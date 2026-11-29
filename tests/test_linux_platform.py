"""Equivalencias de Linux (core/linux/): papelera, rutas protegidas, borrado,
unidades y reglas del escáner. En Windows se saltan."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import textwrap
import threading

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="solo Linux")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── papelera ─────────────────────────────────────────────────────────────────

def test_send_to_trash_uses_freedesktop_trash(tmp_path):
    # send2trash lee XDG_DATA_HOME al importarse: se prueba en otro proceso
    data_home = tmp_path / "share"
    victim = tmp_path / "borrame.txt"
    victim.write_text("x")
    script = textwrap.dedent(f"""
        import sys; sys.path.insert(0, {ROOT!r})
        from core.trash import send_to_recycle_bin
        print(send_to_recycle_bin({str(victim)!r}))
    """)
    env = {**os.environ, "XDG_DATA_HOME": str(data_home)}
    out = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "(True, '')", out.stderr
    assert not victim.exists()
    assert (data_home / "Trash" / "files" / "borrame.txt").exists()
    info = (data_home / "Trash" / "info" / "borrame.txt.trashinfo").read_text()
    assert f"Path={victim}" in info or "Path=" in info


def test_send_to_trash_missing_file(tmp_path):
    from core.trash import send_to_recycle_bin

    ok, err = send_to_recycle_bin(str(tmp_path / "no-existe"))
    assert not ok and "no encontrada" in err


# ── rutas protegidas ─────────────────────────────────────────────────────────

def test_protected_paths_cover_system_home_and_ancestors():
    from core.trash import _is_protected

    home = os.path.expanduser("~")
    for path in ("/", "/usr", "/etc", "/boot", "/var/lib", home,
                 os.path.join(home, ".config"), os.path.join(home, ".local", "share")):
        assert _is_protected(path), path
    # padre de una ruta protegida
    assert _is_protected(os.path.dirname(home))
    # lo de dentro del usuario sí se puede borrar
    assert not _is_protected(os.path.join(home, "Descargas", "video.mp4"))
    assert not _is_protected(os.path.join(home, ".cache", "pip"))


def test_delete_permanently_refuses_protected():
    from core.trash import delete_permanently

    ok, err = delete_permanently("/usr")
    assert not ok and "protegida" in err


def test_delete_permanently_handles_read_only_folders(tmp_path):
    """Como la caché de módulos de Go: carpetas 0555 con archivos 0444."""
    from core.trash import delete_permanently

    tree = tmp_path / "mod"
    (tree / "pkg").mkdir(parents=True)
    f = tree / "pkg" / "a.go"
    f.write_text("package a")
    f.chmod(0o444)
    (tree / "pkg").chmod(0o555)
    tree.chmod(0o555)
    try:
        ok, err = delete_permanently(str(tree))
        assert ok, err
        assert not tree.exists()
    finally:
        if tree.exists():
            for p in (tree, tree / "pkg"):
                p.chmod(0o755)


def test_delete_permanently_file_in_read_only_folder(tmp_path):
    from core.trash import delete_permanently

    folder = tmp_path / "ro"
    folder.mkdir()
    f = folder / "x.bin"
    f.write_bytes(b"1")
    folder.chmod(0o555)
    try:
        ok, err = delete_permanently(str(f))
        assert ok, err
        assert not f.exists()
    finally:
        folder.chmod(0o755)


# ── abrir ubicación ──────────────────────────────────────────────────────────

def test_reveal_uses_file_manager_dbus_then_xdg_open(tmp_path, monkeypatch):
    from core.linux import trash as lt

    target = tmp_path / "a b's.txt"
    target.write_text("x")
    calls = []

    class Result:
        returncode = 1

    monkeypatch.setattr(lt.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or Result())
    monkeypatch.setattr(lt.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    lt._reveal(str(target))
    dbus, fallback = calls
    assert "org.freedesktop.FileManager1.ShowItems" in dbus
    # URI escapada: ni espacios ni comillas rompen la llamada
    assert "file://" in dbus[-2] and "%20" in dbus[-2] and "%27" in dbus[-2]
    assert fallback == ["xdg-open", str(tmp_path)]


# ── unidades ─────────────────────────────────────────────────────────────────

def test_list_drives_root_first_and_usage_adds_up():
    from desktop.drives import list_drives

    drives = list_drives()
    assert drives and drives[0]["root"] == "/"
    for d in drives:
        assert abs(d["used"] + d["free"] - d["total"]) < 1
        assert not d["root"].startswith(("/snap", "/boot"))


def test_skipped_mounts_exclude_virtual_filesystems():
    from core.linux.drives import skipped_mounts

    skip = skipped_mounts("/")
    assert {"/proc", "/sys", "/dev", "/run"} <= skip
    assert "/" not in skip


def test_label_for_long_mount_without_fs_label():
    from core.linux.drives import Mount, _label

    m = Mount("/media/ana/94881bfb-5b87-472e-9a10-90f180130ff2", "/dev/sdz9", "ext4")
    assert _label(m, 167e9, {}) == "Volumen de 167 GB"
    assert _label(Mount("/home", "/dev/sda2", "ext4"), 1e12, {}) == "/home"


# ── escáner ──────────────────────────────────────────────────────────────────

def _scan(root) -> tuple[list[dict], dict]:
    from core.scanner import DiskScanner

    q: queue.Queue = queue.Queue()
    DiskScanner(q, threading.Event()).scan(str(root))
    files, done = [], {}
    while not q.empty():
        msg = q.get()
        if msg["type"] == "file_batch":
            files.extend(msg["entries"])
        elif msg["type"] == "done":
            done = msg
    return files, done


def test_scanner_counts_hardlinks_once_and_skips_symlinks_and_fifos(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    big = tmp_path / "a" / "datos.bin"
    big.write_bytes(b"x" * 1000)
    os.link(big, tmp_path / "b" / "copia-dura.bin")
    os.symlink(big, tmp_path / "b" / "enlace.bin")
    os.mkfifo(tmp_path / "b" / "tuberia")
    files, done = _scan(tmp_path)
    names = sorted(f["name"] for f in files)
    assert len([n for n in names if n in ("datos.bin", "copia-dura.bin")]) == 1
    assert "enlace.bin" not in names and "tuberia" not in names
    assert done["total_bytes"] == 1000


def test_scanner_ignores_trash_and_lost_found(tmp_path):
    for name in (".Trash-1000", "lost+found", "normal"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "f.txt").write_text("hola")
    files, _ = _scan(tmp_path)
    assert {os.path.basename(f["parent_dir"]) for f in files} == {"normal"}


def test_scanner_skips_paths_from_mount_table(tmp_path, monkeypatch):
    from core import scanner

    (tmp_path / "otro_disco").mkdir()
    (tmp_path / "otro_disco" / "f.txt").write_text("x")
    (tmp_path / "local").mkdir()
    (tmp_path / "local" / "g.txt").write_text("y")
    monkeypatch.setattr(scanner, "_linux_skip_paths", lambda root: {str(tmp_path / "otro_disco")})
    files, done = _scan(tmp_path)
    assert [f["name"] for f in files] == ["g.txt"]
    assert done["excluded_count"] == 1


# ── limpieza de temporales ───────────────────────────────────────────────────

def _make_temp_tree(base):
    import socket

    (base / "viejo.log").write_text("v" * 10)
    (base / ".X0-lock").write_text("1")
    (base / "carpeta").mkdir()
    (base / "carpeta" / "dentro.tmp").write_text("d" * 5)
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(str(base / "app.sock"))
    return sock


def test_shared_temp_keeps_recent_files_sockets_and_dotfiles(tmp_path, monkeypatch):
    from core import temp_files
    from core.linux import temp_files as lt

    monkeypatch.setattr(lt, "shared_temp_dirs", lambda: [str(tmp_path)])
    sock = _make_temp_tree(tmp_path)
    try:
        # recién creado: un programa en marcha podría usarlo
        result = temp_files.clean_dir_contents(str(tmp_path))
        assert result["deleted"] == [] and (tmp_path / "viejo.log").exists()
        assert temp_files.measure_dir(str(tmp_path)) == (0, 0)
    finally:
        sock.close()


def test_shared_temp_deletes_old_files_but_not_sockets_or_dotfiles(tmp_path, monkeypatch):
    import time as _time

    from core import temp_files
    from core.linux import temp_files as lt

    monkeypatch.setattr(lt, "shared_temp_dirs", lambda: [str(tmp_path)])
    sock = _make_temp_tree(tmp_path)
    future = _time.time() + 3 * 86400
    # como si hubieran pasado 3 días y un reinicio desde que se crearon
    monkeypatch.setattr(lt, "_boot_time", lambda: future - 3600)
    monkeypatch.setattr(lt.time, "time", lambda: future)
    try:
        assert temp_files.measure_dir(str(tmp_path)) == (15, 2)
        result = temp_files.clean_dir_contents(str(tmp_path))
        assert result["freed"] == 15
        assert not (tmp_path / "viejo.log").exists()
        assert not (tmp_path / "carpeta").exists()
        assert (tmp_path / ".X0-lock").exists()
        assert (tmp_path / "app.sock").exists()
    finally:
        sock.close()


def test_browser_cache_is_emptied_completely(tmp_path):
    from core import temp_files

    (tmp_path / "Cache_Data").mkdir()
    (tmp_path / "Cache_Data" / "f_000001").write_bytes(b"x" * 100)
    (tmp_path / "index").write_bytes(b"y" * 10)
    assert temp_files.measure_dir(str(tmp_path)) == (110, 2)
    result = temp_files.clean_dir_contents(str(tmp_path))
    assert result["freed"] == 110 and list(tmp_path.iterdir()) == []


def test_browser_labels_and_processes():
    from core import temp_files

    assert temp_files.browser_of("Chrome Cache") == "Chrome"
    assert temp_files.browser_of("Chromium Code Cache") == "Chromium"
    assert temp_files.browser_of("Firefox Cache (abc) · snap") == "Firefox"
    assert temp_files.browser_of("Miniaturas") == ""
    assert temp_files.browser_of("Temporales del sistema (/tmp)") == ""


def test_temp_roots_find_snap_firefox_and_chrome_profiles(tmp_path, monkeypatch):
    from core.linux import temp_files as lt

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(lt, "shared_temp_dirs", lambda: [])
    ff = tmp_path / "snap/firefox/common/.cache/mozilla/firefox/abc.default/cache2"
    chrome = tmp_path / ".cache/google-chrome/Profile 1/Cache"
    gpu = tmp_path / ".config/google-chrome/Default/GPUCache"
    thumbs = tmp_path / ".cache/thumbnails"
    for p in (ff, chrome, gpu, thumbs):
        p.mkdir(parents=True)
    labels = dict(lt.get_temp_roots())
    assert labels == {
        "Chrome Cache (Profile 1)": str(chrome),
        "Chrome GPU Cache": str(gpu),
        "Firefox Cache (abc.default) · snap": str(ff),
        "Miniaturas": str(thumbs),
    }


def test_shared_temp_dirs_dedup_symlinked_tmpdir(tmp_path, monkeypatch):
    from core.linux import temp_files as lt

    link = tmp_path / "mi_tmp"
    link.symlink_to("/tmp")
    monkeypatch.setenv("TMPDIR", str(link))
    dirs = lt.shared_temp_dirs()
    assert [os.path.realpath(d) for d in dirs].count(os.path.realpath("/tmp")) == 1


# ── riesgos ──────────────────────────────────────────────────────────────────

def _risk_entry(path, size, ext):
    return {"path": path, "name": os.path.basename(path), "size": size, "category": "Otros",
            "extension": ext, "is_cache": False, "parent_dir": os.path.dirname(path),
            "mtime": 0, "atime": 0}


def test_risks_scripts_in_tmp_and_swapfile_is_not_suspicious(tmp_path, monkeypatch):
    from uuid import uuid4

    from core.linux import drives, temp_files as lt
    from core.models import ScanResult
    from core.risk_detector import detect_risks
    from core.scan_store import ScanStore

    monkeypatch.setattr(lt, "shared_temp_dirs", lambda: ["/tmp", "/var/tmp"])
    monkeypatch.setattr(drives, "swap_files", lambda: {"/swapfile"})
    files = [
        _risk_entry("/tmp/instalar.sh", 10, ".sh"),
        _risk_entry("/var/tmp/app.AppImage", 20, ".appimage"),
        _risk_entry("/tmpx/otro.sh", 99, ".sh"),                   # no es /tmp
        _risk_entry("/home/ana/build.sh", 99, ".sh"),              # fuera de temporales
        _risk_entry("/swapfile", 8 * 1024 ** 3, ""),               # intercambio: normal
        _risk_entry("/home/ana/disco-virtual", 500 * 1024 ** 2, ""),
    ]
    store = ScanStore(uuid4().hex, "/", base_dir=tmp_path)
    try:
        store.add_files(files)
        for alerts in (detect_risks(ScanResult(root_path="/", files=files)),
                       detect_risks(ScanResult(root_path="/"), store=store)):
            by_type = {a["type"]: a for a in alerts}
            assert by_type["executable_in_temp"]["size"] == 30
            assert sorted(by_type["executable_in_temp"]["files"]) == ["/tmp/instalar.sh", "/var/tmp/app.AppImage"]
            assert by_type["large_no_extension"]["files"] == ["/home/ana/disco-virtual"]
            assert ".sh" in by_type["executable_in_temp"]["description"]
    finally:
        store.close(delete=True)


def test_swap_image_is_categorized_as_system_not_installer(tmp_path, monkeypatch):
    from core import scanner
    from core.linux import drives

    swap = tmp_path / "swap.img"
    swap.write_bytes(b"\0" * 10)
    (tmp_path / "ubuntu.img").write_bytes(b"\0" * 10)
    monkeypatch.setattr(drives, "swap_files", lambda: {str(swap)})
    monkeypatch.setattr(scanner, "_linux_skip_paths", lambda root: set())
    files, _ = _scan(tmp_path)
    cats = {f["name"]: f["category"] for f in files}
    assert cats == {"swap.img": "Otros", "ubuntu.img": "Instaladores/ISO"}


# ── sección Sistema ──────────────────────────────────────────────────────────

_LSBLK = {
    "blockdevices": [
        {"name": "loop0", "type": "loop", "size": 4096},
        {"name": "zram0", "type": "disk", "size": 1},
        {"name": "sda", "type": "disk", "model": "KINGSTON SA400S37240G", "serial": "5002",
         "size": 240057409536, "rota": False, "tran": "sata", "rev": "S1Z4", "pttype": "dos",
         "phy-sec": 512, "children": [
             {"name": "sda4", "type": "part", "fstype": "ext4", "mountpoints": ["/"]},
             {"name": "sda5", "type": "part", "fstype": "swap", "mountpoints": [None]},
         ]},
        {"name": "nvme0n1", "type": "disk", "model": "Samsung 980", "size": 1000204886016,
         "rota": False, "tran": "nvme", "pttype": "gpt", "children": []},
    ]
}

_UDISKS_DUMP = """\
/org/freedesktop/UDisks2/block_devices/sda:
  org.freedesktop.UDisks2.Block:
    Device:                     /dev/sda
    Drive:                      '/org/freedesktop/UDisks2/drives/KINGSTON'
