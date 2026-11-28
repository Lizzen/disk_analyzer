@echo off
setlocal
title Disk Analyzer

net session >nul 2>&1
if not %errorLevel% == 0 (
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python no encontrado en PATH.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual...
    python -m venv .venv
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import fastapi, uvicorn, webview" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias Python...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

if not exist "frontend\dist\index.html" (
    where npm >nul 2>&1
    if errorlevel 1 (
        echo ERROR: npm no encontrado.
        pause
        exit /b 1
    )
    pushd frontend
    call npm ci
    if errorlevel 1 (
        popd
        pause
        exit /b 1
    )
    call npm run build
    if errorlevel 1 (
        popd
        pause
        exit /b 1
    )
    popd
)

start "" ".venv\Scripts\pythonw.exe" app_web.py
exit /b 0
