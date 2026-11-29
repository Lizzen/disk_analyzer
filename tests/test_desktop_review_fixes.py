"""Pruebas de los fallos encontrados en la revisión de código de la interfaz de escritorio."""

import os
import time
from uuid import uuid4

import pytest

from core.models import FolderNode, ScanResult
from core.scanner import group_by_hash
from desktop.analysis import FolderIndex

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402

from core.scan_store import ScanStore  # noqa: E402
from desktop import scan_controller  # noqa: E402
from tests.paths import IS_WINDOWS, P


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


def _wait_until(pred, timeout_ms=5000):
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(lambda: pred() and loop.quit())
    timer.start()
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return pred()


# Los hilos de fondo de un análisis pueden seguir emitiendo señales un momento
# después del test: los controladores se mantienen vivos hasta el final del módulo.
_KEEP_ALIVE = []


@pytest.fixture
def ctl(qapp, monkeypatch):
    monkeypatch.setattr(scan_controller, "list_drives", lambda: [])
    monkeypatch.setattr(scan_controller, "_temp_groups", lambda: [])   # no medir el %TEMP% real
    c = scan_controller.ScanController()
    _KEEP_ALIVE.append(c)
    yield c
    c.shutdown()


# ── 1. verificar duplicados: dos parejas distintas no son "todas iguales" ──

def test_group_by_hash_keeps_separate_sets_apart(tmp_path):
    a1, a2, b1, b2 = (tmp_path / n for n in ("a1", "a2", "b1", "b2"))
    for f, data in ((a1, b"A" * 64), (a2, b"A" * 64), (b1, b"B" * 64), (b2, b"B" * 64)):
        f.write_bytes(data)
    groups = sorted(sorted(os.path.basename(p) for p in g) for g in group_by_hash([str(p) for p in (a1, a2, b1, b2)]))
    assert groups == [["a1", "a2"], ["b1", "b2"]]


def test_verify_duplicate_two_pairs_is_partial_not_same(ctl, tmp_path):
    paths = []
    for name, data in (("x1", b"A"), ("x2", b"A"), ("y1", b"B"), ("y2", b"B")):
        d = tmp_path / name
        d.mkdir()
        f = d / "report.pdf"
        f.write_bytes(data * 64)
        paths.append(str(f))
    ctl._dup_groups = [{"name": "report.pdf", "size": 64.0, "paths": list(paths), "verified": ""}]  # noqa: SLF001
    ctl.verifyDuplicate(0)
    assert _wait_until(lambda: ctl.duplicates[0]["verified"] not in ("", "checking"))
    assert ctl.duplicates[0]["verified"] == "partial"


# ── 2. verificar duplicados: el resultado llega aunque la lista se rehaga ──

def test_verify_duplicate_survives_list_rebuild(ctl, tmp_path, monkeypatch):
    f1, f2 = tmp_path / "a" / "v.bin", tmp_path / "b" / "v.bin"
    for f in (f1, f2):
        f.parent.mkdir()
        f.write_bytes(b"same" * 16)
    paths = [str(f1), str(f2)]

    real = scan_controller.group_by_hash

    def slow(p):
        time.sleep(0.3)
        return real(p)

    monkeypatch.setattr(scan_controller, "group_by_hash", slow)
    ctl._duplicates = {("v.bin", 64): paths}                                     # noqa: SLF001
    ctl._dup_groups = scan_controller.duplicate_groups(ctl._duplicates)          # noqa: SLF001
    ctl.verifyDuplicate(0)
    # un borrado sin relación rehace los grupos mientras se calcula el hash
    ctl._after_removal([(str(tmp_path / "otro.txt"), 10, 1)])                   # noqa: SLF001
    assert ctl.duplicates[0]["verified"] == "checking"
    assert _wait_until(lambda: ctl.duplicates[0]["verified"] == "same")


# ── 3. vaciar miles de temporales no recorre el árbol por cada archivo ──

def test_forget_many_builds_children_once_and_matches_forget():
    def build():
        idx = FolderIndex(P("C:\\"))
        idx.add(P(r"C:\Temp"), P("C:\\"), 5000, 5000)
        for i in range(50):
            idx.add(P(rf"C:\Temp\d{i}"), P(r"C:\Temp"), 100, 100)
        return idx

    items = [(P(rf"C:\Temp\d{i % 50}\f{i}.tmp"), 1, 1) for i in range(5000)]
    one_by_one, batched = build(), build()
    for item in items[:200]:
        one_by_one.forget(*item)
    batched.forget_many(items[:200])
    assert one_by_one.get(P(r"C:\Temp")) == batched.get(P(r"C:\Temp"))

    calls = 0
    original = FolderIndex._build_children

    def counting(self):
        nonlocal calls
        calls += 1
        return original(self)

    idx = build()
    FolderIndex._build_children = counting
    try:
        idx.forget_many(items)
    finally:
        FolderIndex._build_children = original
    assert calls == 1
    assert idx.get(P(r"C:\Temp"))["size"] == 0


