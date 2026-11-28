"""api.py: carreras entre el bucle de flush, los borrados y el cierre del índice,
forma de la respuesta de borrado y aislamiento de los datos del usuario."""

import asyncio
import os
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import api
import chatbot.config as cfg
from core.models import FolderNode, ScanResult
from core.scan_store import ScanStore

ROOT = os.path.abspath(os.sep)
DATA = os.path.join(ROOT, "data")
client = TestClient(api.app, raise_server_exceptions=False)


def _entry(path, size=10, mtime=1):
    name = os.path.basename(path)
    dot = name.rfind(".")
    return {
        "path": path,
        "name": name,
        "size": size,
        "category": "Otros",
        "extension": name[dot:].lower() if dot > 0 else "",
        "is_cache": False,
        "parent_dir": os.path.dirname(path),
        "mtime": mtime,
        "atime": mtime,
    }


class _FakeWS:
    def __init__(self):
        self.sent = []

    async def send_json(self, data):
        self.sent.append(data)
        await asyncio.sleep(0)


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


@pytest.fixture
def fake_delete(monkeypatch):
    import core.trash as trash

    calls = []

    def ok(path, *a, **k):
        calls.append(path)
        return True, ""

    monkeypatch.setattr(trash, "send_to_recycle_bin", ok)
    monkeypatch.setattr(trash, "delete_permanently", ok)
    return calls


# ── Contrato de la respuesta de borrado ──────────────────────────────────────

@pytest.mark.parametrize("endpoint", ["/api/trash", "/api/delete-permanent"])
def test_delete_response_shape(active_store, fake_delete, endpoint):
    store, _ = active_store
    folder = os.path.join(DATA, "sub")
    store.add_files([_entry(os.path.join(folder, "a.bin"), 3), _entry(os.path.join(folder, "b.bin"), 4)])
    r = client.post(endpoint, json={"path": folder})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "error": "", "removed": 2, "removed_bytes": 7}

    r = client.post(endpoint, json={"path": ""})
    assert r.json() == {"ok": False, "error": "path requerido", "removed": 0, "removed_bytes": 0}


# ── E: borrado mientras el flush modifica last_scan_result ───────────────────

def test_delete_during_flush_never_fails(active_store, fake_delete):
    store, result = active_store
    victim = os.path.join(DATA, "victim")
    store.add_files([_entry(os.path.join(victim, "v.bin"), size=7)])
    result.folders[victim] = FolderNode(path=victim, name="victim", size=7, file_count=1)

    q = queue.Queue()
    for i in range(30_000):
        q.put({"type": "folder", "path": os.path.join(DATA, f"d{i}"), "parent": DATA,
               "size": 1, "file_count": 1})
        if i % 1000 == 0:
            q.put({"type": "heavy_folder", "path": os.path.join(DATA, f"d{i}"),
                   "name": f"d{i}", "parent": DATA, "size": 1})
    q.put({"type": "done", "total_bytes": 0, "elapsed": 0.0,
           "duplicates": {("x.bin", 1): [os.path.join(DATA, "a", "x.bin"), os.path.join(DATA, "b", "x.bin")]}})

    flush = threading.Thread(
        target=lambda: asyncio.run(
            api.flush_queue_to_ws(q, _FakeWS(), threading.Event(), None, result, store)
        )
    )
    flush.start()
    responses = []
    while flush.is_alive() or not responses:
        responses.append(client.post("/api/delete-permanent", json={"path": victim}))
    flush.join(30)

    assert not flush.is_alive()
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses if r.status_code != 200]
    assert all(r.json()["ok"] is True for r in responses)
    assert responses[0].json()["removed"] == 1
    assert len(result.folders) == 30_000          # el flush no perdió carpetas
    assert victim not in result.folders


