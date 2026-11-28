# -*- mode: python ; coding: utf-8 -*-
# Ejecutable de un solo archivo para publicar en GitHub Releases.
#   pyinstaller disk_analyzer_desktop_onefile.spec --noconfirm --distpath dist\release
# Genera dist/release/DiskAnalyzer.exe. Al abrirlo se descomprime en %TEMP%\_MEIxxxx,
# así que arranca algo más despacio que la versión en carpeta (disk_analyzer_desktop.spec).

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
        ("icon.ico", "."),
    ],
    hiddenimports=[
        "PySide6.QtQuick",
        "PySide6.QtQuickControls2",
        "PySide6.QtSvg",
        # Proveedores del chat (se importan bajo demanda) y almacén de claves
        *collect_submodules("chatbot.providers"),
        *collect_submodules("keyring.backends"),
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Ni el servidor web, ni tkinter, ni dependencias opcionales pesadas
    excludes=TRIM["EXCLUDE_MODULES"],
    noarchive=False,
    optimize=0,
)
a.binaries = TRIM["trim"](a.binaries)
a.datas = TRIM["trim"](a.datas)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="DiskAnalyzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=["icon.ico"],
    # Leer todas las carpetas del disco requiere administrador.
    uac_admin=True,
)
