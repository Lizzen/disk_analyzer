# -*- mode: python ; coding: utf-8 -*-
# Versión de Linux de la interfaz nativa (PySide6 + QML).
#   python -m PyInstaller disk_analyzer_linux.spec --noconfirm
# Genera dist/DiskAnalyzer-Linux/ (carpeta con el ejecutable DiskAnalyzer).
# build_linux.sh la empaqueta después como .tar.gz y como AppImage.
#
# Diferencias con disk_analyzer_desktop.spec (Windows): sin icon.ico ni
# uac_admin (en Linux las apps gráficas no se ejecutan como root) y con las
# dependencias propias de Linux: papelera (send2trash) y llavero (Secret Service).

import os
import runpy

from PyInstaller.utils.hooks import collect_submodules

# Quita estilos, módulos y paquetes que la app no usa (ver el archivo)
TRIM = runpy.run_path(os.path.join(SPECPATH, "scripts", "pyinstaller_trim.py"))

a = Analysis(
    ["run_desktop.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("desktop/qml", "desktop/qml"),
        ("assets/icon", "assets/icon"),
        ("packaging/linux", "packaging/linux"),   # lanzador para --install-desktop
    ],
    hiddenimports=[
        "PySide6.QtQuick",
        "PySide6.QtQuickControls2",
        "PySide6.QtSvg",
        # Proveedores del chat (se importan bajo demanda) y almacén de claves
        *collect_submodules("chatbot.providers"),
        *collect_submodules("keyring.backends"),
        # Linux: llavero del escritorio (Secret Service por D-Bus) y papelera
        *collect_submodules("secretstorage"),
        *collect_submodules("jeepney"),
        # (sin las variantes de Windows y macOS de send2trash: no se importan aquí)
        *collect_submodules("send2trash", filter=lambda name: not name.startswith(("send2trash.win", "send2trash.mac"))),
        *collect_submodules("core.linux"),
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Además de lo de Windows: restos del servidor web (uvicorn[standard]) que
    # en Linux sí se instalan y la app de escritorio no usa
    excludes=TRIM["EXCLUDE_MODULES"] + ["uvloop", "httptools", "watchfiles"],
    noarchive=False,
    optimize=0,
)
a.binaries = TRIM["trim"](a.binaries)
a.datas = TRIM["trim"](a.datas)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DiskAnalyzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=True,
    upx=False,
    name="DiskAnalyzer-Linux",
)
