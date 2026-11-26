"""Tests de los endpoints/flujo de api.py que dependen del índice ScanStore."""

import asyncio
import os
import threading
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import api
from core.models import FolderNode, ScanResult
from core.risk_detector import detect_risks
from core.scan_store import ScanStore

ROOT = os.path.abspath(os.sep)
DATA = os.path.join(ROOT, "data")
client = TestClient(api.app, raise_server_exceptions=False)


def _entry(path, size=10, mtime=1, ext=None):
    name = os.path.basename(path)
    if ext is None:
        dot = name.rfind(".")
        ext = name[dot:].lower() if dot > 0 else ""
    return {
        "path": path,
        "name": name,
        "size": size,
        "category": "Otros",
        "extension": ext,
        "is_cache": False,
        "parent_dir": os.path.dirname(path),
        "mtime": mtime,
        "atime": mtime,
    }


@pytest.fixture
def active_store(tmp_path, monkeypatch):
    scan_id = uuid4().hex
    store = ScanStore(scan_id, DATA, base_dir=tmp_path)
    result = ScanResult(root_path=DATA)
    monkeypatch.setattr(api, "current_scan_store", store)
    monkeypatch.setattr(api, "current_scan_id", scan_id)
    monkeypatch.setattr(api, "last_scan_result", result)
    yield store, result
    store.close(delete=True)


# ── #2 borrar → desaparece del índice ─────────────────────────────────────────

@pytest.mark.parametrize(
    "endpoint, trash_fn",
    [("/api/trash", "send_to_recycle_bin"), ("/api/delete-permanent", "delete_permanently")],
)
def test_delete_removes_folder_from_index_and_result(active_store, monkeypatch, endpoint, trash_fn):
    import core.trash as trash

    store, result = active_store
    sub = os.path.join(DATA, "sub")
    files = [
        _entry(os.path.join(DATA, "keep.bin"), size=1),
        _entry(os.path.join(sub, "a.bin"), size=2),
        _entry(os.path.join(sub, "deep", "b.bin"), size=4),
        _entry(os.path.join(DATA, "sub2", "c.bin"), size=8),
    ]
    store.add_files(files)
    result.files = list(files)
    result.total_bytes = 15
    result.folders = {
        DATA: FolderNode(path=DATA, name="data", size=15, file_count=4),
        sub: FolderNode(path=sub, name="sub", size=6, file_count=2),
        os.path.join(sub, "deep"): FolderNode(path=os.path.join(sub, "deep"), name="deep", size=4, file_count=1),
    }
    result.duplicates = {("a.bin", 2): [os.path.join(sub, "a.bin"), os.path.join(DATA, "sub2", "a.bin")]}

    calls = []
    monkeypatch.setattr(trash, trash_fn, lambda p, *a, **k: (calls.append(p), (True, ""))[1])

    r = client.post(endpoint, json={"path": sub})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "error": "", "removed": 2, "removed_bytes": 6}
    assert calls == [sub]

    listing = client.get(f"/api/scans/{store.scan_id}/files").json()
    assert {f["name"] for f in listing["files"]} == {"keep.bin", "c.bin"}
    assert {f["name"] for f in result.files} == {"keep.bin", "c.bin"}
    assert set(result.folders) == {DATA}
    assert result.folders[DATA].size == 9 and result.folders[DATA].file_count == 2
    assert result.total_bytes == 9
    assert result.duplicates == {}


def test_delete_single_file_and_failed_delete(active_store, monkeypatch):
    import core.trash as trash

    store, result = active_store
    target = os.path.join(DATA, "big.iso")
    store.add_files([_entry(target, size=5), _entry(os.path.join(DATA, "big.iso.part"), size=1)])

    monkeypatch.setattr(trash, "delete_permanently", lambda p, *a, **k: (False, "Permiso denegado"))
    r = client.post("/api/delete-permanent", json={"path": target})
    assert r.json() == {"ok": False, "error": "Permiso denegado", "removed": 0, "removed_bytes": 0}
    assert store.count() == 2

    monkeypatch.setattr(trash, "delete_permanently", lambda p, *a, **k: (True, ""))
    r = client.post("/api/delete-permanent", json={"path": target})
    assert r.json() == {"ok": True, "error": "", "removed": 1, "removed_bytes": 5}
    assert [f["name"] for f in store.query()["files"]] == ["big.iso.part"]


def test_delete_invalid_path_reports_removed_zero():
    r = client.post("/api/trash", json={"path": ""})
    assert r.json() == {"ok": False, "error": "path requerido", "removed": 0, "removed_bytes": 0}


def test_deleted_file_disappears_from_export_and_risks(active_store, monkeypatch, tmp_path):
    import core.trash as trash

    store, result = active_store
    temp = str(tmp_path / "FakeTemp")
    monkeypatch.setenv("TEMP", temp)
    monkeypatch.setenv("TMP", temp)
    exe = os.path.join(temp, "setup.exe")
    store.add_files([_entry(exe, size=50), _entry(os.path.join(DATA, "a.txt"), size=1)])

    assert any(a["type"] == "executable_in_temp" for a in client.get("/api/risks").json()["alerts"])
    monkeypatch.setattr(trash, "send_to_recycle_bin", lambda p: (True, ""))
    assert client.post("/api/trash", json={"path": exe}).json()["removed"] == 1

    assert not any(a["type"] == "executable_in_temp" for a in client.get("/api/risks").json()["alerts"])
    exported = client.post("/api/export", json={"format": "json"}).json()
    assert [f["name"] for f in exported["files"]] == ["a.txt"]


