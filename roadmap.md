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

## Next
1. **Persistence** — back the dataset store with SQLite/Postgres; add migrations.
2. **More formats** — Parquet ingestion and file-upload (multipart) endpoints.
3. **LLM translator** — an LLM-backed implementation of the `Translator`
   protocol for phrasings the rule-based grammar misses (keep the deterministic
   translator as an offline fallback and for tests).
4. **More engine ops** — joins, time-series resampling, pivot, histograms.
5. **Async/long-running runs** — job queue (Celery/Temporal) + run status API.
6. **Observability** — structured logging, request tracing, `/metrics`.
7. **Auth & rate limiting** for multi-tenant use.

Pick any item and open a PR.
