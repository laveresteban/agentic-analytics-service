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
from datetime import date, datetime
from typing import Any, Iterable

# Bump on any change to analytics semantics — receipts pin this so a result can
# be tied to the exact engine that produced it.
__version__ = "0.3.0"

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


# --------------------------------------------------------------------------- #
# Joins across datasets
# --------------------------------------------------------------------------- #
def join(
    left: Dataset,
    right: Dataset,
    on: str,
    how: str = "inner",
    right_on: str | None = None,
    suffix: str = "_right",
) -> Dataset:
    """Join two datasets on a key column.

    ``how`` is ``inner`` (only matching keys) or ``left`` (every left row, with
    right columns filled where a match exists). ``right_on`` lets the right key
    have a different name. Overlapping non-key columns from the right side are
    renamed with ``suffix`` so no data is silently dropped.
    """
    if how not in ("inner", "left"):
        raise AnalyticsError(f"unsupported join type: {how!r} (use 'inner' or 'left')")
    r_key = right_on or on

    # Index the right side by join key (first match wins per key group; all
    # matches are emitted so a one-to-many join fans out as expected).
    index: dict[Any, list[Row]] = defaultdict(list)
    for row in right:
        if r_key in row and row[r_key] is not None:
            index[row[r_key]].append(row)

    left_cols = set(columns(left))

    def _merge(l_row: Row, r_row: Row | None) -> Row:
        merged = dict(l_row)
        if r_row is None:
            return merged
        for key, val in r_row.items():
            if key == r_key:
                continue
            merged[key + suffix if key in left_cols else key] = val
        return merged

    out: Dataset = []
    for l_row in left:
        matches = index.get(l_row.get(on), [])
        if matches:
            out.extend(_merge(l_row, r_row) for r_row in matches)
        elif how == "left":
            out.append(_merge(l_row, None))
    return out


# --------------------------------------------------------------------------- #
# Time-series primitives
# --------------------------------------------------------------------------- #
_PERIOD_FREQS = ("day", "week", "month", "quarter", "year")


def _as_datetime(value: Any) -> datetime | None:
    """Best-effort parse of a cell into a ``datetime`` (dates become midnight)."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        text = value.strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            for fmt in ("%Y/%m/%d", "%m/%d/%Y", "%d-%m-%Y"):
                try:
                    return datetime.strptime(value.strip(), fmt)
                except ValueError:
                    continue
    return None


def _period_key(dt: datetime, freq: str) -> str:
    """Canonical, sortable label for the period ``dt`` falls in."""
    if freq == "day":
        return dt.strftime("%Y-%m-%d")
    if freq == "week":
        iso = dt.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    if freq == "month":
        return dt.strftime("%Y-%m")
    if freq == "quarter":
        return f"{dt.year}-Q{(dt.month - 1) // 3 + 1}"
    if freq == "year":
        return dt.strftime("%Y")
    raise AnalyticsError(f"unsupported freq: {freq!r} (use one of {list(_PERIOD_FREQS)})")


def _reduce(vals: list[float], agg: str) -> Any:
    if not vals:
        return None
    if agg == "sum":
        return sum(vals)
    if agg == "mean":
        return statistics.fmean(vals)
    if agg == "median":
        return statistics.median(vals)
    if agg == "min":
        return min(vals)
    if agg == "max":
        return max(vals)
    if agg == "count":
        return len(vals)
    raise AnalyticsError(f"unsupported agg: {agg!r} (use one of {list(_AGGS)})")


def resample(
    dataset: Dataset,
    date_column: str,
    freq: str = "month",
    metric: str | None = None,
    agg: str = "sum",
) -> list[dict]:
    """Bucket rows into calendar periods and reduce a metric per period.

    Returns one row per period, sorted chronologically, with keys
    ``period`` and ``<agg>``. ``count`` ignores ``metric``.
    """
    if freq not in _PERIOD_FREQS:
        raise AnalyticsError(f"unsupported freq: {freq!r} (use one of {list(_PERIOD_FREQS)})")
    if agg != "count" and not metric:
        raise AnalyticsError(f"agg {agg!r} requires a metric column")

    buckets: dict[str, list[float]] = defaultdict(list)
    for row in dataset:
        dt = _as_datetime(row.get(date_column))
        if dt is None:
            continue
        key = _period_key(dt, freq)
        if agg == "count":
            buckets[key].append(1)
        elif _is_number(row.get(metric)):
            buckets[key].append(row[metric])
        else:
            buckets.setdefault(key, [])

    return [{"period": k, agg: _reduce(v, agg)} for k, v in sorted(buckets.items())]


def rolling(
    dataset: Dataset,
    date_column: str,
    metric: str,
    window: int = 3,
    agg: str = "mean",
) -> list[dict]:
    """Trailing rolling-window reduction of ``metric`` ordered by ``date_column``.

    Rows are sorted chronologically; each output row carries the original
    ``date`` and metric plus ``rolling_<agg>`` over the trailing ``window`` rows
    (``None`` until the window fills).
    """
    if window < 1:
        raise AnalyticsError("window must be >= 1")
    dated = [
        (dt, row[metric])
        for row in dataset
        if (dt := _as_datetime(row.get(date_column))) is not None and _is_number(row.get(metric))
    ]
    dated.sort(key=lambda p: p[0])
    out: list[dict] = []
    for i, (dt, val) in enumerate(dated):
        if i + 1 >= window:
            win = [v for _, v in dated[i + 1 - window : i + 1]]
            rolled = _reduce(win, agg)
        else:
            rolled = None
        out.append({"date": dt.isoformat(), metric: val, f"rolling_{agg}": rolled})
    return out


def period_over_period(
    dataset: Dataset,
    date_column: str,
    metric: str | None = None,
    freq: str = "month",
    agg: str = "sum",
) -> list[dict]:
    """Resample to periods, then add the delta and percent change vs the prior period."""
    series = resample(dataset, date_column, freq, metric, agg)
    out: list[dict] = []
    prev: Any = None
    for point in series:
        value = point[agg]
        delta = pct = None
        if _is_number(value) and _is_number(prev):
            delta = value - prev
            pct = (delta / prev * 100.0) if prev != 0 else None
        out.append({**point, "delta": delta, "pct_change": pct})
        prev = value
    return out
