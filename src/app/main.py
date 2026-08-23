"""FastAPI application for the Agentic Analytics Service.

Exposes three surfaces:

* ``/health`` — liveness probe.
* ``/datasets`` — ingest and inspect named datasets.
* ``/agents`` — run agents (the tool-using analytics agent, and a legacy echo
  example kept for backwards compatibility).
"""

from __future__ import annotations

from typing import Any

from fastapi import Body, FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.agents.analytics_agent import AnalyticsAgent
from src.agents.example_agent import ExampleAgent
from src.agents.translator import RuleBasedTranslator, TranslationError
from src.analytics import receipts
from src.analytics.engine import AnalyticsError
from src.analytics.ingest import IngestError, parse_csv
from src.analytics.semantic import SemanticError, semantic_layer
from src.analytics.store import DatasetNotFound, store

app = FastAPI(
    title="Agentic Analytics Service",
    version="0.3.0",
    description="Dataset ingestion, an analytics engine, and a tool-using analytics agent.",
)

analytics_agent = AnalyticsAgent()
translator = RuleBasedTranslator(semantic=semantic_layer)


def _resolver(dataset_id: str):
    """Resolve a dataset id to its rows, for cross-dataset joins."""
    try:
        return store.get(dataset_id).rows
    except DatasetNotFound:
        raise HTTPException(status_code=404, detail=f"join dataset not found: {dataset_id}")


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
class CreateDatasetRequest(BaseModel):
    name: str = Field(..., min_length=1)
    rows: list[dict[str, Any]] = Field(default_factory=list)


class RunRequest(BaseModel):
    """Legacy example-agent request (kept for backwards compatibility)."""

    agent_name: str
    payload: dict = {}


class AnalyzeRequest(BaseModel):
    dataset_id: str
    plan: list[dict[str, Any]] = Field(default_factory=list)


class AskRequest(BaseModel):
    dataset_id: str
    query: str = Field(..., min_length=1, description="A human-friendly analytics request.")
    run: bool = Field(True, description="If false, only return the translated plan (a dry run).")


class DefineMetricRequest(BaseModel):
    name: str = Field(..., min_length=1)
    column: str = Field(..., min_length=1)
    agg: str = "sum"
    filters: list[dict[str, Any]] = Field(default_factory=list)
    description: str = ""


class DefineDimensionRequest(BaseModel):
    name: str = Field(..., min_length=1)
    column: str = Field(..., min_length=1)
    op: str = "eq"
    value: Any = None
    description: str = ""


class ReproduceRequest(BaseModel):
    dataset_id: str
    plan: list[dict[str, Any]] = Field(default_factory=list)
    receipt: dict[str, Any]


# --------------------------------------------------------------------------- #
# Health
# --------------------------------------------------------------------------- #
@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# --------------------------------------------------------------------------- #
# Datasets
# --------------------------------------------------------------------------- #
@app.post("/datasets", status_code=201)
async def create_dataset(req: CreateDatasetRequest) -> dict[str, Any]:
    record = store.create(req.name, req.rows)
    return record.summary()


@app.post("/datasets/csv", status_code=201)
async def create_dataset_csv(
    name: str,
    csv_text: str = Body(..., media_type="text/plain", description="Raw CSV with a header row."),
) -> dict[str, Any]:
    """Ingest a dataset from raw CSV (numbers/booleans inferred per cell)."""
    try:
        rows = parse_csv(csv_text)
    except IngestError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return store.create(name, rows).summary()


@app.get("/datasets")
async def list_datasets() -> dict[str, Any]:
    return {"datasets": [r.summary() for r in store.list()]}


@app.get("/datasets/{dataset_id}")
async def get_dataset(dataset_id: str, limit: int = 20) -> dict[str, Any]:
    try:
        record = store.get(dataset_id)
    except DatasetNotFound:
        raise HTTPException(status_code=404, detail="Dataset not found")
    summary = record.summary()
    summary["preview"] = record.rows[: max(limit, 0)]
    return summary


@app.delete("/datasets/{dataset_id}", status_code=204)
async def delete_dataset(dataset_id: str) -> None:
    try:
        store.delete(dataset_id)
    except DatasetNotFound:
        raise HTTPException(status_code=404, detail="Dataset not found")


