"""A tool-using analytics agent.

The agent runs a **plan** — an ordered list of steps — against a dataset,
threading a *working set* of rows through the loop:

    plan -> act (call tool) -> observe (record result) -> persist working set

Steps come in two kinds:

* **transforms** (``filter``, ``top_n``) narrow the working set for later steps;
* **terminals** (``schema``, ``describe``, ``aggregate``, ``correlation``)
  read the working set and emit an observation.

This planner is deterministic and offline. It is structured so an LLM planner
can later emit the same step list from a natural-language goal without changing
the executor.
"""

from __future__ import annotations

from typing import Any

from src.agents.base import ToolRegistry
from src.analytics import engine
from src.analytics.engine import AnalyticsError, Dataset

_TRANSFORMS = {"filter", "top_n"}


class AnalyticsAgent:
    def __init__(self) -> None:
        self.tools = ToolRegistry()
        self.tools.register("schema", "Infer column types.", engine.schema)
        self.tools.register("describe", "Summary statistics per column.", engine.describe)
        self.tools.register("filter", "Keep rows matching column/op/value.", engine.filter_rows)
        self.tools.register("aggregate", "Group by a column and reduce a metric.", engine.aggregate)
        self.tools.register("top_n", "Rank rows by a column.", engine.top_n)
        self.tools.register("correlation", "Pearson correlation of two columns.", engine.correlation)

    def capabilities(self) -> list[dict[str, str]]:
        return self.tools.describe()

    def _act(self, step: dict[str, Any], working: Dataset) -> Any:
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
        if tool == "schema":
            return engine.schema(working)
        if tool == "describe":
            return engine.describe(working, params.get("columns"))
        if tool == "aggregate":
            return engine.aggregate(working, params["group_by"], params.get("metric"), params.get("agg", "count"))
        if tool == "correlation":
            return engine.correlation(working, params["col_a"], params["col_b"])
        raise AnalyticsError(f"unhandled tool: {tool!r}")  # pragma: no cover

    def run(self, dataset: Dataset, plan: list[dict[str, Any]]) -> dict[str, Any]:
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
                result = self._act(step, working)
            except (KeyError, AnalyticsError) as exc:
                raise AnalyticsError(f"step {index} ({step.get('tool')!r}): {exc}") from exc

            observation: dict[str, Any] = {"step": index, "tool": step["tool"]}
            if step["tool"] in _TRANSFORMS:
                working = result
                observation["rows_remaining"] = len(working)
            else:
                observation["result"] = result
                final = result
            trace.append(observation)

        return {"steps": len(plan), "rows_in": len(dataset), "trace": trace, "result": final}
