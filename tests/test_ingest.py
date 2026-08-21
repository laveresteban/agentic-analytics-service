import pytest

from src.analytics.ingest import IngestError, coerce_scalar, load_file, parse_csv, parse_json


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("10", 10),
        ("3.5", 3.5),
        ("true", True),
        ("FALSE", False),
        ("", None),
        ("n/a", None),
        ("south", "south"),
        (42, 42),  # already typed, passes through
    ],
)
def test_coerce_scalar(raw, expected):
    assert coerce_scalar(raw) == expected


def test_parse_csv_infers_types():
    rows = parse_csv("region,revenue\nnorth,100\nsouth,80\n")
    assert rows == [
        {"region": "north", "revenue": 100},
        {"region": "south", "revenue": 80},
    ]


def test_parse_csv_no_header():
    with pytest.raises(IngestError):
        parse_csv("")


def test_parse_json_array_and_wrapper():
    assert parse_json('[{"a": 1}]') == [{"a": 1}]
    assert parse_json('{"rows": [{"a": 1}]}') == [{"a": 1}]


def test_parse_json_bad():
    with pytest.raises(IngestError):
        parse_json("{not json")
    with pytest.raises(IngestError):
        parse_json('[1, 2, 3]')  # not objects


def test_load_file_csv(tmp_path):
    p = tmp_path / "data.csv"
    p.write_text("region,revenue\nnorth,100\n", encoding="utf-8")
    assert load_file(p) == [{"region": "north", "revenue": 100}]


def test_load_file_unsupported(tmp_path):
    p = tmp_path / "data.txt"
    p.write_text("hi", encoding="utf-8")
    with pytest.raises(IngestError):
        load_file(p)


def test_load_file_missing(tmp_path):
    with pytest.raises(IngestError):
        load_file(tmp_path / "nope.csv")