# ── #3 contexto del chat al cancelar / terminar sin 'done' ────────────────────

class _FakeWS:
    def __init__(self, on_send=None, fail=False):
        self.sent = []
        self._on_send = on_send
        self._fail = fail

    async def send_json(self, data):
        if self._fail:
            raise RuntimeError("socket closed")
        self.sent.append(data)
        if self._on_send:
            self._on_send()


def _batch(n=3):
    return {"type": "file_batch", "entries": [
        _entry(os.path.join(DATA, f"f{i}.bin"), size=i + 1) for i in range(n)
    ]}


def test_flush_populates_files_on_cancel(active_store):
    store, result = active_store
    cancel = threading.Event()
    q = api.ScanMessageQueue(cancel)
    q.put(_batch())
    ws = _FakeWS(on_send=cancel.set)   # el usuario cancela tras el primer envío

    alive = threading.Thread(target=cancel.wait, daemon=True)
    alive.start()
    asyncio.run(api.flush_queue_to_ws(q, ws, cancel, alive, result, store))

    assert ws.sent and cancel.is_set()
    assert [f["name"] for f in result.files] == ["f2.bin", "f1.bin", "f0.bin"]


def test_flush_populates_files_when_scanner_dies(active_store):
    store, result = active_store
    cancel = threading.Event()
    q = api.ScanMessageQueue(cancel)
    q.put(_batch(2))
    dead = threading.Thread(target=lambda: None)
    dead.start()
    dead.join()
    asyncio.run(api.flush_queue_to_ws(q, _FakeWS(), cancel, dead, result, store))
    assert len(result.files) == 2


def test_flush_populates_files_on_exception(active_store):
    store, result = active_store
    cancel = threading.Event()
    q = api.ScanMessageQueue(cancel)
    q.put(_batch(2))
    asyncio.run(api.flush_queue_to_ws(q, _FakeWS(fail=True), cancel, None, result, store))
    assert len(result.files) == 2


def test_flush_populates_files_on_done_before_sending(active_store):
    store, result = active_store
    cancel = threading.Event()
    q = api.ScanMessageQueue(cancel)
    q.put(_batch(2))
    q.put({"type": "done", "total_bytes": 3, "elapsed": 0.1, "duplicates": {}})
    seen = []
    ws = _FakeWS(on_send=lambda: seen.append(len(result.files)))
    asyncio.run(api.flush_queue_to_ws(q, ws, cancel, None, result, store))
    assert seen == [2]
    assert result.total_bytes == 3


def test_chat_falls_back_to_store_when_context_files_empty(active_store, monkeypatch):
    store, result = active_store
    store.add_files(_batch(2)["entries"])
    seen = {}

    class _FakeProvider:
        def is_available(self):
            return True, ""

        def send(self, messages, on_chunk=None, **kw):
            seen["context"] = "\n".join(str(getattr(m, "content", m)) for m in messages)
            on_chunk("ok")
            return "ok"

    monkeypatch.setattr(api, "_get_provider", lambda pid: _FakeProvider())
    r = client.post("/api/chat", json={"message": "hola", "provider": "gemini"})
    assert r.status_code == 200 and "[DONE]" in r.text
    assert len(result.files) == 2
    assert "f1.bin" in seen["context"]


def test_populate_result_files_ignores_closed_store(tmp_path):
    store = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    store.close(delete=True)
    result = ScanResult(root_path=DATA)
    assert api._populate_result_files(result, store) is False
    assert result.files == []


# ── #4 riesgos con consultas acotadas ─────────────────────────────────────────

def _risk_entries(temp):
    big = 200 * 1024 ** 2
    return [
        _entry(os.path.join(temp, "setup.exe"), size=50),
        _entry(os.path.join(temp, "sub", "run.PS1", ), size=70, ext=".ps1"),
        _entry(os.path.join(DATA, "app.exe"), size=999),                # fuera de TEMP
        _entry(os.path.join(DATA, "disk_image"), size=big),             # grande sin extensión
        _entry(os.path.join(DATA, "small_noext"), size=10),
        _entry(os.path.join(DATA, "movie.mkv"), size=big * 2),
    ]


