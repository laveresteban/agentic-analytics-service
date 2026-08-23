from src.analytics.store import DatasetStore, JSONFileBackend, MemoryBackend


def test_memory_backend_is_ephemeral():
    s = DatasetStore(MemoryBackend())
    s.create("a", [{"x": 1}])
    assert len(DatasetStore(MemoryBackend()).list()) == 0


def test_json_backend_persists_across_instances(tmp_path):
    path = tmp_path / "store.json"
    s1 = DatasetStore(JSONFileBackend(path))
    rec = s1.create("sales", [{"region": "north", "revenue": 100}])

    # A brand-new store over the same file sees the data.
    s2 = DatasetStore(JSONFileBackend(path))
    assert [r.id for r in s2.list()] == [rec.id]
    assert s2.get(rec.id).rows == [{"region": "north", "revenue": 100}]


def test_json_backend_reflects_delete(tmp_path):
    path = tmp_path / "store.json"
    s1 = DatasetStore(JSONFileBackend(path))
    rec = s1.create("sales", [{"x": 1}])
    s1.delete(rec.id)
    assert DatasetStore(JSONFileBackend(path)).list() == []


def test_make_store_uses_env(tmp_path, monkeypatch):
    from src.analytics import store as store_mod

    path = tmp_path / "env-store.json"
    monkeypatch.setenv("AAS_STORE_PATH", str(path))
    s = store_mod.make_store()
    s.create("d", [{"a": 1}])
    assert path.exists()
