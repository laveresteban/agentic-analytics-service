"""A shared, versioned semantic layer — the agent's accumulating memory.

Most analytics tools re-derive every definition from scratch on each query. Here
a team pins the definitions that matter once — *"active revenue excludes
refunds"*, *"core region means north or south"* — and every later query resolves
against them. Definitions are **versioned**: each change bumps a version and
keeps history, so an answer can cite exactly which definition of a metric it
used.

Two kinds of definition:

* **metrics** — a numeric column plus a default aggregation and optional
  pre-filters (e.g. ``status != refunded``). Referencing the metric name in a
  query expands into those filters + the aggregation.
* **dimensions** — a named ``column op value`` predicate (e.g. ``core_region``)
  that expands into a filter step.

Pure stdlib; the store is in-memory but exposes ``export``/``import_`` so it can
be persisted alongside datasets.
"""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from typing import Any

Step = dict[str, Any]


class SemanticError(ValueError):
    """Raised for unknown or malformed metric/dimension definitions."""


@dataclass
class MetricDefinition:
    name: str
    column: str
    agg: str = "sum"
    filters: list[Step] = field(default_factory=list)
    description: str = ""
    version: int = 1

    def steps(self, group_by: str | None) -> list[Step]:
        """Expand into plan steps: pre-filters, then the aggregation if grouped."""
        plan = [dict(f) for f in self.filters]
        if group_by is not None:
            plan.append({
                "tool": "aggregate",
                "params": {"group_by": group_by, "metric": self.column, "agg": self.agg},
            })
        return plan


@dataclass
class DimensionDefinition:
    name: str
    column: str
    op: str
    value: Any
    description: str = ""
    version: int = 1

    def step(self) -> Step:
        return {"tool": "filter", "params": {"column": self.column, "op": self.op, "value": self.value}}


class SemanticLayer:
    """Thread-safe, versioned registry of metric and dimension definitions."""

    def __init__(self) -> None:
        self._metrics: dict[str, MetricDefinition] = {}
        self._dimensions: dict[str, DimensionDefinition] = {}
        self._history: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    # -- metrics ------------------------------------------------------------ #
    def define_metric(
        self,
        name: str,
        column: str,
        agg: str = "sum",
        filters: list[Step] | None = None,
        description: str = "",
    ) -> MetricDefinition:
        key = name.strip().lower()
        if not key:
            raise SemanticError("metric name must be non-empty")
        with self._lock:
            version = self._metrics[key].version + 1 if key in self._metrics else 1
            defn = MetricDefinition(name=key, column=column, agg=agg,
                                    filters=list(filters or []), description=description, version=version)
            self._metrics[key] = defn
            self._history.append({"kind": "metric", "name": key, "version": version, "definition": asdict(defn)})
        return defn

    def get_metric(self, name: str) -> MetricDefinition:
        try:
            return self._metrics[name.strip().lower()]
        except KeyError as exc:
            raise SemanticError(f"unknown metric: {name!r}") from exc

    # -- dimensions --------------------------------------------------------- #
    def define_dimension(
        self, name: str, column: str, op: str, value: Any, description: str = ""
    ) -> DimensionDefinition:
        key = name.strip().lower()
        if not key:
            raise SemanticError("dimension name must be non-empty")
        with self._lock:
            version = self._dimensions[key].version + 1 if key in self._dimensions else 1
            defn = DimensionDefinition(name=key, column=column, op=op, value=value,
                                       description=description, version=version)
            self._dimensions[key] = defn
            self._history.append({"kind": "dimension", "name": key, "version": version, "definition": asdict(defn)})
        return defn

    def get_dimension(self, name: str) -> DimensionDefinition:
        try:
            return self._dimensions[name.strip().lower()]
        except KeyError as exc:
            raise SemanticError(f"unknown dimension: {name!r}") from exc

    # -- introspection ------------------------------------------------------ #
    def metric_names(self) -> list[str]:
        return sorted(self._metrics)

    def dimension_names(self) -> list[str]:
        return sorted(self._dimensions)

    def catalog(self) -> dict[str, Any]:
        return {
            "metrics": {n: asdict(d) for n, d in self._metrics.items()},
            "dimensions": {n: asdict(d) for n, d in self._dimensions.items()},
        }

    def history(self) -> list[dict[str, Any]]:
        return list(self._history)

    def export(self) -> dict[str, Any]:
        return {"catalog": self.catalog(), "history": list(self._history)}

    def import_(self, blob: dict[str, Any]) -> None:
        with self._lock:
            self._metrics = {
                n: MetricDefinition(**d) for n, d in blob.get("catalog", {}).get("metrics", {}).items()
            }
            self._dimensions = {
                n: DimensionDefinition(**d) for n, d in blob.get("catalog", {}).get("dimensions", {}).items()
            }
            self._history = list(blob.get("history", []))

    def clear(self) -> None:
        with self._lock:
            self._metrics.clear()
            self._dimensions.clear()
            self._history.clear()


# Module-level default layer used by the app and translator.
semantic_layer = SemanticLayer()
