from src.analytics import rigor


def _checks(findings):
    return {f["check"] for f in findings}


def test_small_sample_flagged():
    rows = [{"g": "a", "v": 1}, {"g": "b", "v": 2}]
    findings = rigor.inspect("aggregate", {"group_by": "g", "metric": "v", "agg": "sum"}, rows, [{"g": "a", "sum": 1}])
    assert "small_sample" in _checks(findings)


def test_zero_rows_is_error():
    findings = rigor.inspect("describe", {}, [], {})
    assert any(f["check"] == "small_sample" and f["severity"] == "error" for f in findings)


def test_concentration_flagged():
    rows = [{"g": "a", "v": 1000}, {"g": "a", "v": 10}, {"g": "a", "v": 10}] + [
        {"g": "b", "v": 5} for _ in range(10)
    ]
    result = [{"g": "a", "sum": 1020}, {"g": "b", "sum": 50}]
    findings = rigor.inspect("aggregate", {"group_by": "g", "metric": "v", "agg": "sum"}, rows, result)
    conc = [f for f in findings if f["check"] == "concentration"]
    assert conc and conc[0]["group"] == "a"


def test_outliers_flagged():
    rows = [{"g": "a", "v": 10} for _ in range(20)] + [{"g": "a", "v": 100000}]
    findings = rigor.inspect("aggregate", {"group_by": "g", "metric": "v", "agg": "mean"}, rows, [{"g": "a", "mean": 1}])
    assert "outliers" in _checks(findings)


def test_many_segments_flagged():
    result = [{"g": i, "count": 1} for i in range(20)]
    rows = [{"g": i, "v": 1} for i in range(20)]
    findings = rigor.inspect("aggregate", {"group_by": "g", "agg": "count"}, rows, result)
    assert "multiple_comparisons" in _checks(findings)


def test_simpsons_paradox_detected():
    # Classic reversal: group B has higher overall mean, but A wins in every stratum.
    rows = [
        # stratum X: A beats B
        {"grp": "A", "conf": "X", "v": 90}, {"grp": "A", "conf": "X", "v": 90},
        {"grp": "B", "conf": "X", "v": 80},
        # stratum Y: A beats B
        {"grp": "A", "conf": "Y", "v": 20},
        {"grp": "B", "conf": "Y", "v": 10}, {"grp": "B", "conf": "Y", "v": 10},
    ]
    # Overall: A mean = (90+90+20)/3 = 66.7 ; B mean = (80+10+10)/3 = 33.3 -> A higher.
    # We want a reversal, so flip: make B higher overall but A higher per-stratum.
    rows = [
        {"grp": "A", "conf": "X", "v": 90},
        {"grp": "B", "conf": "X", "v": 80}, {"grp": "B", "conf": "X", "v": 80}, {"grp": "B", "conf": "X", "v": 80},
        {"grp": "A", "conf": "Y", "v": 20}, {"grp": "A", "conf": "Y", "v": 20}, {"grp": "A", "conf": "Y", "v": 20},
        {"grp": "B", "conf": "Y", "v": 10},
    ]
    # A overall mean = (90+20+20+20)/4 = 37.5 ; B = (80*3+10)/4 = 62.5 -> B higher overall.
    # Per stratum X: A=90 > B=80 ; Y: A=20 > B=10 -> A higher in both. Reversal!
    findings = rigor.inspect("aggregate", {"group_by": "grp", "metric": "v", "agg": "mean"}, rows, [])
    assert "simpsons_paradox" in _checks(findings)


def test_clean_aggregate_has_no_paradox():
    rows = [{"grp": "A", "conf": "X", "v": 90}, {"grp": "B", "conf": "X", "v": 10},
            {"grp": "A", "conf": "Y", "v": 80}, {"grp": "B", "conf": "Y", "v": 20}]
    findings = rigor.inspect("aggregate", {"group_by": "grp", "metric": "v", "agg": "mean"}, rows, [])
    assert "simpsons_paradox" not in _checks(findings)
