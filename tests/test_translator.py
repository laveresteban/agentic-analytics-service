import pytest

from src.agents.analytics_agent import AnalyticsAgent
from src.agents.translator import RuleBasedTranslator, TranslationError, translate


@pytest.fixture
def tr():
    return RuleBasedTranslator()


def test_headline_query_filter_then_aggregate(tr, sales_rows):
    plan = tr.translate("filter to south then sum revenue per product", sales_rows)
    assert plan == [
        {"tool": "filter", "params": {"column": "region", "op": "eq", "value": "south"}},
        {"tool": "aggregate", "params": {"group_by": "product", "agg": "sum", "metric": "revenue"}},
    ]


def test_headline_query_actually_runs(sales_rows):
    plan = translate("filter to south then sum revenue per product", sales_rows)
    out = AnalyticsAgent().run(sales_rows, plan)
    by = {r["product"]: r["sum"] for r in out["result"]}
    assert by == {"gadget": 300, "widget": 200}


def test_bare_value_infers_column(tr, sales_rows):
    plan = tr.translate("only north", sales_rows)
    assert plan == [{"tool": "filter", "params": {"column": "region", "op": "eq", "value": "north"}}]


@pytest.mark.parametrize(
    "text,expected_op,expected_value",
    [
        ("where revenue > 100", "gt", 100),
        ("revenue greater than 100", "gt", 100),
        ("revenue at least 250", "gte", 250),
        ("units under 8", "lt", 8),
        ("region is south", "eq", "south"),
    ],
)
def test_filter_comparisons(tr, sales_rows, text, expected_op, expected_value):
    plan = tr.translate(text, sales_rows)
    assert plan[0]["tool"] == "filter"
    assert plan[0]["params"]["op"] == expected_op
    assert plan[0]["params"]["value"] == expected_value


def test_aggregate_average_and_count(tr, sales_rows):
    avg = tr.translate("average revenue by region", sales_rows)[0]
    assert avg == {"tool": "aggregate", "params": {"group_by": "region", "agg": "mean", "metric": "revenue"}}

    cnt = tr.translate("count by region", sales_rows)[0]
    assert cnt == {"tool": "aggregate", "params": {"group_by": "region", "agg": "count"}}


def test_top_and_bottom(tr, sales_rows):
    top = tr.translate("top 3 by revenue", sales_rows)[0]
    assert top == {"tool": "top_n", "params": {"column": "revenue", "n": 3, "ascending": False}}

    bottom = tr.translate("bottom 2 by units", sales_rows)[0]
    assert bottom == {"tool": "top_n", "params": {"column": "units", "n": 2, "ascending": True}}


def test_describe_and_schema(tr, sales_rows):
    assert tr.translate("describe revenue", sales_rows)[0] == {
        "tool": "describe",
        "params": {"columns": ["revenue"]},
    }
    assert tr.translate("summary", sales_rows)[0] == {"tool": "describe", "params": {}}
    assert tr.translate("show schema", sales_rows)[0] == {"tool": "schema"}


def test_correlation(tr, sales_rows):
    plan = tr.translate("correlation between revenue and units", sales_rows)
    assert plan[0] == {"tool": "correlation", "params": {"col_a": "revenue", "col_b": "units"}}


def test_unparseable_clause_raises(tr, sales_rows):
    with pytest.raises(TranslationError):
        tr.translate("please do something magical", sales_rows)


def test_empty_query_raises(tr, sales_rows):
    with pytest.raises(TranslationError):
        tr.translate("   ", sales_rows)
