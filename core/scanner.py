"""
Scanner de disco adaptado para GUI.
Emite mensajes en una queue.Queue en lugar de imprimir por consola.
Soporta cancelación mediante threading.Event.

Optimizaciones v2:
  - os.scandir() recursivo en lugar de os.walk() + os.stat() separado
    → evita una syscall de stat extra por archivo (DirEntry ya trae el stat en caché)
  - Emisión por lotes de archivos (BATCH_SIZE) → reduce contención en la queue
  - Lock de duplicados reducido: acumular localmente y fusionar al final
  - Extensión extraída del DirEntry.name sin llamar splitext
  - Lookup de categoría con dict inverso (ext→cat) O(1) en lugar de iterar
"""

import hashlib
import os
import queue
import stat as _stat
import sys
import threading
import time as _time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from utils import logger as log

# ── Configuración ─────────────────────────────────────────────────────────────

IGNORAR_CARPETAS: frozenset = frozenset({
    # Sistema Windows
    "Windows", "System Volume Information", "$Recycle.Bin",
    "Recovery", "PerfLogs", "MSOCache", "WpSystem",
    "WindowsApps", "WinSxS",
})

# Carpetas que el usuario puede añadir manualmente para excluir del escaneo
_user_ignore: set[str] = set()

def get_ignore_list() -> list[str]:
    """Devuelve la lista combinada de carpetas ignoradas (sistema + usuario)."""
    return sorted(IGNORAR_CARPETAS | _user_ignore)

def add_ignore(name: str):
    """Añade una carpeta a la lista de ignoradas (solo nombre, no ruta completa)."""
    _user_ignore.add(name)

def remove_ignore(name: str):
    """Elimina una carpeta de la lista de ignoradas por el usuario."""
    _user_ignore.discard(name)

_IS_LINUX = sys.platform.startswith("linux")
# Linux: carpeta de recuperación de ext4 (solo root) y papeleras de cada disco
# (.Trash-1000), el equivalente de $Recycle.Bin.
_LINUX_IGNORE: frozenset = frozenset({"lost+found"})


def _should_ignore(name: str) -> bool:
    if _IS_LINUX and (name in _LINUX_IGNORE or name.startswith(".Trash-")):
        return True
    return name in IGNORAR_CARPETAS or name in _user_ignore or name.startswith("$")


def _linux_skip_paths(root_path: str) -> set[str]:
    """Rutas en las que no se entra al analizar en Linux: otros discos montados,
    sistemas de archivos virtuales y la papelera del usuario."""
    from core.linux.drives import skipped_mounts

    skip = skipped_mounts(root_path)
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    skip.add(os.path.join(data_home, "Trash"))
    return skip

CATEGORIAS_EXT = {
    "Temporales/Cache": {
        ".tmp", ".temp", ".cache", ".log", ".dmp", ".bak",
        ".old", ".chk", ".gid", ".thumbs", ".etl",
    },
    "Videos": {
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv",
        ".m4v", ".webm", ".mpg", ".mpeg", ".ts", ".vob", ".3gp",
    },
    "Imagenes": {
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff",
        ".raw", ".heic", ".webp", ".psd", ".ai", ".cr2", ".nef",
    },
    "Audio": {
        ".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a", ".opus",
    },
    "Instaladores/ISO": {
        ".iso", ".img", ".exe", ".msi", ".zip", ".rar",
        ".7z", ".tar", ".gz", ".cab", ".apk", ".xz", ".zst",
    },
    "Documentos": {
        ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx",
        ".ppt", ".odt", ".txt", ".csv", ".epub",
    },
    "Desarrollo (compilados)": {
        ".pyo", ".pyc", ".class", ".o", ".obj", ".pdb",
        ".ilk", ".suo", ".user", ".ncb", ".idb",
    },
    "Bases de datos": {
        ".db", ".sqlite", ".sqlite3", ".mdf", ".ldf", ".accdb",
    },
}

# Dict inverso ext→categoría para lookup O(1)
_EXT_TO_CAT: dict[str, str] = {}
for _cat, _exts in CATEGORIAS_EXT.items():
    for _e in _exts:
        _EXT_TO_CAT[_e] = _cat

