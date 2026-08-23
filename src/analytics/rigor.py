"""Automatic rigor checks — an analyst that tells you when a number misleads.

After a terminal analytics step computes an answer, these checks run over the
same rows and annotate the result with warnings a careful human analyst would
raise: tiny samples, a metric driven by a couple of outliers, a group ranking
that reverses once you control for a confounder (Simpson's paradox), and
many-segment scans that invite cherry-picking.

Every check is pure-Python and cheap. Each returns zero or more findings::

    {"check": "small_sample", "severity": "warning", "message": "...", ...}

The agent attaches the collected findings to a step's observation so the caller
sees the caveats inline with the number, not buried.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any

from src.analytics.engine import Dataset, _is_number, schema

Finding = dict[str, Any]

SMALL_SAMPLE = 5          # groups/samples at or below this are "small"
CONCENTRATION = 0.6       # a single row contributing >=60% of a sum is concentrated
OUTLIER_SIGMA = 3.0       # values this many stdevs from the mean are outliers
MANY_SEGMENTS = 12        # aggregations with more groups than this invite cherry-picking


def _find(check: str, message: str, severity: str = "warning", **extra: Any) -> Finding:
    return {"check": check, "severity": severity, "message": message, **extra}


def _small_sample(working: Dataset, params: dict) -> list[Finding]:
    n = len(working)
    if n == 0:
        return [_find("small_sample", "the result is computed over zero rows", severity="error", n=0)]
    if n <= SMALL_SAMPLE:
        return [_find("small_sample", f"only {n} rows feed this result; treat it as indicative, not conclusive", n=n)]
    return []


def _outliers(working: Dataset, metric: str | None) -> list[Finding]:
    if not metric:
        return []
    vals = [r[metric] for r in working if _is_number(r.get(metric))]
    if len(vals) < 4:
        return []
    mean = statistics.fmean(vals)
    sd = statistics.stdev(vals)
    if sd == 0:
        return []
    extreme = [v for v in vals if abs(v - mean) > OUTLIER_SIGMA * sd]
    if extreme:
        return [_find(
            "outliers",
            f"{len(extreme)} of {len(vals)} {metric!r} values lie beyond {OUTLIER_SIGMA}σ; "
            f"means/sums may be distorted by them",
            metric=metric, count=len(extreme), examples=extreme[:3],
        )]
    return []


def _concentration(working: Dataset, group_by: str, metric: str, agg: str) -> list[Finding]:
    """Flag sum groups whose total is dominated by a single row."""
    if agg != "sum" or not metric:
        return []
    groups: dict[Any, list[float]] = defaultdict(list)
    for r in working:
        if _is_number(r.get(metric)):
            groups[r.get(group_by)].append(r[metric])
    findings: list[Finding] = []
    for key, vals in groups.items():
        total = sum(vals)
        if total > 0 and max(vals) / total >= CONCENTRATION:
            share = max(vals) / total
            findings.append(_find(
                "concentration",
                f"group {key!r}: {share:.0%} of the {metric} sum comes from one row",
                group=key, share=round(share, 3),
            ))
    return findings


def _multiple_comparisons(result: Any) -> list[Finding]:
    if isinstance(result, list) and len(result) > MANY_SEGMENTS:
        return [_find(
            "multiple_comparisons",
            f"{len(result)} segments were compared; the most extreme one will look "
            f"significant by chance — validate before acting on a single standout",
            segments=len(result),
        )]
    return []


def _simpsons_paradox(working: Dataset, group_by: str, metric: str) -> list[Finding]:
    """Detect a mean ranking between two groups that reverses under a confounder.

    For each other categorical column C, compare the overall group means with the
    means computed within each C-stratum. If, restricted to a stratum both groups
    appear in, the ordering flips, that's the classic Simpson's paradox signal.
    """
    types = schema(working)
    if types.get(group_by) not in ("categorical", "numeric"):
        return []

    def _mean(rows: Dataset) -> float | None:
        vals = [r[metric] for r in rows if _is_number(r.get(metric))]
        return statistics.fmean(vals) if vals else None

    overall: dict[Any, float | None] = {}
    by_group: dict[Any, Dataset] = defaultdict(list)
    for r in working:
        by_group[r.get(group_by)].append(r)
    for g, rows in by_group.items():
        overall[g] = _mean(rows)
    groups = [g for g in overall if overall[g] is not None]
    if len(groups) < 2:
        return []

    findings: list[Finding] = []
    for conf, kind in types.items():
        if conf in (group_by, metric) or kind != "categorical":
            continue
        strata: dict[Any, dict[Any, float | None]] = defaultdict(dict)
        for r in working:
            strata[r.get(conf)][r.get(group_by)] = None  # placeholder to collect keys
        # Compute stratum means.
        cell: dict[tuple[Any, Any], Dataset] = defaultdict(list)
        for r in working:
            cell[(r.get(conf), r.get(group_by))].append(r)
        for a in groups:
            for b in groups:
                if a >= b or overall[a] is None or overall[b] is None:
                    continue
                overall_order = overall[a] > overall[b]
                reversed_in = []
                for s in strata:
                    ma, mb = _mean(cell[(s, a)]), _mean(cell[(s, b)])
                    if ma is None or mb is None:
                        continue
                    if (ma > mb) != overall_order:
                        reversed_in.append(s)
                if reversed_in and len(reversed_in) == sum(
                    1 for s in strata if _mean(cell[(s, a)]) is not None and _mean(cell[(s, b)]) is not None
                ):
                    findings.append(_find(
                        "simpsons_paradox",
                        f"controlling for {conf!r}, {a!r} vs {b!r} on mean {metric} reverses "
                        f"in every stratum — the headline ranking is a confounding artifact",
                        severity="high",
                        confounder=conf, groups=[a, b],
                    ))
    return findings


def inspect(tool: str, params: dict, working: Dataset, result: Any) -> list[Finding]:
    """Run the checks relevant to a terminal step; return collected findings."""
    params = params or {}
    findings: list[Finding] = []

    if tool == "aggregate":
        group_by = params.get("group_by")
        metric = params.get("metric")
        agg = params.get("agg", "count")
        findings += _small_sample(working, params)
        findings += _outliers(working, metric)
        findings += _multiple_comparisons(result)
        if group_by and metric:
            findings += _concentration(working, group_by, metric, agg)
            if agg == "mean":
                findings += _simpsons_paradox(working, group_by, metric)
    elif tool in ("describe", "correlation"):
        findings += _small_sample(working, params)
        if tool == "correlation":
            findings += _outliers(working, params.get("col_a"))
            findings += _outliers(working, params.get("col_b"))

    return findings
