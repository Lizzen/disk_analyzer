"""Papelera, rutas protegidas y «abrir ubicación» en Linux.

Equivalencias con Windows (core/trash.py):
    Papelera de reciclaje (SHFileOperation)  -> papelera del escritorio (freedesktop.org)
    C:\\Windows, C:\\Program Files...          -> /usr, /etc, /boot, /var...
    %USERPROFILE%, AppData                   -> $HOME, ~/.config, ~/.local/share, ~/.cache
    explorer /select,<archivo>               -> gestor de archivos por D-Bus (FileManager1)
"""

from __future__ import annotations

import os
import stat
import subprocess
import threading
from pathlib import Path


# ── papelera ─────────────────────────────────────────────────────────────────

def send_to_trash(path: str) -> tuple[bool, str]:
    """Mueve `path` a la papelera del escritorio (se puede restaurar desde
    Nautilus, Dolphin...). En otro disco usa su propia papelera .Trash-<uid>."""
    try:
        from send2trash import send2trash
    except ImportError:
        return _gio_trash(path)
    try:
        send2trash(path)
        return True, ""
    except PermissionError:
        return False, f"Permiso denegado: {os.path.basename(path)}"
    except Exception as exc:  # noqa: BLE001 - se intenta con gio
        ok, err = _gio_trash(path)
        return (True, "") if ok else (False, f"No se pudo mover a la papelera: {exc}")


def _gio_trash(path: str) -> tuple[bool, str]:
    try:
        r = subprocess.run(["gio", "trash", "--", path], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"No se pudo mover a la papelera: {exc}"
    if r.returncode == 0:
        return True, ""
    return False, (r.stderr.strip() or "No se pudo mover a la papelera")


# ── rutas protegidas ─────────────────────────────────────────────────────────

_SYSTEM_DIRS = (
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib32", "/lib64", "/libx32",
    "/media", "/mnt", "/opt", "/proc", "/root", "/run", "/sbin", "/snap", "/srv", "/sys",
    "/tmp", "/usr", "/usr/bin", "/usr/lib", "/usr/local", "/usr/share", "/var", "/var/lib",
    "/var/log", "/var/tmp", "/lost+found",
)


def protected_paths() -> set[str]:
    """Carpetas que nunca se borran (ni ellas ni sus carpetas padre)."""
    home = os.path.expanduser("~")
    xdg = {var: os.environ.get(var, "") for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")}
    protected = set(_SYSTEM_DIRS)
    protected.update({
        home,
        os.path.join(home, ".config"),
        os.path.join(home, ".local"),
        os.path.join(home, ".local", "share"),
        os.path.join(home, ".local", "share", "Trash"),
        os.path.join(home, ".cache"),
    })
    protected.update(p for p in xdg.values() if p and os.path.isabs(p))
    # Raíz de cada disco montado: borrarla vaciaría el disco entero
    try:
        from core.linux.drives import list_mounts

        protected.update(m.mountpoint for m in list_mounts() if m.mountpoint.startswith("/"))
    except Exception:  # noqa: BLE001
        pass
    return {os.path.normpath(p) for p in protected}


def fix_permissions_and_retry(func, path, _exc_info) -> None:
    """Gestor de errores de borrado (rmtree onexc/onerror y os.remove).

    En Linux borrar un archivo depende de los permisos de su carpeta, no del
    archivo: se da permiso de escritura a la carpeta padre y se reintenta.
    Caso típico: la caché de módulos de Go (~/go/pkg/mod) es de solo lectura.
    """
    parent = os.path.dirname(path) or "."
    try:
        mode = os.stat(parent).st_mode
        os.chmod(parent, mode | stat.S_IWUSR | stat.S_IXUSR)
    except OSError:
        pass
    if func in (os.remove, os.unlink, os.rmdir):
        func(path)
    else:
        raise PermissionError(f"Permiso denegado: {path}")


# ── abrir ubicación ──────────────────────────────────────────────────────────

_FM_CALL = [
    "gdbus", "call", "--session",
    "--dest", "org.freedesktop.FileManager1",
    "--object-path", "/org/freedesktop/FileManager1",
]


def _uri(path: str) -> str:
    return Path(path).as_uri()


def _reveal(path: str) -> None:
    """Abre el gestor de archivos (Nautilus, Dolphin, Nemo...) con el archivo
    seleccionado, como `explorer /select,`. Si no responde, abre la carpeta."""
    if os.path.isdir(path):
        method, target = "org.freedesktop.FileManager1.ShowFolders", path
    elif os.path.exists(path):
        method, target = "org.freedesktop.FileManager1.ShowItems", path
    else:
        parent = os.path.dirname(path)
        if not os.path.isdir(parent):
            return
        method, target = "org.freedesktop.FileManager1.ShowFolders", parent
    try:
        r = subprocess.run(
            [*_FM_CALL, "--method", method, f"['{_uri(target)}']", ""],
            capture_output=True, timeout=5,
        )
        if r.returncode == 0:
            return
    except (OSError, subprocess.TimeoutExpired):
        pass
    folder = target if os.path.isdir(target) else os.path.dirname(target)
    try:
        subprocess.Popen(["xdg-open", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


def reveal_in_file_manager(path: str) -> None:
    # En un hilo aparte: la llamada por D-Bus puede tardar y no debe congelar la ventana
    threading.Thread(target=_reveal, args=(path,), daemon=True, name="dka-reveal").start()
