"""Reproducible run receipts — answers you can defend and re-execute.

An agentic answer is only trustworthy if someone else can reproduce the exact
number. A *receipt* pins everything needed to do that:

* a content hash of the input rows,
* a content hash of the plan that was run,
* the engine version that produced the result,
* a hash of the result itself,
* an ISO timestamp, and
* an optional HMAC signature so a receipt can be proven un-tampered.

Re-running the same plan over rows with the same ``dataset_hash`` on the same
``engine_version`` must yield the same ``result_hash`` — that is the guarantee.
Everything here is stdlib-only (``hashlib``/``hmac``/``json``).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from typing import Any

from src.analytics.engine import __version__ as ENGINE_VERSION

Row = dict[str, Any]

_SECRET_ENV = "AAS_SIGNING_SECRET"


def _canonical(obj: Any) -> bytes:
    """Deterministic JSON encoding: sorted keys, no incidental whitespace."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _sha256(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj)).hexdigest()


def dataset_hash(rows: list[Row]) -> str:
    return _sha256(rows)


def plan_hash(plan: list[dict]) -> str:
    return _sha256(plan)


def _signing_secret(secret: str | None) -> str | None:
    return secret if secret is not None else os.environ.get(_SECRET_ENV)


def make_receipt(
    dataset_id: str,
    rows: list[Row],
    plan: list[dict],
    result: Any,
    *,
    secret: str | None = None,
) -> dict[str, Any]:
    """Build a receipt binding inputs, plan, engine version, and result.

    If a secret is supplied (or ``AAS_SIGNING_SECRET`` is set) the receipt is
    HMAC-signed so tampering is detectable via :func:`verify`.
    """
    receipt: dict[str, Any] = {
        "engine_version": ENGINE_VERSION,
        "dataset_id": dataset_id,
        "dataset_hash": dataset_hash(rows),
        "row_count": len(rows),
        "plan_hash": plan_hash(plan),
        "result_hash": _sha256(result),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    key = _signing_secret(secret)
    if key:
        receipt["signature"] = _sign(receipt, key)
    return receipt


def _sign(receipt: dict[str, Any], secret: str) -> str:
    payload = {k: v for k, v in receipt.items() if k != "signature"}
    return hmac.new(secret.encode("utf-8"), _canonical(payload), hashlib.sha256).hexdigest()


def verify(receipt: dict[str, Any], *, secret: str | None = None) -> bool:
    """Return True if ``receipt`` carries a valid signature for ``secret``.

    Unsigned receipts, or a missing secret, return False — absence of a proof is
    not proof.
    """
    key = _signing_secret(secret)
    sig = receipt.get("signature")
    if not key or not sig:
        return False
    return hmac.compare_digest(sig, _sign(receipt, key))


def reproduce(rows: list[Row], plan: list[dict], result: Any, receipt: dict[str, Any]) -> dict[str, Any]:
    """Check whether re-running produced inputs/output matching a prior receipt.

    Returns a per-field match report plus an overall ``reproduced`` verdict, so a
    caller can see *what* diverged (data drift vs. plan change vs. engine bump).
    """
    checks = {
        "dataset_hash": dataset_hash(rows) == receipt.get("dataset_hash"),
        "plan_hash": plan_hash(plan) == receipt.get("plan_hash"),
        "result_hash": _sha256(result) == receipt.get("result_hash"),
        "engine_version": ENGINE_VERSION == receipt.get("engine_version"),
    }
    return {"reproduced": all(checks.values()), "checks": checks}
