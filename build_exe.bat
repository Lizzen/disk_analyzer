@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Disk Analyzer - build reproducible
echo ============================================================

where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python no encontrado en PATH.
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo ERROR: npm no encontrado en PATH.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Creando entorno virtual...
    python -m venv .venv
    if errorlevel 1 exit /b 1
)

echo [2/5] Instalando dependencias Python fijadas...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 exit /b 1

echo [3/5] Instalando y validando frontend...
pushd frontend
call npm ci
if errorlevel 1 (
    popd
    exit /b 1
)
call npm run lint
if errorlevel 1 (
    popd
    exit /b 1
)
call npm run build
if errorlevel 1 (
    popd
    exit /b 1
)
popd

echo [4/5] Ejecutando tests Python...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 exit /b 1

echo [5/5] Generando ejecutable...
if exist "dist\DiskAnalyzer.exe" del /q "dist\DiskAnalyzer.exe"
if exist "build\disk_analyzer" rmdir /s /q "build\disk_analyzer"
".venv\Scripts\python.exe" -m PyInstaller disk_analyzer.spec --noconfirm --clean
if errorlevel 1 exit /b 1

if not exist "dist\DiskAnalyzer.exe" (
    echo ERROR: no se genero dist\DiskAnalyzer.exe
    exit /b 1
)

for %%A in ("dist\DiskAnalyzer.exe") do set "EXE_SIZE=%%~zA"
echo.
echo BUILD COMPLETADO: %~dp0dist\DiskAnalyzer.exe
echo Bytes: %EXE_SIZE%
exit /b 0
