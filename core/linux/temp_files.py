"""Temporales y cachés de navegador en Linux (equivalente de %TEMP%, las cachés
de Chrome/Edge/Firefox en AppData y las miniaturas de Windows).

Diferencia importante con Windows: en Linux un archivo abierto no está
bloqueado y se puede borrar aunque un programa lo esté usando. En /tmp hay
sockets y bloqueos de la sesión actual (servidor gráfico, IPC de VS Code,
tmux, ssh-agent...). Por eso en las carpetas temporales compartidas solo se
borra lo que es del usuario y es anterior al último arranque y a las últimas
24 h: ningún proceso en marcha puede estar usándolo. Las cachés de navegador y
las miniaturas se vacían enteras, como en Windows.
"""

from __future__ import annotations

import glob
import os
import stat
import time

_DAY = 86400

# Procesos de navegador (nombre en /proc, máx. 15 caracteres) -> navegador
BROWSER_PROCESSES = {
    "chrome": "Chrome",
    "google-chrome": "Chrome",
    "chromium": "Chromium",
    "chromium-browse": "Chromium",
    "msedge": "Edge",
    "microsoft-edge": "Edge",
    "brave": "Brave",
    "firefox": "Firefox",
    "firefox-bin": "Firefox",
    "firefox-esr": "Firefox",
}
BROWSER_NAMES = ("Chrome", "Chromium", "Edge", "Brave", "Firefox")


def _home(*parts: str) -> str:
    return os.path.join(os.path.expanduser("~"), *parts)


def _xdg_cache() -> str:
    value = os.environ.get("XDG_CACHE_HOME", "")
    return value if os.path.isabs(value) else _home(".cache")


def _xdg_config() -> str:
    value = os.environ.get("XDG_CONFIG_HOME", "")
    return value if os.path.isabs(value) else _home(".config")


def shared_temp_dirs() -> list[str]:
    """Carpetas temporales compartidas con otros programas y usuarios."""
    dirs = []
    for p in (os.environ.get("TMPDIR", ""), "/tmp", "/var/tmp"):
        if p and os.path.isdir(p) and os.path.realpath(p) not in [os.path.realpath(d) for d in dirs]:
            dirs.append(p)
    return dirs


def _chromium_caches(name: str, cache_base: str, config_base: str) -> list[tuple[str, str]]:
    """Cache, Code Cache y GPUCache de todos los perfiles de un navegador Chromium."""
    out = []
    for base, kinds in ((cache_base, ("Cache", "Code Cache")), (config_base, ("GPUCache",))):
        for profile in sorted(glob.glob(os.path.join(glob.escape(base), "*"))):
            if not os.path.isdir(profile):
                continue
            pname = os.path.basename(profile)
            if pname != "Default" and not pname.startswith("Profile "):
                continue
            suffix = "" if pname == "Default" else f" ({pname})"
            for kind in kinds:
                p = os.path.join(profile, kind)
                label = f"{name} {'Code Cache' if kind == 'Code Cache' else 'GPU Cache' if kind == 'GPUCache' else 'Cache'}{suffix}"
                out.append((label, p))
    return out


def _firefox_caches(base: str, origin: str) -> list[tuple[str, str]]:
    out = []
    for c in sorted(glob.glob(os.path.join(glob.escape(base), "*", "cache2"))):
        profile = os.path.basename(os.path.dirname(c))
        out.append((f"Firefox Cache ({profile[:12]}){origin}", c))
    return out


