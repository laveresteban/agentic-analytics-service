from src.analytics import receipts
from src.analytics.engine import __version__ as ENGINE_VERSION

ROWS = [{"region": "north", "revenue": 100}, {"region": "south", "revenue": 300}]
PLAN = [{"tool": "aggregate", "params": {"group_by": "region", "metric": "revenue", "agg": "sum"}}]
RESULT = [{"region": "south", "sum": 300}, {"region": "north", "sum": 100}]


def test_receipt_pins_hashes_and_version():
    r = receipts.make_receipt("ds1", ROWS, PLAN, RESULT)
    assert r["engine_version"] == ENGINE_VERSION
    assert r["row_count"] == 2
    assert len(r["dataset_hash"]) == 64
    assert "signature" not in r  # no secret configured


def test_hash_is_order_independent_for_keys():
    a = receipts.dataset_hash([{"a": 1, "b": 2}])
    b = receipts.dataset_hash([{"b": 2, "a": 1}])
    assert a == b


def test_reproduce_matches_identical_run():
    r = receipts.make_receipt("ds1", ROWS, PLAN, RESULT)
    report = receipts.reproduce(ROWS, PLAN, RESULT, r)
    assert report["reproduced"] is True
    assert all(report["checks"].values())


def test_reproduce_detects_data_drift():
    r = receipts.make_receipt("ds1", ROWS, PLAN, RESULT)
    drifted = ROWS + [{"region": "west", "revenue": 5}]
    report = receipts.reproduce(drifted, PLAN, RESULT, r)
    assert report["reproduced"] is False
    assert report["checks"]["dataset_hash"] is False
    assert report["checks"]["plan_hash"] is True


def test_signed_receipt_verifies():
    r = receipts.make_receipt("ds1", ROWS, PLAN, RESULT, secret="topsecret")
    assert "signature" in r
    assert receipts.verify(r, secret="topsecret") is True
    assert receipts.verify(r, secret="wrong") is False


def test_tampered_receipt_fails_verification():
    r = receipts.make_receipt("ds1", ROWS, PLAN, RESULT, secret="topsecret")
    r["row_count"] = 999
    assert receipts.verify(r, secret="topsecret") is False


def test_unsigned_receipt_is_not_valid():
    r = receipts.make_receipt("ds1", ROWS, PLAN, RESULT)
    assert receipts.verify(r, secret="topsecret") is False
