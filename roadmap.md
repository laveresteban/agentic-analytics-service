Roadmap — initial priorities

1. Agent basics
   - Implement plan -> act -> observe loop
   - Add simple tool interface (HTTP, DB, file)
2. Persistence
   - Add Postgres schema for tasks/results
   - Add Redis (or Celery) for task queueing
3. Testing and CI
   - pytest + coverage
   - GitHub Actions: lint, tests, build container
4. API & UX
   - Endpoints for submitting jobs, monitoring runs, and retrieving analytics results
5. Examples
   - Build example analytics workflows: ETL + aggregate + dashboard-ready output

If you'd like, pick one roadmap item and the next message will implement it as the next change.