"""ScanStore: lectores de solo lectura (sin ficheros huérfanos tras close),
lecturas multi-sentencia con instantánea coherente, rollback de add_files y
prefiltro LIKE conservador frente a str.lower() de Python."""

import os
import random
import sqlite3
import threading
import time
from uuid import uuid4

import pytest

from core import scan_store as scan_store_mod
from core.scan_store import ScanStore, StoreClosedError, _like_fold_pattern, _readonly_uri

ROOT = os.path.abspath(os.sep)
DATA = os.path.join(ROOT, "data")


def _p(*parts):
    return os.path.join(DATA, *parts)


def _entry(path, size=10, mtime=0):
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


@pytest.fixture
def store(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    yield s
    s.close(delete=True)


# ── 5: lectores mode=ro ──────────────────────────────────────────────────────

def test_readers_are_readonly_uri_and_work_with_wal_writer(tmp_path):
    base = tmp_path / "dir con espacio #%&=ñ"
    s = ScanStore(uuid4().hex, DATA, base_dir=base)
    try:
        assert s.path.exists()                       # el escritor crea la base
        s.add_files([_entry(_p("a.bin"), 3), _entry(_p("b.bin"), 4)])
        assert s._conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert s.count() == 2
        assert s.query()["total"] == 2
        assert os.path.exists(f"{s.path}-shm")       # lector WAL con -shm presente
        reader = s._idle_readers[0]
        with pytest.raises(sqlite3.OperationalError):
            reader.execute("DELETE FROM files")      # de verdad es de solo lectura
        # Escribir con el lector abierto sigue funcionando y el lector lo ve.
        s.add_files([_entry(_p("c.bin"), 5)])
        assert s.count() == 3
    finally:
        s.close(delete=True)
    assert list(base.iterdir()) == []


def test_readonly_connect_fails_instead_of_creating_file(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.close(delete=True)
    assert not s.path.exists()
    with pytest.raises(sqlite3.OperationalError):
        s._connect(readonly=True)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(os.name != "nt", reason="rutas de Windows")
def test_readonly_uri_windows_paths():
    assert _readonly_uri(r"C:\a b\x#%.sqlite3") == "file:///C:/a%20b/x%23%25.sqlite3?mode=ro"
    # UNC: autoridad vacía (SQLite rechaza file://servidor/...).
    assert _readonly_uri(r"\\srv\share\x.sqlite3") == "file:////srv/share/x.sqlite3?mode=ro"
    assert _readonly_uri("C:\\Ñ\\x.sqlite3") == "file:///C:/%C3%91/x.sqlite3?mode=ro"


@pytest.mark.parametrize("close_wait", [0.1, 10.0], ids=["close-times-out", "close-waits"])
def test_close_delete_racing_fresh_reader_leaves_no_orphan(tmp_path, monkeypatch, close_wait):
    """Un lector que ya pasó la comprobación de _closed y está abriendo su
    conexión cuando close(delete=True) borra los ficheros."""
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.add_files([_entry(_p("a.bin"))])
    entered, release = threading.Event(), threading.Event()
    original = s._connect

    def gated_connect(*, readonly=False):
        if readonly:
            entered.set()
            assert release.wait(10)
        return original(readonly=readonly)

    monkeypatch.setattr(s, "_connect", gated_connect)
    outcome = {}

    def read():
        try:
            outcome["value"] = s.count()
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc

    reader = threading.Thread(target=read)
    reader.start()
    assert entered.wait(5)

    closer = threading.Thread(target=lambda: s.close(delete=True, wait=close_wait))
    closer.start()
    closer.join(0.5 if close_wait > 1 else 5)
    if close_wait > 1:
        assert closer.is_alive()        # close() espera al lector que conecta
    release.set()
    reader.join(5)
    closer.join(5)
    assert not reader.is_alive() and not closer.is_alive()
    assert isinstance(outcome.get("error"), StoreClosedError)
    assert list(tmp_path.iterdir()) == []


def test_reader_connect_error_when_closed_is_store_closed(tmp_path, monkeypatch):
    """Si close() borró la base antes de que el lector conecte, mode=ro hace
    fallar la conexión y se traduce a StoreClosedError (sin recrear el fichero)."""
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    original = s._connect

    def connect_after_files_deleted(*, readonly=False):
        if readonly:
            with s._state:
                s._closed = True
            with s._write_lock:
                scan_store_mod._close_quietly(s._conn)
            s._delete_files()
        return original(readonly=readonly)

    monkeypatch.setattr(s, "_connect", connect_after_files_deleted)
    with pytest.raises(StoreClosedError):
        s.count()
    assert list(tmp_path.iterdir()) == []
    assert s._connecting == 0


# ── 7: instantánea coherente en lecturas multi-sentencia ──────────────────────

def _commit_between_statements(s, monkeypatch, action):
    original = s._fetch
    state = {"calls": 0}

    def fetch(conn, sql, params=()):
        rows = original(conn, sql, params)
        state["calls"] += 1
        if state["calls"] == 1:
            action()                     # otra conexión confirma entre sentencias
        return rows

    monkeypatch.setattr(s, "_fetch", fetch)
    return state


def test_python_sqlite_transaction_control_allows_explicit_begin(store):
    store.add_files([_entry(_p("a.bin"))])
    with store._snapshot() as conn:
        assert conn.autocommit == sqlite3.LEGACY_TRANSACTION_CONTROL
        assert conn.in_transaction
        store._fetch(conn, "SELECT COUNT(*) FROM files")
        assert conn.in_transaction
    assert not conn.in_transaction


def test_query_count_and_rows_share_snapshot(store, monkeypatch):
    store.add_files([_entry(_p(f"a{i}.bin"), size=i + 1) for i in range(5)])
    state = _commit_between_statements(
        store, monkeypatch,
        lambda: store.add_files([_entry(_p(f"new{i}.bin"), size=100) for i in range(7)]),
    )
    result = store.query(limit=1000)
    assert state["calls"] == 2
    assert result["total"] == len(result["files"]) == 5
    monkeypatch.undo()
    after = store.query(limit=1000)       # el lector del pool no quedó en la instantánea vieja
    assert after["total"] == len(after["files"]) == 12


def test_timeline_buckets_and_top_files_share_snapshot(store, monkeypatch):
    now = 1_000_000_000
    store.add_files([_entry(_p(f"a{i}.bin"), mtime=now - 10) for i in range(3)])
    store.add_files([_entry(_p(f"b{i}.bin"), mtime=now - 40 * 86400) for i in range(2)])
    _commit_between_statements(store, monkeypatch, lambda: store.remove_path(DATA))
    result = store.timeline(now=now)
    assert result["total_count"] == 5
    for bucket in result["buckets"]:
        assert bucket["count"] > 0 and len(bucket["files"]) == bucket["count"]
    monkeypatch.undo()
    assert store.timeline(now=now)["buckets"] == []


def test_summarize_aggregate_and_top_share_snapshot(store, monkeypatch):
    store.add_files([_entry(_p(f"a{i}.exe"), size=10) for i in range(4)])
    _commit_between_statements(
        store, monkeypatch,
        lambda: store.add_files([_entry(_p(f"z{i}.exe"), size=999) for i in range(3)]),
    )
    result = store.summarize(extensions=[".exe"], top=100)
    assert result["count"] == len(result["top"]) == 4
    assert result["bytes"] == sum(f["size"] for f in result["top"]) == 40


def test_snapshot_is_always_ended_on_error(store, monkeypatch):
    store.add_files([_entry(_p("a.bin"))])
    original = store._fetch
    state = {"calls": 0}

    def failing_fetch(conn, sql, params=()):
        state["calls"] += 1
        if state["calls"] == 2:
            raise RuntimeError("boom")
        return original(conn, sql, params)

    monkeypatch.setattr(store, "_fetch", failing_fetch)
    with pytest.raises(RuntimeError, match="boom"):
        store.query()
    monkeypatch.undo()
    assert store._idle_readers and not any(c.in_transaction for c in store._idle_readers)
    store.add_files([_entry(_p("b.bin"))])
    assert store.query()["total"] == 2


def test_snapshot_interrupted_by_close_is_store_closed_and_deletes(tmp_path, monkeypatch):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.add_files([_entry(_p("a.bin"))])
    original = s._fetch
    entered, release = threading.Event(), threading.Event()
    seen_conns = []

    def gated_fetch(conn, sql, params=()):
        rows = original(conn, sql, params)
        seen_conns.append(conn)
        entered.set()
        assert release.wait(10)
        return rows

    monkeypatch.setattr(s, "_fetch", gated_fetch)
    outcome = {}

    def read():
        try:
            outcome["value"] = s.query()
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc

    t = threading.Thread(target=read)
    t.start()
    assert entered.wait(5)
    assert seen_conns[0].in_transaction
    s.close(delete=True, wait=0.1)
    release.set()
    t.join(5)
    assert not t.is_alive()
    # La siguiente sentencia ve el cierre (o la interrupción) → StoreClosedError.
    assert isinstance(outcome.get("error"), StoreClosedError)
    assert list(tmp_path.iterdir()) == []


# ── 8a: add_files hace rollback si falla a mitad de lote ─────────────────────

def test_add_files_rolls_back_partial_batch(store):
    store._conn.execute(
        "CREATE TEMP TRIGGER fail_on_boom BEFORE INSERT ON main.files "
        "WHEN NEW.name = 'boom.bin' BEGIN SELECT RAISE(ABORT, 'disk full (simulado)'); END"
    )
    with pytest.raises(sqlite3.DatabaseError):
        store.add_files([_entry(_p("ok1.bin")), _entry(_p("ok2.bin")), _entry(_p("boom.bin"))])
    assert not store._conn.in_transaction
    store.add_files([_entry(_p("ok3.bin"))])     # su commit no arrastra ok1/ok2
    paths = sorted(f["path"] for f in store.query()["files"])
    assert paths == [_p("ok3.bin")]


# ── 6: prefiltro LIKE conservador ('İ' frente a "i" final, Kelvin) ───────────

def test_like_fold_pattern_trailing_i_accepts_dotted_capital_i():
    assert _like_fold_pattern("C:\\Users\\Bi") == "c:\\users\\b_"
    assert _like_fold_pattern("C:\\Users\\BI") == "c:\\users\\b_"
    assert _like_fold_pattern("C:\\Users\\Bix") == "c:\\users\\bix"   # "i" interior: exacta
    assert _like_fold_pattern("C:\\İx") == "c:\\"


@pytest.mark.parametrize("prefix", ["C:\\Users\\Bi", "c:\\users\\BI", "C:\\Users\\B"])
def test_summarize_prefix_ending_in_i_matches_dotted_capital_i(store, prefix):
    stored = "C:\\Users\\Bİ\\a.exe"
    store.add_files([_entry(stored, size=1)])
    expected = int(stored.lower().startswith(prefix.lower()))
    assert expected == 1
    assert store.summarize(extensions=[".exe"], path_prefixes=[prefix])["count"] == expected


def test_same_or_under_ascii_path_with_k_matches_kelvin_row(store, monkeypatch):
    monkeypatch.setattr(scan_store_mod, "_CASE_INSENSITIVE_PATHS", True)
    row = os.path.join(ROOT, "\u212aits", "a.bin")       # 'Kits' con signo Kelvin
    store.add_files([_entry(row, size=5)])
    assert store.measure_path(os.path.join(ROOT, "kits")) == (1, 5)
    assert store.remove_path(os.path.join(ROOT, "KITS")) == 1


@pytest.mark.skipif(os.name != "nt", reason="plegado de rutas de Windows")
def test_prefix_matching_fuzz_matches_python_lower(store):
    rng = random.Random(20261126)
    alphabet = list("abiIkKx\\_%!. ") + ["İ", "ı", "\u212a", "\u0307", "á", "Á", "ß", "ẞ", "Σ", "σ", "ς"]

    def rand(n):
        return "".join(rng.choice(alphabet) for _ in range(n))

    rows = sorted({"C:\\" + rand(rng.randint(0, 5)) for _ in range(400)})
    store.add_files([{"path": r, "name": r, "size": 1, "parent_dir": "x"} for r in rows])
    for _ in range(300):
        if rng.random() < 0.5:
            base = rng.choice(rows)
            prefix = "".join(
                c.upper() if rng.random() < 0.3 else c
                for c in base[: rng.randint(3, len(base))]
            )
        else:
            prefix = "C:\\" + rand(rng.randint(0, 4))
        expected = sum(r.lower().startswith(prefix.lower()) for r in rows)
        assert store.summarize(path_prefixes=[prefix])["count"] == expected, ascii(prefix)

        stripped = prefix.rstrip("\\")
        path = stripped if stripped and not stripped.endswith(":") else prefix
        folder = path if path.endswith("\\") else path + "\\"
        expected_under = sum(
            r.lower() == path.lower() or r.lower().startswith(folder.lower())
            or r == path or r.startswith(folder)
            for r in rows
        )
        assert store.measure_path(prefix)[0] == expected_under, ascii(prefix)


def test_close_wait_returns_quickly_without_readers(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.count()
    t0 = time.perf_counter()
    s.close(delete=True)
    assert time.perf_counter() - t0 < 1
    assert list(tmp_path.iterdir()) == []
