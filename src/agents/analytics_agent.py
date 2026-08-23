"""A tool-using analytics agent.

The agent runs a **plan** — an ordered list of steps — against a dataset,
threading a *working set* of rows through the loop:

    plan -> act (call tool) -> observe (record result) -> persist working set

Steps come in two kinds:

* **transforms** (``filter``, ``top_n``, ``join``) narrow or reshape the working
  set for later steps;
* **terminals** (``schema``, ``describe``, ``aggregate``, ``correlation``,
  ``resample``, ``rolling``, ``period_over_period``, ``chart``) read the working
  set and emit an observation.

Every terminal observation is annotated with automatic **rigor findings** (see
:mod:`src.analytics.rigor`) — small-sample, outlier, concentration, Simpson's
paradox, and many-segment caveats — so the caller sees when a number misleads.

This planner is deterministic and offline. It is structured so an LLM planner
can later emit the same step list from a natural-language goal without changing
the executor.
"""

from __future__ import annotations

from typing import Any, Callable

from src.agents.base import ToolRegistry
from src.analytics import charts, engine, rigor
from src.analytics.engine import AnalyticsError, Dataset

_TRANSFORMS = {"filter", "top_n", "join"}

# Resolves a dataset id to its rows (for joins). Injected per run.
Resolver = Callable[[str], Dataset]


class AnalyticsAgent:
    def __init__(self) -> None:
        self.tools = ToolRegistry()
        self.tools.register("schema", "Infer column types.", engine.schema)
        self.tools.register("describe", "Summary statistics per column.", engine.describe)
        self.tools.register("filter", "Keep rows matching column/op/value.", engine.filter_rows)
        self.tools.register("aggregate", "Group by a column and reduce a metric.", engine.aggregate)
        self.tools.register("top_n", "Rank rows by a column.", engine.top_n)
        self.tools.register("correlation", "Pearson correlation of two columns.", engine.correlation)
        self.tools.register("join", "Join another dataset on a key column.", engine.join)
        self.tools.register("resample", "Bucket rows into calendar periods.", engine.resample)
        self.tools.register("rolling", "Trailing rolling-window over a metric.", engine.rolling)
        self.tools.register("period_over_period", "Period deltas and percent change.", engine.period_over_period)
        self.tools.register("chart", "Build a Vega-Lite chart spec from the working set.", charts.vega_spec)

    def capabilities(self) -> list[dict[str, str]]:
        return self.tools.describe()

    def _act(self, step: dict[str, Any], working: Dataset, resolver: Resolver | None, last_result: Any) -> Any:
        tool = step.get("tool")
        params = step.get("params", {}) or {}
        if not isinstance(params, dict):
            raise AnalyticsError("step 'params' must be an object")
        if tool not in self.tools:
            raise AnalyticsError(f"unknown tool: {tool!r}")

        if tool == "filter":
            return engine.filter_rows(working, params["column"], params.get("op", "eq"), params.get("value"))
        if tool == "top_n":
            return engine.top_n(working, params["column"], params.get("n", 5), params.get("ascending", False))
        if tool == "join":
            right = self._resolve_right(params, resolver)
            return engine.join(
                working, right, params["on"], params.get("how", "inner"),
                params.get("right_on"), params.get("suffix", "_right"),
            )
        if tool == "schema":
            return engine.schema(working)
        if tool == "describe":
            return engine.describe(working, params.get("columns"))
        if tool == "aggregate":
            return engine.aggregate(working, params["group_by"], params.get("metric"), params.get("agg", "count"))
        if tool == "correlation":
            return engine.correlation(working, params["col_a"], params["col_b"])
        if tool == "resample":
            return engine.resample(working, params["date_column"], params.get("freq", "month"),
                                   params.get("metric"), params.get("agg", "sum"))
        if tool == "rolling":
            return engine.rolling(working, params["date_column"], params["metric"],
                                  params.get("window", 3), params.get("agg", "mean"))
        if tool == "period_over_period":
            return engine.period_over_period(working, params["date_column"], params.get("metric"),
                                             params.get("freq", "month"), params.get("agg", "sum"))
        if tool == "chart":
            source = last_result if params.get("from") == "result" and isinstance(last_result, list) else working
            x, y = params.get("x"), params.get("y")
            if params.get("auto"):
                if not source or not isinstance(source, list) or not isinstance(source[0], dict):
                    raise AnalyticsError("chart 'auto' needs a non-empty list result to infer axes")
                fields = list(source[0].keys())
                if len(fields) < 2:
                    raise AnalyticsError("chart 'auto' needs a result with at least two fields")
                x, y = fields[0], fields[1]
            return charts.vega_spec(source, x, y, params.get("mark", "bar"),
                                    params.get("color"), params.get("title"))
        raise AnalyticsError(f"unhandled tool: {tool!r}")  # pragma: no cover

    @staticmethod
    def _resolve_right(params: dict[str, Any], resolver: Resolver | None) -> Dataset:
        if "right" in params and isinstance(params["right"], list):
            return params["right"]
        right_id = params.get("right_dataset_id")
        if right_id and resolver is not None:
            return resolver(right_id)
        raise AnalyticsError("join needs 'right' rows or a resolvable 'right_dataset_id'")

    def run(
        self,
        dataset: Dataset,
        plan: list[dict[str, Any]],
        resolver: Resolver | None = None,
    ) -> dict[str, Any]:
        """Execute ``plan`` against ``dataset``; return a trace + final result."""
        if not isinstance(plan, list):
            raise AnalyticsError("plan must be a list of steps")

        working: Dataset = list(dataset)
        trace: list[dict[str, Any]] = []
        final: Any = None

        for index, step in enumerate(plan):
            if not isinstance(step, dict) or "tool" not in step:
                raise AnalyticsError(f"step {index} must be an object with a 'tool' field")
            try:
                result = self._act(step, working, resolver, final)
            except (KeyError, AnalyticsError) as exc:
                raise AnalyticsError(f"step {index} ({step.get('tool')!r}): {exc}") from exc

            observation: dict[str, Any] = {"step": index, "tool": step["tool"]}
            if step["tool"] in _TRANSFORMS:
                working = result
                observation["rows_remaining"] = len(working)
            else:
                observation["result"] = result
                findings = rigor.inspect(step["tool"], step.get("params", {}) or {}, working, result)
                if findings:
                    observation["findings"] = findings
                final = result
            trace.append(observation)

        return {"steps": len(plan), "rows_in": len(dataset), "trace": trace, "result": final}
