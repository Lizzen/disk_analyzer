"""Al cambiar de unidad se conserva el análisis anterior y se recupera al volver."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402

from desktop import scan_controller  # noqa: E402

_KEEP_ALIVE = []


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


def _wait_until(pred, timeout_ms=15000):
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(lambda: pred() and loop.quit())
    timer.start()
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return pred()


@pytest.fixture
def ctl(qapp, monkeypatch):
    monkeypatch.setattr(scan_controller, "list_drives", lambda: [])
    monkeypatch.setattr(scan_controller, "_temp_groups", lambda: [])
    c = scan_controller.ScanController()
    _KEEP_ALIVE.append(c)
    yield c
    c.shutdown()


@pytest.fixture
def drives(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, n in ((a, 3), (b, 2)):
        (d / "sub").mkdir(parents=True)
        for i in range(n):
            (d / "sub" / f"f{i}.bin").write_bytes(b"x" * 100)
    return str(a), str(b)


def _done(ctl, root):
    return lambda: ctl.info["root"] == root and ctl.info["hasResult"] and not ctl.info["scanning"] \
        and ctl.scan_result is not None


def test_switching_back_restores_without_rescanning(ctl, drives):
    a, b = drives
    ctl.startScan(a)
    assert _wait_until(_done(ctl, a))
    store_a, folders_a = ctl.store, ctl._folders                         # noqa: SLF001

    assert ctl.openDrive(b) is False                  # nueva: se analiza
    assert _wait_until(_done(ctl, b))
    assert not store_a.closed                          # la de A se guarda

    assert ctl.openDrive(a) is True                    # vuelta a A: sin analizar
    assert ctl.store is store_a and ctl._folders is folders_a           # noqa: SLF001
    assert ctl.info["root"] == a and ctl.info["files"] == 3
    assert ctl.folderInfo(a)["files"] == 3
    assert ctl.openDrive(a) is True                    # la que ya se ve: nada


def test_rescan_discards_saved_analysis(ctl, drives):
    a, b = drives
    ctl.startScan(a)
    assert _wait_until(_done(ctl, a))
    old = ctl.store
    ctl.openDrive(b)
    assert _wait_until(_done(ctl, b))
    ctl.startScan(a)                                   # «Volver a analizar»
    assert _wait_until(lambda: old.closed, 5000)
    assert _wait_until(_done(ctl, a))
    assert ctl.store is not old


def test_rescan_same_drive_closes_previous_index(ctl, drives):
    a, _ = drives
    ctl.startScan(a)
    assert _wait_until(_done(ctl, a))
    old = ctl.store
    ctl.startScan(a)
    assert _wait_until(lambda: old.closed, 5000)
    assert not ctl._saved                             # noqa: SLF001


def test_leaving_unfinished_scan_discards_it(ctl, drives):
    a, b = drives
    ctl.startScan(a)
    unfinished = ctl.store
    ctl._s.info = {**ctl.info, "scanning": True}      # noqa: SLF001 - aún analizando
    ctl.openDrive(b)
    assert _wait_until(lambda: unfinished.closed, 5000)
    assert not ctl._saved                             # noqa: SLF001


def test_late_results_reach_saved_analysis(ctl, drives):
    """Los riesgos llegan después de terminar: si ya se cambió de unidad, van a la guardada."""
    a, b = drives
    ctl.startScan(a)
    assert _wait_until(_done(ctl, a))
    saved = ctl._s                                    # noqa: SLF001
    ctl.openDrive(b)
    changes = []
    ctl.infoChanged.connect(lambda: changes.append(ctl.info["root"]))
    risk = {"type": "x", "severity": "high", "title": "t", "description": "", "path": a,
            "size": 1.0, "action": "", "files": []}
    ctl._apply_snapshot(saved, {"_risks": [risk]})    # noqa: SLF001
    assert saved.risks == [risk] and saved.info["riskHigh"] == 1
    assert ctl.info["root"] == b and ctl.info["riskCount"] == 0
    assert changes == []                               # la que se ve no cambia


def test_temp_cleanup_updates_saved_analyses(ctl, drives, monkeypatch):
    a, b = drives
    temp = __import__("os").path.join(a, "sub")
    monkeypatch.setattr(scan_controller, "get_temp_roots", lambda: [("Temp", temp)])
    ctl.startScan(a)
    assert _wait_until(_done(ctl, a))
    saved = ctl._s                                    # noqa: SLF001
    ctl.openDrive(b)
    assert _wait_until(_done(ctl, b))
    ctl.cleanTemp([temp])
    assert _wait_until(lambda: saved.store.count() == 0 and saved.info["files"] == 0, 5000)
    assert saved.folders.total(a)[1] == 0
    assert ctl.info["root"] == b and ctl.info["files"] == 2


def test_shutdown_closes_saved_analyses(qapp, monkeypatch, drives):
    monkeypatch.setattr(scan_controller, "list_drives", lambda: [])
    monkeypatch.setattr(scan_controller, "_temp_groups", lambda: [])
    c = scan_controller.ScanController()
    _KEEP_ALIVE.append(c)
    a, b = drives
    c.startScan(a)
    assert _wait_until(_done(c, a))
    store_a = c.store
    c.openDrive(b)
    assert _wait_until(_done(c, b))
    store_b = c.store
    c.shutdown()
    assert store_a.closed and store_b.closed
    assert not store_a.path.exists()
