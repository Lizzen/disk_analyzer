"""Recorte del ejecutable de escritorio (lo usan los dos .spec de desktop).

La app solo usa Qt Quick con el estilo Basic, Layouts y Shapes. PyInstaller
mete además otros estilos de Qt Controls, el teclado virtual, diálogos,
traducciones de Qt y paquetes que arrastran dependencias opcionales
(matplotlib, IPython, numpy...). Quitarlos reduce el tamaño y, sobre todo,
el número de archivos: el .exe de un solo archivo los descomprime en cada arranque.
"""

# Paquetes que llegan por importaciones opcionales de otras librerías
EXCLUDE_MODULES = [
    "fastapi", "starlette", "uvicorn", "webview", "tkinter", "pytest",
    "numpy", "matplotlib", "PIL", "IPython", "ipykernel", "jedi", "parso",
    "contourpy", "kiwisolver", "fontTools", "tornado", "zmq",
    "jupyter_client", "jupyter_core",
    "PySide6.QtWidgets",
]

_UNUSED_STYLES = (
    "material", "universal", "imagine", "fusion", "fluentwinui3",
    "windows", "macos", "ios", "designer",
)
_DROP_DIRS = (
    "pyside6/translations/",
    "pyside6/qml/qttest/",
    "pyside6/qml/qtquick/virtualkeyboard/",
    "pyside6/qml/qtquick/dialogs/",
    "pyside6/qml/qtquick/nativestyle/",
    "pyside6/qml/qtquick/particles/",
    "pyside6/qml/qtquick/timeline/",
    "pyside6/qml/qtquick/tooling/",
    "pyside6/qml/qtquick/vectorimage/",
    *(f"pyside6/qml/qtquick/controls/{style}/" for style in _UNUSED_STYLES),
)
_DROP_FILES = (
    "pyside6/opengl32sw.dll",   # OpenGL por software; Qt Quick usa Direct3D 11
)
_DROP_DLL_PREFIXES = (
    *(f"qt6quickcontrols2{style}" for style in _UNUSED_STYLES),
    "qt6quickcontrols2windowsstyle",
    "qt6quickdialogs2", "qt6virtualkeyboard", "qt6quickparticles",
    "qt6quicktimeline", "qt6quickvectorimage", "qt6widgets",
)


def _keep(dest: str) -> bool:
    path = dest.replace("\\", "/").lower()
    # Linux: PySide6/Qt/qml, PySide6/Qt/translations... (en Windows, PySide6/qml)
    path = path.replace("pyside6/qt/", "pyside6/", 1)
    if path.startswith(_DROP_DIRS) or path in _DROP_FILES:
        return False
    name = path.rsplit("/", 1)[-1]
    if name.endswith(".dll"):
        return not name.startswith(_DROP_DLL_PREFIXES)
    # Linux: libQt6QuickControls2Material.so.6 equivale a Qt6QuickControls2Material.dll
    if name.startswith("lib") and (".so." in name or name.endswith(".so")):
        return not name[3:].startswith(_DROP_DLL_PREFIXES)
    return True


def trim(toc):
    """Filtra una lista TOC de PyInstaller (binaries o datas)."""
    return [entry for entry in toc if _keep(entry[0])]
