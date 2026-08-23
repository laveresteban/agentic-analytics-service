import pytest

from src.analytics import charts
from src.analytics.engine import AnalyticsError

AGG = [{"product": "widget", "sum": 200}, {"product": "gadget", "sum": 300}]


def test_vega_spec_basic_shape():
    spec = charts.vega_spec(AGG, x="product", y="sum", mark="bar")
    assert spec["mark"]["type"] == "bar"
    assert spec["encoding"]["x"] == {"field": "product", "type": "nominal"}
    assert spec["encoding"]["y"] == {"field": "sum", "type": "quantitative"}
    assert spec["data"]["values"] == AGG


def test_vega_spec_bad_mark():
    with pytest.raises(AnalyticsError):
        charts.vega_spec(AGG, x="product", y="sum", mark="pie")


def test_vega_spec_missing_column():
    with pytest.raises(AnalyticsError):
        charts.vega_spec(AGG, x="product", y="nope")


def test_vega_spec_empty_rows():
    with pytest.raises(AnalyticsError):
        charts.vega_spec([], x="a", y="b")


def test_agent_chart_from_result(sales_rows):
    from src.agents.analytics_agent import AnalyticsAgent

    plan = [
        {"tool": "aggregate", "params": {"group_by": "product", "metric": "revenue", "agg": "sum"}},
        {"tool": "chart", "params": {"x": "product", "y": "sum", "mark": "bar", "from": "result"}},
    ]
    out = AnalyticsAgent().run(sales_rows, plan)
    assert out["result"]["$schema"].startswith("https://vega.github.io")
    assert out["result"]["mark"]["type"] == "bar"


def test_agent_chart_auto_axes(sales_rows):
    from src.agents.analytics_agent import AnalyticsAgent

    plan = [
        {"tool": "aggregate", "params": {"group_by": "region", "metric": "revenue", "agg": "sum"}},
        {"tool": "chart", "params": {"mark": "bar", "from": "result", "auto": True}},
    ]
    out = AnalyticsAgent().run(sales_rows, plan)
    assert out["result"]["encoding"]["x"]["field"] == "region"
    assert out["result"]["encoding"]["y"]["field"] == "sum"
