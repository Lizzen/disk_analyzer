# -*- mode: python ; coding: utf-8 -*-
# Ejecutable de la interfaz nativa (PySide6 + QML).
# Genera dist/DiskAnalyzer-Desktop/DiskAnalyzer.exe (carpeta: arranque rápido).

a = Analysis(
    ["run_desktop.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("desktop/qml", "desktop/qml"),
        ("icon.ico", "."),
    ],
    hiddenimports=[
        "PySide6.QtQuick",
        "PySide6.QtQuickControls2",
        "PySide6.QtSvg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # La versión nativa no usa el servidor web ni la interfaz tkinter antigua.
    excludes=["fastapi", "starlette", "uvicorn", "webview", "tkinter", "pytest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DiskAnalyzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=["icon.ico"],
    # Leer todas las carpetas del disco requiere administrador.
    uac_admin=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="DiskAnalyzer-Desktop",
)
