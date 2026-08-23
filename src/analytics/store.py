"""Dataset store with a pluggable storage backend.

The store keeps named datasets keyed by a generated id. Persistence is a
*backend* concern, so the same store works in-memory (fast, ephemeral — the CI
and test default) or durably against a JSON file, without the API layer changing.
Swap in a database- or Parquet-backed implementation later by satisfying the
small :class:`StorageBackend` protocol.

Backends are deliberately stdlib-only. Choose one via ``make_store()``, which
honours the ``AAS_STORE_PATH`` environment variable (a path → durable JSON store;
unset → in-memory).
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from src.analytics.engine import Dataset, columns, schema


class DatasetNotFound(KeyError):
    """Raised when a dataset id is not present in the store."""


@dataclass
class DatasetRecord:
    id: str
    name: str
    rows: Dataset = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "rows": len(self.rows),
            "columns": columns(self.rows),
            "schema": schema(self.rows),
        }

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "rows": self.rows}

    @classmethod
    def from_dict(cls, blob: dict[str, Any]) -> "DatasetRecord":
        return cls(id=blob["id"], name=blob["name"], rows=list(blob.get("rows", [])))


# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #
class StorageBackend(Protocol):
    """Persistence for the dataset registry. Implement to add durability."""

    def load(self) -> dict[str, DatasetRecord]:  # pragma: no cover - protocol
        ...

    def save(self, data: dict[str, DatasetRecord]) -> None:  # pragma: no cover - protocol
        ...


class MemoryBackend:
    """No durability — the store lives only for the process. The default."""

    def load(self) -> dict[str, DatasetRecord]:
        return {}

    def save(self, data: dict[str, DatasetRecord]) -> None:
        return None


class JSONFileBackend:
    """Persist the whole registry to a single JSON file (atomic writes)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, DatasetRecord]:
        if not self.path.exists():
            return {}
        blob = json.loads(self.path.read_text(encoding="utf-8"))
        return {rid: DatasetRecord.from_dict(rec) for rid, rec in blob.items()}

    def save(self, data: dict[str, DatasetRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {rid: rec.to_dict() for rid, rec in data.items()}
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, default=str), encoding="utf-8")
        tmp.replace(self.path)


class DatasetStore:
    """Thread-safe dataset registry backed by a :class:`StorageBackend`."""

    def __init__(self, backend: StorageBackend | None = None) -> None:
        self._backend: StorageBackend = backend or MemoryBackend()
        self._lock = threading.Lock()
        self._data: dict[str, DatasetRecord] = self._backend.load()

    def create(self, name: str, rows: Dataset) -> DatasetRecord:
        record = DatasetRecord(id=uuid.uuid4().hex[:12], name=name, rows=list(rows))
        with self._lock:
            self._data[record.id] = record
            self._backend.save(self._data)
        return record

    def get(self, dataset_id: str) -> DatasetRecord:
        try:
            return self._data[dataset_id]
        except KeyError as exc:
            raise DatasetNotFound(dataset_id) from exc

    def list(self) -> list[DatasetRecord]:
        return list(self._data.values())

    def delete(self, dataset_id: str) -> None:
        with self._lock:
            if dataset_id not in self._data:
                raise DatasetNotFound(dataset_id)
            del self._data[dataset_id]
            self._backend.save(self._data)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._backend.save(self._data)


def make_store() -> DatasetStore:
    """Build the process store, choosing a backend from the environment.

    ``AAS_STORE_PATH`` set → a durable :class:`JSONFileBackend` at that path;
    unset → an in-memory store.
    """
    path = os.environ.get("AAS_STORE_PATH")
    return DatasetStore(JSONFileBackend(path) if path else None)


# Module-level default store used by the app and agent.
store = make_store()
