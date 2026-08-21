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
from src.agents.translator import TranslationError, translate
from src.analytics.engine import AnalyticsError
from src.analytics.ingest import IngestError, parse_csv
from src.analytics.store import DatasetNotFound, store

app = FastAPI(
    title="Agentic Analytics Service",
    version="0.2.0",
    description="Dataset ingestion, an analytics engine, and a tool-using analytics agent.",
)

analytics_agent = AnalyticsAgent()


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
        result = analytics_agent.run(record.rows, req.plan)
    except AnalyticsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"agent": "analytics", "dataset_id": req.dataset_id, **result}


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
        plan = translate(req.query, record.rows)
    except TranslationError as exc:
        raise HTTPException(status_code=422, detail=f"Could not translate query: {exc}")

    response: dict[str, Any] = {
        "agent": "analytics",
        "dataset_id": req.dataset_id,
        "query": req.query,
        "plan": plan,
    }
    if not req.run:
        return response
    try:
        result = analytics_agent.run(record.rows, plan)
    except AnalyticsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    response.update(result)
    return response
