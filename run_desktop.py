"""Lanzador de la aplicación de escritorio nativa (PySide6 + QML).

Uso: python run_desktop.py   (o pythonw run_desktop.py para no abrir consola)

Solo Linux:
    --install-desktop     añade Disk Analyzer al menú de aplicaciones (sin root)
    --uninstall-desktop   lo quita
"""

import os
import sys


def _ensure_admin() -> None:
    """Relanza con permisos de administrador para poder leer todas las carpetas.

    En el ejecutable empaquetado lo pide el propio manifiesto (uac_admin).
    DISK_ANALYZER_SKIP_ADMIN=1 lo desactiva (pruebas y capturas automáticas).
    """
    if (
        sys.platform != "win32"
        or getattr(sys, "frozen", False)
        or os.environ.get("DISK_ANALYZER_SKIP_ADMIN") == "1"
    ):
        return
    import ctypes

    if ctypes.windll.shell32.IsUserAnAdmin():
        return
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"
    script = os.path.abspath(__file__)
    params = " ".join(f'"{a}"' for a in [script, *sys.argv[1:]])
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, os.path.dirname(script), 1)
    if ret > 32:
        sys.exit(0)  # el proceso elevado continúa
    # Si el usuario rechaza el aviso de UAC se sigue sin elevar: verá menos carpetas.


def _desktop_entry_command() -> int | None:
    """Linux: --install-desktop / --uninstall-desktop (no abren la ventana)."""
    if not sys.platform.startswith("linux"):
        return None
    if "--install-desktop" not in sys.argv and "--uninstall-desktop" not in sys.argv:
        return None
    from pathlib import Path

    from core.linux import desktop_entry

    base = Path(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))))
    if "--uninstall-desktop" in sys.argv:
        removed = desktop_entry.uninstall()
        print("Lanzador eliminado." if removed else "No había ningún lanzador instalado.")
    else:
        path = desktop_entry.install(base, base / "assets" / "icon" / "icon-256.png")
        print(f"Disk Analyzer añadido al menú de aplicaciones: {path}")
    return 0


if __name__ == "__main__":
    _ensure_admin()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    code = _desktop_entry_command()
    if code is not None:
        sys.exit(code)
    from desktop.app import main

    sys.exit(main())
