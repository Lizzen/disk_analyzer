#!/usr/bin/env bash
# Disk Analyzer desde el código fuente en Linux (equivalente de run_admin.bat).
#   ./run.sh                     abre la app (crea el entorno la primera vez)
#   ./run.sh --install-desktop   la añade al menú de aplicaciones
#
# A diferencia de Windows no pide permisos de administrador: en Linux las
# apps gráficas no se ejecutan como root. Se analiza todo lo que tu usuario
# puede leer; lo demás aparece como «sin acceso».
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: Python 3 no encontrado. Instálalo con el gestor de paquetes de tu distribución." >&2
    exit 1
fi

if [ ! -x .venv/bin/python ]; then
    echo "Creando entorno virtual..."
    if ! python3 -m venv .venv; then
        echo "ERROR: falta el módulo venv. En Ubuntu/Debian: sudo apt install python3-venv" >&2
        exit 1
    fi
fi

if ! .venv/bin/python -c "import PySide6, psutil, keyring, send2trash" >/dev/null 2>&1; then
    echo "Instalando dependencias de Python..."
    .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
fi

# Qt necesita libxcb-cursor0 en sesiones X11 (en Wayland no)
if [ "${XDG_SESSION_TYPE:-}" = "x11" ] && ! ldconfig -p 2>/dev/null | grep -q "libxcb-cursor.so.0"; then
    echo "AVISO: falta libxcb-cursor0. En Ubuntu/Debian: sudo apt install libxcb-cursor0" >&2
fi

exec .venv/bin/python run_desktop.py "$@"
