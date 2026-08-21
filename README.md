# agentic-analytics-service

A small, dependency-light FastAPI service for **agentic analytics**: ingest
datasets, run a pure-Python analytics engine over them, and let a **tool-using
agent** execute multi-step analysis plans.

The analytics engine uses only the Python standard library (`statistics`), so
the service runs anywhere and CI stays fast. The internals are structured so you
can later swap the engine for pandas/polars or plug an LLM planner in front of
the agent — without changing the HTTP layer.

## Features

- **Dataset API** — create (from JSON rows or raw CSV), list, inspect, and
  delete named datasets held in an in-memory store, with automatic schema and
  per-cell type inference.
- **Offline CLI** — ask plain-language questions against a CSV/JSON file with no
  server running (`python -m src.cli ask …`).
- **Analytics engine** — `schema`, `describe`, `filter`, `aggregate`, `top_n`,
  and `correlation`, all pure Python.
- **Plain-language queries** — ask *"filter to south then sum revenue per
  product"* and a local, deterministic translator (no API key) turns it into a
  plan, resolving bare terms like "south" against the dataset's own values. An
  LLM translator can drop in behind the same interface.
- **Analytics agent** — runs an ordered *plan* of tool calls with a
  plan → act → observe → persist loop, threading a working set of rows through
  transforms (`filter`, `top_n`) into terminal analytics.
- **Ops-ready** — Dockerfile with `HEALTHCHECK`, docker-compose, and a GitHub
  Actions pipeline (tests on Python 3.10–3.12 + container health smoke test).

## Quickstart (local)

```bash
python -m venv .venv
.\.venv\Scripts\activate           # Windows;  source .venv/bin/activate on Unix
pip install -r requirements-dev.txt
uvicorn src.app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the interactive API.

### No server? Use the CLI

Ask plain-language questions directly against a `.csv`/`.json` file, offline:

```bash
python -m src.cli ask examples/sales.csv "filter to south then sum revenue per product"
python -m src.cli schema examples/sales.csv
python -m src.cli describe examples/sales.csv revenue
```

Add `--plan-only` to `ask` to see the translated plan without running it.

## Example: ask a plain-language question

```bash
# After creating a dataset (see below), just ask:
curl -s -X POST localhost:8000/agents/analytics/ask -H 'content-type: application/json' -d '{
  "dataset_id": "<dataset_id>",
  "query": "filter to south then sum revenue per product"
}'
# -> echoes the translated "plan" plus the "result"
```

See [EXAMPLES.md](EXAMPLES.md) for the full list of phrasings the translator
understands (`top 3 by revenue`, `average revenue by region`, `where revenue > 100`, …).

## Example: ingest and analyze with an explicit plan

```bash
# 1. Create a dataset
curl -s -X POST localhost:8000/datasets -H 'content-type: application/json' -d '{
  "name": "sales",
  "rows": [
    {"region": "north", "product": "widget", "revenue": 100},
    {"region": "south", "product": "gadget", "revenue": 300},
    {"region": "south", "product": "widget", "revenue": 120}
  ]
}'
# -> {"id": "<dataset_id>", "rows": 3, "schema": {...}}

# 2. Ask the agent to filter to "south" then sum revenue per product
curl -s -X POST localhost:8000/agents/analytics/analyze -H 'content-type: application/json' -d '{
  "dataset_id": "<dataset_id>",
  "plan": [
    {"tool": "filter", "params": {"column": "region", "op": "eq", "value": "south"}},
    {"tool": "aggregate", "params": {"group_by": "product", "metric": "revenue", "agg": "sum"}}
  ]
}'
```

## Plan step reference

| tool | kind | params |
|------|------|--------|
| `filter` | transform | `column`, `op` (`eq`,`ne`,`gt`,`gte`,`lt`,`lte`,`contains`), `value` |
| `top_n` | transform | `column`, `n`, `ascending` |
| `schema` | terminal | — |
| `describe` | terminal | `columns` (optional) |
| `aggregate` | terminal | `group_by`, `metric`, `agg` (`count`,`sum`,`mean`,`median`,`min`,`max`) |
| `correlation` | terminal | `col_a`, `col_b` |

Transforms narrow the working set for subsequent steps; the last terminal step's
output becomes the run `result`. Every step is recorded in the run `trace`.

More worked queries and use cases: [EXAMPLES.md](EXAMPLES.md).

## Project layout

- `src/app/main.py` — FastAPI app and endpoints
- `src/analytics/engine.py` — pure-Python analytics operations
- `src/analytics/store.py` — in-memory dataset store
- `src/agents/analytics_agent.py` — tool-using agent + plan executor
- `src/agents/translator.py` — plain-language → plan translator
- `src/agents/base.py` — tool registry
- `src/analytics/ingest.py` — CSV/JSON loading + type inference
- `src/cli.py` — offline command-line interface
- `examples/sales.csv` — sample dataset
- `tests/` — engine, store, agent, translator, ingest, CLI, and API tests

## Run with Docker

```bash
docker compose up --build       # http://localhost:8000
```

## Tests

```bash
pytest -q
```

## Roadmap

See [roadmap.md](roadmap.md). Contributions welcome — see
[CONTRIBUTING.md](CONTRIBUTING.md).