CACHE_FOLDER_NAMES: frozenset = frozenset({
    "node_modules", "__pycache__", ".git", "dist", "build", ".cache",
    ".next", ".nuxt", "venv", ".venv", "env",
})

DUP_MIN_SIZE    = 1024 * 1024    # 1 MB — mínimo para candidato a duplicado
DUP_MAX_GROUPS  = 20_000         # máximo de grupos de duplicados por hilo (evita RAM ilimitada)
BATCH_SIZE      = 500            # archivos por lote antes de poner en queue
PROGRESS_EVERY  = 2000           # emitir progreso cada N archivos dentro de una carpeta


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ext_categoria(ext_lower: str) -> str:
    """Categoría a partir de la extensión (ya en minúsculas). O(1)."""
    return _EXT_TO_CAT.get(ext_lower, "Otros")


# ── Scanner principal ─────────────────────────────────────────────────────────

class DiskScanner:
    """
    Escanea un directorio raíz de forma paralela y emite mensajes en msg_queue.

    Tipos de mensaje:
      {"type": "start",    "root": str, "n_top": int}
      {"type": "file_batch", "entries": list[dict]}       ← NUEVO: lote de archivos
      {"type": "folder",   "path": str, "parent": str, "size": int, "file_count": int}
      {"type": "progress", "done": int, "total": int, "current": str, "bytes": int}
      {"type": "done",     "total_bytes": int, "elapsed": float, "duplicates": dict}
      {"type": "error",    "path": str, "msg": str}
    """

    def __init__(self, msg_queue: queue.Queue, cancel_event: threading.Event,
                 max_workers: int = 0, scan_id: str = ""):
        self._q = msg_queue
        self._cancel = cancel_event
        self._scan_id = scan_id
        # 0 → auto: usa CPU count * 2, mínimo 8, máximo 32
        cpu = os.cpu_count() or 4
        self._max_workers = max_workers or min(max(cpu * 2, 8), 32)
        self._lock = threading.Lock()
        self._bytes_total = 0
        self._files_total = 0
        self._done_count = 0
        self._total_top = 0   # total de carpetas top-level (para % progreso)
        self._error_count = 0  # carpetas/archivos con error de acceso
        self._excluded_count = 0
        # Cada hilo acumula duplicados localmente; se fusionan al final con un solo lock
        self._local_dups: list[dict] = []
        # Solo Linux: rutas a no recorrer e inodos con varios enlaces duros ya contados
        self._skip_paths: set[str] = set()
        self._inodes: set[tuple[int, int]] = set()
        self._swap_files: set[str] = set()

    # ── público ────────────────────────────────────────────────────────────────

    def scan(self, root_path: str):
        t0 = _time.perf_counter()
        log.info("SCAN START  root=%s  workers=%d", root_path, self._max_workers)
        if _IS_LINUX:
            from core.linux.drives import swap_files
            self._skip_paths = _linux_skip_paths(root_path)
            self._swap_files = swap_files()

        top_folders = self._top_folders(root_path)
        total_top = len(top_folders)
        self._total_top = total_top
        log.info("SCAN top-level folders=%d", total_top)

        self._q.put({
            "type": "start",
            "root": root_path,
            "n_top": total_top,
            "scan_id": self._scan_id,
            "scan_mode": "full",
        })

        # Los archivos situados directamente en la raíz no pertenecen a ninguna
        # carpeta top-level y deben indexarse explícitamente.
        self._scan_root_files(root_path)

        with ThreadPoolExecutor(max_workers=self._max_workers) as ex:
            futures = {
                ex.submit(self._scan_folder, folder, root_path): folder
                for folder in top_folders
            }
            for fut in as_completed(futures):
                if self._cancel.is_set():
                    log.info("SCAN cancelled — stopping after_completed loop")
                    break
                try:
                    fut.result()
                except Exception as exc:
                    log.error("SCAN future error  path=%s  exc=%s", futures[fut], exc)
                    self._q.put({"type": "error",
                                 "path": futures[fut], "msg": str(exc)})

        elapsed = _time.perf_counter() - t0
        log.info("SCAN DONE  elapsed=%.2fs  bytes=%d  errors=%d  dups_candidates=%d",
                 elapsed, self._bytes_total, self._error_count, len(self._local_dups))

        # Fusionar duplicados locales de todos los hilos
        merged: dict = defaultdict(list)
        for local in self._local_dups:
            for key, paths in local.items():
                merged[key].extend(paths)

        # dict.fromkeys preserva orden y deduplica en una pasada (O(n)).
        # Usamos la misma estructura para el chequeo de longitud, evitando
        # crear un set adicional con set(v).
        real_dups = {}
        for k, v in merged.items():
            deduped = list(dict.fromkeys(v))
            if len(deduped) > 1:
                real_dups[k] = deduped
        log.info("SCAN dup groups after dedup=%d", len(real_dups))

        self._q.put({
            "type": "done",
            "total_bytes": self._bytes_total,
            "bytes_scanned": self._bytes_total,
            "files_scanned": self._files_total,
            "elapsed": elapsed,
            "duplicates": real_dups,
            "errors": self._error_count,
            "error_count": self._error_count,
            "excluded_count": self._excluded_count,
            "scan_id": self._scan_id,
            "scan_mode": "full",
        })

    # ── privado ────────────────────────────────────────────────────────────────

    def _linux_skip_file(self, st) -> bool:
        """Linux: no se cuentan enlaces simbólicos ni archivos especiales (sockets,
        FIFO, dispositivos), y un archivo con varios enlaces duros solo una vez."""
        if not _stat.S_ISREG(st.st_mode):
            return True
        if st.st_nlink > 1:
            key = (st.st_dev, st.st_ino)
            with self._lock:
                if key in self._inodes:
                    return True
                self._inodes.add(key)
        return False

    def _top_folders(self, root_path: str) -> list[str]:
        result: list[str] = []
        try:
            with os.scandir(root_path) as it:
                for e in it:
                    try:
                        if _should_ignore(e.name) or (self._skip_paths and e.path in self._skip_paths):
                            if e.is_dir(follow_symlinks=False):
                                self._excluded_count += 1
                            log.debug("IGNORE protected folder=%s", e.path)
                            continue
                        if e.is_dir(follow_symlinks=False):
                            result.append(e.path)
                    except (PermissionError, OSError) as exc:
                        log.warning("TOP_FOLDERS access error  path=%s  exc=%s", e.path, exc)
        except (PermissionError, OSError) as exc:
            log.error("TOP_FOLDERS root not accessible  path=%s  exc=%s", root_path, exc)
            self._q.put({"type": "error", "path": root_path, "msg": str(exc)})
        return result

    def _scan_root_files(self, root_path: str) -> None:
        """Indexa los archivos directos de la raíz sin recorrer sus subcarpetas."""
        batch: list[dict] = []
        local_dups: dict = defaultdict(list)
        total_size = 0
        total_files = 0
        root_is_cache = os.path.basename(os.path.normpath(root_path)).lower() in CACHE_FOLDER_NAMES
        try:
            with os.scandir(root_path) as it:
                for entry in it:
                    if self._cancel.is_set():
                        return
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            continue
                        st = entry.stat(follow_symlinks=False)
                        if _IS_LINUX and self._linux_skip_file(st):
                            continue
                        size = st.st_size
                        name = entry.name
                        dot = name.rfind(".")
                        ext = name[dot:].lower() if dot > 0 else ""
                        category = _ext_categoria(ext)
                        if self._swap_files and entry.path in self._swap_files:
                            category = "Otros"   # /swap.img: como pagefile.sys, no un .img
                        batch.append({
                            "path": entry.path,
                            "name": name,
                            "size": size,
                            "category": category,
                            "extension": ext,
                            "is_cache": root_is_cache,
                            "parent_dir": root_path,
                            "mtime": int(st.st_mtime),
                            "atime": int(st.st_atime),
                        })
                        total_size += size
                        total_files += 1
                        if size > DUP_MIN_SIZE and len(local_dups) < DUP_MAX_GROUPS:
                            local_dups[(name.lower(), size)].append(entry.path)
                        if len(batch) >= BATCH_SIZE:
                            self._q.put({"type": "file_batch", "entries": batch})
                            batch = []
                    except (PermissionError, OSError) as exc:
                        self._error_count += 1
                        self._q.put({"type": "error", "path": entry.path, "msg": str(exc)})
        except (PermissionError, OSError):
            # _top_folders ya ha emitido el error de la raíz.
            return

        if batch:
            self._q.put({"type": "file_batch", "entries": batch})
        with self._lock:
            if local_dups:
                self._local_dups.append(dict(local_dups))
            self._bytes_total += total_size
            self._files_total += total_files

    def _scan_folder(self, folder_path: str, root_path: str):
        """
        Recorre folder_path recursivamente con os.scandir (evita stat extra).
        Emite mensajes de carpeta y lotes de archivos.
        """
        if self._cancel.is_set():
            log.debug("FOLDER skipped (cancelled before start)  path=%s", folder_path)
            return

        t_folder = _time.perf_counter()
        log.debug("FOLDER START  path=%s", folder_path)

        local_dups: dict = defaultdict(list)
        folder_size = 0
        folder_files = 0
        files_since_progress = 0   # contador para emitir progreso intermedio
        dir_stats: dict[str, list] = {}

        # Pila de (dirpath, parent_path, is_cache) para DFS iterativo sin recursión Python
        # is_cache se propaga hacia abajo: si un ancestro es carpeta cache, todo lo de dentro también
        root_is_cache = folder_path.split(os.sep)[-1].lower() in CACHE_FOLDER_NAMES
        stack: list[tuple[str, str, bool]] = [(folder_path, os.path.dirname(folder_path), root_is_cache)]

        while stack:
            if self._cancel.is_set():
                log.debug("FOLDER cancelled mid-DFS  path=%s  files_so_far=%d", folder_path, folder_files)
                return

            dirpath, parent_path, dir_is_cache = stack.pop()
            log.debug("DIR  path=%s", dirpath)
            dir_size = 0
            dir_file_count = 0
            batch: list[dict] = []

            try:
                with os.scandir(dirpath) as it:
                    for entry in it:
                        if self._cancel.is_set():
                            return
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if _should_ignore(entry.name) or (self._skip_paths and entry.path in self._skip_paths):
                                    with self._lock:
                                        self._excluded_count += 1
                                    continue
                                child_is_cache = dir_is_cache or entry.name.lower() in CACHE_FOLDER_NAMES
                                stack.append((entry.path, dirpath, child_is_cache))
                            else:
                                # Usar stat en caché del DirEntry (ya disponible en NTFS)
                                st = entry.stat(follow_symlinks=False)
                                if _IS_LINUX and self._linux_skip_file(st):
                                    continue
                                s = st.st_size
                                name = entry.name

                                # Extensión sin llamar splitext
                                dot = name.rfind(".")
                                ext = name[dot:].lower() if dot > 0 else ""

                                cat = _ext_categoria(ext)
                                if self._swap_files and cat == "Instaladores/ISO" and entry.path in self._swap_files:
                                    cat = "Otros"
                                is_cache = dir_is_cache

                                batch.append({
                                    "path": entry.path,
                                    "name": name,
                                    "size": s,
                                    "category": cat,
                                    "extension": ext,
                                    "is_cache": is_cache,
                                    "parent_dir": dirpath,
                                    "mtime": int(st.st_mtime),
                                    "atime": int(st.st_atime),
                                })

                                dir_size    += s
                                folder_size += s
                                dir_file_count  += 1
                                folder_files    += 1
                                files_since_progress += 1

                                if s > DUP_MIN_SIZE and len(local_dups) < DUP_MAX_GROUPS:
                                    local_dups[(name.lower(), s)].append(entry.path)

                                # Emitir lote cuando llega al límite
                                if len(batch) >= BATCH_SIZE:
                                    self._q.put({"type": "file_batch", "entries": batch})
                                    batch = []

                                # Progreso intermedio: dentro de una carpeta grande.
                                # Lee sin lock: int reads en CPython son atómicos bajo el GIL.
                                if files_since_progress >= PROGRESS_EVERY:
                                    files_since_progress = 0
                                    self._q.put({
                                        "type":    "progress",
                                        "done":    self._done_count,
                                        "total":   self._total_top,
                                        "current": dirpath,
                                        "bytes":   self._bytes_total + folder_size,
                                    })

                        except (PermissionError, OSError) as e:
                            log.warning("ENTRY error  path=%s  exc=%s", entry.path, e)
                            with self._lock:
                                self._error_count += 1
                            self._q.put({"type": "error", "path": entry.path, "msg": str(e)})

            except (PermissionError, OSError) as e:
                log.warning("SCANDIR error  path=%s  exc=%s", dirpath, e)
                with self._lock:
                    self._error_count += 1
                self._q.put({"type": "error", "path": dirpath, "msg": str(e)})

            # Vaciar lote restante
            if batch:
                self._q.put({"type": "file_batch", "entries": batch})

            dir_stats[dirpath] = [dir_size, dir_file_count, parent_path]

        # Propagar los totales de cada subcarpeta hacia sus ancestros. Así cada
        # evento de carpeta representa su tamaño recursivo real, no solo los
        # archivos situados directamente dentro de ella.
        for path in sorted(
            dir_stats,
            key=lambda value: value.count(os.sep),
            reverse=True,
        ):
            size, file_count, parent_path = dir_stats[path]
            if parent_path in dir_stats:
                dir_stats[parent_path][0] += size
                dir_stats[parent_path][1] += file_count

        for path, (size, file_count, parent_path) in dir_stats.items():
            if path == folder_path:
                continue
            self._q.put({
                "type": "folder",
                "path": path,
                "parent": parent_path,
                "size": size,
                "file_count": file_count,
            })

        # Guardar duplicados locales
        with self._lock:
            self._local_dups.append(dict(local_dups))
            self._bytes_total += folder_size
            self._files_total += folder_files
            self._done_count  += 1
            done = self._done_count

        elapsed_f = _time.perf_counter() - t_folder
        log.info("FOLDER DONE  path=%s  files=%d  bytes=%d  elapsed=%.2fs",
                 folder_path, folder_files, folder_size, elapsed_f)

        parent = os.path.dirname(folder_path)
        self._q.put({
            "type": "folder",
            "path": folder_path,
            "parent": parent,
            "size": folder_size,
            "file_count": folder_files,
        })
        self._q.put({
            "type": "progress",
            "done": done,
            "total": self._total_top,
            "current": folder_path,
            "bytes": self._bytes_total,
        })


