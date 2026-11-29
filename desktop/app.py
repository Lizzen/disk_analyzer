"""Punto de entrada de la aplicación de escritorio (PySide6 + QML)."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path


def _base_dir() -> Path:
    # PyInstaller descomprime en sys._MEIPASS
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


SYSTEM_PREFETCH_MS = 3000   # precarga de la sección Sistema tras arrancar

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

    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtGui import QFont, QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine

    _preload_qt_dlls()

    from desktop.bridge import AppInfo, Formatter, PlatformText, Settings, ThemeController
    from desktop.chat_controller import ChatController
    from desktop.file_model import FileListModel
    from desktop.scan_controller import ScanController
    from desktop.system_controller import SystemController

    app = QGuiApplication(sys.argv)
    app.setApplicationName("Disk Analyzer")
    app.setOrganizationName("DiskAnalyzer")
    if sys.platform == "win32":
        icon = base / "icon.ico"
    else:
        icon = base / "assets" / "icon" / "icon-256.png"
        # Wayland no usa el icono de la ventana: lo toma del lanzador
        # disk-analyzer.desktop con este mismo nombre.
        app.setDesktopFileName("disk-analyzer")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    font = QFont("Segoe UI Variable Text")
    font.setPixelSize(13)
    app.setFont(font)

    qsettings = QSettings("DiskAnalyzer", "Desktop")
    theme = ThemeController(qsettings)
    scan = ScanController()
    files = FileListModel(scan)
    system = SystemController()
    chat = ChatController(scan, qsettings)
    formatter = Formatter()
    settings = Settings(qsettings)

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("Theme", theme)
    ctx.setContextProperty("Scan", scan)
    ctx.setContextProperty("Files", files)
    ctx.setContextProperty("Fmt", formatter)
    ctx.setContextProperty("Prefs", settings)
    ctx.setContextProperty("System", system)
    ctx.setContextProperty("Chat", chat)
    app_info = AppInfo()
    ctx.setContextProperty("AppInfo", app_info)
    plat = PlatformText()
    ctx.setContextProperty("Plat", plat)
    engine.load(str(base / "desktop" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        return 1

    _dev_hooks(engine, scan, theme, app, chat)
    # Equipo y discos se leen con PowerShell (~2 s): se precargan poco después de
    # arrancar para que la sección Sistema se abra ya rellena.
    QTimer.singleShot(SYSTEM_PREFETCH_MS, system.prefetch)

    code = app.exec()
    scan.shutdown()
    system.shutdown()
    chat.shutdown()
    # El motor QML se destruye antes que los objetos que usa (evita errores al cerrar)
    del engine
    return code


def _dev_hooks(engine, scan, theme, app, chat) -> None:
    """Ganchos de desarrollo por variables de entorno (capturas automáticas).

    DKA_AUTOSCAN=C:\\        analiza esa ruta al arrancar
    DKA_THEME=negro          usa ese tema sin guardarlo
    DKA_PAGE=5               abre esa sección
    DKA_COLLAPSE=rail,side   pliega esos paneles sin guardarlo
    DKA_FAKE_CHAT=pregunta   abre el chat y pregunta con un proveedor falso (sin red)
    DKA_FAKE_CHAT_EDIT=1     además pone esa pregunta en modo edición
    DKA_CHECK_PROVIDERS=out  importa los proveedores de IA, escribe el resultado y cierra
                             (comprueba que el ejecutable no ha perdido dependencias)
    DKA_FILE_MENU=<ms>       abre el menú contextual del archivo actual tras <ms>
                             (con DKA_SCREENSHOT guarda también <out>_menu.png)
    DKA_TEST_DUPS=<carpeta>  crea duplicados falsos ahí, pulsa con el ratón «Comprobar
                             contenido» e «IA» y escribe <carpeta>/result.json; cierra
    DKA_SCREENSHOT=out.png   guarda una captura y cierra
    DKA_SCREENSHOT_PAGES=0,1 una captura por sección (out_0.png, out_1.png)
    DKA_SCREENSHOT_AFTER=done|<ms>  cuándo capturar (por defecto 2500 ms)
    """
    from PySide6.QtCore import QTimer

    env = os.environ
    root = engine.rootObjects()[0]
    if env.get("DKA_CHECK_PROVIDERS"):
        import json

        from chatbot.providers.registry import PROVIDER_IDS, create_provider

        report = {}
        for pid in PROVIDER_IDS:
            try:
                create_provider(pid).is_available()
                report[pid] = "ok"
            except Exception as exc:  # noqa: BLE001
                report[pid] = f"{type(exc).__name__}: {exc}"
        platform_mods = ("win32com.shell",) if sys.platform == "win32" else (
            "send2trash", "secretstorage", "keyring.backends.SecretService")
        for mod in ("google.genai", "anthropic", "groq", "keyring", "psutil", *platform_mods):
            try:
                __import__(mod)
                report[mod] = "ok"
            except Exception as exc:  # noqa: BLE001
                report[mod] = f"{type(exc).__name__}: {exc}"
        with open(env["DKA_CHECK_PROVIDERS"], "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
        QTimer.singleShot(0, app.quit)
        return
    if env.get("DKA_THEME"):
        theme._id = env["DKA_THEME"]  # noqa: SLF001 - solo desarrollo, sin persistir
        theme.changed.emit()
    for part in filter(None, env.get("DKA_COLLAPSE", "").split(",")):
        root.setProperty(f"{part}Collapsed", True)  # rail, side (sin guardar)
    for part in filter(None, env.get("DKA_EXPAND", "").split(",")):
        root.setProperty(f"{part}Collapsed", False)
    if env.get("DKA_PAGE"):
        root.setProperty("page", int(env["DKA_PAGE"]))
    if env.get("DKA_FAKE_CHAT"):
        from desktop import chat_controller
        from desktop.fake_provider import FakeProvider

        chat_controller.create_provider = lambda pid: FakeProvider(delay=0.01)
        QTimer.singleShot(600, root.openChat)
        QTimer.singleShot(900, lambda: chat.send(env["DKA_FAKE_CHAT"]))
        if env.get("DKA_FAKE_CHAT_EDIT"):
            # pone en edición la primera pregunta (para revisar el editor en capturas)
            from PySide6.QtCore import QObject
            QTimer.singleShot(2500, lambda: root.findChild(QObject, "chatPanel").setProperty("editIndex", 0))
    if env.get("DKA_TEST_CLEAN"):
        # Prueba de la limpieza de punta a punta con una carpeta temporal falsa
        from PySide6.QtCore import QMetaObject, QObject

        from desktop import scan_controller as sc

        fake = env["DKA_TEST_CLEAN"]
        sc.get_temp_roots = lambda: [("Prueba", fake)]

        def run_clean():
            root.confirmCleanTemp([fake], 1.0)
            confirm = root.findChild(QObject, "confirm")
            QTimer.singleShot(400, lambda: QMetaObject.invokeMethod(confirm, "go"))
        QTimer.singleShot(800, run_clean)
    if env.get("DKA_TEST_DUPS"):
        _test_duplicates(root, scan, chat, app, env["DKA_TEST_DUPS"])
    if env.get("DKA_FILE_MENU"):
        from PySide6.QtCore import QMetaObject, QObject

        files_page = root.findChild(QObject, "filesPage")
        QTimer.singleShot(int(env["DKA_FILE_MENU"]),
                          lambda: QMetaObject.invokeMethod(files_page, "openMenuOnCurrent"))
        if env.get("DKA_SCREENSHOT"):
            # los menús van en la capa Overlay, que la captura normal no incluye
            menu_png = env["DKA_SCREENSHOT"].replace(".png", "_menu.png")
            QTimer.singleShot(int(env["DKA_FILE_MENU"]) + 400,
                              lambda: files_page.setProperty("menuShotPath", menu_png))
    if env.get("DKA_AUTOSCAN"):
        QTimer.singleShot(300, lambda: root.scanDrive(env["DKA_AUTOSCAN"], True))

    out = env.get("DKA_SCREENSHOT")
    if not out:
        return

    # DKA_SCREENSHOT_PAGES=0,1,2 -> una captura por sección (out_<n>.png)
    pages = [int(x) for x in env.get("DKA_SCREENSHOT_PAGES", "").split(",") if x.strip()]
    queue = [(pg, out.replace(".png", f"_{pg}.png")) for pg in pages] or [(None, out)]

    def next_shot():
        if not queue:
            app.quit()
            return
        pg, path = queue.pop(0)
        if pg is not None:
            root.setProperty("page", pg)
        QTimer.singleShot(1500 if pg == 5 else 700, lambda: root.setProperty("shotPath", path))

    root.shotSaved.connect(next_shot)

    def shoot():
        next_shot()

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


def _test_duplicates(root, scan, chat, app, folder: str) -> None:
    """Prueba de punta a punta de la sección Duplicados con clics de ratón reales."""
    import json

    from PySide6.QtCore import QPointF, Qt, QTimer
    from PySide6.QtQuick import QQuickItem  # noqa: F401 - registra el conversor de QQuickItem*
    from PySide6.QtGui import QGuiApplication, QMouseEvent

    from desktop import chat_controller
    from desktop.analysis import duplicate_groups
    from desktop.fake_provider import FakeProvider

    chat_controller.create_provider = lambda pid: FakeProvider(delay=0.01)
    base = Path(folder)
    paths = []
    for sub, data in (("a", b"A"), ("b", b"A"), ("c", b"B")):
        (base / sub).mkdir(parents=True, exist_ok=True)
        f = base / sub / "informe.pdf"
        f.write_bytes(data * 4096)
        paths.append(str(f))
    scan._duplicates = {("informe.pdf", 4096): paths}            # noqa: SLF001
    scan._dup_groups = duplicate_groups(scan._duplicates)       # noqa: SLF001
    scan.resultsChanged.emit()
    root.setProperty("page", 2)
    root.resize(1400, 900)   # sin pantalla real la ventana sale pequeña y los botones quedan fuera
    result: dict = {}

    def items(item):
        # los delegados de un ListView no cuelgan del árbol de QObject: se recorre el visual
        yield item
        for child in item.childItems():
            yield from items(child)

    def click(text: str) -> bool:
        for item in items(root.property("contentItem")):
            if item.property("text") == text and item.isVisible() and item.width() > 0:
                pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
                # eventos a mano: QtTest no va en el ejecutable
                for kind, buttons in ((QMouseEvent.MouseButtonPress, Qt.LeftButton),
                                      (QMouseEvent.MouseButtonRelease, Qt.NoButton)):
                    event = QMouseEvent(kind, pos, pos, Qt.LeftButton, buttons, Qt.NoModifier)
                    QGuiApplication.sendEvent(root, event)
                return True
        return False

    def finish() -> None:
        group = scan.duplicates[0]
        result.update(verified=group["verified"], sameSets=group["sameSets"],
                      chat=[m["text"] for m in chat.messages])
        (base / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        app.quit()

    # Pasos encadenados: cada uno espera a que el anterior haya terminado
    steps = [
        (lambda: True, lambda: result.update(clickedVerify=click("Comprobar contenido"))),
        (lambda: scan.duplicates[0]["verified"] not in ("", "checking"),
         lambda: result.update(clickedAi=click("IA"))),
        (lambda: len(chat.messages) >= 2 and not chat.busy, finish),
    ]
    poll = QTimer(app)
    deadline = QTimer(app)

    def tick() -> None:
        if steps and steps[0][0]():
            steps.pop(0)[1]()
        if not steps:
            poll.stop()

    poll.timeout.connect(tick)
    deadline.setSingleShot(True)
    deadline.timeout.connect(lambda: steps and (poll.stop(), finish()))
    QTimer.singleShot(900, lambda: poll.start(50))
    deadline.start(15000)


if __name__ == "__main__":
    sys.exit(main())