/org/freedesktop/UDisks2/drives/KINGSTON:
  org.freedesktop.UDisks2.Drive:
    Model:                      KINGSTON SA400S37240G
  org.freedesktop.UDisks2.Drive.Ata:
    SmartEnabled:               true
    SmartFailing:               false
    SmartNumAttributesFailing:  0
    SmartNumBadSectors:         3
    SmartPowerOnSeconds:        11412000
    SmartSupported:             true
    SmartTemperature:           313.15
/org/freedesktop/UDisks2/block_devices/nvme0n1:
  org.freedesktop.UDisks2.Block:
    Drive:                      '/org/freedesktop/UDisks2/drives/Samsung'
/org/freedesktop/UDisks2/drives/Samsung:
  org.freedesktop.UDisks2.NVMe.Controller:
    SmartCriticalWarning:       []
    SmartPowerOnHours:          812
    SmartTemperature:           318
    SmartUpdated:               1795914769
"""


def test_disk_health_from_lsblk_and_udisks(monkeypatch):
    import json

    from core.linux import system_info as lsi

    def fake_run(cmd, timeout=10):
        if cmd[0] == "lsblk":
            return json.dumps(_LSBLK)
        if cmd[:2] == ["udisksctl", "dump"]:
            return _UDISKS_DUMP
        return ""

    monkeypatch.setattr(lsi, "_run", fake_run)
    monkeypatch.setattr(lsi, "_root_disk", lambda: "sda")
    monkeypatch.setattr(lsi, "_disk_usage_for", lambda disk: None)
    disks = lsi.get_disk_health()["disks"]
    assert [d["device_id"] for d in disks] == ["sda", "nvme0n1"]       # zram y loop fuera
    sda, nvme = disks
    assert (sda["model"], sda["media_type"], sda["bus_type"], sda["is_boot"]) == \
        ("KINGSTON SA400S37240G", "SSD", "SATA", True)
    assert sda["health"] == "Caution"                                  # 3 sectores dañados
    assert (sda["temperature"], sda["power_on_hours"]) == (40, 3170)
    assert (nvme["health"], nvme["temperature"], nvme["power_on_hours"]) == ("Good", 45, 812)
    assert nvme["bus_type"] == "NVMe" and nvme["partition_style"] == "GPT"


def test_ram_slots_from_udev(monkeypatch):
    from core.linux import system_info as lsi

    props = "\n".join([
        "MEMORY_DEVICE_0_SIZE=8589934592", "MEMORY_DEVICE_0_TYPE=DDR4",
        "MEMORY_DEVICE_0_CONFIGURED_SPEED_MTS=3200", "MEMORY_DEVICE_0_MANUFACTURER=Samsung",
        "MEMORY_DEVICE_1_SIZE=0", "MEMORY_DEVICE_1_TYPE=Unknown",              # ranura vacía
        "MEMORY_DEVICE_2_SIZE=4294967296", "MEMORY_DEVICE_2_SPEED_MTS=2666",
        "MEMORY_DEVICE_2_MANUFACTURER=To Be Filled By O.E.M.",
    ])
    monkeypatch.setattr(lsi, "_run", lambda cmd, timeout=10: props)
    assert lsi._ram_slots() == [
        {"manufacturer": "Samsung", "capacity": 8589934592, "speed_mhz": 3200, "type": "DDR4"},
        {"manufacturer": "—", "capacity": 4294967296, "speed_mhz": 2666, "type": "DDR"},
    ]


@pytest.mark.parametrize("line, expected", [
    ('00:01.0 "VGA compatible controller" "Advanced Micro Devices, Inc. [AMD/ATI]" '
     '"Wani [Radeon R5/R6/R7 Graphics]" -rc4 "HP" "Wani"', "AMD Radeon R5/R6/R7 Graphics"),
    ('01:00.0 "VGA compatible controller" "NVIDIA Corporation" "GA106 [GeForce RTX 3060]"',
     "NVIDIA GeForce RTX 3060"),
    ('00:02.0 "VGA compatible controller" "Intel Corporation" "Alder Lake-P GT2 [Iris Xe Graphics]"',
     "Intel Iris Xe Graphics"),
])
def test_gpu_names_from_lspci(monkeypatch, line, expected):
    from core.linux import system_info as lsi

    monkeypatch.setattr(lsi, "_run", lambda cmd, timeout=10: line)
    assert lsi._lspci_name("0000:00:01.0") == expected


def test_system_info_has_same_keys_as_windows():
    """La página Sistema lee las mismas claves en los dos sistemas."""
    from core.linux.system_info import get_system_info

    info = get_system_info()
    assert set(info) == {"ok", "machine", "cpu", "ram", "gpus"}
    assert {"manufacturer", "model", "os", "os_version", "os_build", "bios_version",
            "uptime_sec"} <= set(info["machine"])
    assert {"name", "cores", "threads", "current_mhz", "load_pct", "per_core_pct",
            "temperature"} <= set(info["cpu"])
    assert {"total", "used", "available", "pct", "slots"} <= set(info["ram"])
    for gpu in info["gpus"]:
        assert {"name", "vram_bytes", "resolution", "driver", "utilization_pct",
                "vram_used_bytes", "temperature"} <= set(gpu)


# ── dependencias regenerables ────────────────────────────────────────────────

def test_app_caches_are_not_project_dependencies(monkeypatch):
    from desktop.analysis import FolderIndex

    home = "/home/ana"
    monkeypatch.setenv("HOME", home)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    idx = FolderIndex("/home")
    idx.add(home, "/home", 10_000, 100)
    for path, size in ((f"{home}/.cache", 4000),                                   # caché general (y la de esta app)
                       (f"{home}/snap", 3000), (f"{home}/snap/firefox", 3000),
                       (f"{home}/snap/firefox/common", 3000),
                       (f"{home}/snap/firefox/common/.cache", 3000),               # caché de una app snap
                       (f"{home}/proyecto", 2000),
                       (f"{home}/proyecto/.cache", 500),                           # caché de un proyecto: sí
                       (f"{home}/proyecto/node_modules", 1500)):
        idx.add(path, os.path.dirname(path), size, 1)
    found = [f["path"] for f in idx.regenerable()]
    assert sorted(found) == [f"{home}/proyecto/.cache", f"{home}/proyecto/node_modules"]


# ── lanzador del menú de aplicaciones ────────────────────────────────────────

def test_install_and_uninstall_desktop_entry(tmp_path, monkeypatch):
    from pathlib import Path

    from core.linux import desktop_entry

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("APPIMAGE", "/home/ana/Apps/Disk Analyzer.AppImage")
    icon = Path(ROOT) / "assets" / "icon" / "icon-256.png"
    path = desktop_entry.install(Path(ROOT), icon)
    text = path.read_text(encoding="utf-8")
    assert path == tmp_path / "applications" / "disk-analyzer.desktop"
    assert "Exec='/home/ana/Apps/Disk Analyzer.AppImage'" in text     # ruta con espacios, entrecomillada
    assert "Icon=disk-analyzer" in text and "Name=Disk Analyzer" in text
    assert (tmp_path / "icons/hicolor/256x256/apps/disk-analyzer.png").read_bytes() == icon.read_bytes()
    assert len(desktop_entry.uninstall()) == 2
    assert not path.exists()


def test_desktop_file_id_matches_wayland_app_id():
    """Wayland asocia la ventana al lanzador por este nombre (app.setDesktopFileName)."""
    with open(os.path.join(ROOT, "desktop", "app.py"), encoding="utf-8") as fh:
        assert 'setDesktopFileName("disk-analyzer")' in fh.read()
    assert os.path.isfile(os.path.join(ROOT, "packaging", "linux", "disk-analyzer.desktop"))
