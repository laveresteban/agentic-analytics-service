"""Translate human-friendly queries into analytics plans.

Turns a sentence like::

    filter to south then sum revenue per product

into the step list the :class:`~src.agents.analytics_agent.AnalyticsAgent`
executes::

    [
      {"tool": "filter",    "params": {"column": "region", "op": "eq", "value": "south"}},
      {"tool": "aggregate", "params": {"group_by": "product", "metric": "revenue", "agg": "sum"}},
    ]

This is a **deterministic, offline** translator: no API key, no network. It
resolves bare terms (``south``) to ``column = value`` using the dataset's own
schema and categorical values. It is intentionally a small keyword grammar, not
a full NLP model — but it implements the :class:`Translator` protocol, so an
LLM-backed translator can be swapped in without touching the agent or API.
"""

from __future__ import annotations

import re
from typing import Any, Protocol, runtime_checkable

from src.analytics.engine import Dataset, schema as infer_schema

Step = dict[str, Any]
Plan = list[Step]


class TranslationError(ValueError):
    """Raised when a clause can't be mapped to a known analytics step."""


@runtime_checkable
class Translator(Protocol):
    """Anything that turns a natural-language query into a plan."""

    def translate(self, query: str, dataset: Dataset) -> Plan:  # pragma: no cover
        ...


# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #
# Aggregation words -> engine agg name.
_AGG_WORDS = {
    "sum": "sum", "total": "sum",
    "average": "mean", "avg": "mean", "mean": "mean",
    "median": "median",
    "min": "min", "minimum": "min", "smallest": "min", "lowest": "min",
    "max": "max", "maximum": "max", "largest": "max", "highest": "max",
    "count": "count", "number": "count",
}

# Filter comparison phrases, longest first so "greater than or equal" wins over
# "greater than". Each maps to an engine operator.
_OP_PHRASES: list[tuple[str, str]] = [
    ("greater than or equal to", "gte"),
    ("less than or equal to", "lte"),
    ("at least", "gte"),
    ("at most", "lte"),
    ("greater than", "gt"),
    ("more than", "gt"),
    ("less than", "lt"),
    ("fewer than", "lt"),
    ("not equal to", "ne"),
    ("is not", "ne"),
    ("equal to", "eq"),
    ("equals", "eq"),
    ("contains", "contains"),
    ("includes", "contains"),
    ("above", "gt"),
    ("over", "gt"),
    ("below", "lt"),
    ("under", "lt"),
    (">=", "gte"),
    ("<=", "lte"),
    ("!=", "ne"),
    (">", "gt"),
    ("<", "lt"),
    ("=", "eq"),
    (" is ", "eq"),
]

# Words to strip from the front of a filter clause.
_FILTER_LEAD = re.compile(
    r"^(filter(ed)?|keep|only|just|show|find|rows?|records?|where|with|to|for|in)\b\s*",
    re.IGNORECASE,
)


def _cast(value: str) -> Any:
    """Best-effort scalar cast: int -> float -> stripped string."""
    value = value.strip().strip("'\"").strip()
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def _categorical_index(dataset: Dataset, types: dict[str, str]) -> dict[str, str]:
    """Map each lowercased categorical value to the column it appears in.

    First column wins on ties, which is deterministic across runs.
    """
    index: dict[str, str] = {}
    for col, kind in types.items():
        if kind != "categorical":
            continue
        for row in dataset:
            val = row.get(col)
            if isinstance(val, str):
                index.setdefault(val.lower(), col)
    return index


def _find_column(text: str, types: dict[str, str]) -> str | None:
    """First schema column mentioned as a whole word in ``text``."""
    best: tuple[int, str] | None = None
    low = text.lower()
    for col in types:
        m = re.search(rf"\b{re.escape(col.lower())}\b", low)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), col)
    return best[1] if best else None


