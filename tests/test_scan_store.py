from uuid import uuid4

from fastapi.testclient import TestClient

import api
from core.scan_store import ScanStore
from tests.paths import P


def _entries():
    return [
        {
            "path": P(r"C:\data\video.mp4"),
            "name": "video.mp4",
            "size": 300,
            "category": "Videos",
            "extension": ".mp4",
            "is_cache": False,
            "parent_dir": P(r"C:\data"),
            "mtime": 30,
            "atime": 30,
        },
        {
            "path": P(r"C:\data\node_modules\cache.bin"),
            "name": "cache.bin",
            "size": 200,
            "category": "Otros",
            "extension": ".bin",
            "is_cache": True,
            "parent_dir": P(r"C:\data\node_modules"),
            "mtime": 20,
            "atime": 20,
        },
        {
            "path": P(r"C:\data\readme.txt"),
            "name": "readme.txt",
            "size": 100,
            "category": "Documentos",
            "extension": ".txt",
            "is_cache": False,
            "parent_dir": P(r"C:\data"),
            "mtime": 10,
            "atime": 10,
        },
    ]


def test_scan_store_filters_sorts_and_pages(tmp_path):
    store = ScanStore(uuid4().hex, P(r"C:\data"), base_dir=tmp_path)
    try:
        store.add_files(_entries())
        assert store.count() == 3

        first_page = store.query(limit=2, sort="size", order="desc")
        assert first_page["total"] == 3
        assert [item["name"] for item in first_page["files"]] == [
            "video.mp4",
            "cache.bin",
        ]

        cached = store.query(cache=True)
        assert cached["total"] == 1
        assert cached["files"][0]["is_cache"] is True

        filtered = store.query(query="readme", category="Documentos", min_size=50)
        assert [item["name"] for item in filtered["files"]] == ["readme.txt"]

        old = store.query(accessed_before=20, sort="atime", order="asc")
        assert [item["name"] for item in old["files"]] == [
            "readme.txt",
            "cache.bin",
        ]
    finally:
        store.close(delete=True)


def test_scan_store_aggregate_totals(tmp_path):
    store = ScanStore(uuid4().hex, P(r"C:\data"), base_dir=tmp_path)
    try:
        assert store.aggregate() == {
            "files": 0, "bytes": 0, "cache_files": 0, "cache_bytes": 0, "categories": {},
        }
        store.add_files(_entries())
        agg = store.aggregate()
        assert agg["files"] == 3
        assert agg["bytes"] == 600
        assert agg["cache_files"] == 1
        assert agg["cache_bytes"] == 200
        assert agg["categories"] == {
            "Videos": {"files": 1, "bytes": 300},
            "Otros": {"files": 1, "bytes": 200},
            "Documentos": {"files": 1, "bytes": 100},
        }

        store.remove_path(P(r"C:\data\node_modules"))
        agg = store.aggregate()
        assert agg["bytes"] == 400
        assert agg["cache_bytes"] == 0
        assert "Otros" not in agg["categories"]
    finally:
        store.close(delete=True)


def _index_names(store):
    with store._reader() as conn:  # noqa: SLF001 - inspección del esquema en el test
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%'").fetchall()
    return {row["name"] for row in rows}


def test_scan_store_bulk_defers_indexes_until_finish(tmp_path):
    store = ScanStore(uuid4().hex, P(r"C:\data"), base_dir=tmp_path, bulk=True)
    try:
        assert store.bulk is True
        assert _index_names(store) == set()
        store.add_files(_entries())
        # Sin índices secundarios las consultas siguen funcionando
        assert [f["name"] for f in store.query(sort="size")["files"]] == [
            "video.mp4", "cache.bin", "readme.txt",
        ]
        store.finish_bulk()
        store.finish_bulk()  # idempotente
        assert store.bulk is False
        assert "idx_files_size" in _index_names(store)
        assert store.aggregate()["bytes"] == 600
    finally:
        store.close(delete=True)


def test_scan_store_bulk_keeps_last_version_of_repeated_path(tmp_path):
    store = ScanStore(uuid4().hex, P(r"C:\data"), base_dir=tmp_path, bulk=True)
    try:
        entries = _entries()
        store.add_files(entries)
        store.add_files([{**entries[0], "size": 999}])   # misma ruta, otra vez
        store.finish_bulk()
        assert store.count() == 3
        video = store.query(query="video")["files"][0]
        assert video["size"] == 999
        # tras finish_bulk la ruta es única: un nuevo add reemplaza
        store.add_files([{**entries[0], "size": 5}])
        assert store.count() == 3
        assert store.remove_path(entries[0]["path"]) == 1
    finally:
        store.close(delete=True)


def test_scan_store_remove_files_by_exact_path(tmp_path):
    store = ScanStore(uuid4().hex, P(r"C:\data"), base_dir=tmp_path)
    try:
        store.add_files(_entries())
        assert store.remove_files([P(r"C:\data\video.mp4"), P(r"C:\data\no-existe.bin")]) == 1
        assert store.count() == 2
        assert store.remove_files([]) == 0
    finally:
        store.close(delete=True)


def test_health_endpoint():
    response = TestClient(api.app).get("/api/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "version" in response.json()


def test_scan_files_endpoint_uses_active_store(tmp_path, monkeypatch):
    scan_id = uuid4().hex
    store = ScanStore(scan_id, P(r"C:\data"), base_dir=tmp_path)
    store.add_files(_entries())
    monkeypatch.setattr(api, "current_scan_store", store)
    monkeypatch.setattr(api, "current_scan_id", scan_id)
    try:
        response = TestClient(api.app).get(
            f"/api/scans/{scan_id}/files",
            params={"limit": 2, "sort": "name", "order": "asc"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == 3
        assert len(payload["files"]) == 2

        missing = TestClient(api.app).get("/api/scans/not-current/files")
        assert missing.status_code == 404
    finally:
        store.close(delete=True)

