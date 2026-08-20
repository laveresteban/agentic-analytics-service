from httpx import ASGITransport, AsyncClient

from src.app.main import app


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _create(ac, rows):
    return (await ac.post("/datasets", json={"name": "s", "rows": rows})).json()["id"]


async def test_ask_translates_and_runs(sales_rows):
    async with _client() as ac:
        ds = await _create(ac, sales_rows)
        r = await ac.post(
            "/agents/analytics/ask",
            json={"dataset_id": ds, "query": "filter to south then sum revenue per product"},
        )
        assert r.status_code == 200
        body = r.json()
        # The translated plan is echoed back so the user can see/inspect it.
        assert body["plan"][0]["tool"] == "filter"
        assert body["plan"][1]["tool"] == "aggregate"
        by = {row["product"]: row["sum"] for row in body["result"]}
        assert by == {"gadget": 300, "widget": 200}


async def test_ask_dry_run_returns_plan_only(sales_rows):
    async with _client() as ac:
        ds = await _create(ac, sales_rows)
        r = await ac.post(
            "/agents/analytics/ask",
            json={"dataset_id": ds, "query": "average revenue by region", "run": False},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["plan"] == [
            {"tool": "aggregate", "params": {"group_by": "region", "agg": "mean", "metric": "revenue"}}
        ]
        assert "result" not in body


async def test_ask_untranslatable_returns_422(sales_rows):
    async with _client() as ac:
        ds = await _create(ac, sales_rows)
        r = await ac.post("/agents/analytics/ask", json={"dataset_id": ds, "query": "do a barrel roll"})
        assert r.status_code == 422


async def test_ask_missing_dataset():
    async with _client() as ac:
        r = await ac.post("/agents/analytics/ask", json={"dataset_id": "nope", "query": "summary"})
        assert r.status_code == 404