class RuleBasedTranslator:
    """Keyword-grammar translator. Implements :class:`Translator`."""

    def translate(self, query: str, dataset: Dataset) -> Plan:
        if not query or not query.strip():
            raise TranslationError("empty query")
        types = infer_schema(dataset)
        index = _categorical_index(dataset, types)

        plan: Plan = []
        for clause in self._split(query):
            plan.append(self._parse_clause(clause, types, index))
        if not plan:
            raise TranslationError(f"could not parse any step from: {query!r}")
        return plan

    # -- clause splitting --------------------------------------------------- #
    @staticmethod
    def _split(query: str) -> list[str]:
        # Separate on "then", "and then", semicolons, and commas. Plain "and"
        # is left intact so "revenue and units" (correlation) stays one clause.
        parts = re.split(r"\band then\b|\bthen\b|;|,", query, flags=re.IGNORECASE)
        return [p.strip() for p in parts if p.strip()]

    # -- clause dispatch ---------------------------------------------------- #
    def _parse_clause(self, clause: str, types: dict[str, str], index: dict[str, str]) -> Step:
        low = clause.lower().strip()

        if re.fullmatch(r"(show\s+)?(schema|columns|types|dtypes)", low):
            return {"tool": "schema"}

        if re.match(r"^(describe|summar(y|ize)|profile|stats|statistics)\b", low):
            cols = [c for c in types if re.search(rf"\b{re.escape(c.lower())}\b", low)]
            params = {"columns": cols} if cols else {}
            return {"tool": "describe", "params": params}

        if "correlat" in low or "relationship between" in low:
            return self._parse_correlation(clause, types)

        if re.match(r"^(top|bottom|highest|lowest|largest|smallest)\b", low):
            return self._parse_top_n(clause, low, types)

        agg_step = self._try_parse_aggregate(clause, low, types)
        if agg_step is not None:
            return agg_step

        return self._parse_filter(clause, types, index)

    # -- correlation -------------------------------------------------------- #
    def _parse_correlation(self, clause: str, types: dict[str, str]) -> Step:
        cols = re.findall(r"\b(\w+)\b", clause.lower())
        found = [c for c in cols if c in types]
        # De-duplicate while preserving order.
        ordered = list(dict.fromkeys(found))
        if len(ordered) < 2:
            raise TranslationError(
                f"correlation needs two known columns; found {ordered or 'none'} in {clause!r}"
            )
        return {"tool": "correlation", "params": {"col_a": ordered[0], "col_b": ordered[1]}}

    # -- top_n -------------------------------------------------------------- #
    def _parse_top_n(self, clause: str, low: str, types: dict[str, str]) -> Step:
        ascending = bool(re.match(r"^(bottom|lowest|smallest)\b", low))
        num_match = re.search(r"\b(\d+)\b", low)
        n = int(num_match.group(1)) if num_match else 5
        # Column: prefer the one after "by", else any numeric column mentioned.
        after_by = re.search(r"\bby\b\s+(.*)$", low)
        column = _find_column(after_by.group(1), types) if after_by else None
        if column is None:
            column = _find_column(low, types)
        if column is None:
            raise TranslationError(f"top/bottom needs a column to rank by, in {clause!r}")
        return {"tool": "top_n", "params": {"column": column, "n": n, "ascending": ascending}}

    # -- aggregate ---------------------------------------------------------- #
    def _try_parse_aggregate(self, clause: str, low: str, types: dict[str, str]) -> Step | None:
        group_match = re.search(r"\b(?:per|by|grouped by|for each)\b\s+(.*)$", low)
        agg_word = next((w for w in _AGG_WORDS if re.search(rf"\b{w}\b", low)), None)
        if group_match is None and agg_word is None:
            return None

        if group_match is None:
            raise TranslationError(
                f"aggregation {clause!r} is missing a group ('... per <column>')"
            )
        group_by = _find_column(group_match.group(1), types)
        if group_by is None:
            raise TranslationError(f"unknown group-by column in {clause!r}")

        agg = _AGG_WORDS.get(agg_word) if agg_word else None
        # Metric = a numeric column mentioned before the "per/by" split.
        head = low[: group_match.start()]
        metric = next(
            (c for c in types if types[c] == "numeric" and re.search(rf"\b{re.escape(c)}\b", head)),
            None,
        )
        if agg is None:
            agg = "sum" if metric else "count"
        if agg != "count" and metric is None:
            raise TranslationError(
                f"'{agg}' needs a numeric column to aggregate, in {clause!r}"
            )
        params: dict[str, Any] = {"group_by": group_by, "agg": agg}
        if metric is not None:
            params["metric"] = metric
        return {"tool": "aggregate", "params": params}

    # -- filter ------------------------------------------------------------- #
    def _parse_filter(self, clause: str, types: dict[str, str], index: dict[str, str]) -> Step:
        body = clause.strip()
        while True:
            stripped = _FILTER_LEAD.sub("", body).strip()
            if stripped == body:
                break
            body = stripped
        low = body.lower()

        for phrase, op in _OP_PHRASES:
            pos = low.find(phrase)
            if pos == -1:
                continue
            left = body[:pos].strip()
            right = body[pos + len(phrase):].strip()
            column = _find_column(left, types) or _find_column(right, types)
            if column is None:
                continue
            # The value is whichever side isn't the column.
            value_text = right if _find_column(left, types) else left
            value_text = re.sub(rf"\b{re.escape(column)}\b", "", value_text, flags=re.IGNORECASE).strip()
            return {"tool": "filter", "params": {"column": column, "op": op, "value": _cast(value_text)}}

        # No operator phrase: treat the remaining text as a bare categorical
        # value and infer its column from the dataset (e.g. "south").
        key = body.lower().strip()
        if key in index:
            return {"tool": "filter", "params": {"column": index[key], "op": "eq", "value": body.strip()}}

        raise TranslationError(
            f"could not understand clause {clause!r}. Try 'where <column> <op> <value>', "
            f"'<agg> <metric> per <column>', 'top N by <column>', or a known category value."
        )


# Default translator used by the app.
default_translator: Translator = RuleBasedTranslator()


def translate(query: str, dataset: Dataset, translator: Translator | None = None) -> Plan:
    """Convenience wrapper around the default (or a supplied) translator."""
    return (translator or default_translator).translate(query, dataset)