def get_temp_roots() -> list[tuple[str, str]]:
    """(etiqueta, ruta) de cada carpeta que se puede vaciar."""
    cache, config = _xdg_cache(), _xdg_config()
    snap, flat = _home("snap"), _home(".var", "app")
    candidates: list[tuple[str, str]] = []

    for p in shared_temp_dirs():
        candidates.append((f"Temporales del sistema ({p})", p))

    # Chrome, Chromium, Edge y Brave: instalados con .deb/.rpm, snap o flatpak
    chromium_like = (
        ("Chrome", os.path.join(cache, "google-chrome"), os.path.join(config, "google-chrome")),
        ("Chrome", os.path.join(flat, "com.google.Chrome", "cache", "google-chrome"),
         os.path.join(flat, "com.google.Chrome", "config", "google-chrome")),
        ("Chromium", os.path.join(cache, "chromium"), os.path.join(config, "chromium")),
        ("Chromium", os.path.join(snap, "chromium", "common", ".cache", "chromium"),
         os.path.join(snap, "chromium", "common", "chromium")),
        ("Chromium", os.path.join(flat, "org.chromium.Chromium", "cache", "chromium"),
         os.path.join(flat, "org.chromium.Chromium", "config", "chromium")),
        ("Edge", os.path.join(cache, "microsoft-edge"), os.path.join(config, "microsoft-edge")),
        ("Brave", os.path.join(cache, "BraveSoftware", "Brave-Browser"),
         os.path.join(config, "BraveSoftware", "Brave-Browser")),
        ("Brave", os.path.join(snap, "brave", "common", ".cache", "BraveSoftware", "Brave-Browser"),
         os.path.join(snap, "brave", "common", ".config", "BraveSoftware", "Brave-Browser")),
    )
    for name, cache_base, config_base in chromium_like:
        candidates += _chromium_caches(name, cache_base, config_base)

    # Firefox: normal, snap y flatpak
    candidates += _firefox_caches(os.path.join(cache, "mozilla", "firefox"), "")
    candidates += _firefox_caches(os.path.join(snap, "firefox", "common", ".cache", "mozilla", "firefox"), " · snap")
    candidates += _firefox_caches(
        os.path.join(flat, "org.mozilla.firefox", "cache", "mozilla", "firefox"), " · flatpak")

    # Miniaturas de imágenes y vídeos (como thumbcache de Windows)
    candidates.append(("Miniaturas", os.path.join(cache, "thumbnails")))

    roots, seen = [], set()
    for label, p in candidates:
        if not os.path.isdir(p):
            continue
        key = os.path.realpath(p)
        if key in seen:
            continue
        seen.add(key)
        roots.append((label, p))
    return roots


# ── qué se puede borrar ──────────────────────────────────────────────────────

def _boot_time() -> float:
    try:
        import psutil

        return float(psutil.boot_time())
    except Exception:  # noqa: BLE001
        return time.time() - _DAY


def keep_policy(root: str):
    """Devuelve keep(entry, depth) -> True si la entrada NO se debe tocar.

    Fuera de las carpetas temporales compartidas solo se respetan los archivos
    especiales (sockets, FIFO, dispositivos).
    """
    norm = os.path.realpath(root)
    shared = norm in {os.path.realpath(d) for d in shared_temp_dirs()}
    uid = os.getuid()
    cutoff = min(_boot_time(), time.time() - _DAY)

    def keep(entry: os.DirEntry, depth: int) -> bool:
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            return True
        mode = st.st_mode
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
            return True                     # sockets, FIFO, dispositivos: de programas en marcha
        if not shared:
            return False
        if depth == 0 and entry.name.startswith("."):
            return True                     # .X11-unix, .X0-lock, .ICE-unix...
        if st.st_uid != uid:
            return True                     # de otro usuario o del sistema
        # Reciente (también una carpeta a la que se han añadido archivos): puede
        # ser de un programa en marcha
        return max(st.st_mtime, st.st_ctime) >= cutoff

    return keep


def running_browsers() -> set[str]:
    try:
        import psutil
    except ImportError:
        return set()
    found = set()
    for proc in psutil.process_iter(["name", "exe"]):
        names = {(proc.info.get("name") or "").lower(),
                 os.path.basename(proc.info.get("exe") or "").lower()}
        for n in names:
            if n in BROWSER_PROCESSES:
                found.add(BROWSER_PROCESSES[n])
    return found
