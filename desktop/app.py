"""Punto de entrada de la aplicación de escritorio (PySide6 + QML)."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path


def _base_dir() -> Path:
    # PyInstaller descomprime en sys._MEIPASS
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


_QT_QUICK_DLLS = (
    "Qt6QmlMeta", "Qt6QmlModels", "Qt6QmlWorkerScript", "Qt6Quick", "Qt6QuickLayouts",
    "Qt6QuickShapes", "Qt6QuickEffects", "Qt6QuickTemplates2", "Qt6QuickControls2",
    "Qt6QuickControls2Impl", "Qt6QuickControls2Basic", "Qt6QuickControls2BasicStyleImpl",
)


def _preload_qt_dlls() -> None:
    """Carga por ruta completa las DLL de Qt Quick que usan los plugins QML.

    Con el Python de Microsoft Store, Qt no encuentra las dependencias de los
    plugins QML (p. ej. qtquick2plugin.dll -> Qt6Quick.dll) aunque estén en la
    carpeta de PySide6. Una vez cargadas en el proceso se resuelven por nombre.
    En el ejecutable empaquetado no hace falta: todo está junto al .exe.
    """
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    import ctypes
    import PySide6

    folder = Path(PySide6.__file__).parent
    for name in _QT_QUICK_DLLS:
        dll = folder / f"{name}.dll"
        if dll.exists():
            try:
                ctypes.WinDLL(str(dll))
            except OSError:
                logging.getLogger("dka.desktop").warning("no se pudo precargar %s", dll.name)


def main() -> int:
    base = _base_dir()
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))

    if sys.platform == "win32":
        try:
            import ctypes
            # Agrupa la ventana con su propio icono en la barra de tareas
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DiskAnalyzer.Desktop")
        except Exception:
            pass

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # El logger "dka" (utils/logger.py) ya escribe en logs/; no repetirlo en consola.
    logging.getLogger("dka").propagate = False

    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QFont, QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine

    _preload_qt_dlls()

    from desktop.bridge import Formatter, Settings, ThemeController
    from desktop.file_model import FileListModel
    from desktop.scan_controller import ScanController

    app = QGuiApplication(sys.argv)
    app.setApplicationName("Disk Analyzer")
    app.setOrganizationName("DiskAnalyzer")
    icon = base / "icon.ico"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    font = QFont("Segoe UI Variable Text")
    font.setPixelSize(13)
    app.setFont(font)

    qsettings = QSettings("DiskAnalyzer", "Desktop")
    theme = ThemeController(qsettings)
    scan = ScanController()
    files = FileListModel(scan)
    formatter = Formatter()
    settings = Settings(qsettings)

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("Theme", theme)
    ctx.setContextProperty("Scan", scan)
    ctx.setContextProperty("Files", files)
    ctx.setContextProperty("Fmt", formatter)
    ctx.setContextProperty("Prefs", settings)
    engine.load(str(base / "desktop" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        return 1

    _dev_hooks(engine, scan, theme, app)

    code = app.exec()
    scan.shutdown()
    # El motor QML se destruye antes que los objetos que usa (evita errores al cerrar)
    del engine
    return code


def _dev_hooks(engine, scan, theme, app) -> None:
    """Ganchos de desarrollo por variables de entorno (capturas automáticas).

    DKA_AUTOSCAN=C:\\        analiza esa ruta al arrancar
    DKA_THEME=negro          usa ese tema sin guardarlo
    DKA_PAGE=5               abre esa sección
    DKA_COLLAPSE=rail,side   pliega esos paneles sin guardarlo
    DKA_SCREENSHOT=out.png   guarda una captura y cierra
    DKA_SCREENSHOT_AFTER=done|<ms>  cuándo capturar (por defecto 2500 ms)
    """
    from PySide6.QtCore import QTimer

    env = os.environ
    root = engine.rootObjects()[0]
    if env.get("DKA_THEME"):
        theme._id = env["DKA_THEME"]  # noqa: SLF001 - solo desarrollo, sin persistir
        theme.changed.emit()
    for part in filter(None, env.get("DKA_COLLAPSE", "").split(",")):
        root.setProperty(f"{part}Collapsed", True)  # rail, side (sin guardar)
    if env.get("DKA_PAGE"):
        root.setProperty("page", int(env["DKA_PAGE"]))
    if env.get("DKA_AUTOSCAN"):
        QTimer.singleShot(300, lambda: root.scanDrive(env["DKA_AUTOSCAN"]))

    out = env.get("DKA_SCREENSHOT")
    if not out:
        return

    def shoot():
        # Main.qml renderiza la escena (no la pantalla) y cierra la aplicación
        root.setProperty("shotPath", out)

    after = env.get("DKA_SCREENSHOT_AFTER", "2500")
    if after == "done":
        def check():
            info = scan.info
            if info["hasResult"] and not info["scanning"] and info["tempBytes"] >= 0:
                QTimer.singleShot(800, shoot)
            else:
                QTimer.singleShot(500, check)
        QTimer.singleShot(1500, check)
    else:
        QTimer.singleShot(int(after), shoot)


if __name__ == "__main__":
    sys.exit(main())
