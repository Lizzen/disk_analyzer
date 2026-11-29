"""Textos que dependen del sistema: en Windows deben ser los de siempre."""

import os
import re

from desktop.platform_text import LINUX, WINDOWS, fill

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QML = os.path.join(ROOT, "desktop", "qml")


def _docs_bodies() -> list[str]:
    with open(os.path.join(QML, "docs.js"), encoding="utf-8") as fh:
        raw = re.findall(r'body: "((?:[^"\\]|\\.)*)"', fh.read())
    return [s.replace("\\\\", "\\") for s in raw]   # como los interpreta el motor JS


def test_both_systems_define_the_same_texts():
    assert set(WINDOWS) == set(LINUX)
    assert all(LINUX[k] for k in LINUX)


def test_windows_texts_are_the_original_ones():
    assert WINDOWS["fileManager"] == "Explorador"
    assert WINDOWS["trash"] == "Papelera de reciclaje"
    assert WINDOWS["keyStore"] == "Administrador de credenciales de Windows"
    assert WINDOWS["unscanned"] == "Carpetas de Windows, archivos del sistema y otros usuarios"


def test_docs_read_exactly_as_before_on_windows():
    bodies = {fill(b, WINDOWS) for b in _docs_bodies()}
    for original in (
        "Pulsa una unidad en la barra superior (C:, D:…) o «Analizar».",
        "abrirla en el Explorador o mandarla a la papelera.",
        "Temporales de Windows y cachés de navegadores",
        "Las claves, en el Administrador de credenciales de Windows. Los modelos y el resto de "
        "ajustes del asistente, en %APPDATA%\\DiskAnalyzer\\settings.json (compartido con la versión web).",
    ):
        assert any(original in b for b in bodies), original


def test_every_placeholder_exists():
    used = set()
    for name in os.listdir(QML):
        if name.endswith((".qml", ".js")):
            with open(os.path.join(QML, name), encoding="utf-8") as fh:
                text = fh.read()
            used |= set(re.findall(r"Plat\.t\.(\w+)", text))
            if name == "docs.js":
                used |= set(re.findall(r"\{(\w+)\}", text))
    assert used and used <= set(WINDOWS)
    for body in _docs_bodies():
        assert "{" not in fill(body, LINUX)


# ── prompt del asistente ─────────────────────────────────────────────────────

def test_linux_prompt_replaces_every_windows_fragment():
    from chatbot.context_builder import _LINUX_REPLACEMENTS, WINDOWS_SYSTEM_PROMPT, linux_prompt

    for old, _new in _LINUX_REPLACEMENTS:
        assert old in WINDOWS_SYSTEM_PROMPT, old[:60]   # si alguien cambia el texto, avisa
    prompt = linux_prompt(WINDOWS_SYSTEM_PROMPT, distro="Fedora Linux 41")
    assert "para Linux (Fedora Linux 41)" in prompt
    assert "[SCAN:/ruta/carpeta]" in prompt and "/home/nombre/Descargas" in prompt
    for windows_only in ("C:\\", "AppData", "Explorador", "PowerShell", "hiberfil"):
        assert windows_only not in prompt, windows_only


def test_windows_prompt_is_unchanged():
    import sys

    from chatbot.context_builder import SYSTEM_PROMPT, WINDOWS_SYSTEM_PROMPT

    assert WINDOWS_SYSTEM_PROMPT.startswith(
        "Eres un asistente experto en análisis de disco y gestión de archivos para Windows.")
    assert "[SCAN:C:\\ruta\\carpeta]" in WINDOWS_SYSTEM_PROMPT
    if sys.platform == "win32":
        assert SYSTEM_PROMPT is WINDOWS_SYSTEM_PROMPT
