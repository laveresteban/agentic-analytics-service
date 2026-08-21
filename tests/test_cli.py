import json

from src.cli import main

CSV = "region,product,revenue\nnorth,widget,100\nsouth,gadget,300\nsouth,widget,120\n"


def _csv_file(tmp_path):
    p = tmp_path / "sales.csv"
    p.write_text(CSV, encoding="utf-8")
    return str(p)


def test_ask_runs_and_prints_result(tmp_path, capsys):
    code = main(["ask", _csv_file(tmp_path), "filter to south then sum revenue per product"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    by = {r["product"]: r["sum"] for r in out["result"]}
    assert by == {"gadget": 300, "widget": 120}


def test_ask_plan_only(tmp_path, capsys):
    code = main(["ask", _csv_file(tmp_path), "average revenue by region", "--plan-only"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["plan"][0]["tool"] == "aggregate"
    assert "result" not in out


def test_schema(tmp_path, capsys):
    code = main(["schema", _csv_file(tmp_path)])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["revenue"] == "numeric"
    assert out["region"] == "categorical"


def test_untranslatable_returns_error(tmp_path, capsys):
    code = main(["ask", _csv_file(tmp_path), "do a barrel roll"])
    assert code == 1
    assert "error:" in capsys.readouterr().err


def test_missing_file_returns_error(tmp_path, capsys):
    code = main(["schema", str(tmp_path / "nope.csv")])
    assert code == 1
    assert "error:" in capsys.readouterr().err
