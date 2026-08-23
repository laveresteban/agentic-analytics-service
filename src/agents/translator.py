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
schema and categorical values, understands time-series phrasing ("monthly
revenue", "3-month rolling average", "month over month"), can emit charts ("as a
bar chart"), and expands **semantic-layer** definitions (a pinned metric like
"active_revenue"). It also *surfaces its assumptions* so a caller can see and
contest them. It implements the :class:`Translator` protocol, so an LLM-backed
translator can be swapped in without touching the agent or API.
"""

from __future__ import annotations

import re
from typing import Any, Protocol, runtime_checkable

from src.analytics.engine import Dataset, schema as infer_schema
from src.analytics.semantic import SemanticLayer, SemanticError, semantic_layer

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

# Calendar-period words -> engine freq. Adjective forms map too ("monthly").
_FREQ_WORDS = {
    "day": "day", "daily": "day",
    "week": "week", "weekly": "week",
    "month": "month", "monthly": "month",
    "quarter": "quarter", "quarterly": "quarter",
    "year": "year", "yearly": "year", "annual": "year", "annually": "year",
}

# Chart mark keywords -> Vega-Lite mark.
_MARK_WORDS = {"bar": "bar", "line": "line", "area": "area", "point": "point", "scatter": "point"}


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


def _first_column_of(types: dict[str, str], kind: str) -> str | None:
    return next((c for c, k in types.items() if k == kind), None)


class RuleBasedTranslator:
    """Keyword-grammar translator. Implements :class:`Translator`."""

    def __init__(self, semantic: SemanticLayer | None = None) -> None:
        # Defaults to the shared module-level layer so pinned definitions apply.
        self.semantic = semantic if semantic is not None else semantic_layer

    def translate(self, query: str, dataset: Dataset) -> Plan:
        return self.translate_with_assumptions(query, dataset)[0]

    def translate_with_assumptions(self, query: str, dataset: Dataset) -> tuple[Plan, list[str]]:
        """Like :meth:`translate`, but also return the assumptions it made.

        Assumptions are human-readable notes ("defaulted agg to 'sum'",
        "resolved 'south' to region == south", "expanded metric 'active_revenue'")
        so the caller can see and contest what the translator inferred.
        """
        if not query or not query.strip():
            raise TranslationError("empty query")
        types = infer_schema(dataset)
        index = _categorical_index(dataset, types)
        assumptions: list[str] = []

        # Semantic-layer metric/dimension expansion happens before clause parsing.
        query, prefix_steps = self._expand_semantics(query, assumptions)

        plan: Plan = list(prefix_steps)
        for clause in self._split(query):
            step = self._parse_clause(clause, types, index, assumptions)
            if step is not None:
                plan.append(step)
        if not plan:
            raise TranslationError(f"could not parse any step from: {query!r}")
        return plan, assumptions

    # -- semantic expansion ------------------------------------------------- #
    def _expand_semantics(self, query: str, assumptions: list[str]) -> tuple[str, Plan]:
        """Replace defined dimension/metric names with their underlying columns.

        Dimensions become pre-filter steps; metrics substitute their base column
        into the query (so downstream aggregate/describe parsing picks it up) and
        record the default aggregation. Records each expansion as an assumption.
        """
        prefix: Plan = []
        low = query.lower()
        for name in self.semantic.dimension_names():
            if re.search(rf"\b{re.escape(name)}\b", low):
                dim = self.semantic.get_dimension(name)
                prefix.append(dim.step())
                query = re.sub(rf"\b{re.escape(name)}\b", "", query, flags=re.IGNORECASE)
                assumptions.append(
                    f"expanded dimension {name!r} (v{dim.version}) to "
                    f"{dim.column} {dim.op} {dim.value!r}"
                )
        low = query.lower()
        for name in self.semantic.metric_names():
            if re.search(rf"\b{re.escape(name)}\b", low):
                met = self.semantic.get_metric(name)
                prefix.extend(dict(f) for f in met.filters)
                # Substitute the metric name with its base column for parsing.
                query = re.sub(rf"\b{re.escape(name)}\b", met.column, query, flags=re.IGNORECASE)
                assumptions.append(
                    f"expanded metric {name!r} (v{met.version}) to column "
                    f"{met.column!r} (default agg {met.agg!r}), applying {len(met.filters)} filter(s)"
                )
        return query, prefix

    # -- clause splitting --------------------------------------------------- #
    @staticmethod
    def _split(query: str) -> list[str]:
        # Separate on "then", "and then", semicolons, and commas. Plain "and"
        # is left intact so "revenue and units" (correlation) stays one clause.
        parts = re.split(r"\band then\b|\bthen\b|;|,", query, flags=re.IGNORECASE)
        return [p.strip() for p in parts if p.strip()]

    # -- clause dispatch ---------------------------------------------------- #
    def _parse_clause(
        self, clause: str, types: dict[str, str], index: dict[str, str], assumptions: list[str]
    ) -> Step | None:
        low = clause.lower().strip()

        if re.fullmatch(r"(show\s+)?(schema|columns|types|dtypes)", low):
            return {"tool": "schema"}

        # Chart-only clause ("as a bar chart", "plot it") charts the prior result.
        chart = self._try_parse_chart(clause, low, types, assumptions)
        if chart is not None:
            return chart

        if re.match(r"^(describe|summar(y|ize)|profile|stats|statistics)\b", low):
            cols = [c for c in types if re.search(rf"\b{re.escape(c.lower())}\b", low)]
            params = {"columns": cols} if cols else {}
            return {"tool": "describe", "params": params}

        if "correlat" in low or "relationship between" in low:
            return self._parse_correlation(clause, types)

        # Time-series: month-over-month, rolling/moving average, per-period.
        ts = self._try_parse_timeseries(clause, low, types, assumptions)
        if ts is not None:
            return ts

        if re.match(r"^(top|bottom|highest|lowest|largest|smallest)\b", low):
            return self._parse_top_n(clause, low, types)

        agg_step = self._try_parse_aggregate(clause, low, types, assumptions)
        if agg_step is not None:
            return agg_step

        return self._parse_filter(clause, types, index, assumptions)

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

    # -- charts ------------------------------------------------------------- #
    def _try_parse_chart(
        self, clause: str, low: str, types: dict[str, str], assumptions: list[str]
    ) -> Step | None:
        if not re.search(r"\b(chart|plot|graph|visuali[sz]e)\b", low):
            return None
        mark = next((_MARK_WORDS[w] for w in _MARK_WORDS if re.search(rf"\b{w}\b", low)), "bar")
        # If this clause is *only* about charting (no metric to compute), chart
        # the previous step's result using its first two fields.
        cols = [c for c in types if re.search(rf"\b{re.escape(c.lower())}\b", low)]
        if len(cols) >= 2:
            params = {"x": cols[0], "y": cols[1], "mark": mark, "from": "result"}
        else:
            # Chart the prior aggregate result: x = group label, y = value.
            params = {"x": "__auto__", "y": "__auto__", "mark": mark, "from": "result", "auto": True}
        assumptions.append(f"charting the prior result as a {mark} chart")
        return {"tool": "chart", "params": params}

    # -- time series -------------------------------------------------------- #
    def _try_parse_timeseries(
        self, clause: str, low: str, types: dict[str, str], assumptions: list[str]
    ) -> Step | None:
        date_col = _first_column_of(types, "date") or self._guess_date_column(types)
        freq_word = next((w for w in _FREQ_WORDS if re.search(rf"\b{w}\b", low)), None)
        is_pop = bool(re.search(r"\b(month|period|year|quarter|week)[ -]over[ -](month|period|year|quarter|week)\b", low)
                      or "period over period" in low)
        is_rolling = bool(re.search(r"\b(rolling|moving|trailing)\b", low))

        if not (is_pop or is_rolling or freq_word):
            return None
        if date_col is None:
            return None  # fall through to other parsers when there's no time axis

        metric = next(
            (c for c in types if types[c] == "numeric" and re.search(rf"\b{re.escape(c)}\b", low)),
            None,
        )
        agg_word = next((w for w in _AGG_WORDS if re.search(rf"\b{w}\b", low)), None)
        agg = _AGG_WORDS.get(agg_word, "mean" if is_rolling else "sum")
        freq = _FREQ_WORDS.get(freq_word, "month")

        if is_rolling:
            if metric is None:
                raise TranslationError(f"rolling window needs a numeric metric, in {clause!r}")
            num = re.search(r"\b(\d+)\b", low)
            window = int(num.group(1)) if num else 3
            assumptions.append(f"rolling {agg} over a {window}-row window on {metric!r} by {date_col!r}")
            return {"tool": "rolling", "params": {"date_column": date_col, "metric": metric,
                                                  "window": window, "agg": agg}}
        if is_pop:
            assumptions.append(f"period-over-period {agg} of {metric or 'rows'} by {freq} on {date_col!r}")
            params = {"date_column": date_col, "freq": freq, "agg": agg}
            if metric:
                params["metric"] = metric
            return {"tool": "period_over_period", "params": params}

        # Plain per-period resample.
        if metric is None and agg != "count":
            agg = "count"
        assumptions.append(f"resampling {metric or 'rows'} to {freq} buckets with {agg} on {date_col!r}")
        params = {"date_column": date_col, "freq": freq, "agg": agg}
        if metric:
            params["metric"] = metric
        return {"tool": "resample", "params": params}

    @staticmethod
    def _guess_date_column(types: dict[str, str]) -> str | None:
        """Heuristic: a column named like a date, treated as the time axis."""
        for col in types:
            if re.search(r"\b(date|day|month|time|timestamp|period)\b", col.lower()):
                return col
        return None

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
    def _try_parse_aggregate(
        self, clause: str, low: str, types: dict[str, str], assumptions: list[str]
    ) -> Step | None:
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
            assumptions.append(f"defaulted aggregation to {agg!r}")
        if agg != "count" and metric is None:
            raise TranslationError(
                f"'{agg}' needs a numeric column to aggregate, in {clause!r}"
            )
        params: dict[str, Any] = {"group_by": group_by, "agg": agg}
        if metric is not None:
            params["metric"] = metric
        return {"tool": "aggregate", "params": params}

    # -- filter ------------------------------------------------------------- #
    def _parse_filter(
        self, clause: str, types: dict[str, str], index: dict[str, str], assumptions: list[str]
    ) -> Step:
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
            assumptions.append(f"resolved {body.strip()!r} to {index[key]} == {body.strip()!r}")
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