def test_after_removal_filters_duplicates_inside_removed_folder(ctl):
    ctl._duplicates = {                                                          # noqa: SLF001
        ("a.iso", 10): [P(r"C:\keep\a.iso"), P(r"C:\gone\sub\a.iso"), P(r"C:\other\a.iso")],
        ("b.iso", 10): [P(r"C:\gone\b.iso"), P(r"C:\keep\b.iso")],
    }
    ctl._after_removal([(r"C:\Gone" if IS_WINDOWS else P(r"C:\gone"), 30, 2)])                                    # noqa: SLF001
    assert ctl._duplicates == {("a.iso", 10): [P(r"C:\keep\a.iso"), P(r"C:\other\a.iso")]}  # noqa: SLF001


# ── 4. la raíz del análisis cuenta sus archivos sueltos ──

def test_root_total_includes_loose_root_files():
    idx = FolderIndex(P("C:\\"))
    idx.add(P(r"C:\Users"), P("C:\\"), 1000, 10)
    idx.add_root_files(20_000, 2)                  # pagefile.sys, hiberfil.sys
    assert idx.total(P("C:\\")) == (21_000.0, 12)
    idx.forget(P(r"C:\pagefile.sys"), 15_000, 1)      # borrar un archivo de la raíz
    assert idx.total(P("C:\\")) == (6_000.0, 11)
    idx.forget(P(r"C:\Users"), 1000, 10)              # borrar una carpeta de la raíz
    assert idx.total(P("C:\\")) == (5_000.0, 1)


def test_consumer_counts_root_files_in_folder_info(ctl, tmp_path):
    (tmp_path / "suelto.bin").write_bytes(b"x" * 500)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "dentro.bin").write_bytes(b"y" * 100)
    ctl.startScan(str(tmp_path))
    assert _wait_until(lambda: ctl.info["hasResult"] and not ctl.info["scanning"], 15000)
    info = ctl.folderInfo(str(tmp_path))
    assert info["size"] == 600
    assert info["files"] == 2


# ── 5. un recálculo de totales viejo no pisa al nuevo ──

def test_stale_refresh_does_not_overwrite_newer_totals(ctl, tmp_path, monkeypatch):
    store = ScanStore(uuid4().hex, str(tmp_path), base_dir=tmp_path / "idx")
    ctl._store = store                                                           # noqa: SLF001
    results = iter([
        {"files": 1, "bytes": 100, "cache_files": 0, "cache_bytes": 0, "categories": {}},   # viejo
        {"files": 0, "bytes": 0, "cache_files": 0, "cache_bytes": 0, "categories": {}},     # nuevo
    ])
    delays = iter([0.4, 0.0])

    def fake_aggregate():
        value, delay = next(results), next(delays)
        time.sleep(delay)
        return value

    monkeypatch.setattr(store, "aggregate", fake_aggregate)
    monkeypatch.setattr(scan_controller, "_compute_insight", lambda s: None)
    ctl._refresh_totals()                                                        # noqa: SLF001
    ctl._refresh_totals()                                                        # noqa: SLF001
    _wait_until(lambda: False, 800)
    assert ctl.info["files"] == 0
    assert ctl.info["bytes"] == 0
    store.close(delete=True)


# ── 7. el indicador de actividad sigue mientras quede un trabajo en curso ──

def test_busy_stays_until_last_job_finishes(ctl):
    ctl.run(lambda: time.sleep(0.4), None, busy="grande")
    ctl.run(lambda: time.sleep(0.1), None, busy="pequeño")
    assert ctl.info["busy"] == "pequeño"
    assert _wait_until(lambda: ctl.info["busy"] == "grande", 300)    # el pequeño acabó, el grande no
    assert _wait_until(lambda: ctl.info["busy"] == "")


def test_busy_clears_when_job_fails(ctl):
    def boom():
        raise scan_controller.StoreClosedError("cerrado")

    ctl.run(boom, None, busy="trabajando")
    assert _wait_until(lambda: ctl.info["busy"] == "")


# ── 8. al salir se borran también los índices de análisis anteriores ──

