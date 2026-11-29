"""Lanzador en el menú de aplicaciones (equivalente al acceso directo de Windows).

Instala para el usuario actual, sin root:
    ~/.local/share/applications/disk-analyzer.desktop
    ~/.local/share/icons/hicolor/256x256/apps/disk-analyzer.png

El nombre "disk-analyzer" coincide con setDesktopFileName() de desktop/app.py:
así GNOME y KDE en Wayland muestran el icono de la app en el dock.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

APP_ID = "disk-analyzer"


def _data_home() -> Path:
    value = os.environ.get("XDG_DATA_HOME", "")
    return Path(value) if os.path.isabs(value) else Path.home() / ".local" / "share"


def _paths() -> tuple[Path, Path]:
    data = _data_home()
    return (data / "applications" / f"{APP_ID}.desktop",
            data / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png")


def launch_command() -> list[str]:
    """Cómo se vuelve a abrir esta misma copia de la app."""
    appimage = os.environ.get("APPIMAGE")          # lo define el propio AppImage
    if appimage:
        return [appimage]
    if getattr(sys, "frozen", False):
        return [sys.executable]
    root = Path(__file__).resolve().parents[2]
    return [sys.executable, str(root / "run_desktop.py")]


def _template(base: Path) -> str:
    for candidate in (base / "packaging" / "linux" / f"{APP_ID}.desktop",
                      Path(__file__).resolve().parents[2] / "packaging" / "linux" / f"{APP_ID}.desktop"):
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    raise FileNotFoundError(f"{APP_ID}.desktop")


def install(base: Path, icon: Path) -> Path:
    desktop_file, icon_file = _paths()
    exec_line = " ".join(shlex.quote(part) for part in launch_command())
    text = "\n".join(
        f"Exec={exec_line}" if line.startswith("Exec=") else line
        for line in _template(base).splitlines()
    ) + "\n"
    desktop_file.parent.mkdir(parents=True, exist_ok=True)
    icon_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(icon, icon_file)
    desktop_file.write_text(text, encoding="utf-8")
    _refresh(desktop_file.parent)
    return desktop_file


def uninstall() -> list[Path]:
    removed = []
    for path in _paths():
        if path.exists():
            path.unlink()
            removed.append(path)
    _refresh(_paths()[0].parent)
    return removed


def _refresh(folder: Path) -> None:
    # Opcional: que el menú se entere sin cerrar sesión
    try:
        subprocess.run(["update-desktop-database", str(folder)], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
