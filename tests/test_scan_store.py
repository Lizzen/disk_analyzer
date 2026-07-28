from uuid import uuid4

from fastapi.testclient import TestClient

import api
from core.scan_store import ScanStore


def _entries():
    return [
        {
            "path": r"C:\data\video.mp4",
            "name": "video.mp4",
            "size": 300,
            "category": "Videos",
            "extension": ".mp4",
            "is_cache": False,
            "parent_dir": r"C:\data",
            "mtime": 30,
            "atime": 30,
        },
        {
            "path": r"C:\data\node_modules\cache.bin",
            "name": "cache.bin",
            "size": 200,
            "category": "Otros",
            "extension": ".bin",
            "is_cache": True,
            "parent_dir": r"C:\data\node_modules",
            "mtime": 20,
            "atime": 20,
        },
        {
            "path": r"C:\data\readme.txt",
            "name": "readme.txt",
            "size": 100,
            "category": "Documentos",
            "extension": ".txt",
            "is_cache": False,
            "parent_dir": r"C:\data",
            "mtime": 10,
            "atime": 10,
        },
    ]


def test_scan_store_filters_sorts_and_pages(tmp_path):
    store = ScanStore(uuid4().hex, r"C:\data", base_dir=tmp_path)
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


def test_health_endpoint():
    response = TestClient(api.app).get("/api/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "version" in response.json()


def test_scan_files_endpoint_uses_active_store(tmp_path, monkeypatch):
    scan_id = uuid4().hex
    store = ScanStore(scan_id, r"C:\data", base_dir=tmp_path)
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

