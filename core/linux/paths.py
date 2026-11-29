"""Carpetas de la aplicación en Linux, según la especificación XDG Base Directory.

Equivalencias con Windows:
    %APPDATA%\\DiskAnalyzer              -> ~/.config/DiskAnalyzer        (ajustes)
    %LOCALAPPDATA%\\DiskAnalyzer\\scans   -> ~/.cache/DiskAnalyzer/scans   (índices)
    <carpeta del programa>\\logs         -> ~/.local/state/DiskAnalyzer/logs
"""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "DiskAnalyzer"


def _xdg(var: str, default: str, environ=os.environ) -> Path:
    # La especificación pide ignorar valores vacíos o relativos.
    value = environ.get(var, "").strip()
    if value and os.path.isabs(value):
        return Path(value)
    return Path.home() / default


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / APP_DIR_NAME


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache") / APP_DIR_NAME


def scan_dir() -> Path:
    return cache_dir() / "scans"


def log_dir(environ=os.environ) -> Path:
    override = environ.get("DISK_ANALYZER_LOG_DIR", "").strip()
    if override:
        return Path(override)
    return _xdg("XDG_STATE_HOME", os.path.join(".local", "state"), environ) / APP_DIR_NAME / "logs"
