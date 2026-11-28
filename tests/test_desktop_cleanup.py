import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402

from desktop import scan_controller  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


def _spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_clean_temp_only_touches_known_temp_roots(qapp, tmp_path, monkeypatch):
    temp = tmp_path / "Temp"
    (temp / "sub").mkdir(parents=True)
    (temp / "a.tmp").write_bytes(b"x" * 100)
    (temp / "sub" / "b.log").write_bytes(b"y" * 50)
    outside = tmp_path / "Documentos"
    outside.mkdir()
    (outside / "tesis.docx").write_bytes(b"z")

    monkeypatch.setattr(scan_controller, "get_temp_roots", lambda: [("Temp", str(temp))])
    monkeypatch.setattr(scan_controller, "list_drives", lambda: [])
    monkeypatch.setattr(scan_controller, "running_browsers", lambda: set())
    ctl = scan_controller.ScanController()
    toasts = []
    ctl.toast.connect(lambda msg, kind: toasts.append((kind, msg)))

    ctl.cleanTemp([str(outside)])          # no es una carpeta temporal conocida
    ctl.cleanTemp([str(temp)])
    for _ in range(100):
        if toasts:
            break
        _spin(50)

    assert list(temp.iterdir()) == []                      # vaciada
    assert temp.exists()                                    # la carpeta raíz se conserva
    assert (outside / "tesis.docx").exists()               # lo de fuera, intacto
    assert toasts and toasts[0][0] == "ok"
    ctl.shutdown()


def test_delete_paths_removes_permanently_and_updates_index(qapp, tmp_path, monkeypatch):
    import os
    import stat
    from uuid import uuid4

    from core.scan_store import ScanStore

    data = tmp_path / "data"
    data.mkdir()
    keep = data / "keep.txt"
    keep.write_bytes(b"k" * 10)
    gone = data / "grande.iso"
    gone.write_bytes(b"x" * 300)
    os.chmod(gone, stat.S_IREAD)                 # solo lectura: también se borra

    monkeypatch.setattr(scan_controller, "list_drives", lambda: [])
    ctl = scan_controller.ScanController()
    store = ScanStore(uuid4().hex, str(data), base_dir=tmp_path / "idx")
    store.add_files([
        {"path": str(p), "name": p.name, "size": p.stat().st_size, "category": "Otros",
         "extension": p.suffix, "is_cache": False, "parent_dir": str(data), "mtime": 1, "atime": 1}
        for p in (keep, gone)
    ])
    ctl._store = store                            # noqa: SLF001 - índice preparado a mano
    ctl._info["root"] = str(data)                 # noqa: SLF001
    toasts = []
    ctl.toast.connect(lambda msg, kind: toasts.append((kind, msg)))

    ctl.deletePaths([str(gone)])
    for _ in range(100):
        if toasts:
            break
        _spin(50)

    assert not gone.exists()
    assert keep.exists()
    assert store.count() == 1
    assert toasts[0][0] == "ok" and "para siempre" in toasts[0][1]
    assert ctl.info["busy"] == ""
    ctl.shutdown()
