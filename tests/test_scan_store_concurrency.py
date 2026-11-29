"""ScanStore: rutas no ASCII (plegado de mayúsculas como Python), lecturas
concurrentes con el escritor y cierre seguro con lecturas en curso."""

import os
import sys
import threading
import time
from uuid import uuid4

import pytest

from core import scan_store as scan_store_mod
from core.models import ScanResult
from core.risk_detector import detect_risks
from core.scan_store import ScanStore, StoreClosedError

ROOT = os.path.abspath(os.sep)
DATA = os.path.join(ROOT, "data")
USER = os.path.join(ROOT, "Users", "Ángel")
TEMP_NON_ASCII = os.path.join(USER, "AppData", "Local", "Temp")


def _p(*parts):
    return os.path.join(DATA, *parts)


def _entry(path, size=10, mtime=0, ext=None):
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


def _recase(path, fn):
    """Cambia mayúsculas de la parte de usuario (p. ej. C:\\USERS\\ÁNGEL\\...)."""
    return path.replace("Ángel", fn("Ángel")).replace("Users", fn("Users"))


@pytest.fixture
def store(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    yield s
    s.close(delete=True)


@pytest.fixture(params=[True, False], ids=["case-insensitive", "case-sensitive"])
def path_mode(request, monkeypatch):
    monkeypatch.setattr(scan_store_mod, "_CASE_INSENSITIVE_PATHS", request.param)
    return request.param


# ── A: rutas no ASCII ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("stored_case", [str, str.upper, str.lower], ids=["same", "upper", "lower"])
def test_exec_in_temp_non_ascii_store_matches_in_memory(store, monkeypatch, stored_case):
    monkeypatch.setenv("TEMP", TEMP_NON_ASCII)
    monkeypatch.setenv("TMP", TEMP_NON_ASCII)
    if not sys.platform.startswith("win"):
        # En Linux la carpeta temporal no sale de %TEMP% sino de /tmp, /var/tmp...
        from core.linux import temp_files as linux_temp
        monkeypatch.setattr(linux_temp, "shared_temp_dirs", lambda: [TEMP_NON_ASCII])
    monkeypatch.setenv("LOCALAPPDATA", os.path.join(USER, "AppData", "Local"))
    stored_temp = _recase(TEMP_NON_ASCII, stored_case)
    files = [
        _entry(os.path.join(stored_temp, "setup.exe"), size=50),
        _entry(os.path.join(stored_temp, "sub", "Run.BAT"), size=30, ext=".BAT"),
        _entry(os.path.join(stored_temp, "readme.txt"), size=999),
        _entry(os.path.join(USER, "AppData", "Local", "Other", "x.exe"), size=70),
        _entry(_p("app.exe"), size=70),
    ]
    store.add_files(files)

    in_memory = detect_risks(ScanResult(root_path=DATA, files=files))
    from_store = detect_risks(ScanResult(root_path=DATA), store=store)
    assert [a["type"] for a in from_store] == ["executable_in_temp"]
    assert from_store == in_memory
    assert from_store[0]["size"] == 80
    assert len(from_store[0]["files"]) == 2


def test_summarize_prefix_uses_python_lower_semantics(store):
    store.add_files([
        _entry(os.path.join(ROOT, "ÉTÉ", "a.exe"), size=1),
        _entry(os.path.join(ROOT, "été", "b.exe"), size=2),
        _entry(os.path.join(ROOT, "ete", "c.exe"), size=4),
    ])
    s = store.summarize(extensions=[".exe"], path_prefixes=[os.path.join(ROOT, "Été") + os.sep])
    assert (s["count"], s["bytes"]) == (2, 3)


@pytest.mark.parametrize(
    "stored_dir, prefix_dir",
    [
        ("İstanbul", "istanbul"),     # 'İ'.lower() tiene dos caracteres
        ("\u212aelvin", "kelvin"),    # signo Kelvin -> 'k'
        ("straße", "STRASSE"),        # lower() no pliega 'ß': no coincide (como en memoria)
    ],
)
def test_summarize_prefix_edge_cases_match_python_lower(store, stored_dir, prefix_dir):
    stored = os.path.join(ROOT, stored_dir, "a.exe")
    store.add_files([_entry(stored, size=1)])
    prefix = os.path.join(ROOT, prefix_dir).lower()
    expected = int(stored.lower().startswith(prefix))
    s = store.summarize(extensions=[".exe"], path_prefixes=[prefix])
    assert s["count"] == expected


def test_like_fold_pattern_is_superset_of_python_lower():
    from core.scan_store import _like_fold_pattern

    assert _like_fold_pattern("C:\\Users\\Ángel") == "c:\\users\\_ngel"
    assert _like_fold_pattern("x%_!y") == "x!%!_!!y"
    assert _like_fold_pattern("C:\\İx") == "c:\\"
    assert _like_fold_pattern("Kk") == "__"


def test_summarize_query_plan_uses_extension_index(store):
    """El top de exec-in-temp no debe recorrer idx_files_size fila a fila."""
    plan = store._conn.execute(
        "EXPLAIN QUERY PLAN SELECT path FROM files "
        "WHERE lower(extension) IN ('.exe', '.bat') "
        "AND (substr(py_lower(path), 1, 3) = 'c:/') "
        "ORDER BY +size DESC, path COLLATE NOCASE ASC LIMIT 10"
    ).fetchall()
    detail = " ".join(str(r["detail"]) for r in plan)
    assert "idx_files_ext" in detail
    assert "idx_files_size" not in detail


@pytest.mark.parametrize("stored_case", [str.upper, str.lower], ids=["upper", "lower"])
def test_same_or_under_folds_non_ascii_case_on_windows(store, monkeypatch, stored_case):
    monkeypatch.setattr(scan_store_mod, "_CASE_INSENSITIVE_PATHS", True)
    folder = os.path.join(USER, "x")
    stored = _recase(folder, stored_case)
    store.add_files([
        _entry(os.path.join(stored, "a.bin"), size=1),
        _entry(os.path.join(stored, "deep", "b.bin"), size=2),
        _entry(os.path.join(USER, "xy", "sibling.bin"), size=4),             # prefijo hermano
        _entry(os.path.join(ROOT, "Users", "Angel", "x", "c.bin"), size=8),  # sin tilde
    ])
    assert store.query(parent=folder)["total"] == 2
    assert store.timeline(parent=folder)["total_count"] == 2
    assert store.measure_path(folder) == (2, 3)
    assert store.measure_path(os.path.join(folder, "A.BIN")) == (1, 1)
    assert store.remove_path_measured(folder) == (2, 3)
    assert {f["name"] for f in store.query()["files"]} == {"sibling.bin", "c.bin"}


def test_same_or_under_case_sensitive_mode_keeps_exact_semantics(store, monkeypatch):
    monkeypatch.setattr(scan_store_mod, "_CASE_INSENSITIVE_PATHS", False)
    store.add_files([_entry(os.path.join(USER.upper(), "x", "a.bin"))])
    assert store.remove_path(os.path.join(USER, "x")) == 0
    assert store.remove_path(os.path.join(USER.upper(), "x")) == 1


def test_remove_exact_indexed_paths_always_succeeds(store, path_mode):
    """Una ruta sacada del propio índice (lo que el usuario pulsa) se borra siempre."""
    names = ["Ángel", "ñandú", "Ελληνικά", "日本語", "x%_!y", "plain"]
    store.add_files([_entry(os.path.join(ROOT, "Users", n, "f.bin"), size=3) for n in names])
    for row in store.query(limit=100)["files"]:
        assert store.remove_path_measured(row["path"]) == (1, 3)
    assert store.count() == 0


# ── B: concurrencia y cierre ──────────────────────────────────────────────────

_ENDLESS_SQL = (
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
    "SELECT max(x) FROM c"
)


def _start_endless_read(s):
    """Lanza en otro hilo una lectura que no termina sola."""
    started = threading.Event()
    outcome = {}

    def run():
        try:
            with s._reader() as conn:
                started.set()
                s._fetch(conn, _ENDLESS_SQL)
            outcome["result"] = "finished"
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert started.wait(5)
    time.sleep(0.1)  # que la consulta esté realmente en ejecución
    return t, outcome


def test_long_read_does_not_block_writes_or_other_reads(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.add_files([_entry(_p(f"f{i}.bin"), size=i) for i in range(100)])
    t, outcome = _start_endless_read(s)
    try:
        t0 = time.perf_counter()
        s.add_files([_entry(_p("new.bin"), size=1000)])
        assert s.remove_path(_p("f1.bin")) == 1
        assert s.count() == 100
        assert s.query(limit=1)["files"][0]["name"] == "new.bin"
        assert s.measure_path(DATA) == (100, sum(range(100)) - 1 + 1000)
        assert s.summarize(extensions=[".bin"], top=1)["count"] == 100
        assert s.timeline()["total_count"] == 100
        assert time.perf_counter() - t0 < 3
        assert t.is_alive()
    finally:
        t0 = time.perf_counter()
        s.close(delete=True)
        close_time = time.perf_counter() - t0
    assert close_time < 3
    t.join(5)
    assert not t.is_alive()
    assert isinstance(outcome.get("error"), StoreClosedError)
    assert list(tmp_path.iterdir()) == []


def test_close_with_reader_that_never_releases_defers_delete(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.add_files([_entry(_p("a.bin"))])
    cm = s._reader()
    cm.__enter__()
    t0 = time.perf_counter()
    s.close(delete=True, wait=0.2)          # no se queda colgado
    assert time.perf_counter() - t0 < 2
    assert s.closed
    cm.__exit__(None, None, None)           # la última lectura borra los ficheros
    assert list(tmp_path.iterdir()) == []


def test_operations_after_close_raise_store_closed(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.add_files([_entry(_p("a.bin"))])
    s.count()                                # deja un lector ocioso en el pool
    s.close(delete=True)
    s.close(delete=True)                     # idempotente
    calls = [
        lambda: s.count(),
        lambda: s.query(),
        lambda: s.timeline(),
        lambda: s.summarize(extensions=[".bin"]),
        lambda: s.measure_path(DATA),
        lambda: s.remove_path(DATA),
        lambda: s.add_files([_entry(_p("b.bin"))]),
    ]
    for call in calls:
        with pytest.raises(StoreClosedError):
            call()
    assert list(tmp_path.iterdir()) == []


def test_concurrent_reader_and_writer_threads(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    errors = []
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            try:
                s.add_files([_entry(_p(f"w{i}.bin"), size=1)])
                if i % 10 == 0:
                    s.remove_path(_p(f"w{i // 2}.bin"))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
                return
            i += 1

    def reader():
        while not stop.is_set():
            try:
                s.query(limit=5)
                s.timeline()
                s.count()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
                return

    threads = [threading.Thread(target=writer)] + [threading.Thread(target=reader) for _ in range(4)]
    for t in threads:
        t.start()
    time.sleep(0.5)
    stop.set()
    for t in threads:
        t.join(5)
    s.close(delete=True)
    assert errors == []
    assert list(tmp_path.iterdir()) == []