def test_active_scan_drops_queued_deleted_paths_and_corrects_totals(active_store, fake_delete, monkeypatch):
    store, result = active_store
    stream = api._ScanStream(result, store)
    monkeypatch.setattr(api, "_current_scan_stream", stream)
    parent = os.path.join(DATA, "parent")
    victim = os.path.join(parent, "victim")
    deep = os.path.join(victim, "deep")
    sibling = os.path.join(parent, "victim-other")
    indexed = os.path.join(victim, "old.bin")
    queued = os.path.join(deep, "same.bin")
    keep1 = os.path.join(parent, "same.bin")
    keep2 = os.path.join(sibling, "same.bin")
    q = queue.Queue()
    q.put({"type": "start", "root": DATA, "scan_id": store.scan_id})
    q.put({"type": "file_batch", "entries": [_entry(indexed), _entry(keep1, 20)]})

    class DeleteAfterFirstBatch(_FakeWS):
        async def send_json(self, data):
            await super().send_json(data)
            if len(self.sent) != 1:
                return
            # El productor ya tiene datos viejos en cola cuando responde el borrado.
            q.put({"type": "file_batch", "entries": [_entry(queued, 20), _entry(keep2, 20)]})
            q.put({"type": "folder", "path": deep, "parent": victim, "size": 20, "file_count": 1})
            q.put({"type": "folder", "path": victim, "parent": parent, "size": 30, "file_count": 2})
            q.put({"type": "heavy_folder", "path": victim, "parent": parent, "size": 30})
            q.put({"type": "folder", "path": sibling, "parent": parent, "size": 20, "file_count": 1})
            q.put({"type": "folder", "path": parent, "parent": DATA, "size": 70, "file_count": 4})
            q.put({"type": "done", "total_bytes": 70, "bytes_scanned": 70, "files_scanned": 4,
                   "duplicates": {("same.bin", 20): [queued, keep1, keep2]}})
            response = client.post("/api/delete-permanent", json={"path": victim})
            assert response.json() == {"ok": True, "error": "", "removed": 1, "removed_bytes": 10}
            assert response.headers["X-Scan-Id"] == store.scan_id
            assert response.headers["X-Scan-Delete-Streamed"] == "true"

    ws = DeleteAfterFirstBatch()
    asyncio.run(api.flush_queue_to_ws(q, ws, threading.Event(), None, result, store, stream))

    deleted, files, sibling_msg, parent_msg, done = ws.sent[1]
    assert deleted["type"] == "deleted" and deleted["path"] == victim
    assert deleted["categories"] == {"Otros": 10}
    assert [entry["path"] for entry in files["entries"]] == [keep2]
    assert (sibling_msg["path"], sibling_msg["size"], sibling_msg["file_count"]) == (sibling, 20, 1)
    assert (parent_msg["path"], parent_msg["size"], parent_msg["file_count"]) == (parent, 40, 2)
    assert (done["type"], done["total_bytes"], done["bytes_scanned"], done["files_scanned"]) == ("done", 40, 40, 2)
    assert done["duplicates"] == [{"name": "same.bin", "size": 20, "paths": [keep1, keep2]}]
    assert {entry["path"] for entry in store.query()["files"]} == {keep1, keep2}
    assert {entry["path"] for entry in result.files} == {keep1, keep2}
    assert set(result.folders) == {parent, sibling}
    assert (result.folders[parent].size, result.folders[parent].file_count, result.total_bytes) == (40, 2, 40)
    assert result.heavy_folders == []
    assert result.duplicates == {("same.bin", 20): [keep1, keep2]}


def test_delete_committed_during_terminal_send_follows_done(active_store, fake_delete, monkeypatch):
    store, result = active_store
    stream = api._ScanStream(result, store)
    monkeypatch.setattr(api, "_current_scan_stream", stream)
    victim = os.path.join(DATA, "a", "same.bin")
    survivor = os.path.join(DATA, "b", "same.bin")
    q = queue.Queue()
    q.put({"type": "file_batch", "entries": [_entry(victim), _entry(survivor)]})
    q.put({"type": "done", "total_bytes": 20, "files_scanned": 2,
           "duplicates": {("same.bin", 10): [victim, survivor]}})

    class DeleteDuringSend(_FakeWS):
        async def send_json(self, data):
            await super().send_json(data)
            if data[-1]["type"] == "done":
                response = client.post("/api/delete-permanent", json={"path": victim})
                assert response.json()["ok"]
                assert response.headers["X-Scan-Delete-Streamed"] == "true"

    ws = DeleteDuringSend()
    asyncio.run(api.flush_queue_to_ws(q, ws, threading.Event(), None, result, store, stream))

    assert ws.sent[0][-1]["type"] == "done"
    assert [(message["type"], message["path"], message["removed_bytes"]) for message in ws.sent[1]] == [
        ("deleted", victim, 10),
    ]
    assert result.total_bytes == 10
    assert result.duplicates == {}
    assert [entry["path"] for entry in result.files] == [survivor]


def test_done_enqueued_while_sending_delete_reaches_websocket(active_store, fake_delete, monkeypatch):
    store, result = active_store
    stream = api._ScanStream(result, store)
    monkeypatch.setattr(api, "_current_scan_stream", stream)
    q = queue.Queue()
    release_scanner = threading.Event()

    def produce_done():
        assert release_scanner.wait(5)
        q.put({"type": "done", "total_bytes": 0, "files_scanned": 0, "duplicates": {}})

    scanner = threading.Thread(target=produce_done, daemon=True)

    class FinishScannerDuringSend(_FakeWS):
        async def send_json(self, data):
            await super().send_json(data)
            if data[0]["type"] == "deleted":
                release_scanner.set()
                scanner.join(5)
                assert not scanner.is_alive()

    response = client.post("/api/trash", json={"path": os.path.join(DATA, "gone.bin")})
    assert response.headers["X-Scan-Delete-Streamed"] == "true"
    ws = FinishScannerDuringSend()
    scanner.start()
    asyncio.run(api.flush_queue_to_ws(q, ws, threading.Event(), scanner, result, store, stream))

    assert [msg["type"] for frame in ws.sent for msg in frame] == ["deleted", "done"]


