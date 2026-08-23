import pytest

from src.analytics import engine
from src.analytics.engine import AnalyticsError

SERIES = [
    {"date": "2024-01-05", "revenue": 100},
    {"date": "2024-01-20", "revenue": 50},
    {"date": "2024-02-10", "revenue": 200},
    {"date": "2024-03-01", "revenue": 400},
]


def test_resample_month_sum():
    out = engine.resample(SERIES, "date", freq="month", metric="revenue", agg="sum")
    assert out == [
        {"period": "2024-01", "sum": 150},
        {"period": "2024-02", "sum": 200},
        {"period": "2024-03", "sum": 400},
    ]


def test_resample_is_chronological():
    shuffled = list(reversed(SERIES))
    out = engine.resample(shuffled, "date", freq="month", metric="revenue", agg="sum")
    assert [r["period"] for r in out] == ["2024-01", "2024-02", "2024-03"]


def test_resample_count_ignores_metric():
    out = engine.resample(SERIES, "date", freq="month", agg="count")
    assert out[0] == {"period": "2024-01", "count": 2}


def test_resample_quarter_and_year():
    q = engine.resample(SERIES, "date", freq="quarter", metric="revenue", agg="sum")
    assert q == [{"period": "2024-Q1", "sum": 750}]
    y = engine.resample(SERIES, "date", freq="year", metric="revenue", agg="sum")
    assert y == [{"period": "2024", "sum": 750}]


def test_resample_bad_freq():
    with pytest.raises(AnalyticsError):
        engine.resample(SERIES, "date", freq="fortnight", metric="revenue")


def test_rolling_mean_window():
    out = engine.rolling(SERIES, "date", "revenue", window=2, agg="mean")
    assert out[0]["rolling_mean"] is None            # window not yet full
    assert out[1]["rolling_mean"] == pytest.approx(75.0)   # (100+50)/2
    assert out[2]["rolling_mean"] == pytest.approx(125.0)  # (50+200)/2


def test_rolling_bad_window():
    with pytest.raises(AnalyticsError):
        engine.rolling(SERIES, "date", "revenue", window=0)


def test_period_over_period_deltas():
    out = engine.period_over_period(SERIES, "date", "revenue", freq="month", agg="sum")
    assert out[0]["delta"] is None
    assert out[1]["delta"] == 50            # 200 - 150
    assert out[1]["pct_change"] == pytest.approx(50 / 150 * 100)
    assert out[2]["delta"] == 200           # 400 - 200


def test_various_date_formats_parse():
    rows = [{"d": "2024/01/01", "v": 1}, {"d": "01/15/2024", "v": 2}]
    out = engine.resample(rows, "d", freq="month", metric="v", agg="sum")
    assert out == [{"period": "2024-01", "sum": 3}]
