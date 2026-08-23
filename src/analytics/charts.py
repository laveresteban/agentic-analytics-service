"""Build Vega-Lite chart specs from analytics results.

A *terminal* analytics step can return a chart instead of raw numbers, so a
plain-language ask like "revenue by product as a bar chart" answers with
something renderable. We emit a `Vega-Lite <https://vega.github.io/vega-lite/>`_
spec — a plain JSON dict — so no plotting library is needed here; any frontend
(or the docs) can render it. Depends only on the standard library.
"""

from __future__ import annotations

from typing import Any

from src.analytics.engine import AnalyticsError, Dataset, schema

Row = dict[str, Any]

_MARKS = ("bar", "line", "point", "area")
# Vega-Lite encoding "type" per inferred engine type.
_ENCODING_TYPE = {"numeric": "quantitative", "categorical": "nominal", "empty": "nominal"}


def _infer_type(rows: Dataset, column: str) -> str:
    return _ENCODING_TYPE.get(schema(rows).get(column, "categorical"), "nominal")


def vega_spec(
    rows: Dataset,
    x: str,
    y: str,
    mark: str = "bar",
    color: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """Return a Vega-Lite spec plotting ``y`` against ``x`` over ``rows``.

    ``mark`` is one of ``bar``, ``line``, ``point``, ``area``. Encoding types are
    inferred from the data so numeric axes are quantitative and labels nominal.
    """
    if mark not in _MARKS:
        raise AnalyticsError(f"unsupported mark: {mark!r} (use one of {list(_MARKS)})")
    if not rows:
        raise AnalyticsError("cannot build a chart from an empty result")
    present = set().union(*(r.keys() for r in rows))
    for axis, col in (("x", x), ("y", y)):
        if col not in present:
            raise AnalyticsError(f"chart {axis} column {col!r} not in data (have {sorted(present)})")

    encoding: dict[str, Any] = {
        "x": {"field": x, "type": _infer_type(rows, x)},
        "y": {"field": y, "type": _infer_type(rows, y)},
    }
    if color and color in present:
        encoding["color"] = {"field": color, "type": _infer_type(rows, color)}

    spec: dict[str, Any] = {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "mark": {"type": mark, "tooltip": True},
        "encoding": encoding,
        "data": {"values": list(rows)},
    }
    if title:
        spec["title"] = title
    return spec
