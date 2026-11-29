"""Coordina el escaneo, el índice y las acciones sobre archivos para la interfaz QML.

Hilos:
- El escáner (core.scanner.DiskScanner) produce mensajes en una cola.
- Un hilo consumidor los vuelca en el índice SQLite y acumula totales.
- Las consultas y acciones lentas van a un ThreadPoolExecutor.
- Todo lo que toca la interfaz vuelve al hilo principal mediante señales Qt
  (conexión en cola automática), y se descarta si pertenece a un escaneo antiguo.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

from PySide6.QtCore import Property, QObject, Signal, Slot

from core.models import ScanResult
from core.risk_detector import detect_risks
from core.scan_store import ScanStore, StoreClosedError, cleanup_stale_scans, default_scan_dir
from core.scanner import DiskScanner, group_by_hash
from core.temp_files import browser_of, clean_dir_contents, get_temp_roots, measure_dir, running_browsers
from core.trash import _is_protected, delete_permanently, open_in_explorer, send_to_recycle_bin

from . import fmt
from .analysis import FolderIndex, _key, duplicate_groups, user_duplicates
from .drives import disk_usage, list_drives

log = logging.getLogger("dka.desktop")

SNAPSHOT_EVERY_S = 0.12      # refresco de cifras durante el escaneo
FILES_REFRESH_EVERY_S = 3.0  # refresco de la lista durante el escaneo (sin índices aún)
OLD_AFTER_S = 180 * 86400    # "sin abrir" = 6 meses
OLD_MIN_SIZE = 100 * 1024**2
CONTEXT_FOLDER_MIN = 256 * 1024**2   # carpetas que se pasan al chat y a los riesgos
CONTEXT_FILES = 500                  # archivos más grandes en el contexto del chat
# Los índices de la propia app (…\DiskAnalyzer\scans\) no se muestran: con el
# Python de Microsoft Store esa carpeta aparece por dos rutas y parecían duplicados.
_OWN_FILES = os.sep + "diskanalyzer" + os.sep + "scans" + os.sep


def _is_own(path: str) -> bool:
    return _OWN_FILES in path.lower()


def _without_own(duplicates: dict) -> dict:
    out = {}
    for key, paths in duplicates.items():
        kept = [p for p in paths if not _is_own(p)]
        if len(kept) > 1:
            out[key] = kept
    return out


class _CancellableQueue(queue.Queue):
    """Cola acotada que no bloquea al escáner si el escaneo se cancela."""

    def __init__(self, cancel: threading.Event, maxsize: int = 256):
        super().__init__(maxsize=maxsize)
        self._cancel = cancel

    def put(self, item, block=True, timeout=None):
        while not self._cancel.is_set():
            try:
                return super().put(item, timeout=0.2)
            except queue.Full:
                continue
        return None


def _empty_info() -> dict:
    return {
        "root": "", "scanning": False, "hasResult": False, "cancelled": False,
        "files": 0, "bytes": 0.0, "elapsed": 0.0, "progress": 0.0, "current": "",
        "errors": 0, "diskTotal": 0.0, "diskUsed": 0.0, "diskFree": 0.0,
        "categories": [], "cacheBytes": 0.0, "regenBytes": 0.0, "tempBytes": -1.0,
        "dupBytes": 0.0, "dupGroups": 0, "insight": None, "finishedAt": 0.0,
        "riskCount": 0, "riskHigh": 0, "busy": "",
    }


def _categories_list(cats: dict) -> list[dict]:
    items = [
        {"key": k, "bytes": float(v["bytes"]), "files": int(v["files"])}
        for k, v in cats.items() if v["bytes"] > 0
    ]
    return sorted(items, key=lambda c: c["bytes"], reverse=True)


def _category_bytes(cats: dict) -> dict:
    """{categoría: bytes} con todas las categorías del índice (para el chat)."""
    return {k: int(v["bytes"]) for k, v in cats.items() if v["bytes"] > 0}


def _duplicate_waste(duplicates: dict) -> tuple[float, int]:
    waste = 0
    for (_name, size), paths in duplicates.items():
        waste += size * (len(paths) - 1)
    return float(waste), len(duplicates)


def _compute_insight(store: ScanStore) -> dict | None:
    """Archivos grandes que llevan más de 6 meses sin abrirse."""
    res = store.query(
        accessed_before=int(time.time() - OLD_AFTER_S),
        min_size=OLD_MIN_SIZE, sort="size", order="desc", limit=500,
    )
    if not res["total"]:
        return None
    return {
        "count": int(res["total"]),
        "bytes": float(sum(f["size"] for f in res["files"])),
        "partial": res["total"] > len(res["files"]),
    }


def _temp_groups() -> list[dict]:
    """Carpetas temporales con su tamaño real y si su navegador está abierto."""
    open_browsers = running_browsers()
    groups = []
    for label, path in get_temp_roots():
        size, files = measure_dir(path)
        if files:
            browser = browser_of(label)
            groups.append({
                "label": label, "path": path, "size": float(size), "files": int(files),
                "browser": browser, "browserOpen": browser in open_browsers,
            })
    groups.sort(key=lambda g: g["size"], reverse=True)
    return groups


def _risks_for_qml(alerts: list[dict]) -> list[dict]:
    return [
        {
            "type": a.get("type", ""), "severity": a.get("severity", "low"),
            "title": a.get("title", ""), "description": a.get("description", ""),
            "path": a.get("path", ""), "size": float(a.get("size", 0) or 0),
            "action": a.get("action", ""), "files": list(a.get("files", []))[:10],
        }
        for a in alerts
    ]


class ScanController(QObject):
    infoChanged = Signal()
    drivesChanged = Signal()
    resultsChanged = Signal()       # carpetas, duplicados, limpieza o riesgos
    filesInvalidated = Signal()
    pathsRemoved = Signal(list)
    toast = Signal(str, str)        # mensaje, tipo ("ok" | "error" | "info")

    _snapshot = Signal(int, object)
    _done = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._io = ThreadPoolExecutor(max_workers=3, thread_name_prefix="dka-io")
        self._gen = 0
        self._store: ScanStore | None = None
        self._cancel: threading.Event | None = None
        self._duplicates: dict = {}
        self._dup_groups: list[dict] = []
        self._folders: FolderIndex | None = None
        self._regen: list[dict] = []
        self._temp: list[dict] = []
        self._risks: list[dict] = []
        self._scan_result: ScanResult | None = None
        self._info = _empty_info()
        self._drives: list[dict] = []
        self._refresh_seq = 0                    # solo vale el recálculo de totales más reciente
        self._busy_seq = 0
        self._busy_jobs: dict[int, str] = {}     # trabajos en curso -> texto de la barra de estado
        self._closing: set[ScanStore] = set()    # índices viejos pendientes de cerrar
        self._closing_lock = threading.Lock()
        self._snapshot.connect(self._apply_snapshot)
        self._done.connect(self._deliver)
        self._io.submit(self._cleanup_stale)
        self.refreshDrives()

    # ── utilidades ───────────────────────────────────────────────────────

    @staticmethod
    def _cleanup_stale() -> None:
        try:
            cleanup_stale_scans(default_scan_dir())
        except Exception:
            log.exception("cleanup_stale_scans failed")

    def run(self, fn: Callable, callback: Callable | None = None, busy: str = "") -> None:
        """Ejecuta fn en segundo plano y llama a callback(resultado) en el hilo principal.

        Con `busy`, la barra de estado muestra ese texto hasta que el trabajo termina
        (bien o con error); si hay varios a la vez, se ve el último que sigue en curso.
        """
        token = self._begin_busy(busy) if busy else None
        fut = self._io.submit(fn)
        fut.add_done_callback(lambda f: self._done.emit((callback, f, token)))

    def _begin_busy(self, text: str) -> int:
        self._busy_seq += 1
        self._busy_jobs[self._busy_seq] = text
        self._update(busy=text)
        return self._busy_seq

    def _end_busy(self, token: int) -> None:
        self._busy_jobs.pop(token, None)
        text = next(reversed(self._busy_jobs.values()), "")
        if text != self._info["busy"]:
            self._update(busy=text)

    @Slot(object)
    def _deliver(self, payload) -> None:
        callback, fut, token = payload
        fut: Future
        try:
            try:
                result = fut.result()
            except StoreClosedError:
                return
            except Exception as exc:  # noqa: BLE001
                log.exception("background task failed")
                self.toast.emit(f"Error: {exc}", "error")
                return
            if callback:
                callback(result)
        finally:
            if token is not None:
                self._end_busy(token)

    def _update(self, **changes) -> None:
        self._info = {**self._info, **changes}
        self.infoChanged.emit()

    @property
    def store(self) -> ScanStore | None:
        return self._store

    @property
    def scan_result(self) -> ScanResult | None:
        """Resumen del último escaneo para el contexto del chat."""
        return self._scan_result

    # ── propiedades QML ──────────────────────────────────────────────────

    @Property("QVariantMap", notify=infoChanged)
    def info(self):
        return self._info

    @Property("QVariantList", notify=drivesChanged)
    def drives(self):
        return self._drives

    @Property("QVariantList", notify=resultsChanged)
    def duplicates(self):
        return self._dup_groups

    @Property("QVariantList", notify=resultsChanged)
    def regenerable(self):
        return self._regen

    @Property("QVariantList", notify=resultsChanged)
    def tempGroups(self):
        return self._temp

    @Property("QVariantList", notify=resultsChanged)
    def risks(self):
        return self._risks

    # ── unidades ─────────────────────────────────────────────────────────

    @Slot()
    def refreshDrives(self) -> None:
        self._drives = list_drives()
        self.drivesChanged.emit()
        root = self._info["root"]
        if root:
            usage = disk_usage(root)
            if usage:
                self._update(diskTotal=usage["total"], diskUsed=usage["used"], diskFree=usage["free"])

    # ── carpetas ─────────────────────────────────────────────────────────

    @Slot(str, result="QVariantList")
    def folderChildren(self, path: str) -> list:
        return self._folders.children(path) if self._folders else []

    @Slot(str, result="QVariantMap")
    def folderInfo(self, path: str) -> dict:
        if not self._folders:
            return {}
        size, files = self._folders.total(path)
        return {"path": path, "name": os.path.basename(os.path.normpath(path)) or path,
                "size": size, "files": files}

    # ── escaneo ──────────────────────────────────────────────────────────

    @Slot(str)
    def startScan(self, root: str) -> None:
        root = os.path.normpath(os.path.abspath(root))
        if not os.path.isdir(root):
            self.toast.emit(f"No se puede abrir {root}", "error")
            return
        self._stop_current()

        self._gen += 1
        gen = self._gen
        scan_id = uuid.uuid4().hex
        store = ScanStore(scan_id, root, bulk=True)
        cancel = threading.Event()
        q = _CancellableQueue(cancel)
        self._store, self._cancel, self._duplicates = store, cancel, {}
        self._dup_groups, self._regen, self._temp, self._risks = [], [], [], []
        self._folders, self._scan_result = None, None
        self.resultsChanged.emit()

        usage = disk_usage(root) or {"total": 0.0, "used": 0.0, "free": 0.0}
        self._info = {
            **_empty_info(), "root": root, "scanning": True,
            "diskTotal": usage["total"], "diskUsed": usage["used"], "diskFree": usage["free"],
        }
        self.infoChanged.emit()
        self.filesInvalidated.emit()

        scanner = threading.Thread(
            target=self._run_scanner, args=(root, q, cancel, scan_id), daemon=True, name="dka-scanner"
        )
        consumer = threading.Thread(
            target=self._consume, args=(gen, root, q, cancel, store, scanner), daemon=True, name="dka-consumer"
        )
        scanner.start()
        consumer.start()

    @staticmethod
    def _run_scanner(root, q, cancel, scan_id) -> None:
        try:
            DiskScanner(q, cancel, scan_id=scan_id).scan(root)
        except Exception as exc:  # noqa: BLE001
            log.exception("scanner crashed")
            q.put({"type": "error", "path": root, "msg": str(exc)})

    @Slot()
    def cancelScan(self) -> None:
        if self._cancel is not None and self._info["scanning"]:
            self._cancel.set()

    def _stop_current(self) -> None:
        if self._cancel is not None:
            self._cancel.set()
        old = self._store
        self._store = None
        if old is not None:
            with self._closing_lock:
                self._closing.add(old)
            self._io.submit(self._close_pending, old)

    def _close_pending(self, store: ScanStore) -> None:
        """Cierra un índice viejo salvo que shutdown() ya se haya encargado."""
        with self._closing_lock:
            if store not in self._closing:
                return
            self._closing.discard(store)
        self._close_store(store)

    @staticmethod
    def _close_store(store: ScanStore) -> None:
        try:
            store.close(delete=True)
        except Exception:
            log.exception("closing scan store failed")

    def shutdown(self) -> None:
        """Cierra al salir: cancela el escaneo y borra los índices en este mismo hilo.

        cancel_futures descarta los cierres encolados que aún no habían empezado,
        así que esos índices (y el actual) se cierran aquí.
        """
        if self._cancel is not None:
            self._cancel.set()
        store, self._store = self._store, None
        self._io.shutdown(wait=False, cancel_futures=True)
        with self._closing_lock:
            pending, self._closing = list(self._closing), set()
        for old in pending:
            self._close_store(old)
        if store is not None:
            self._close_store(store)

    def _consume(self, gen, root, q, cancel, store, scanner) -> None:
        cats: dict = defaultdict(lambda: {"files": 0, "bytes": 0})
        folders = FolderIndex(root)
        root_key, root_len = _key(root), len(root)
        files = total = cache = errors = 0
        progress, current = 0.0, ""
        t0 = time.monotonic()
        last_emit = last_refresh = 0.0
        done_msg = None

        def snapshot(refresh: bool) -> None:
            self._snapshot.emit(gen, {
                "files": files, "bytes": float(total), "cacheBytes": float(cache),
                "errors": errors, "progress": progress, "current": fmt.short_path(current),
                "elapsed": time.monotonic() - t0, "categories": _categories_list(cats),
                "_refresh": refresh,
            })

        try:
            while not cancel.is_set():
                try:
                    msg = q.get(timeout=0.1)
                except queue.Empty:
                    msg = None
                    if not scanner.is_alive() and q.empty():
                        break
                if msg is not None:
                    kind = msg.get("type")
                    if kind == "file_batch":
                        entries = [e for e in msg["entries"] if not _is_own(e["path"])]
                        store.add_files(entries)
                        root_size = root_files = 0
                        for e in entries:
                            c = cats[e["category"]]
                            c["files"] += 1
                            c["bytes"] += e["size"]
                            total += e["size"]
                            if e["is_cache"]:
                                cache += e["size"]
                            # archivos sueltos de la raíz: la longitud descarta casi todo sin normalizar
                            parent = e.get("parent_dir", "")
                            if len(parent) <= root_len + 1 and _key(parent) == root_key:
                                root_size += e["size"]
                                root_files += 1
                        if root_files:
                            folders.add_root_files(root_size, root_files)
                        files += len(entries)
                    elif kind == "folder":
                        folders.add(msg["path"], msg.get("parent", ""), msg.get("size", 0), msg.get("file_count", 0))
                    elif kind == "progress":
                        if msg.get("total"):
                            progress = msg["done"] / msg["total"]
                        current = msg.get("current", current)
                    elif kind == "error":
                        errors += 1
                    elif kind == "done":
                        done_msg = msg
                        break
                now = time.monotonic()
                if now - last_emit >= SNAPSHOT_EVERY_S:
                    refresh = now - last_refresh >= FILES_REFRESH_EVERY_S
                    snapshot(refresh)
                    last_emit = now
                    if refresh:
                        last_refresh = now
        except StoreClosedError:
            return

        try:
            store.finish_bulk()  # índices secundarios de una vez: listas y filtros rápidos
        except StoreClosedError:
            return

        regen = folders.regenerable()
        if done_msg is None:
            # Cancelado o el escáner terminó sin "done": se conserva lo indexado.
            self._snapshot.emit(gen, {
                "scanning": False, "cancelled": cancel.is_set(), "hasResult": files > 0,
                "files": files, "bytes": float(total), "cacheBytes": float(cache),
                "regenBytes": float(sum(r["size"] for r in regen)),
                "errors": errors, "elapsed": time.monotonic() - t0,
                "categories": _categories_list(cats), "current": "", "finishedAt": time.time(),
                "_folders": folders, "_regen": regen, "_refresh": True,
            })
            return

        try:
            agg = store.aggregate()
            duplicates = _without_own(done_msg.get("duplicates", {}))
            dup_bytes, dup_groups = _duplicate_waste(user_duplicates(duplicates))
            elapsed = float(done_msg.get("elapsed", time.monotonic() - t0))
            self._snapshot.emit(gen, {
                "scanning": False, "hasResult": True, "progress": 1.0, "current": "",
                "files": agg["files"], "bytes": float(agg["bytes"]),
                "cacheBytes": float(agg["cache_bytes"]),
                "regenBytes": float(sum(r["size"] for r in regen)),
                "categories": _categories_list(agg["categories"]),
                "elapsed": elapsed,
                "errors": int(done_msg.get("errors", errors)),
                "dupBytes": dup_bytes, "dupGroups": dup_groups,
                "finishedAt": time.time(), "_duplicates": duplicates,
                "_folders": folders, "_regen": regen, "_refresh": True,
            })

            scan_result = ScanResult(
                root_path=root, total_bytes=int(agg["bytes"]), elapsed=elapsed,
                folders=folders.folder_nodes(CONTEXT_FOLDER_MIN),
                files=store.query(limit=CONTEXT_FILES, sort="size", order="desc")["files"],
                duplicates=user_duplicates(duplicates),
                categories=_category_bytes(agg["categories"]),
                file_count=int(agg["files"]), folder_count=len(folders),
            )
            risks = _risks_for_qml(detect_risks(scan_result, store))
            self._snapshot.emit(gen, {
                "insight": _compute_insight(store), "_scan_result": scan_result, "_risks": risks,
            })
            temp = _temp_groups()
            self._snapshot.emit(gen, {"tempBytes": float(sum(g["size"] for g in temp)), "_temp": temp})
        except StoreClosedError:
            return

    @Slot(int, object)
    def _apply_snapshot(self, gen: int, data: dict) -> None:
        if gen != self._gen:
            return
        refresh = data.pop("_refresh", False)
        results = False
        if "_duplicates" in data:
            self._duplicates = data.pop("_duplicates")
            self._dup_groups = duplicate_groups(self._duplicates)
            results = True
        if "_folders" in data:
            self._folders = data.pop("_folders")
            results = True
        if "_regen" in data:
            self._regen = data.pop("_regen")
            results = True
        if "_temp" in data:
            self._temp = data.pop("_temp")
            results = True
        if "_scan_result" in data:
            self._scan_result = data.pop("_scan_result")
        if "_risks" in data:
            self._set_risks(data.pop("_risks"), data)
            results = True
        self._update(**data)
        if results:
            self.resultsChanged.emit()
        if refresh:
            self.filesInvalidated.emit()

    def _set_risks(self, risks: list[dict], info: dict) -> None:
        self._risks = risks
        info["riskCount"] = len(risks)
        info["riskHigh"] = sum(1 for r in risks if r["severity"] == "high")

    # ── acciones sobre archivos ──────────────────────────────────────────

    @Slot(str)
    def openInExplorer(self, path: str) -> None:
        if path:
            open_in_explorer(os.path.normpath(path))

    @Slot(list)
    def trashPaths(self, paths: list) -> None:
        self._remove_paths(paths, permanent=False)

    @Slot(list)
    def deletePaths(self, paths: list) -> None:
        """Borra de forma permanente (sin papelera). La UI pide confirmación antes."""
        self._remove_paths(paths, permanent=True)

    def _remove_paths(self, paths: list, permanent: bool) -> None:
        if self._info["scanning"]:
            self.toast.emit("Espera a que termine el análisis para borrar archivos", "error")
            return
        store, gen = self._store, self._gen
        if store is None or not paths:
            return

        noun = "elemento" if len(paths) == 1 else "elementos"
        busy = (f"Eliminando {len(paths)} {noun}…" if permanent
                else f"Moviendo {len(paths)} {noun} a la papelera…")

        def work():
            moved, freed, errors = [], 0, []
            for raw in paths:
                path = os.path.normpath(str(raw))
                if _is_protected(path):
                    errors.append(f"{os.path.basename(path)} es un archivo protegido del sistema")
                    continue
                ok, err = delete_permanently(path) if permanent else send_to_recycle_bin(path)
                if not ok:
                    errors.append(err or f"No se pudo eliminar {os.path.basename(path)}")
                    continue
                count, size = store.remove_path_measured(path)
                moved.append((path, size, count))
                freed += size
            return moved, freed, errors

        def done(result) -> None:
            if gen != self._gen:
                return
            moved, freed, errors = result
            if moved:
                noun = "elemento" if len(moved) == 1 else "elementos"
                self._after_removal(moved)
                where = "eliminados para siempre" if permanent else "en la papelera"
                if permanent and len(moved) == 1:
                    where = "eliminado para siempre"
                self.toast.emit(f"{len(moved)} {noun} {where}, {fmt.size(freed)} liberados", "ok")
            if errors:
                extra = f" (y {len(errors) - 1} más)" if len(errors) > 1 else ""
                self.toast.emit(errors[0] + extra, "error")

        self.run(work, done, busy=busy)

    def _after_removal(self, moved: list[tuple[str, int, int]]) -> None:
        """Actualiza totales, carpetas, duplicados, limpieza y riesgos tras borrar."""
        paths = [p for p, _, _ in moved]
        gone = {_key(p) for p in paths}

        def removed(p: str) -> bool:
            # la ruta o alguna carpeta que la contiene se ha borrado (coste: profundidad)
            k = _key(p)
            while True:
                if k in gone:
                    return True
                parent = os.path.dirname(k)
                if parent == k:
                    return False
                k = parent

        if self._folders is not None:
            self._folders.forget_many(moved)
            self._regen = self._folders.regenerable()
        self._duplicates = {
            k: kept for k, v in self._duplicates.items()
            if len(kept := [p for p in v if not removed(p)]) > 1
        }
        verified = {tuple(g["paths"]): (g["verified"], g.get("sameSets", [])) for g in self._dup_groups}
        self._dup_groups = duplicate_groups(self._duplicates)
        for g in self._dup_groups:
            g["verified"], g["sameSets"] = verified.get(tuple(g["paths"]), ("", []))
        dup_bytes, dup_groups = _duplicate_waste(user_duplicates(self._duplicates))
        usage = disk_usage(self._info["root"]) or {}
        self._update(
            dupBytes=dup_bytes, dupGroups=dup_groups,
            regenBytes=float(sum(r["size"] for r in self._regen)),
            diskUsed=usage.get("used", self._info["diskUsed"]),
            diskFree=usage.get("free", self._info["diskFree"]),
        )
        self.pathsRemoved.emit(paths)
        self.filesInvalidated.emit()
        self.resultsChanged.emit()
        self.refreshDrives()
        self._refresh_totals()

    def _refresh_totals(self) -> None:
        """Recalcula en segundo plano totales, sugerencia y riesgos desde el índice."""
        store, gen, scan = self._store, self._gen, self._scan_result
        if store is None:
            return
        # Con dos borrados seguidos, un recálculo viejo puede terminar después
        # del nuevo: solo se aplica el último pedido.
        self._refresh_seq += 1
        seq = self._refresh_seq
        # Se copian aquí (hilo principal): el trabajo de fondo no toca estado compartido
        dups = user_duplicates(self._duplicates)
        nodes = self._folders.folder_nodes(CONTEXT_FOLDER_MIN) if self._folders else {}
        folder_count = len(self._folders) if self._folders else 0

        def work():
            agg = store.aggregate()
            insight = _compute_insight(store)
            risks = None
            if scan is not None:
                scan.duplicates = dups
                scan.folders = nodes
                scan.files = store.query(limit=CONTEXT_FILES, sort="size", order="desc")["files"]
                scan.total_bytes = int(agg["bytes"])
                scan.categories = _category_bytes(agg["categories"])
                scan.file_count = int(agg["files"])
                scan.folder_count = folder_count
                risks = _risks_for_qml(detect_risks(scan, store))
            return agg, insight, risks

        def done(result) -> None:
            if gen != self._gen or seq != self._refresh_seq:
                return
            agg, insight, risks = result
            changes = {
                "files": agg["files"], "bytes": float(agg["bytes"]),
                "cacheBytes": float(agg["cache_bytes"]),
                "categories": _categories_list(agg["categories"]), "insight": insight,
            }
            if risks is not None:
                self._set_risks(risks, changes)
                self.resultsChanged.emit()
            self._update(**changes)

        self.run(work, done)

    # ── duplicados ───────────────────────────────────────────────────────

    @Slot(int)
    def verifyDuplicate(self, index: int) -> None:
        """Compara el contenido (MD5) del grupo de posibles duplicados en `index`."""
        if 0 <= index < len(self._dup_groups):
            self.verifyDuplicateGroup(list(self._dup_groups[index]["paths"]))

    @Slot(list)
    def verifyDuplicateGroup(self, paths: list) -> None:
        """Compara el contenido (MD5) del grupo con estas rutas.

        QML pasa las rutas y no un índice: el `modelData` de un ListView es una copia
        y `indexOf` sobre la lista original devolvía -1, así que no se comprobaba nada.
        """
        paths = [str(p) for p in paths]
        group = next((g for g in self._dup_groups if g["paths"] == paths), None)
        if group is None or group["verified"] == "checking":
            return
        gen = self._gen
        group["verified"] = "checking"
        self._dup_groups = list(self._dup_groups)  # nueva lista: QML relee
        self.resultsChanged.emit()

        def work():
            try:
                return group_by_hash(paths)
            except Exception:  # noqa: BLE001
                log.exception("verify duplicates failed")
                return None

        def done(same_sets) -> None:
            if gen != self._gen:
                return
            # Un borrado mientras se calculaba rehace la lista de grupos: se busca el
            # grupo actual con las mismas rutas (si ya no existe, no hay nada que marcar).
            current = next((g for g in self._dup_groups if g["paths"] == paths), None)
            if current is None:
                return
            if same_sets is None:
                current["verified"] = ""
                self.toast.emit("No se pudo comprobar el contenido de esos archivos", "error")
            else:
                # Tamaño del mayor conjunto de copias idénticas entre sí. Dos parejas
                # distintas (A1=A2, B1=B2) dan 2, no 4: no son todas iguales.
                identical = max((len(g) for g in same_sets), default=0)
                current["sameSets"] = [list(g) for g in same_sets]
                if identical == len(paths):
                    current["verified"] = "same"
                elif identical >= 2:
                    current["verified"] = "partial"
                else:
                    current["verified"] = "different"
            self._dup_groups = list(self._dup_groups)
            self.resultsChanged.emit()

        self.run(work, done, busy="Comprobando contenido de duplicados…")

    # ── limpieza de temporales ───────────────────────────────────────────

    @Slot(list)
    def cleanTemp(self, roots: list) -> None:
        """Borra de forma permanente el contenido de las carpetas temporales indicadas."""
        known = {os.path.normcase(os.path.normpath(p)) for _, p in get_temp_roots()}
        targets = [os.path.normpath(r) for r in roots if os.path.normcase(os.path.normpath(r)) in known]
        if not targets:
            return
        store, gen = self._store, self._gen

        def work():
            deleted, freed, failed = [], 0, 0
            for root in targets:
                result = clean_dir_contents(root)
                deleted += result["deleted"]
                freed += result["freed"]
                failed += result["failed"]
            if store is not None and deleted:
                try:
                    store.remove_files(path for path, _ in deleted)
                except StoreClosedError:
                    pass
            temp = _temp_groups()
            cleaned = {os.path.normcase(t) for t in targets}
            blocked = sorted({
                g["browser"] for g in temp
                if g["browserOpen"] and os.path.normcase(os.path.normpath(g["path"])) in cleaned
            })
            return deleted, freed, failed, blocked, temp

        def done(result) -> None:
            if gen != self._gen:
                return
            deleted, freed, failed, blocked, temp = result
            self._temp = temp
            self._update(tempBytes=float(sum(g["size"] for g in temp)))
            if deleted:
                self._after_removal([(path, size, 1) for path, size in deleted])
            else:
                self.resultsChanged.emit()
            msg = f"{fmt.size(freed)} liberados ({fmt.count(len(deleted))} archivos)"
            if failed:
                msg += f". {fmt.count(failed)} estaban en uso y se han dejado"
            self.toast.emit(msg, "ok" if deleted else "info")
            if blocked:
                names = " y ".join(blocked)
                self.toast.emit(f"Cierra {names} para vaciar del todo su caché: mientras está abierto la bloquea", "info")

        self.run(work, done, busy="Vaciando temporales…")