# ── Verificación de duplicados por hash ───────────────────────────────────────

_HASH_CHUNK = 65536  # 64 KB por lectura


def _file_md5(path: str) -> str | None:
    """Calcula el MD5 de un fichero. Devuelve None si no se puede leer."""
    h = hashlib.md5()
    try:
        with open(path, "rb") as f:
            while chunk := f.read(_HASH_CHUNK):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def group_by_hash(
    paths: list[str],
    cancel_event: threading.Event | None = None,
) -> list[list[str]]:
    """Agrupa `paths` por MD5 del contenido; solo grupos de 2 o más archivos.

    Cada grupo contiene archivos idénticos entre sí. Los archivos que no se
    pueden leer se descartan.
    """
    hash_groups: dict[str, list[str]] = defaultdict(list)
    for p in paths:
        if cancel_event and cancel_event.is_set():
            break
        md5 = _file_md5(p)
        if md5:
            hash_groups[md5].append(p)
    return [group for group in hash_groups.values() if len(group) > 1]


def verify_duplicates_by_hash(
    candidates: dict,
    cancel_event: threading.Event | None = None,
) -> dict:
    """
    Dado el dict de candidatos {(name, size): [paths, ...]}, calcula el MD5
    de cada fichero y devuelve solo los grupos con hash idéntico.

    Parámetros
    ----------
    candidates  : resultado de DiskScanner.scan → msg["duplicates"]
    cancel_event: si se activa, interrumpe el proceso y devuelve lo obtenido hasta ese momento

    Retorna
    -------
    dict con la misma estructura que candidates pero solo con duplicados reales por contenido:
      {(name, size): [path1, path2, ...]}
    Ojo: si un mismo (name, size) tiene dos conjuntos distintos de copias idénticas,
    la lista los junta; para saber qué es idéntico a qué, usa group_by_hash().
    """
    real: dict = {}
    for key, paths in candidates.items():
        if cancel_event and cancel_event.is_set():
            break
        for group in group_by_hash(paths, cancel_event):
            real.setdefault(key, []).extend(group)
    return real