def test_done_reaches_websocket_when_delete_prunes_duplicates_during_serialization(active_store):
    store, result = active_store
    victim = os.path.join(DATA, "a", "x.bin")
    other = os.path.join(DATA, "b", "x.bin")
    store.add_files([_entry(victim), _entry(other)])

    class Duplicates(dict):
        pruned = False

        def items(self):
            for item in super().items():
                if not self.pruned:
                    self.pruned = True
                    assert api._forget_deleted_path(victim) == (1, 10)
                yield item

    q = queue.Queue()
    q.put({"type": "done", "total_bytes": 20, "duplicates": Duplicates({("x.bin", 10): [victim, other]})})
    ws = _FakeWS()
    asyncio.run(api.flush_queue_to_ws(q, ws, threading.Event(), None, result, store))

    assert ws.sent[0][0]["type"] == "done"
    assert ws.sent[0][0]["duplicates"] == [{"name": "x.bin", "size": 10, "paths": [victim, other]}]
    assert result.duplicates == {}


def test_delete_cannot_leave_stale_chat_files_when_population_overlaps(active_store, monkeypatch):
    store, result = active_store
    victim = os.path.join(DATA, "gone.bin")
    survivor = os.path.join(DATA, "keep.bin")
    store.add_files([_entry(victim), _entry(survivor)])
    snapshot_read = threading.Event()
    index_updated = threading.Event()
    publish = threading.Event()
    lock_held = []
    query = store.query
    remove = store.remove_path_measured

    def pause_after_read(**kwargs):
        snapshot = query(**kwargs)
        snapshot_read.set()
        assert publish.wait(5)
        return snapshot

    def track_index_removal(path):
        removed = remove(path)
        lock_held.append(api._forget_lock.locked())
        index_updated.set()
        return removed

    monkeypatch.setattr(store, "query", pause_after_read)
    monkeypatch.setattr(store, "remove_path_measured", track_index_removal)
    with ThreadPoolExecutor(max_workers=2) as workers:
        populating = workers.submit(api._populate_result_files, result, store)
        try:
            assert snapshot_read.wait(5)
            deleting = workers.submit(api._forget_deleted_path, victim)
            assert index_updated.wait(5)
            assert lock_held == [True]
        finally:
            publish.set()
        assert populating.result(timeout=5) is True
        assert deleting.result(timeout=5) == (1, 10)

    assert [f["path"] for f in result.files] == [survivor]


def test_forget_deleted_path_waits_for_scan_result_lock(active_store, fake_delete):
    """El borrado no toca last_scan_result mientras el flush tiene el lock."""
    _, result = active_store
    victim = os.path.join(DATA, "victim")
    result.folders[victim] = FolderNode(path=victim, name="victim", size=1, file_count=1)
    done = threading.Event()
    out = {}

    def delete():
        out["r"] = client.post("/api/trash", json={"path": victim})
        done.set()

    with api._scan_result_lock:
        t = threading.Thread(target=delete)
        t.start()
        assert not done.wait(0.3)
        assert victim in result.folders
    assert done.wait(5)
    t.join(5)
    assert out["r"].status_code == 200 and out["r"].json()["ok"] is True
    assert victim not in result.folders


def test_flush_mutations_take_scan_result_lock(active_store):
    store, result = active_store
    folder = os.path.join(DATA, "f")
    q = queue.Queue()
    q.put({"type": "folder", "path": folder, "parent": DATA, "size": 1, "file_count": 1})
    q.put({"type": "done", "total_bytes": 1, "elapsed": 0.0, "duplicates": {}})
    flush = threading.Thread(
        target=lambda: asyncio.run(
            api.flush_queue_to_ws(q, _FakeWS(), threading.Event(), None, result, store)
        )
    )
    with api._scan_result_lock:
        flush.start()
        time.sleep(0.3)
        assert folder not in result.folders
    flush.join(5)
    assert not flush.is_alive()
    assert folder in result.folders and result.total_bytes == 1


