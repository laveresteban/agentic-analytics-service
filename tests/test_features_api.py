from httpx import ASGITransport, AsyncClient

from src.app.main import app


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _create(ac, rows, name="s"):
    return (await ac.post("/datasets", json={"name": name, "rows": rows})).json()["id"]


async def test_ask_returns_assumptions_and_receipt(sales_rows):
    async with _client() as ac:
        ds = await _create(ac, sales_rows)
        r = await ac.post("/agents/analytics/ask",
                          json={"dataset_id": ds, "query": "filter to south then sum revenue per product"})
        body = r.json()
        assert "assumptions" in body
        assert body["receipt"]["row_count"] == 5
        assert len(body["receipt"]["dataset_hash"]) == 64


async def test_analyze_result_carries_rigor_findings():
    rows = [{"g": "a", "v": 1}, {"g": "b", "v": 2}]  # tiny sample -> small_sample finding
    async with _client() as ac:
        ds = await _create(ac, rows)
        r = await ac.post("/agents/analytics/analyze", json={
            "dataset_id": ds,
            "plan": [{"tool": "aggregate", "params": {"group_by": "g", "metric": "v", "agg": "sum"}}],
        })
        trace = r.json()["trace"]
        assert any(f["check"] == "small_sample" for f in trace[0].get("findings", []))


async def test_reproduce_endpoint(sales_rows):
    plan = [{"tool": "aggregate", "params": {"group_by": "region", "metric": "revenue", "agg": "sum"}}]
    async with _client() as ac:
        ds = await _create(ac, sales_rows)
        run = (await ac.post("/agents/analytics/analyze", json={"dataset_id": ds, "plan": plan})).json()
        rep = await ac.post("/receipts/reproduce",
                            json={"dataset_id": ds, "plan": plan, "receipt": run["receipt"]})
        assert rep.json()["reproduced"] is True


async def test_semantic_metric_then_ask(sales_rows):
    async with _client() as ac:
        await ac.post("/semantic/metrics", json={
            "name": "big_revenue", "column": "revenue", "agg": "sum",
            "filters": [{"tool": "filter", "params": {"column": "revenue", "op": "gte", "value": 100}}],
        })
        ds = await _create(ac, sales_rows)
        r = await ac.post("/agents/analytics/ask",
                          json={"dataset_id": ds, "query": "big_revenue by region", "run": False})
        plan = r.json()["plan"]
        assert plan[0]["tool"] == "filter"
        assert plan[1]["tool"] == "aggregate"
        assert any("big_revenue" in a for a in r.json()["assumptions"])


async def test_cross_dataset_join_via_analyze(sales_rows):
    async with _client() as ac:
        left = await _create(ac, sales_rows, name="sales")
        right = await _create(ac, [{"region": "south", "lead": "Bo"}], name="leads")
        r = await ac.post("/agents/analytics/analyze", json={
            "dataset_id": left,
            "plan": [
                {"tool": "join", "params": {"right_dataset_id": right, "on": "region"}},
                {"tool": "aggregate", "params": {"group_by": "lead", "metric": "revenue", "agg": "sum"}},
            ],
        })
        assert r.json()["result"][0]["lead"] == "Bo"


async def test_semantic_history_endpoint():
    async with _client() as ac:
        await ac.post("/semantic/dimensions",
                      json={"name": "south", "column": "region", "op": "eq", "value": "south"})
        h = await ac.get("/semantic/history")
        assert h.json()["history"][0]["kind"] == "dimension"