# --------------------------------------------------------------------------- #
# Agents
# --------------------------------------------------------------------------- #
@app.get("/agents")
async def list_agents() -> dict[str, Any]:
    return {
        "agents": ["example", "analytics"],
        "analytics_tools": analytics_agent.capabilities(),
    }


@app.post("/agents/run")
async def run_agent(req: RunRequest) -> dict[str, Any]:
    if req.agent_name == "example":
        agent = ExampleAgent()
        return {"agent": "example", "result": agent.run(req.payload)}
    raise HTTPException(status_code=404, detail="Agent not found")


@app.post("/agents/analytics/analyze")
async def analyze(req: AnalyzeRequest) -> dict[str, Any]:
    try:
        record = store.get(req.dataset_id)
    except DatasetNotFound:
        raise HTTPException(status_code=404, detail="Dataset not found")
    try:
        result = analytics_agent.run(record.rows, req.plan, resolver=_resolver)
    except AnalyticsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    receipt = receipts.make_receipt(req.dataset_id, record.rows, req.plan, result["result"])
    return {"agent": "analytics", "dataset_id": req.dataset_id, **result, "receipt": receipt}


@app.post("/agents/analytics/ask")
async def ask(req: AskRequest) -> dict[str, Any]:
    """Translate a human-friendly query into a plan, then (optionally) run it.

    Example query: ``"filter to south then sum revenue per product"``.
    """
    try:
        record = store.get(req.dataset_id)
    except DatasetNotFound:
        raise HTTPException(status_code=404, detail="Dataset not found")
    try:
        plan, assumptions = translator.translate_with_assumptions(req.query, record.rows)
    except TranslationError as exc:
        raise HTTPException(status_code=422, detail=f"Could not translate query: {exc}")

    response: dict[str, Any] = {
        "agent": "analytics",
        "dataset_id": req.dataset_id,
        "query": req.query,
        "plan": plan,
        "assumptions": assumptions,
    }
    if not req.run:
        return response
    try:
        result = analytics_agent.run(record.rows, plan, resolver=_resolver)
    except AnalyticsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    response.update(result)
    response["receipt"] = receipts.make_receipt(req.dataset_id, record.rows, plan, result["result"])
    return response


# --------------------------------------------------------------------------- #
# Semantic layer — pinned, versioned metric and dimension definitions
# --------------------------------------------------------------------------- #
@app.post("/semantic/metrics", status_code=201)
async def define_metric(req: DefineMetricRequest) -> dict[str, Any]:
    defn = semantic_layer.define_metric(
        req.name, req.column, req.agg, req.filters, req.description
    )
    return {"metric": defn.name, "version": defn.version, "definition": defn.__dict__}


@app.post("/semantic/dimensions", status_code=201)
async def define_dimension(req: DefineDimensionRequest) -> dict[str, Any]:
    defn = semantic_layer.define_dimension(
        req.name, req.column, req.op, req.value, req.description
    )
    return {"dimension": defn.name, "version": defn.version, "definition": defn.__dict__}


@app.get("/semantic/catalog")
async def semantic_catalog() -> dict[str, Any]:
    return semantic_layer.catalog()


@app.get("/semantic/history")
async def semantic_history() -> dict[str, Any]:
    return {"history": semantic_layer.history()}


# --------------------------------------------------------------------------- #
# Receipts — verify and reproduce prior answers
# --------------------------------------------------------------------------- #
@app.post("/receipts/verify")
async def verify_receipt(receipt: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return {"valid": receipts.verify(receipt)}


@app.post("/receipts/reproduce")
async def reproduce_receipt(req: ReproduceRequest) -> dict[str, Any]:
    """Re-run a plan and report whether it reproduces a prior receipt exactly."""
    try:
        record = store.get(req.dataset_id)
    except DatasetNotFound:
        raise HTTPException(status_code=404, detail="Dataset not found")
    try:
        result = analytics_agent.run(record.rows, req.plan, resolver=_resolver)
    except AnalyticsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    report = receipts.reproduce(record.rows, req.plan, result["result"], req.receipt)
    return {"dataset_id": req.dataset_id, **report}
