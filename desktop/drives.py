"""Unidades de disco locales y su ocupación."""

from __future__ import annotations

import shutil
import sys

_DRIVE_REMOVABLE = 2
_DRIVE_FIXED = 3


def list_drives() -> list[dict]:
    """Unidades fijas y extraíbles con espacio total, usado y libre (bytes)."""
    if sys.platform.startswith("linux"):
        from core.linux.drives import list_drives as linux_drives
        return linux_drives()
    roots: list[str] = []
    if sys.platform == "win32":
        import ctypes

        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        for i, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
            if mask & (1 << i):
                root = f"{letter}:\\"
                if k32.GetDriveTypeW(ctypes.c_wchar_p(root)) in (_DRIVE_FIXED, _DRIVE_REMOVABLE):
                    roots.append(root)
    else:
        roots.append("/")

    drives = []
    for root in roots:
        usage = disk_usage(root)
        if usage is None:
            continue  # lector vacío, unidad sin montar...
        drives.append({"root": root, "label": root.rstrip("\\"), **usage})
    return drives


def disk_usage(root: str) -> dict | None:
    if sys.platform.startswith("linux"):
        from core.linux.drives import disk_usage as linux_usage
        return linux_usage(root)
    try:
        total, used, free = shutil.disk_usage(root)
    except OSError:
        return None
    return {"total": float(total), "used": float(used), "free": float(free)}
