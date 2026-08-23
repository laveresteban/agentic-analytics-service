import pytest

from src.analytics.semantic import semantic_layer
from src.analytics.store import store


@pytest.fixture(autouse=True)
def _clean_store():
    """Isolate tests: start and end each with an empty store and semantic layer."""
    store.clear()
    semantic_layer.clear()
    yield
    store.clear()
    semantic_layer.clear()


@pytest.fixture
def sales_rows():
    return [
        {"region": "north", "product": "widget", "revenue": 100, "units": 10},
        {"region": "north", "product": "gadget", "revenue": 250, "units": 5},
        {"region": "south", "product": "widget", "revenue": 80, "units": 8},
        {"region": "south", "product": "gadget", "revenue": 300, "units": 6},
        {"region": "south", "product": "widget", "revenue": 120, "units": 12},
    ]
