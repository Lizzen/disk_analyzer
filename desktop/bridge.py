"""Objetos auxiliares expuestos a QML: tema actual y formato de cifras."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, QSettings, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from . import fmt, platform_text
from .theme import CATEGORIES, DEFAULT_THEME, THEMES, get_theme


class ThemeController(QObject):
    changed = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._id = get_theme(str(settings.value("theme", DEFAULT_THEME)))["id"]

    @Property("QVariantMap", notify=changed)
    def t(self):
        return get_theme(self._id)

    @Property(str, notify=changed)
    def currentId(self):
        return self._id

    @Property("QVariantList", constant=True)
    def themes(self):
        return [
            {
                "id": t["id"], "label": t["label"], "light": t["light"],
                "bg": t["bg"], "rail": t["rail"], "side": t["side"], "text": t["text"],
                "backdrop": t.get("backdrop"),
                "muted": t["muted"], "line": t["line"], "accent": t["accent"],
                "swatch": [t["cats"][c] for c in CATEGORIES[:6]],
            }
            for t in THEMES.values()
        ]

    @Slot(str)
    def setTheme(self, theme_id: str) -> None:
        theme_id = get_theme(theme_id)["id"]
        if theme_id != self._id:
            self._id = theme_id
            self._settings.setValue("theme", theme_id)
            self.changed.emit()


class Formatter(QObject):
    """Formato en español invocable desde QML: Fmt.size(bytes)."""

    @Slot(float, result=str)
    def size(self, n: float) -> str:
        return fmt.size(n)

    @Slot(float, result=str)
    def sizeNumber(self, n: float) -> str:
        return fmt.size_parts(n)[0]

    @Slot(float, result=str)
    def sizeUnit(self, n: float) -> str:
        return fmt.size_parts(n)[1]

    @Slot(float, result=str)
    def count(self, n: float) -> str:
        return fmt.count(n)

    @Slot(float, result=str)
    def duration(self, s: float) -> str:
        return fmt.duration(s)

    @Slot(float, result=str)
    def relative(self, ts: float) -> str:
        return fmt.relative(ts)

    @Slot(str, result=str)
    def shortPath(self, p: str) -> str:
        return fmt.short_path(p)


class Settings(QObject):
    """Preferencias simples persistentes vía QSettings (registro de Windows;
    ~/.config/DiskAnalyzer/Desktop.conf en Linux)."""

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._s = settings

    @Slot(str, result="QVariant")
    def get(self, key: str):
        return self._s.value(key)

    @Slot(str, "QVariant")
    def set(self, key: str, value) -> None:
        self._s.setValue(key, value)


class PlatformText(QObject):
    """Textos que dependen del sistema operativo: Plat.t.fileManager en QML."""

    @Property("QVariantMap", constant=True)
    def t(self):
        return platform_text.TEXTS

    @Slot(str, result=str)
    def fill(self, text: str) -> str:
        """Rellena los marcadores {fileManager}, {keyStore}... de docs.js."""
        return platform_text.fill(text)


class AppInfo(QObject):
    """Versión y carpetas de la aplicación (sección "Acerca de")."""

    @Property(str, constant=True)
    def version(self):
        from desktop import __version__
        return __version__

    @Property(str, constant=True)
    def logDir(self):
        from utils.logger import LOGS_DIR
        return str(LOGS_DIR)

    @Property(str, constant=True)
    def configDir(self):
        from chatbot import config as cfg
        return str(cfg._CONFIG_DIR)  # noqa: SLF001 - misma carpeta que usa la versión web

    @Slot(str)
    def openPath(self, path: str) -> None:
        import os
        os.makedirs(path, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @Slot(str)
    def openUrl(self, url: str) -> None:
        if url.startswith("https://"):
            QDesktopServices.openUrl(QUrl(url))

    @Slot(str)
    def copyText(self, text: str) -> None:
        """Copia texto al portapapeles del sistema."""
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.clipboard().setText(text)
