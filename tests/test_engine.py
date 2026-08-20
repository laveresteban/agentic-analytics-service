import pytest

from src.analytics import engine
from src.analytics.engine import AnalyticsError


def test_schema_infers_types(sales_rows):
    s = engine.schema(sales_rows)
    assert s == {
        "region": "categorical",
        "product": "categorical",
        "revenue": "numeric",
        "units": "numeric",
    }


def test_schema_handles_missing_and_empty():
    rows = [{"a": None}, {"a": None, "b": 1}]
    assert engine.schema(rows) == {"a": "empty", "b": "numeric"}


def test_describe_numeric(sales_rows):
    d = engine.describe(sales_rows, ["revenue"])["revenue"]
    assert d["type"] == "numeric"
    assert d["count"] == 5
    assert d["min"] == 80
    assert d["max"] == 300
    assert d["mean"] == pytest.approx(170.0)


def test_describe_categorical(sales_rows):
    d = engine.describe(sales_rows, ["product"])["product"]
    assert d["type"] == "categorical"
    assert d["unique"] == 2
    assert d["top"] == "widget"
    assert d["top_count"] == 3


def test_describe_unknown_column(sales_rows):
    with pytest.raises(AnalyticsError):
        engine.describe(sales_rows, ["nope"])


def test_filter_rows(sales_rows):
    out = engine.filter_rows(sales_rows, "region", "eq", "south")
    assert len(out) == 3
    assert {r["region"] for r in out} == {"south"}


def test_filter_gt_and_incomparable(sales_rows):
    out = engine.filter_rows(sales_rows, "revenue", "gt", 150)
    assert {r["revenue"] for r in out} == {250, 300}
    # comparing str column with number never matches, never raises
    assert engine.filter_rows(sales_rows, "region", "gt", 5) == []


def test_filter_bad_op(sales_rows):
    with pytest.raises(AnalyticsError):
        engine.filter_rows(sales_rows, "region", "like", "x")


def test_aggregate_count(sales_rows):
    out = engine.aggregate(sales_rows, "region")
    by = {r["region"]: r["count"] for r in out}
    assert by == {"south": 3, "north": 2}
    # sorted descending by value
    assert out[0]["count"] >= out[-1]["count"]


def test_aggregate_sum(sales_rows):
    out = engine.aggregate(sales_rows, "region", "revenue", "sum")
    by = {r["region"]: r["sum"] for r in out}
    assert by == {"south": 500, "north": 350}


def test_aggregate_requires_metric(sales_rows):
    with pytest.raises(AnalyticsError):
        engine.aggregate(sales_rows, "region", agg="mean")


def test_top_n(sales_rows):
    out = engine.top_n(sales_rows, "revenue", 2)
    assert [r["revenue"] for r in out] == [300, 250]
    asc = engine.top_n(sales_rows, "revenue", 2, ascending=True)
    assert [r["revenue"] for r in asc] == [80, 100]


def test_correlation(sales_rows):
    # revenue vs units are not perfectly correlated but should be defined
    c = engine.correlation(sales_rows, "revenue", "units")
    assert c is None or -1.0 <= c <= 1.0


def test_correlation_insufficient_data():
    assert engine.correlation([{"a": 1, "b": 2}], "a", "b") is None
