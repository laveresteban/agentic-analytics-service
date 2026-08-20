import pytest
from httpx import ASGITransport, AsyncClient

from src.app.main import app


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_create_and_get_dataset(sales_rows):
    async with _client() as ac:
        r = await ac.post("/datasets", json={"name": "sales", "rows": sales_rows})
        assert r.status_code == 201
        ds = r.json()
        assert ds["rows"] == 5
        assert ds["schema"]["revenue"] == "numeric"

        got = await ac.get(f"/datasets/{ds['id']}")
        assert got.status_code == 200
        assert len(got.json()["preview"]) == 5


async def test_list_and_delete(sales_rows):
    async with _client() as ac:
        created = (await ac.post("/datasets", json={"name": "s", "rows": sales_rows})).json()
        listed = await ac.get("/datasets")
        assert len(listed.json()["datasets"]) == 1

        deleted = await ac.delete(f"/datasets/{created['id']}")
        assert deleted.status_code == 204
        assert (await ac.get("/datasets")).json()["datasets"] == []


async def test_get_missing_dataset():
    async with _client() as ac:
        r = await ac.get("/datasets/doesnotexist")
        assert r.status_code == 404


async def test_analyze_endpoint(sales_rows):
    async with _client() as ac:
        ds = (await ac.post("/datasets", json={"name": "s", "rows": sales_rows})).json()
        r = await ac.post(
            "/agents/analytics/analyze",
            json={
                "dataset_id": ds["id"],
                "plan": [
                    {"tool": "filter", "params": {"column": "region", "op": "eq", "value": "south"}},
                    {"tool": "aggregate", "params": {"group_by": "product", "metric": "revenue", "agg": "sum"}},
                ],
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["agent"] == "analytics"
        by = {row["product"]: row["sum"] for row in body["result"]}
        assert by == {"gadget": 300, "widget": 200}


async def test_analyze_bad_plan_returns_400(sales_rows):
    async with _client() as ac:
        ds = (await ac.post("/datasets", json={"name": "s", "rows": sales_rows})).json()
        r = await ac.post(
            "/agents/analytics/analyze",
            json={"dataset_id": ds["id"], "plan": [{"tool": "aggregate", "params": {}}]},
        )
        assert r.status_code == 400


async def test_analyze_missing_dataset():
    async with _client() as ac:
        r = await ac.post("/agents/analytics/analyze", json={"dataset_id": "nope", "plan": []})
        assert r.status_code == 404


async def test_list_agents_exposes_tools():
    async with _client() as ac:
        r = await ac.get("/agents")
        assert r.status_code == 200
        assert "analytics" in r.json()["agents"]
        assert any(t["name"] == "aggregate" for t in r.json()["analytics_tools"])
