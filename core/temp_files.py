"""Detección y vaciado de carpetas de archivos temporales y cachés de navegador (Windows)."""

import os
import stat
import sys

# En Linux las carpetas y las reglas salen de core/linux/temp_files.py
_IS_LINUX = sys.platform.startswith("linux")


def _same_dir_key(path: str) -> str:
    """Clave para detectar la misma carpeta escrita de dos formas
    (mayúsculas, nombre corto 8.3 como JOHNDO~1, enlaces)."""
    try:
        path = os.path.realpath(path)
    except (OSError, ValueError):
        pass
    return os.path.normcase(os.path.normpath(path))


class _SeenDirs(set):
    """Conjunto de carpetas ya incluidas, comparadas por ruta real."""

    def __contains__(self, path) -> bool:
        return super().__contains__(_same_dir_key(path))

    def add(self, path) -> None:
        super().add(_same_dir_key(path))


def get_temp_roots() -> list[tuple[str, str]]:
    """Devuelve lista de (label, path) para carpetas de archivos temporales.

    Cada carpeta aparece una sola vez aunque %TEMP% y %LOCALAPPDATA%/Temp la
    nombren de forma distinta.
    """
    if _IS_LINUX:
        from core.linux.temp_files import get_temp_roots as linux_roots
        return linux_roots()
    roots = []
    localappdata = os.environ.get("LOCALAPPDATA", "")
    appdata      = os.environ.get("APPDATA", "")

    # %TEMP% / %TMP%
    seen = _SeenDirs()
    for var in ("TEMP", "TMP"):
        p = os.environ.get(var, "")
        if p and os.path.isdir(p) and p not in seen:
            roots.append(("Windows Temp (%TEMP%)", p))
            seen.add(p)

    # AppData\Local\Temp (puede diferir de %TEMP%)
    if localappdata:
        p = os.path.join(localappdata, "Temp")
        if os.path.isdir(p) and p not in seen:
            roots.append(("AppData Local Temp", p))
            seen.add(p)

    # Cachés de navegadores
    browser_paths = []
    if localappdata:
        browser_paths += [
            ("Chrome Cache",     os.path.join(localappdata, "Google", "Chrome", "User Data", "Default", "Cache")),
            ("Chrome GPU Cache", os.path.join(localappdata, "Google", "Chrome", "User Data", "Default", "GPUCache")),
            ("Chrome Code Cache",os.path.join(localappdata, "Google", "Chrome", "User Data", "Default", "Code Cache")),
            ("Edge Cache",       os.path.join(localappdata, "Microsoft", "Edge", "User Data", "Default", "Cache")),
            ("Edge GPU Cache",   os.path.join(localappdata, "Microsoft", "Edge", "User Data", "Default", "GPUCache")),
        ]
    if appdata:
        # Firefox: perfiles en %APPDATA%\Mozilla\Firefox\Profiles\*\cache2
        ff_profiles = os.path.join(appdata, "Mozilla", "Firefox", "Profiles")
        if os.path.isdir(ff_profiles):
            try:
                for entry in os.scandir(ff_profiles):
                    if entry.is_dir(follow_symlinks=False):
                        c = os.path.join(entry.path, "cache2")
                        if os.path.isdir(c):
                            browser_paths.append((f"Firefox Cache ({entry.name[:12]})", c))
            except OSError:
                pass

    for label, p in browser_paths:
        if os.path.isdir(p) and p not in seen:
            roots.append((label, p))
            seen.add(p)

    # Thumbnails de Windows
    if localappdata:
        p = os.path.join(localappdata, "Microsoft", "Windows", "Explorer")
        if os.path.isdir(p) and p not in seen:
            roots.append(("Windows Thumbnails", p))
            seen.add(p)

    return roots


def scan_temp_dir(label: str, path: str, max_files: int = 3000) -> dict:
    """Escanea un directorio temporal de forma superficial (2 niveles)."""
    files = []
    total = 0
    try:
        stack = [(path, 0)]
        while stack and len(files) < max_files:
            dirpath, depth = stack.pop()
            try:
                with os.scandir(dirpath) as it:
                    for e in it:
                        if len(files) >= max_files:
                            break
                        try:
                            if e.is_dir(follow_symlinks=False) and depth < 2:
                                stack.append((e.path, depth + 1))
                            elif e.is_file(follow_symlinks=False):
                                st = e.stat(follow_symlinks=False)
                                files.append({"path": e.path, "name": e.name, "size": st.st_size})
                                total += st.st_size
                        except OSError:
                            pass
            except OSError:
                pass
    except OSError:
        pass
    files.sort(key=lambda f: f["size"], reverse=True)
    return {"label": label, "path": path, "files": files[:500], "total_size": total, "total_files": len(files)}


# ── Vaciado ───────────────────────────────────────────────────────────────────

_REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT: enlaces simbólicos y uniones

