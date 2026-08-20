"""In-memory dataset store.

A process-local registry of named datasets. Intentionally simple — swap for a
database-backed store later without changing the API layer, which only depends
on this module's public methods.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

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


class DatasetStore:
    """Thread-safe in-memory store keyed by generated dataset id."""

    def __init__(self) -> None:
        self._data: dict[str, DatasetRecord] = {}
        self._lock = threading.Lock()

    def create(self, name: str, rows: Dataset) -> DatasetRecord:
        record = DatasetRecord(id=uuid.uuid4().hex[:12], name=name, rows=list(rows))
        with self._lock:
            self._data[record.id] = record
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

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


# Module-level default store used by the app and agent.
store = DatasetStore()