def test_risks_endpoint_uses_store_without_loading_all_rows(active_store, monkeypatch, tmp_path):
    store, result = active_store
    temp = str(tmp_path / "Temp")
    monkeypatch.setenv("TEMP", temp)
    monkeypatch.setenv("TMP", temp)
    entries = _risk_entries(temp)
    store.add_files(entries)
    assert not hasattr(store, "all_files")

    # Tope de memoria: ninguna consulta de riesgos puede pedir más de 10 filas.
    original_summarize = store.summarize
    tops = []
    monkeypatch.setattr(store, "summarize", lambda **kw: (tops.append(kw.get("top")), original_summarize(**kw))[1])

    alerts = client.get("/api/risks").json()["alerts"]
    assert tops and all(t is not None and t <= 10 for t in tops)
    by_type = {a["type"]: a for a in alerts}

    exe = by_type["executable_in_temp"]
    assert exe["title"].startswith("2 ")
    assert exe["size"] == 120
    assert exe["path"] == os.path.join(temp, "sub", "run.PS1")
    assert exe["files"] == [os.path.join(temp, "sub", "run.PS1"), os.path.join(temp, "setup.exe")]

    large = by_type["large_no_extension"]
    assert large["title"].startswith("1 ")
    assert large["path"] == os.path.join(DATA, "disk_image")

    # Mismo resultado que el detector en memoria sobre la lista completa.
    in_memory = detect_risks(ScanResult(root_path=DATA, files=entries))
    assert alerts == in_memory


def test_risks_endpoint_falls_back_to_result_files(monkeypatch, tmp_path):
    temp = str(tmp_path / "Temp")
    monkeypatch.setenv("TEMP", temp)
    monkeypatch.setenv("TMP", temp)
    monkeypatch.setattr(api, "current_scan_store", None)
    monkeypatch.setattr(api, "last_scan_result", ScanResult(root_path=DATA, files=_risk_entries(temp)))
    types = {a["type"] for a in client.get("/api/risks").json()["alerts"]}
    assert {"executable_in_temp", "large_no_extension"} <= types


# ── #8 timeline ───────────────────────────────────────────────────────────────

def test_timeline_endpoint_contract(active_store):
    store, _ = active_store
    now = 1_800_000_000
    store.add_files([
        _entry(os.path.join(DATA, "new.bin"), size=3, mtime=now - 3600),
        _entry(os.path.join(DATA, "sub", "old.bin"), size=5, mtime=now - 4 * 365 * 86400),
        _entry(os.path.join(DATA, "nodate.bin"), size=7, mtime=0),
    ])
    r = client.get(f"/api/scans/{store.scan_id}/timeline", params={"now": now})
    assert r.status_code == 200
    payload = r.json()
    assert set(payload) == {"scan_id", "total_count", "total_bytes", "buckets"}
    assert payload["scan_id"] == store.scan_id
    assert payload["total_count"] == 3 and payload["total_bytes"] == 15
    assert [b["label"] for b in payload["buckets"]] == ["Última semana", "Más de 3 años", "Sin fecha"]
    for bucket in payload["buckets"]:
        assert set(bucket) == {"label", "count", "bytes", "files"}
    files_row = client.get(f"/api/scans/{store.scan_id}/files").json()["files"][0]
    assert set(payload["buckets"][0]["files"][0]) == set(files_row)

    filtered = client.get(
        f"/api/scans/{store.scan_id}/timeline",
        params={"now": now, "parent": os.path.join(DATA, "sub")},
    ).json()
    assert [b["label"] for b in filtered["buckets"]] == ["Más de 3 años"]

    # Sin "now" usa la hora actual.
    assert client.get(f"/api/scans/{store.scan_id}/timeline").json()["total_count"] == 3
    assert client.get("/api/scans/not-current/timeline").status_code == 404


# ── #6 LM Studio: None = no cambiar, "" = borrar ──────────────────────────────

def test_save_config_passes_raw_lm_studio_model(monkeypatch):
    from chatbot import config as cfg

    calls = []
    monkeypatch.setattr(cfg, "set_keys", lambda **kw: calls.append(kw))
    assert api.ConfigRequest.model_fields["LM_STUDIO_MODEL"].default is None

    client.post("/api/config", json={"DEFAULT_PROVIDER": "gemini"})
    client.post("/api/config", json={"LM_STUDIO_MODEL": ""})
    client.post("/api/config", json={"LM_STUDIO_MODEL": "qwen"})
    assert [c["lm_studio_model"] for c in calls] == [None, "", "qwen"]


# ── #5 limpieza en arranque y cierre ──────────────────────────────────────────

def test_lifespan_cleans_stale_scans_and_closes_current_store(tmp_path, monkeypatch):
    old = time.time() - 3600
    stale = tmp_path / f"{uuid4().hex}.sqlite3"
    stale.write_bytes(b"x")
    os.utime(stale, (old, old))

    store = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    os.utime(store.path, (old, old))
    monkeypatch.setattr(api, "default_scan_dir", lambda: tmp_path)
    monkeypatch.setattr(api, "current_scan_store", store)
    monkeypatch.setattr(api, "current_scan_id", store.scan_id)
    monkeypatch.setattr(api, "current_cancel_event", None)

    with TestClient(api.app) as c:
        assert not stale.exists()
        assert store.path.exists()          # el índice actual no se toca
        assert c.get("/api/health").status_code == 200

    assert store.closed
    assert not store.path.exists()
    assert api.current_scan_store is None
    api._shutdown_scan_store()              # idempotente (también registrado en atexit)
