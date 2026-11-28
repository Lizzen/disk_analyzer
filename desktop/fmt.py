"""Formato de cifras, tamaños y fechas en español para la interfaz."""

from __future__ import annotations

import os
import time

_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")


def _es_number(value: float, decimals: int) -> str:
    text = f"{value:,.{decimals}f}"
    # 1,234.5 -> 1.234,5
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def count(n: int | float) -> str:
    """1284551 -> '1.284.551'."""
    return _es_number(int(n), 0)


def size(n: int | float) -> str:
    """Tamaño legible: '16,0 GB', '512 MB', '0 B'."""
    n = float(n or 0)
    unit = 0
    while abs(n) >= 1024 and unit < len(_UNITS) - 1:
        n /= 1024
        unit += 1
    if unit == 0:
        return f"{int(n)} B"
    decimals = 1 if abs(n) < 100 else 0
    return f"{_es_number(n, decimals)} {_UNITS[unit]}"


def size_parts(n: int | float) -> tuple[str, str]:
    """('341', 'GB') para mostrar número y unidad por separado."""
    number, _, unit = size(n).partition(" ")
    return number, unit


def relative(ts: int | float, now: float | None = None) -> str:
    """Fecha relativa: 'ahora', 'hace 5 min', 'ayer', 'hace 3 semanas'..."""
    if not ts:
        return ""
    now = time.time() if now is None else now
    delta = max(0, now - ts)
    minute, hour, day = 60, 3600, 86400
    if delta < minute:
        return "ahora"
    if delta < hour:
        return f"hace {int(delta // minute)} min"
    if delta < day:
        h = int(delta // hour)
        return f"hace {h} h"
    days = int(delta // day)
    if days == 1:
        return "ayer"
    if days < 7:
        return f"hace {days} días"
    if days < 30:
        w = days // 7
        return "hace 1 semana" if w == 1 else f"hace {w} semanas"
    if days < 365:
        m = days // 30
        return "hace 1 mes" if m == 1 else f"hace {m} meses"
    y = days // 365
    return "hace 1 año" if y == 1 else f"hace {y} años"


def short_path(path: str) -> str:
    """Sustituye la carpeta del usuario por '~' para acortar rutas."""
    home = os.path.expanduser("~")
    if home and path.lower().startswith(home.lower()):
        rest = path[len(home):]
        return "~" + (rest if rest else "")
    return path


def duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.0f} s" if seconds >= 10 else f"{_es_number(seconds, 1)} s"
    m, s = divmod(int(seconds), 60)
    return f"{m} min {s} s" if s else f"{m} min"
