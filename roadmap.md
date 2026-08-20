# Roadmap

## Done
- [x] FastAPI service scaffold + health probe
- [x] Pure-Python analytics engine (schema, describe, filter, aggregate, top_n, correlation)
- [x] In-memory dataset store with schema inference
- [x] Tool-using analytics agent with a plan → act → observe loop
- [x] Dataset + analyze REST API
- [x] Test suite (engine, store, agent, API)
- [x] Docker HEALTHCHECK + GitHub Actions CI (matrix tests + container smoke test)

## Next
1. **Persistence** — back the dataset store with SQLite/Postgres; add migrations.
2. **Ingestion** — CSV/Parquet upload endpoints and typed parsing.
3. **LLM planner** — translate a natural-language goal into a tool plan the
   existing executor already understands (keep the deterministic path as a
   fallback and for tests).
4. **More engine ops** — joins, time-series resampling, pivot, histograms.
5. **Async/long-running runs** — job queue (Celery/Temporal) + run status API.
6. **Observability** — structured logging, request tracing, `/metrics`.
7. **Auth & rate limiting** for multi-tenant use.

Pick any item and open a PR.
