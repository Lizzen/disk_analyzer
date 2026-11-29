"""Discos montados en Linux: el equivalente de las unidades C:, D:... de Windows."""

from __future__ import annotations

import os
import shutil
from typing import NamedTuple

# Sistemas de archivos de discos reales (internos, USB, particiones de Windows)
DISK_FSTYPES = frozenset({
    "ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs", "reiserfs", "zfs", "bcachefs",
    "vfat", "exfat", "ntfs", "ntfs3", "fuseblk", "hfsplus", "apfs",
})
# Particiones del sistema que Windows tampoco muestra como unidad (no tienen letra)
_HIDDEN_MOUNTS = ("/boot", "/efi", "/snap", "/var/snap", "/var/lib/docker", "/var/lib/containers")
_SHORT_LABEL = 16


class Mount(NamedTuple):
    mountpoint: str
    device: str
    fstype: str


def list_mounts() -> list[Mount]:
    """Todos los puntos de montaje del sistema, también los virtuales (/proc, tmpfs...)."""
    try:
        import psutil

        return [Mount(p.mountpoint, p.device, p.fstype) for p in psutil.disk_partitions(all=True)]
    except Exception:
        return []


def _hidden(mountpoint: str) -> bool:
    return any(mountpoint == h or mountpoint.startswith(h + "/") for h in _HIDDEN_MOUNTS)


def _fs_labels() -> dict[str, str]:
    """Dispositivo real (/dev/sda6) -> etiqueta del volumen, sin lanzar procesos."""
    labels = {}
    folder = "/dev/disk/by-label"
    try:
        for name in os.listdir(folder):
            dev = os.path.realpath(os.path.join(folder, name))
            # udev escapa los caracteres especiales: "Mi\x20disco" -> "Mi disco"
            labels[dev] = name.encode("latin-1", "backslashreplace").decode("unicode_escape")
    except (OSError, UnicodeError):
        pass
    return labels


def _label(mount: Mount, total: float, labels: dict[str, str]) -> str:
    if len(mount.mountpoint) <= _SHORT_LABEL:
        return mount.mountpoint                     # "/", "/home", "/data"
    fs_label = labels.get(os.path.realpath(mount.device)) if mount.device.startswith("/dev/") else None
    if fs_label:
        return fs_label
    # Como hace GNOME con los volúmenes sin etiqueta
    return f"Volumen de {total / 1e9:.0f} GB"


def disk_usage(root: str) -> dict | None:
    """Total, usado y libre. El espacio reservado para root (5 % en ext4) cuenta
    como usado: así usado + libre = total, igual que en Windows."""
    try:
        total, _used, free = shutil.disk_usage(root)
    except OSError:
        return None
    return {"total": float(total), "used": float(total - free), "free": float(free)}


def swap_files() -> set[str]:
    """Archivos de intercambio activos (/swap.img, /swapfile): el equivalente
    de pagefile.sys. Se leen de /proc/swaps; las particiones no cuentan."""
    files = set()
    try:
        with open("/proc/swaps", encoding="utf-8") as fh:
            next(fh, None)   # cabecera
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "file":
                    # /proc/swaps escapa los espacios como \040
                    files.add(parts[0].replace("\\040", " "))
    except OSError:
        pass
    return files


def list_drives() -> list[dict]:
    """Discos que el usuario puede analizar: "/" primero y el resto por ruta."""
    seen_devices: set[str] = set()
    candidates = sorted(
        (m for m in list_mounts() if m.fstype in DISK_FSTYPES and not _hidden(m.mountpoint)),
        key=lambda m: (m.mountpoint != "/", len(m.mountpoint), m.mountpoint),
    )
    labels = _fs_labels()
    drives = []
    for mount in candidates:
        # El mismo dispositivo montado dos veces (bind mounts): solo la ruta más corta
        if mount.device.startswith("/dev/") and mount.device in seen_devices and mount.fstype != "btrfs":
            continue
        seen_devices.add(mount.device)
        usage = disk_usage(mount.mountpoint)
        if usage is None or usage["total"] <= 0:
            continue
        drives.append({"root": mount.mountpoint, "label": _label(mount, usage["total"], labels), **usage})
    if not drives:
        usage = disk_usage("/")
        if usage:
            drives.append({"root": "/", "label": "/", **usage})
    return drives


def skipped_mounts(root: str) -> set[str]:
    """Puntos de montaje dentro de `root` en los que el análisis no debe entrar.

    Igual que en Windows analizar C: no entra en D:, analizar "/" no entra en
    otros discos (/media/..., /home si es otra partición), ni en sistemas de
    archivos virtuales (/proc, /sys, /dev, /run, tmpfs) ni en los de snap.
    Los subvolúmenes btrfs del mismo disco sí se recorren.
    """
    mounts = list_mounts()
    root = os.path.normpath(root)

    def contains(parent: str, child: str) -> bool:
        return parent == "/" or child == parent or child.startswith(parent + "/")

    # Montaje al que pertenece la propia raíz (el más largo que la contiene)
    owner = max((m for m in mounts if contains(m.mountpoint, root)),
                key=lambda m: len(m.mountpoint), default=None)
    skip = set()
    for m in mounts:
        mp = os.path.normpath(m.mountpoint)
        if mp == root or not contains(root, mp):
            continue
        same_disk = (owner is not None and m.device == owner.device
                     and m.fstype in DISK_FSTYPES and not _hidden(mp))
        if not same_disk:
            skip.add(mp)
    # Pseudo-sistemas siempre presentes, por si la tabla de montajes no se pudo leer
    if root == "/":
        skip.update({"/proc", "/sys", "/dev", "/run"})
    return skip