def test_shutdown_closes_queued_old_stores(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(scan_controller, "list_drives", lambda: [])
    ctl = scan_controller.ScanController()
    _KEEP_ALIVE.append(ctl)
    gate = __import__("threading").Event()
    for _ in range(3):                      # ocupa los 3 hilos: el cierre queda en cola
        ctl._io.submit(gate.wait, 2)        # noqa: SLF001
    old = ScanStore(uuid4().hex, str(tmp_path), base_dir=tmp_path / "idx")
    db = old.path if hasattr(old, "path") else None
    ctl._store = old                        # noqa: SLF001
    ctl._stop_current()                     # noqa: SLF001
    ctl.shutdown()
    gate.set()
    assert old.closed
    if db is not None:
        assert not os.path.exists(db)


# ── 6. la misma carpeta temporal no aparece dos veces ──

@pytest.mark.skipif(not IS_WINDOWS, reason="%TEMP% y mayúsculas: caso de Windows (Linux en test_linux_platform)")
def test_temp_roots_dedup_same_folder_written_differently(tmp_path, monkeypatch):
    from core import temp_files

    local = tmp_path / "Local"
    (local / "Temp").mkdir(parents=True)
    monkeypatch.setenv("TEMP", str(local / "Temp").upper())
    monkeypatch.setenv("TMP", str(local / "Temp"))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    roots = [p for _, p in temp_files.get_temp_roots()]
    assert len(roots) == 1


# ── 9. el chat recibe los recuentos reales, no la muestra ──

def test_context_uses_real_counts_and_categories():
    from chatbot.context_builder import build_context

    scan = ScanResult(
        root_path=P("C:\\"), total_bytes=1000,
        folders={P(r"C:\big"): FolderNode(path=P(r"C:\big"), name="big", size=900, file_count=5)},
        files=[{"path": P(r"C:\big\a.mp4"), "name": "a.mp4", "size": 900, "category": "Videos",
                "extension": ".mp4", "is_cache": False}],
        categories={"Videos": 900, "Documentos": 100},
        file_count=1_200_000, folder_count=80_000,
    )
    text = build_context(scan)
    assert "Archivos encontrados: 1,200,000" in text
    assert "Carpetas encontradas: 80,000" in text
    assert "Documentos" in text           # categoría que no está en la muestra de archivos


def test_scan_result_for_chat_has_real_counts(ctl, tmp_path):
    for i in range(3):
        (tmp_path / f"f{i}.txt").write_bytes(b"z" * 10)
    (tmp_path / "d").mkdir()
    ctl.startScan(str(tmp_path))
    assert _wait_until(lambda: ctl.scan_result is not None, 15000)
    assert ctl.scan_result.file_count == 3
    assert ctl.scan_result.folder_count == 1
    assert ctl.scan_result.categories


# ── 3. verificar duplicados desde QML: por rutas, no por índice ──

def test_verify_duplicate_group_by_paths_records_same_sets(ctl, tmp_path):
    paths = []
    for name, data in (("x1", b"A"), ("x2", b"A"), ("y1", b"B")):
        d = tmp_path / name
        d.mkdir()
        f = d / "foto.jpg"
        f.write_bytes(data * 64)
        paths.append(str(f))
    other = {"name": "otro.bin", "size": 1.0, "paths": ["o1", "o2"], "verified": "", "sameSets": []}
    ctl._dup_groups = [other, {"name": "foto.jpg", "size": 64.0, "paths": list(paths),  # noqa: SLF001
                               "verified": "", "sameSets": []}]
    ctl.verifyDuplicateGroup(list(paths))
    assert _wait_until(lambda: ctl.duplicates[1]["verified"] not in ("", "checking"))
    assert ctl.duplicates[1]["verified"] == "partial"
    assert ctl.duplicates[1]["sameSets"] == [paths[:2]]
    assert ctl.duplicates[0]["verified"] == ""          # el otro grupo no se toca
    ctl.verifyDuplicateGroup(["no", "existe"])          # rutas desconocidas: no hace nada


def test_verify_duplicate_group_error_does_not_stay_checking(ctl, tmp_path, monkeypatch):
    def boom(_paths):
        raise RuntimeError("disco desconectado")

    monkeypatch.setattr(scan_controller, "group_by_hash", boom)
    paths = [str(tmp_path / "a.bin"), str(tmp_path / "b.bin")]
    ctl._dup_groups = [{"name": "a.bin", "size": 1.0, "paths": list(paths),  # noqa: SLF001
                        "verified": "", "sameSets": []}]
    ctl.verifyDuplicateGroup(paths)
    assert ctl.duplicates[0]["verified"] == "checking"
    assert _wait_until(lambda: ctl.duplicates[0]["verified"] == "")
