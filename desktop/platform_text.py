"""Textos de la interfaz que cambian según el sistema operativo.

Los de Windows son exactamente los que la aplicación mostraba antes de la
versión de Linux: en Windows la interfaz no cambia ni una letra.
"""

from __future__ import annotations

import re
import sys

WINDOWS = {
    "osName": "Windows",
    "drives": "C:, D:…",
    "fileManager": "Explorador",
    "trash": "Papelera de reciclaje",
    "tempDocs": "Temporales de Windows",
    "tempNote": "Archivos que Windows y los navegadores vuelven a crear cuando los necesitan. "
                "Se borran de forma permanente; los que estén en uso se dejan.",
    "keyStore": "Administrador de credenciales de Windows",
    "configPath": "%APPDATA%\\DiskAnalyzer\\settings.json",
    "unscanned": "Carpetas de Windows, archivos del sistema y otros usuarios",
}

LINUX = {
    "osName": "Linux",
    "drives": "/, /home…",
    "fileManager": "gestor de archivos",
    "trash": "papelera",
    "tempDocs": "Temporales del sistema",
    "tempNote": "Archivos que el sistema y los navegadores vuelven a crear cuando los necesitan. "
                "Se borran de forma permanente; en /tmp y /var/tmp solo los tuyos de más de un día, "
                "para no tocar los de programas abiertos.",
    "keyStore": "llavero del sistema (GNOME Keyring o KWallet)",
    "configPath": "~/.config/DiskAnalyzer/settings.json",
    "unscanned": "Carpetas del sistema sin permiso de lectura, otros usuarios y espacio reservado",
}

TEXTS = WINDOWS if sys.platform == "win32" else LINUX

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def fill(text: str, texts: dict | None = None) -> str:
    """Sustituye {fileManager}, {keyStore}... por el texto del sistema actual."""
    table = TEXTS if texts is None else texts
    return _PLACEHOLDER.sub(lambda m: table.get(m.group(1), m.group(0)), text)
