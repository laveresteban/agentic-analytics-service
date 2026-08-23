import pytest

from src.analytics import engine
from src.analytics.engine import AnalyticsError


LEFT = [
    {"region": "north", "product": "widget", "revenue": 100},
    {"region": "south", "product": "gadget", "revenue": 300},
    {"region": "west", "product": "widget", "revenue": 50},
]
RIGHT = [
    {"region": "north", "manager": "Ana"},
    {"region": "south", "manager": "Bo"},
]


def test_inner_join_keeps_only_matches():
    out = engine.join(LEFT, RIGHT, on="region")
    assert len(out) == 2
    assert {r["region"] for r in out} == {"north", "south"}
    assert out[0]["manager"] == "Ana"


def test_left_join_keeps_unmatched_left_rows():
    out = engine.join(LEFT, RIGHT, on="region", how="left")
    assert len(out) == 3
    west = next(r for r in out if r["region"] == "west")
    assert "manager" not in west  # no right match, right columns absent


def test_join_one_to_many_fans_out():
    right = RIGHT + [{"region": "north", "manager": "Cy"}]
    out = engine.join(LEFT, right, on="region")
    north = [r for r in out if r["region"] == "north"]
    assert {r["manager"] for r in north} == {"Ana", "Cy"}


def test_join_suffixes_overlapping_columns():
    right = [{"region": "north", "revenue": 999}]
    out = engine.join(LEFT, right, on="region")
    assert out[0]["revenue"] == 100          # left preserved
    assert out[0]["revenue_right"] == 999    # right renamed


def test_join_bad_how_raises():
    with pytest.raises(AnalyticsError):
        engine.join(LEFT, RIGHT, on="region", how="outer")


def test_agent_join_with_inline_right(sales_rows):
    from src.agents.analytics_agent import AnalyticsAgent

    plan = [
        {"tool": "join", "params": {"right": [{"region": "south", "lead": "Bo"}], "on": "region", "how": "inner"}},
        {"tool": "aggregate", "params": {"group_by": "lead", "metric": "revenue", "agg": "sum"}},
    ]
    out = AnalyticsAgent().run(sales_rows, plan)
    assert out["result"][0]["lead"] == "Bo"


def test_agent_join_uses_resolver():
    from src.agents.analytics_agent import AnalyticsAgent

    resolver = lambda rid: [{"region": "north", "manager": "Ana"}] if rid == "R" else []
    plan = [{"tool": "join", "params": {"right_dataset_id": "R", "on": "region"}}]
    out = AnalyticsAgent().run(LEFT, plan, resolver=resolver)
    assert out["trace"][0]["rows_remaining"] == 1
