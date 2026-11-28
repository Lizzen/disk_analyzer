import os
import sys

import pytest

from core.temp_files import browser_of, clean_dir_contents, measure_dir


def _make(path, size=100):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * size)


def test_clean_skips_files_in_use_and_keeps_going(tmp_path):
    root = tmp_path / "Temp"
    files = [root / "a.tmp", root / "cache" / "b.tmp", root / "cache" / "c.tmp", root / "cache" / "d" / "e.log"]
    for f in files:
        _make(str(f))
    locked = open(root / "cache" / "b.tmp", "rb")   # en uso por "otro programa"
    try:
        result = clean_dir_contents(str(root))
    finally:
        locked.close()

    left = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    if sys.platform == "win32":
        assert left == ["cache/b.tmp"]                 # solo queda el bloqueado
        assert result["failed"] == 1
        assert len(result["deleted"]) == 3
        assert result["freed"] == 300
        assert not (root / "cache" / "d").exists()     # carpeta vacía eliminada
    assert root.exists()                                # la raíz se conserva


def test_clean_removes_read_only_files(tmp_path):
    root = tmp_path / "Temp"
    f = root / "ro.tmp"
    _make(str(f))
    os.chmod(f, 0o444)
    result = clean_dir_contents(str(root))
    assert not f.exists()
    assert result["failed"] == 0


@pytest.mark.skipif(sys.platform != "win32", reason="uniones de directorio de Windows")
def test_clean_never_follows_junctions_out_of_temp(tmp_path):
    import _winapi

    outside = tmp_path / "Documentos"
    _make(str(outside / "tesis.docx"))
    root = tmp_path / "Temp"
    root.mkdir()
    _winapi.CreateJunction(str(outside), str(root / "enlace"))

    clean_dir_contents(str(root))

    assert (outside / "tesis.docx").exists()   # el destino del enlace queda intacto
    assert not (root / "enlace").exists()      # el enlace se quita


def test_measure_dir_counts_everything(tmp_path):
    for i in range(5):
        _make(str(tmp_path / f"n{i % 3}" / "x" / f"{i}.tmp"), size=10)
    assert measure_dir(str(tmp_path)) == (50, 5)


def test_browser_of_labels():
    assert browser_of("Chrome Cache") == "Chrome"
    assert browser_of("Firefox Cache (abc123)") == "Firefox"
    assert browser_of("Windows Temp (%TEMP%)") == ""