# Procesos de navegador que bloquean su caché mientras están abiertos
BROWSER_PROCESSES = {
    "Chrome": "chrome.exe",
    "Edge": "msedge.exe",
    "Firefox": "firefox.exe",
}


def _is_link(entry: os.DirEntry) -> bool:
    """Enlace simbólico o unión de directorio: se borra el enlace, nunca su destino."""
    try:
        if entry.is_symlink():
            return True
        st = entry.stat(follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & _REPARSE_POINT)
    except OSError:
        return True   # ante la duda no se entra


def _remove_file(path: str) -> bool:
    try:
        os.remove(path)
        return True
    except PermissionError:
        # Archivo de solo lectura: se quita el atributo y se reintenta.
        # Si sigue fallando es que otro programa lo tiene abierto.
        try:
            os.chmod(path, stat.S_IWRITE)
            os.remove(path)
            return True
        except OSError:
            return False
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _own_runtime_dirs() -> set[str]:
    """Carpeta donde se ha descomprimido este programa, si es un .exe de un solo
    archivo (%TEMP%\\_MEIxxxx). Vaciarla mientras se usa rompería la app."""
    import sys

    meipass = getattr(sys, "_MEIPASS", None)
    return {_same_dir_key(meipass)} if meipass else set()


def clean_dir_contents(root: str) -> dict:
    """Vacía `root` archivo a archivo; lo que esté en uso se deja y se sigue.

    A diferencia de shutil.rmtree, un archivo bloqueado no detiene el resto.
    La carpeta `root` se conserva, y nunca se entra en la carpeta de la propia
    app en ejecución. Devuelve::

        {"freed": bytes, "deleted": [(ruta, bytes), ...], "failed": n}
    """
    deleted: list[tuple[str, int]] = []
    failed = 0
    keep = _own_runtime_dirs()
    linux_keep = _linux_keep(root)

    def walk(path: str, depth: int = 0) -> None:
        nonlocal failed
        try:
            entries = list(os.scandir(path))
        except OSError:
            failed += 1
            return
        for entry in entries:
            if linux_keep is not None and linux_keep(entry, depth):
                continue   # Linux: en uso por un programa o de otro usuario
            if _is_link(entry):
                try:
                    os.unlink(entry.path)
                except OSError:
                    try:
                        os.rmdir(entry.path)   # unión de directorio
                    except OSError:
                        failed += 1
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                failed += 1
                continue
            if is_dir:
                if keep and _same_dir_key(entry.path) in keep:
                    continue   # la app que se está ejecutando
                walk(entry.path, depth + 1)
                try:
                    os.rmdir(entry.path)
                except OSError:
                    pass   # no ha quedado vacía: tiene archivos en uso
                continue
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                size = 0
            if _remove_file(entry.path):
                deleted.append((entry.path, size))
            else:
                failed += 1

    walk(root)
    return {"freed": sum(size for _, size in deleted), "deleted": deleted, "failed": failed}


def measure_dir(root: str) -> tuple[int, int]:
    """(bytes, archivos) de todo lo que hay bajo `root`, sin seguir enlaces.

    No cuenta la carpeta de la propia app en ejecución: no se va a borrar.
    """
    total = files = 0
    keep = _own_runtime_dirs()
    linux_keep = _linux_keep(root)
    stack = [(root, 0)]
    while stack:
        path, depth = stack.pop()
        try:
            entries = list(os.scandir(path))
        except OSError:
            continue
        for entry in entries:
            try:
                if linux_keep is not None and linux_keep(entry, depth):
                    continue   # Linux: no se va a borrar, no se cuenta
                if _is_link(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if not (keep and _same_dir_key(entry.path) in keep):
                        stack.append((entry.path, depth + 1))
                else:
                    total += entry.stat(follow_symlinks=False).st_size
                    files += 1
            except OSError:
                continue
    return total, files


def _linux_keep(root: str):
    """Linux: regla de qué no se toca al vaciar `root` (None en Windows)."""
    if not _IS_LINUX:
        return None
    from core.linux.temp_files import keep_policy
    return keep_policy(root)


def running_browsers() -> set[str]:
    """Navegadores abiertos (bloquean su caché): {"Chrome", "Edge", ...}."""
    if _IS_LINUX:
        from core.linux.temp_files import running_browsers as linux_browsers
        return linux_browsers()
    try:
        import psutil
    except ImportError:
        return set()
    wanted = {exe: name for name, exe in BROWSER_PROCESSES.items()}
    found = set()
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name in wanted:
            found.add(wanted[name])
    return found


def browser_of(label: str) -> str:
    """Navegador al que pertenece una carpeta de caché ("" si no es de navegador)."""
    if _IS_LINUX:
        from core.linux.temp_files import BROWSER_NAMES
        return next((name for name in BROWSER_NAMES if label.startswith(name + " ")), "")
    for name in BROWSER_PROCESSES:
        if label.startswith(name):
            return name
    return ""