def test_delete_after_store_closed_is_ok(active_store, fake_delete):
    store, result = active_store
    target = os.path.join(DATA, "a.bin")
    store.add_files([_entry(target, size=5)])
    result.files = [_entry(target, size=5)]
    store.close()                                 # un escaneo nuevo lo cerró

    r = client.post("/api/trash", json={"path": target})
    assert r.status_code == 200
    # Sin índice se cuenta lo quitado del contexto en memoria.
    assert r.json() == {"ok": True, "error": "", "removed": 1, "removed_bytes": 5}
    assert result.files == []


def test_delete_ok_even_if_forget_crashes(monkeypatch, fake_delete):
    def boom(path):
        raise RuntimeError("boom")

    monkeypatch.setattr(api, "_forget_deleted_path", boom)
    r = client.post("/api/delete-permanent", json={"path": os.path.join(DATA, "x.bin")})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "error": "", "removed": 0, "removed_bytes": 0}
    assert fake_delete == [os.path.join(DATA, "x.bin")]


def test_endpoints_with_store_closed_do_not_500(active_store):
    store, _ = active_store
    store.add_files([_entry(os.path.join(DATA, "a.bin"))])
    store.close()
    assert client.get(f"/api/scans/{store.scan_id}/files").status_code == 404
    assert client.get(f"/api/scans/{store.scan_id}/timeline").status_code == 404
    r = client.get("/api/risks")
    assert r.status_code == 200 and r.json() == {"alerts": []}
    assert client.post("/api/export", json={"format": "json"}).status_code in (200, 204)


def test_risks_when_store_closes_mid_request(active_store, monkeypatch, tmp_path):
    store, _ = active_store
    temp = str(tmp_path / "Temp")
    monkeypatch.setenv("TEMP", temp)
    monkeypatch.setenv("TMP", temp)
    store.add_files([_entry(os.path.join(temp, "setup.exe"), size=50)])
    original_count = store.count

    def count_then_close():
        n = original_count()
        store.close()                             # check-then-act: cierra justo después
        return n

    monkeypatch.setattr(store, "count", count_then_close)
    r = client.get("/api/risks")
    assert r.status_code == 200
    assert r.json() == {"alerts": []}


# ── B: el inicio de un escaneo no bloquea el event loop cerrando el índice ───

def test_ws_start_closes_previous_store_off_loop(tmp_path, monkeypatch, _isolate_user_data):
    scan_root = tmp_path / "root"
    scan_root.mkdir()
    (scan_root / "a.txt").write_bytes(b"x" * 10)
    previous = ScanStore(uuid4().hex, DATA, base_dir=tmp_path / "prev")
    previous.add_files([_entry(os.path.join(DATA, "old.bin"))])

    for name in ("current_scan_thread", "current_cancel_event", "last_scan_result",
                 "current_scan_id"):
        monkeypatch.setattr(api, name, getattr(api, name))
    monkeypatch.setattr(api, "current_scan_store", previous)

    closed_on = []
    original_close = previous.close

    def tracking_close(**kw):
        try:
            asyncio.get_running_loop()
            closed_on.append("event-loop")
        except RuntimeError:
            closed_on.append("worker")
        return original_close(**kw)

    monkeypatch.setattr(previous, "close", tracking_close)

    new_store = None
    try:
        with client.websocket_connect("/ws/scan") as ws:
            ws.send_json({"action": "start", "path": str(scan_root)})
            deadline = time.time() + 20
            done = False
            while not done and time.time() < deadline:
                batch = ws.receive_json()
                done = any(m.get("type") == "done" for m in batch)
            assert done
            new_store = api.current_scan_store
        deadline = time.time() + 5
        while not previous.closed and time.time() < deadline:
            time.sleep(0.05)
        assert previous.closed
        assert not previous.path.exists()
        assert closed_on and closed_on[0] == "worker"   # no en el hilo del event loop
        # El índice nuevo vive en el directorio aislado de los tests.
        assert new_store is not None and new_store is not previous
        assert new_store.base_dir == _isolate_user_data.scans_dir
        assert new_store.count() == 1
    finally:
        if new_store is not None:
            new_store.close(delete=True)
        previous.close(delete=True)


# ── T: aislamiento de configuración ──────────────────────────────────────────

def test_config_writes_are_isolated(_isolate_user_data):
    r = client.post("/api/config", json={"DEFAULT_PROVIDER": "groq", "GEMINI_API_KEY": "test-key"})
    assert r.status_code == 200
    assert cfg._CONFIG_FILE == _isolate_user_data.config_file
    assert _isolate_user_data.config_file.exists()
    assert "test-key" not in _isolate_user_data.config_file.read_text(encoding="utf-8")
    assert _isolate_user_data.keyring == {("DiskAnalyzer", "GEMINI_API_KEY"): "test-key"}
    assert cfg.DEFAULT_PROVIDER == "groq"
    assert client.get("/api/config").json()["has_gemini_key"] is True
