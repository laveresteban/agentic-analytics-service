import pytest

from src.agents.translator import RuleBasedTranslator
from src.analytics.semantic import SemanticError, SemanticLayer


@pytest.fixture
def layer():
    return SemanticLayer()


SALES = [
    {"region": "north", "status": "paid", "revenue": 100},
    {"region": "south", "status": "refunded", "revenue": 300},
    {"region": "south", "status": "paid", "revenue": 120},
]


def test_define_and_get_metric(layer):
    layer.define_metric("active_revenue", column="revenue", agg="sum",
                        filters=[{"tool": "filter", "params": {"column": "status", "op": "ne", "value": "refunded"}}])
    m = layer.get_metric("active_revenue")
    assert m.column == "revenue"
    assert m.version == 1


def test_redefining_bumps_version(layer):
    layer.define_metric("rev", column="revenue")
    layer.define_metric("rev", column="revenue", agg="mean")
    assert layer.get_metric("rev").version == 2
    assert layer.get_metric("rev").agg == "mean"


def test_history_records_changes(layer):
    layer.define_metric("rev", column="revenue")
    layer.define_dimension("core", column="region", op="eq", value="south")
    kinds = {h["kind"] for h in layer.history()}
    assert kinds == {"metric", "dimension"}


def test_unknown_metric_raises(layer):
    with pytest.raises(SemanticError):
        layer.get_metric("nope")


def test_export_import_roundtrip(layer):
    layer.define_metric("rev", column="revenue", agg="sum")
    blob = layer.export()
    fresh = SemanticLayer()
    fresh.import_(blob)
    assert fresh.get_metric("rev").agg == "sum"


def test_translator_expands_metric_with_filters(layer):
    layer.define_metric(
        "active_revenue", column="revenue", agg="sum",
        filters=[{"tool": "filter", "params": {"column": "status", "op": "ne", "value": "refunded"}}],
    )
    tr = RuleBasedTranslator(semantic=layer)
    plan, assumptions = tr.translate_with_assumptions("active_revenue by region", SALES)
    assert plan[0] == {"tool": "filter", "params": {"column": "status", "op": "ne", "value": "refunded"}}
    assert plan[1]["tool"] == "aggregate"
    assert plan[1]["params"]["metric"] == "revenue"
    assert any("active_revenue" in a for a in assumptions)


def test_translator_expands_dimension(layer):
    layer.define_dimension("core_region", column="region", op="eq", value="south")
    tr = RuleBasedTranslator(semantic=layer)
    plan, _ = tr.translate_with_assumptions("core_region", SALES)
    assert plan[0] == {"tool": "filter", "params": {"column": "region", "op": "eq", "value": "south"}}
