"""api.py: _forget_deleted_path retiene _scan_result_lock poco tiempo (el
recorrido va fuera del lock) sin perder inserciones concurrentes del flush;
log de los tests en un temporal; exportación sin datetime.utcnow()."""

import ntpath
import os
import posixpath
import threading
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api
from core.models import FolderNode, ScanResult

ROOT = os.path.abspath(os.sep)
DATA = os.path.join(ROOT, "data")
VICTIM = os.path.join(DATA, "victim")
client = TestClient(api.app, raise_server_exceptions=False)


class _InstrumentedLock:
    """Sustituye a _scan_result_lock: sabe si está tomado y permite ejecutar
    código "del flush" justo después de cada liberación."""

    def __init__(self):
        self._lock = threading.Lock()
        self.held = False
        self.releases = 0
        self.after_release = {}

    def __enter__(self):
        self._lock.acquire()
        self.held = True
        return self

    def __exit__(self, *exc):
        self.held = False
        self.releases += 1
        self._lock.release()
        hook = self.after_release.pop(self.releases, None)
        if hook:
            with self:
                hook()
        return False


def _build_scan(n_other=2000):
    scan = ScanResult(root_path=DATA)
    scan.folders[DATA] = FolderNode(path=DATA, name="data", size=10_000, file_count=100)
    scan.folders[VICTIM] = FolderNode(path=VICTIM, name="victim", size=30, parent=DATA, file_count=3)
    for i in range(3):
        sub = os.path.join(VICTIM, f"s{i}")
        scan.folders[sub] = FolderNode(path=sub, name=f"s{i}", size=10, parent=VICTIM, file_count=1)
    for i in range(n_other):
        p = os.path.join(DATA, f"d{i}")
        scan.folders[p] = FolderNode(path=p, name=f"d{i}", size=1, parent=DATA, file_count=1)
    scan.files = [
        {"path": os.path.join(VICTIM, f"s{i}", "f.bin"), "name": "f.bin", "size": 10} for i in range(3)
    ] + [{"path": os.path.join(DATA, f"d{i}", "g.bin"), "name": "g.bin", "size": 1} for i in range(n_other)]
    scan.heavy_folders = [
        {"path": VICTIM, "name": "victim", "size": 30},
        {"path": os.path.join(DATA, "d1"), "name": "d1", "size": 1},
    ]
    scan.duplicates = {
        ("x.bin", 10): [os.path.join(VICTIM, "s0", "x.bin"), os.path.join(DATA, "d1", "x.bin")],
        ("y.bin", 5): [os.path.join(VICTIM, "s0", "y.bin"), os.path.join(VICTIM, "s1", "y.bin"),
                       os.path.join(DATA, "d2", "y.bin")],
        ("z.bin", 1): [os.path.join(DATA, "d3", "z.bin"), os.path.join(DATA, "d4", "z.bin")],
    }
    scan.total_bytes = 10_000
    return scan


@pytest.fixture
def scan(monkeypatch):
    s = _build_scan()
    monkeypatch.setattr(api, "last_scan_result", s)
    monkeypatch.setattr(api, "current_scan_store", None)
    return s


def _assert_victim_forgotten(s):
    assert not any(k == VICTIM or k.startswith(VICTIM + os.sep) for k in s.folders)
    assert not any(f["path"].startswith(VICTIM + os.sep) for f in s.files)
    assert all(h["path"] != VICTIM for h in s.heavy_folders)
    # Grupos que se quedan con menos de 2 rutas dejan de ser duplicados.
    assert ("x.bin", 10) not in s.duplicates
    assert ("y.bin", 5) not in s.duplicates


def test_forget_does_not_scan_collections_while_holding_lock(scan, monkeypatch):
    lock = _InstrumentedLock()
    monkeypatch.setattr(api, "_scan_result_lock", lock)
    calls = {"held": 0, "free": 0}
    normcase = os.path.normcase

    def counting_normcase(value):
        calls["held" if lock.held else "free"] += 1
        return normcase(value)

    monkeypatch.setattr(os.path, "normcase", counting_normcase)
    removed, removed_bytes = api._forget_deleted_path(VICTIM)

    assert (removed, removed_bytes) == (3, 30)
    assert calls["free"] > 4000               # el recorrido (O(n)) se hizo...
    assert calls["held"] == 0                 # ...sin el lock
    assert lock.releases == 2                 # instantánea + aplicación
    _assert_victim_forgotten(scan)
    assert len(scan.folders) == 2000 + 1      # DATA + d0..d1999
    assert scan.folders[DATA].size == 10_000 - 30
    assert scan.folders[DATA].file_count == 97
    assert scan.total_bytes == 10_000 - 30
    assert ("z.bin", 1) in scan.duplicates
    assert [h["path"] for h in scan.heavy_folders] == [os.path.join(DATA, "d1")]


