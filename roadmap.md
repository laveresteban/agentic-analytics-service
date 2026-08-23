# Roadmap

## Done
- [x] FastAPI service scaffold + health probe
- [x] Pure-Python analytics engine (schema, describe, filter, aggregate, top_n, correlation)
- [x] In-memory dataset store with schema inference
- [x] Tool-using analytics agent with a plan → act → observe loop
- [x] Plain-language query translator (local/deterministic) + `/ask` endpoint
- [x] Dataset + analyze REST API
- [x] Test suite (engine, store, agent, API)
- [x] CSV/JSON ingestion with per-cell type inference
- [x] Offline CLI (`python -m src.cli`)
- [x] Docker HEALTHCHECK + GitHub Actions CI (matrix tests + container smoke test)
- [x] **Pluggable persistence** — `StorageBackend` protocol; in-memory (default)
      or durable JSON-file store via `AAS_STORE_PATH` (swap for SQL/Parquet later)
- [x] **Joins across datasets** — `join` transform (inner/left) + cross-dataset
      joins by id through the agent resolver
- [x] **Time-series primitives** — `resample`, `rolling`, `period_over_period`,
      with plain-language phrasing ("monthly revenue", "3-month rolling average",
      "revenue month over month")
- [x] **Charts as a terminal step** — Vega-Lite spec output ("… as a bar chart")
- [x] **Reproducible run receipts** — signed (HMAC) plan/data/result hashes +
      engine version; `/receipts/verify` and `/receipts/reproduce`
- [x] **Automatic rigor checks** — small-sample, outlier, concentration,
      Simpson's paradox, and multiple-comparisons findings attached inline
- [x] **Semantic layer** — versioned pinned metric/dimension definitions the
      translator expands, with change history

## Next
1. **Heavier persistence** — a SQL/Parquet `StorageBackend` behind the same protocol.
2. **More formats** — Parquet ingestion and file-upload (multipart) endpoints.
3. **LLM translator** — an LLM-backed implementation of the `Translator`
   protocol for phrasings the rule-based grammar misses (keep the deterministic
   translator as an offline fallback and for tests).
4. **Proactive monitoring** — schedule datasets for anomaly/trend-break watching
   and auto-generated narratives (builds on the rigor + receipts layers).
5. **What-if / counterfactual** planning — branch the working set and simulate.
6. **Async/long-running runs** — job queue (Celery/Temporal) + run status API.
7. **Observability** — structured logging, request tracing, `/metrics`.
8. **Auth & rate limiting** for multi-tenant use.

Pick any item and open a PR.
