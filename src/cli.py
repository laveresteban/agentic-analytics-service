"""Command-line interface for the analytics engine — no server required.

Point it at a CSV/JSON file and ask in plain language::

    python -m src.cli ask data/sales.csv "filter to south then sum revenue per product"
    python -m src.cli schema data/sales.csv
    python -m src.cli describe data/sales.csv

Runs the same translator and agent the HTTP API uses, entirely offline.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from src.agents.analytics_agent import AnalyticsAgent
from src.agents.translator import RuleBasedTranslator, TranslationError
from src.analytics import receipts
from src.analytics.engine import AnalyticsError, describe, schema
from src.analytics.ingest import IngestError, load_file


def _emit(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str))


def _cmd_ask(args: argparse.Namespace) -> int:
    rows = load_file(args.file)
    plan, assumptions = RuleBasedTranslator().translate_with_assumptions(args.query, rows)
    if args.plan_only:
        _emit({"query": args.query, "plan": plan, "assumptions": assumptions})
        return 0
    result = AnalyticsAgent().run(rows, plan)
    receipt = receipts.make_receipt(args.file, rows, plan, result["result"])
    _emit({
        "query": args.query,
        "plan": plan,
        "assumptions": assumptions,
        "result": result["result"],
        "trace": result["trace"],
        "receipt": receipt,
    })
    return 0


def _cmd_schema(args: argparse.Namespace) -> int:
    _emit(schema(load_file(args.file)))
    return 0


def _cmd_describe(args: argparse.Namespace) -> int:
    rows = load_file(args.file)
    _emit(describe(rows, args.columns or None))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="analytics", description="Offline analytics CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ask = sub.add_parser("ask", help="Translate a plain-language query and run it.")
    p_ask.add_argument("file", help="Path to a .csv or .json dataset.")
    p_ask.add_argument("query", help='e.g. "filter to south then sum revenue per product"')
    p_ask.add_argument("--plan-only", action="store_true", help="Show the translated plan, don't run it.")
    p_ask.set_defaults(func=_cmd_ask)

    p_schema = sub.add_parser("schema", help="Print inferred column types.")
    p_schema.add_argument("file")
    p_schema.set_defaults(func=_cmd_schema)

    p_desc = sub.add_parser("describe", help="Print summary statistics.")
    p_desc.add_argument("file")
    p_desc.add_argument("columns", nargs="*", help="Optional subset of columns.")
    p_desc.set_defaults(func=_cmd_describe)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (IngestError, TranslationError, AnalyticsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
