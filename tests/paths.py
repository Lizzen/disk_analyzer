"""Rutas de ejemplo de los tests, escritas en formato Windows.

En Windows P() las devuelve tal cual. En Linux las traduce a una ruta
equivalente: "C:\\" pasa a "/", otra unidad "D:\\" a "/mnt/d" y "\\" a "/".
"""

from __future__ import annotations

import os
import re

IS_WINDOWS = os.name == "nt"
_DRIVE = re.compile(r"^([A-Za-z]):\\?")


def P(path: str) -> str:
    if IS_WINDOWS:
        return path
    match = _DRIVE.match(path)
    if not match:
        return path.replace("\\", "/")
    letter = match.group(1).upper()
    prefix = "/" if letter == "C" else f"/mnt/{letter.lower()}/"
    rest = path[match.end():].replace("\\", "/")
    full = prefix + rest
    return full.rstrip("/") or "/"
