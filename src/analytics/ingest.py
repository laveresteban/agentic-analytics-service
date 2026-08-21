"""Load datasets from common formats into the row-dict shape the engine uses.

Keeps type inference in one place so CSV, JSON, and file loading all agree on
what counts as a number. Depends only on the standard library.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from src.analytics.engine import Dataset


class IngestError(ValueError):
    """Raised when input can't be parsed into a dataset."""


# Strings that should become Python ``None`` rather than a literal value.
_NULLS = {"", "na", "n/a", "null", "none", "nan"}


def coerce_scalar(value: Any) -> Any:
    """Infer a scalar's type from a raw string (CSV cells are all strings).

    Order: null -> bool -> int -> float -> str. Non-strings pass through, so
    JSON that is already typed is left untouched.
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text.lower() in _NULLS:
        return None
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def parse_csv(text: str) -> Dataset:
    """Parse CSV text (with a header row) into typed row dicts."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise IngestError("CSV has no header row")
    rows: Dataset = []
    for raw in reader:
        rows.append({key: coerce_scalar(val) for key, val in raw.items() if key is not None})
    return rows


def parse_json(text: str) -> Dataset:
    """Parse a JSON array of objects (or ``{"rows": [...]}``) into a dataset."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise IngestError(f"invalid JSON: {exc}") from exc
    if isinstance(data, dict) and "rows" in data:
        data = data["rows"]
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise IngestError("JSON must be an array of objects (or {\"rows\": [...]})")
    return data


def load_file(path: str | Path) -> Dataset:
    """Load a dataset from a ``.csv`` or ``.json`` file, inferring by extension."""
    p = Path(path)
    if not p.exists():
        raise IngestError(f"file not found: {p}")
    text = p.read_text(encoding="utf-8")
    suffix = p.suffix.lower()
    if suffix == ".csv":
        return parse_csv(text)
    if suffix == ".json":
        return parse_json(text)
    raise IngestError(f"unsupported file type: {suffix!r} (use .csv or .json)")
