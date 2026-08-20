import pytest
from httpx import ASGITransport, AsyncClient
from src.app.main import app


@pytest.mark.asyncio
async def test_health():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r = await ac.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_run_agent_example():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r = await ac.post("/agents/run", json={"agent_name": "example", "payload": {"foo": "bar"}})
    assert r.status_code == 200
    j = r.json()
    assert j["agent"] == "example"
    assert j["result"]["echo"] == {"foo": "bar"}
