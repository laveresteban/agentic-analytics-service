from src.agents.translator import RuleBasedTranslator

SERIES = [
    {"date": "2024-01-05", "revenue": 100, "region": "north"},
    {"date": "2024-02-10", "revenue": 200, "region": "south"},
]


def _tr():
    # Fresh layer avoids picking up module-level definitions from other tests.
    from src.analytics.semantic import SemanticLayer
    return RuleBasedTranslator(semantic=SemanticLayer())


def test_monthly_resample():
    plan = _tr().translate("monthly revenue", SERIES)
    assert plan[0]["tool"] == "resample"
    assert plan[0]["params"]["freq"] == "month"
    assert plan[0]["params"]["metric"] == "revenue"


def test_rolling_average():
    plan = _tr().translate("3-month rolling average of revenue", SERIES)
    step = plan[0]
    assert step["tool"] == "rolling"
    assert step["params"]["window"] == 3
    assert step["params"]["agg"] == "mean"


def test_period_over_period():
    plan = _tr().translate("revenue month over month", SERIES)
    assert plan[0]["tool"] == "period_over_period"


def test_non_time_aggregate_still_works():
    # "average revenue by region" must remain a plain aggregate, not a resample.
    plan = _tr().translate("average revenue by region", SERIES)
    assert plan[0]["tool"] == "aggregate"
    assert plan[0]["params"] == {"group_by": "region", "agg": "mean", "metric": "revenue"}


def test_chart_suffix_appends_chart_step():
    plan = _tr().translate("sum revenue per region then as a bar chart", SERIES)
    assert plan[-1]["tool"] == "chart"
    assert plan[-1]["params"]["mark"] == "bar"
    assert plan[-1]["params"]["from"] == "result"


def test_assumptions_surface_resample():
    _, assumptions = _tr().translate_with_assumptions("monthly revenue", SERIES)
    assert any("resampling" in a for a in assumptions)
