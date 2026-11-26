"""Tests del índice SQLite (ScanStore): filtros por carpeta, borrado, timeline,
resúmenes acotados y limpieza de índices huérfanos."""

import os
import time
from uuid import uuid4

import pytest

from core import scan_store as scan_store_mod
from core.scan_store import TIMELINE_LABELS, ScanStore, cleanup_stale_scans

ROOT = os.path.abspath(os.sep)            # "C:\\" en Windows, "/" en POSIX
DATA = os.path.join(ROOT, "data")


def _p(*parts):
    return os.path.join(DATA, *parts)


def _entry(path, size=10, mtime=0, ext=None, **extra):
    name = os.path.basename(path)
    if ext is None:
        dot = name.rfind(".")
        ext = name[dot:].lower() if dot > 0 else ""
    entry = {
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
    entry.update(extra)
    return entry


@pytest.fixture
def store(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    yield s
    s.close(delete=True)


@pytest.fixture(params=[True, False], ids=["case-insensitive", "case-sensitive"])
def path_mode(request, monkeypatch):
    """Ejecuta el test con las dos estrategias de comparación de rutas."""
    monkeypatch.setattr(scan_store_mod, "_CASE_INSENSITIVE_PATHS", request.param)
    return request.param


# ── #1 filtro parent ──────────────────────────────────────────────────────────

def test_parent_filter_includes_nested_subfolders(store, path_mode):
    store.add_files([
        _entry(_p("a.bin")),
        _entry(_p("sub", "b.bin")),
        _entry(_p("sub", "deep", "c.bin")),
        _entry(os.path.join(ROOT, "other", "d.bin")),
    ])
    result = store.query(parent=DATA)
    assert result["total"] == 3
    assert {f["name"] for f in result["files"]} == {"a.bin", "b.bin", "c.bin"}

    assert store.query(parent=_p("sub"))["total"] == 2
    # Con separador final el resultado es el mismo.
    assert store.query(parent=_p("sub") + os.sep)["total"] == 2


def test_parent_filter_drive_root(store, path_mode):
    store.add_files([
        _entry(os.path.join(ROOT, "top.bin")),
        _entry(_p("a.bin")),
        _entry(_p("sub", "b.bin")),
    ])
    assert store.query(parent=ROOT)["total"] == 3


def test_parent_filter_does_not_match_sibling_prefix_or_wildcards(store, path_mode):
    store.add_files([
        _entry(_p("sub", "x.bin")),
        _entry(_p("sub2", "y.bin")),       # comparte prefijo textual con "sub"
        _entry(_p("s_b", "z.bin")),        # "_" es comodín en LIKE
        _entry(_p("sab", "w.bin")),
        _entry(_p("100%", "v.bin")),       # "%" es comodín en LIKE
        _entry(_p("100x", "u.bin")),
    ])
    assert [f["name"] for f in store.query(parent=_p("sub"))["files"]] == ["x.bin"]
    assert [f["name"] for f in store.query(parent=_p("s_b"))["files"]] == ["z.bin"]
    assert [f["name"] for f in store.query(parent=_p("100%"))["files"]] == ["v.bin"]


def test_text_query_with_backslash_and_wildcards(store):
    store.add_files([
        _entry(_p("sub", "report_1.txt")),
        _entry(_p("sub", "reportX1.txt")),
    ])
    names = [f["name"] for f in store.query(query="report_1")["files"]]
    assert names == ["report_1.txt"]
    assert store.query(query=os.sep + "sub" + os.sep)["total"] == 2


# ── #2 remove_path ────────────────────────────────────────────────────────────

def test_remove_path_file_and_folder(store, path_mode):
    store.add_files([
        _entry(_p("a.bin"), size=1),
        _entry(_p("sub", "b.bin"), size=2),
        _entry(_p("sub", "deep", "c.bin"), size=4),
        _entry(_p("sub2", "d.bin"), size=8),
        _entry(_p("s_b", "e.bin"), size=16),
    ])
    assert store.measure_path(_p("sub")) == (2, 6)

    assert store.remove_path(_p("a.bin")) == 1
    assert store.remove_path(_p("a.bin")) == 0
    assert store.remove_path(_p("sub")) == 2
    remaining = {f["name"] for f in store.query()["files"]}
    assert remaining == {"d.bin", "e.bin"}
    # "_" no actúa como comodín: "sab" no existe y no borra "s_b".
    assert store.remove_path(_p("sab")) == 0
    assert store.count() == 2
    assert store.remove_path("") == 0


# ── #8 timeline ──────────────────────────────────────────────────────────────

NOW = 1_800_000_000


def test_timeline_buckets_labels_order_and_top_files(store):
    entries = [
        _entry(_p("week.bin"), size=1, mtime=NOW - 1 * 86400),
        _entry(_p("month.bin"), size=2, mtime=NOW - 10 * 86400),
        _entry(_p("year.bin"), size=4, mtime=NOW - 100 * 86400),
        _entry(_p("old.bin"), size=8, mtime=NOW - 2 * 365 * 86400),
        _entry(_p("nodate.bin"), size=32, mtime=0),
    ]
    # 7 archivos de > 3 años para comprobar el límite de 5 por grupo.
    entries += [
        _entry(_p("ancient", f"f{i}.bin"), size=100 + i, mtime=NOW - 5 * 365 * 86400)
        for i in range(7)
    ]
    store.add_files(entries)

    result = store.timeline(now=NOW)
    assert result["scan_id"] == store.scan_id
    assert result["total_count"] == 12
    assert result["total_bytes"] == sum(e["size"] for e in entries)
    assert [b["label"] for b in result["buckets"]] == list(TIMELINE_LABELS)
    assert TIMELINE_LABELS[3] == "1\u20133 años"

    by_label = {b["label"]: b for b in result["buckets"]}
    assert by_label["Última semana"]["count"] == 1
    assert by_label["Sin fecha"]["bytes"] == 32
    ancient = by_label["Más de 3 años"]
    assert ancient["count"] == 7
    assert ancient["bytes"] == sum(100 + i for i in range(7))
    assert [f["name"] for f in ancient["files"]] == [f"f{i}.bin" for i in range(6, 1, -1)]
    row = ancient["files"][0]
    assert set(row) == {
        "path", "name", "size", "category", "extension",
        "is_cache", "parent_dir", "mtime", "atime",
    }
    assert row["is_cache"] is False


def test_timeline_boundaries_and_filters(store, path_mode):
    store.add_files([
        _entry(_p("exactly7d.bin"), size=1, mtime=NOW - 7 * 86400),
        _entry(_p("sub", "fresh.bin"), size=5, mtime=NOW - 60),
    ])
    result = store.timeline(now=NOW)
    labels = [b["label"] for b in result["buckets"]]
    assert labels == ["Última semana", "Último mes"]   # 7 días exactos → Último mes

    filtered = store.timeline(now=NOW, parent=_p("sub"))
    assert filtered["total_count"] == 1
    assert [b["label"] for b in filtered["buckets"]] == ["Última semana"]

    empty = store.timeline(now=NOW, min_size=1000)
    assert empty == {"scan_id": store.scan_id, "total_count": 0, "total_bytes": 0, "buckets": []}


# ── #4 summarize ─────────────────────────────────────────────────────────────

def test_summarize_bounded_and_filtered(store):
    temp = os.path.join(ROOT, "Temp")
    store.add_files([
        _entry(os.path.join(temp, "setup.EXE"), size=50, ext=".EXE"),
        _entry(os.path.join(temp, "x", "run.bat"), size=30),
        _entry(os.path.join(temp, "doc.txt"), size=999),
        _entry(_p("app.exe"), size=70),
    ] + [_entry(os.path.join(temp, f"i{i}.msi"), size=i) for i in range(1, 21)])

    s = store.summarize(extensions={".exe", ".bat", ".msi"},
                        path_prefixes=[temp.lower()], top=3)
    assert s["count"] == 22
    assert s["bytes"] == 50 + 30 + sum(range(1, 21))
    assert [f["name"] for f in s["top"]] == ["setup.EXE", "run.bat", "i20.msi"]

    assert store.summarize(extensions=[".exe"], path_prefixes=[])["count"] == 0
    assert store.summarize(extensions=[])["count"] == 0


# ── close / cleanup (#5) ─────────────────────────────────────────────────────

def test_close_is_idempotent_and_deletes_files(tmp_path):
    s = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    s.add_files([_entry(_p("a.bin"))])
    s.close()
    s.close(delete=True)
    assert s.closed
    assert list(tmp_path.iterdir()) == []


def test_cleanup_stale_scans(tmp_path):
    old = time.time() - 3600
    stale_id = uuid4().hex
    names = {
        "stale": [f"{stale_id}.sqlite3", f"{stale_id}.sqlite3-wal", f"{stale_id}.sqlite3-shm"],
        "recent": [f"{uuid4().hex}.sqlite3"],
        "foreign": ["notes.sqlite3", "abc.txt", f"{uuid4().hex}.sqlite3.bak"],
    }
    for group, files in names.items():
        for name in files:
            f = tmp_path / name
            f.write_bytes(b"x")
            if group != "recent":
                os.utime(f, (old, old))

    current = ScanStore(uuid4().hex, DATA, base_dir=tmp_path)
    try:
        current.add_files([_entry(_p("a.bin"))])
        for suffix in ("", "-wal", "-shm"):
            f = tmp_path / f"{current.path.name}{suffix}"
            if f.exists():
                os.utime(f, (old, old))

        removed = cleanup_stale_scans(tmp_path, keep=[current.path])
        assert removed == 3
        left = {p.name for p in tmp_path.iterdir()}
        assert not any(n.startswith(stale_id) for n in left)
        assert set(names["recent"]) <= left
        assert set(names["foreign"]) <= left
        assert current.path.name in left
        assert current.count() == 1
    finally:
        current.close(delete=True)

    assert cleanup_stale_scans(tmp_path / "missing") == 0