def test_forget_keeps_concurrent_flush_inserts_and_drops_late_victims(scan, monkeypatch):
    lock = _InstrumentedLock()
    monkeypatch.setattr(api, "_scan_result_lock", lock)
    late_victim = os.path.join(VICTIM, "late")
    late_other = os.path.join(DATA, "late")

    def flush_between_snapshot_and_apply():
        # Lo que haría el bucle de flush mientras el borrado calcula sin lock.
        api._apply_folder_msg(scan, {"type": "folder", "path": late_victim, "parent": VICTIM,
                                     "size": 1, "file_count": 1})
        api._apply_folder_msg(scan, {"type": "folder", "path": late_other, "parent": DATA,
                                     "size": 1, "file_count": 1})
        api._apply_folder_msg(scan, {"type": "heavy_folder", "path": late_victim,
                                     "name": "late", "parent": VICTIM, "size": 1})
        api._apply_folder_msg(scan, {"type": "heavy_folder", "path": late_other,
                                     "name": "late", "parent": DATA, "size": 1})
        # 'done' sustituye los duplicados; _populate_result_files, los archivos.
        scan.duplicates = {
            ("w.bin", 7): [os.path.join(VICTIM, "a.bin"), os.path.join(DATA, "b.bin")],
            ("v.bin", 7): [os.path.join(DATA, "c.bin"), os.path.join(DATA, "e.bin")],
        }
        scan.files = [
            {"path": os.path.join(VICTIM, "new.bin"), "name": "new.bin", "size": 4},
            {"path": os.path.join(DATA, "keep.bin"), "name": "keep.bin", "size": 6},
        ]

    lock.after_release[1] = flush_between_snapshot_and_apply
    removed, removed_bytes = api._forget_deleted_path(VICTIM)

    assert lock.releases == 3                 # instantánea, hook del flush, aplicación
    assert late_victim not in scan.folders
    assert late_other in scan.folders
    assert not any(k == VICTIM or k.startswith(VICTIM + os.sep) for k in scan.folders)
    assert len(scan.folders) == 2000 + 2
    assert [h["path"] for h in scan.heavy_folders] == [os.path.join(DATA, "d1"), late_other]
    assert scan.duplicates == {
        ("v.bin", 7): [os.path.join(DATA, "c.bin"), os.path.join(DATA, "e.bin")],
    }
    assert [f["name"] for f in scan.files] == ["keep.bin"]
    # Sin índice, lo quitado se mide sobre la lista de archivos vigente.
    assert (removed, removed_bytes) == (1, 4)


def test_concurrent_forgets_are_serialized_and_consistent(monkeypatch):
    scan = _build_scan(n_other=5000)
    monkeypatch.setattr(api, "last_scan_result", scan)
    monkeypatch.setattr(api, "current_scan_store", None)
    targets = [os.path.join(DATA, f"d{i}") for i in range(0, 200, 7)] + [VICTIM]
    barrier = threading.Barrier(len(targets))
    errors = []

    def forget(path):
        try:
            barrier.wait(5)
            api._forget_deleted_path(path)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=forget, args=(t,)) for t in targets]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors
    assert all(t not in scan.folders for t in targets)
    assert len(scan.folders) == 5000 + 1 - (len(targets) - 1)
    assert not any(f["path"].startswith(VICTIM + os.sep) for f in scan.files)
    assert len(scan.files) == 5000 - (len(targets) - 1)


# ── 10: log temporal en los tests y formato de exported_at ───────────────────

def test_tests_do_not_log_to_real_localappdata():
    log_dir = Path(os.environ["DISK_ANALYZER_LOG_DIR"])
    assert Path(api._LOG_FILE).parent == log_dir
    real = os.environ.get("LOCALAPPDATA")
    if real:
        assert not Path(api._LOG_FILE).is_relative_to(Path(real) / "DiskAnalyzer")


def test_resolve_log_dir_default_and_override(tmp_path):
    local = str(tmp_path / "local")
    # Windows: %LOCALAPPDATA%\DiskAnalyzer\logs; Linux: $XDG_STATE_HOME/DiskAnalyzer/logs
    base = {"LOCALAPPDATA": local, "XDG_STATE_HOME": local}
    assert api._resolve_log_dir(base) == Path(local) / "DiskAnalyzer" / "logs"
    assert api._resolve_log_dir({**base, "DISK_ANALYZER_LOG_DIR": "  "}) == \
        Path(local) / "DiskAnalyzer" / "logs"
    assert api._resolve_log_dir(
        {**base, "DISK_ANALYZER_LOG_DIR": str(tmp_path / "x")}
    ) == tmp_path / "x"


def test_export_json_exported_at_is_naive_utc_without_deprecation(monkeypatch):
    scan = ScanResult(root_path=DATA)
    scan.files = [{"path": os.path.join(DATA, "a.bin"), "name": "a.bin", "size": 1,
                   "category": "Otros", "extension": ".bin", "is_cache": False,
                   "mtime": 0, "atime": 0}]
    monkeypatch.setattr(api, "last_scan_result", scan)
    monkeypatch.setattr(api, "current_scan_store", None)
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        r = client.post("/api/export", json={"format": "json"})
    assert r.status_code == 200
    stamp = datetime.fromisoformat(r.json()["exported_at"])
    assert stamp.tzinfo is None               # mismo formato que utcnow().isoformat()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs(now - stamp) < timedelta(minutes=1)


def test_os_path_module_is_expected():
    # Sanity del test de normcase: api usa os.path (ntpath en Windows).
    assert os.path in (ntpath, posixpath)
