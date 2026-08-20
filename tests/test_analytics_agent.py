import pytest

from src.agents.analytics_agent import AnalyticsAgent
from src.analytics.engine import AnalyticsError


def test_capabilities_lists_tools():
    names = {t["name"] for t in AnalyticsAgent().capabilities()}
    assert {"schema", "describe", "filter", "aggregate", "top_n", "correlation"} <= names


def test_single_terminal_step(sales_rows):
    agent = AnalyticsAgent()
    out = agent.run(sales_rows, [{"tool": "aggregate", "params": {"group_by": "region", "metric": "revenue", "agg": "sum"}}])
    assert out["rows_in"] == 5
    by = {r["region"]: r["sum"] for r in out["result"]}
    assert by == {"south": 500, "north": 350}


def test_filter_then_aggregate_threads_working_set(sales_rows):
    agent = AnalyticsAgent()
    plan = [
        {"tool": "filter", "params": {"column": "region", "op": "eq", "value": "south"}},
        {"tool": "aggregate", "params": {"group_by": "product", "metric": "revenue", "agg": "sum"}},
    ]
    out = agent.run(sales_rows, plan)
    assert out["trace"][0]["rows_remaining"] == 3
    by = {r["product"]: r["sum"] for r in out["result"]}
    assert by == {"gadget": 300, "widget": 200}


def test_empty_plan_returns_no_result(sales_rows):
    out = AnalyticsAgent().run(sales_rows, [])
    assert out["result"] is None
    assert out["steps"] == 0


def test_bad_step_raises_with_index(sales_rows):
    agent = AnalyticsAgent()
    with pytest.raises(AnalyticsError) as exc:
        agent.run(sales_rows, [{"tool": "aggregate", "params": {}}])
    assert "step 0" in str(exc.value)


def test_unknown_tool(sales_rows):
    with pytest.raises(AnalyticsError):
        AnalyticsAgent().run(sales_rows, [{"tool": "nope"}])
