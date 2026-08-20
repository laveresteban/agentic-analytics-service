"""Pure-Python analytics engine.

Operates on a *dataset* — a list of row dicts with homogeneous-ish keys. All
functions are deliberately dependency-free (only the stdlib ``statistics``
module) so the service runs anywhere and CI stays fast. Swap in pandas/polars
later behind the same function signatures if you outgrow this.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Any, Iterable

Row = dict[str, Any]
Dataset = list[Row]

# Comparison operators supported by ``filter_rows``.
_OPS = {
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "gt": lambda a, b: a > b,
    "gte": lambda a, b: a >= b,
    "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b,
    "contains": lambda a, b: b in a if a is not None else False,
}

_AGGS = ("sum", "mean", "min", "max", "count", "median")


class AnalyticsError(ValueError):
    """Raised for malformed analytics requests (bad column, op, agg, ...)."""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def columns(dataset: Dataset) -> list[str]:
    """Ordered union of keys seen across rows."""
    seen: dict[str, None] = {}
    for row in dataset:
        for key in row:
            seen.setdefault(key, None)
    return list(seen)


def _numeric_values(dataset: Dataset, column: str) -> list[float]:
    return [row[column] for row in dataset if _is_number(row.get(column))]


def schema(dataset: Dataset) -> dict[str, str]:
    """Infer a coarse type per column: ``numeric``, ``categorical``, or ``empty``."""
    result: dict[str, str] = {}
    for col in columns(dataset):
        values = [row[col] for row in dataset if row.get(col) is not None]
        if not values:
            result[col] = "empty"
        elif all(_is_number(v) for v in values):
            result[col] = "numeric"
        else:
            result[col] = "categorical"
    return result


def describe(dataset: Dataset, cols: Iterable[str] | None = None) -> dict[str, dict]:
    """Summary statistics per column, chosen by inferred type."""
    types = schema(dataset)
    target = list(cols) if cols is not None else list(types)
    out: dict[str, dict] = {}
    for col in target:
        if col not in types:
            raise AnalyticsError(f"unknown column: {col!r}")
        if types[col] == "numeric":
            nums = _numeric_values(dataset, col)
            out[col] = {
                "type": "numeric",
                "count": len(nums),
                "mean": statistics.fmean(nums) if nums else None,
                "median": statistics.median(nums) if nums else None,
                "min": min(nums) if nums else None,
                "max": max(nums) if nums else None,
                "stdev": statistics.stdev(nums) if len(nums) > 1 else 0.0,
            }
        else:
            values = [row[col] for row in dataset if row.get(col) is not None]
            counter = Counter(values)
            top_value, top_count = (counter.most_common(1)[0] if counter else (None, 0))
            out[col] = {
                "type": types[col],
                "count": len(values),
                "unique": len(counter),
                "top": top_value,
                "top_count": top_count,
            }
    return out


def filter_rows(dataset: Dataset, column: str, op: str, value: Any) -> Dataset:
    """Return rows where ``column op value`` holds. Missing values never match."""
    if op not in _OPS:
        raise AnalyticsError(f"unsupported operator: {op!r} (use one of {sorted(_OPS)})")
    predicate = _OPS[op]
    result = []
    for row in dataset:
        cell = row.get(column)
        if cell is None:
            continue
        try:
            if predicate(cell, value):
                result.append(row)
        except TypeError:
            # Incomparable types (e.g. str vs int) simply don't match.
            continue
    return result


def aggregate(
    dataset: Dataset,
    group_by: str,
    metric: str | None = None,
    agg: str = "count",
) -> list[dict]:
    """Group rows by ``group_by`` and reduce ``metric`` with ``agg``.

    ``count`` ignores ``metric``. All other aggregations require a numeric
    ``metric`` column. Results are sorted by value, descending.
    """
    if agg not in _AGGS:
        raise AnalyticsError(f"unsupported agg: {agg!r} (use one of {list(_AGGS)})")
    if agg != "count" and not metric:
        raise AnalyticsError(f"agg {agg!r} requires a metric column")

    buckets: dict[Any, list[float]] = defaultdict(list)
    counts: dict[Any, int] = defaultdict(int)
    for row in dataset:
        key = row.get(group_by)
        counts[key] += 1
        if metric is not None and _is_number(row.get(metric)):
            buckets[key].append(row[metric])

    results = []
    for key in counts:
        if agg == "count":
            value: Any = counts[key]
        else:
            vals = buckets.get(key, [])
            if not vals:
                value = None
            elif agg == "sum":
                value = sum(vals)
            elif agg == "mean":
                value = statistics.fmean(vals)
            elif agg == "median":
                value = statistics.median(vals)
            elif agg == "min":
                value = min(vals)
            else:  # max
                value = max(vals)
        results.append({group_by: key, agg: value})

    results.sort(key=lambda r: (r[agg] is not None, r[agg]), reverse=True)
    return results


def top_n(dataset: Dataset, column: str, n: int = 5, ascending: bool = False) -> Dataset:
    """Rows with the largest (or smallest) ``column`` value."""
    if n < 0:
        raise AnalyticsError("n must be non-negative")
    ranked = [row for row in dataset if row.get(column) is not None]
    ranked.sort(key=lambda r: r[column], reverse=not ascending)
    return ranked[:n]


def correlation(dataset: Dataset, col_a: str, col_b: str) -> float | None:
    """Pearson correlation over rows where both columns are numeric.

    Returns ``None`` when there is too little variance/data to define it.
    """
    pairs = [
        (row[col_a], row[col_b])
        for row in dataset
        if _is_number(row.get(col_a)) and _is_number(row.get(col_b))
    ]
    if len(pairs) < 2:
        return None
    xs, ys = zip(*pairs)
    try:
        corr = statistics.correlation(xs, ys)  # py3.10+
    except statistics.StatisticsError:
        return None
    return None if math.isnan(corr) else corr
