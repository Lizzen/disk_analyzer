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

from core.scan_store import ScanStore, StoreClosedError, cleanup_stale_scans, default_scan_dir
from core.scanner import DiskScanner
from core.temp_files import get_temp_roots, scan_temp_dir
from core.trash import _is_protected, open_in_explorer, send_to_recycle_bin

from . import fmt
from .drives import disk_usage, list_drives

log = logging.getLogger("dka.desktop")

SNAPSHOT_EVERY_S = 0.12      # refresco de cifras durante el escaneo
FILES_REFRESH_EVERY_S = 3.0  # refresco de la lista durante el escaneo (sin índices aún)
OLD_AFTER_S = 180 * 86400    # "sin abrir" = 6 meses
OLD_MIN_SIZE = 100 * 1024**2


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
        "categories": [], "cacheBytes": 0.0, "tempBytes": -1.0,
        "dupBytes": 0.0, "dupGroups": 0, "insight": None, "finishedAt": 0.0,
    }


def _categories_list(cats: dict) -> list[dict]:
    items = [
        {"key": k, "bytes": float(v["bytes"]), "files": int(v["files"])}
        for k, v in cats.items() if v["bytes"] > 0
    ]
    return sorted(items, key=lambda c: c["bytes"], reverse=True)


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


class ScanController(QObject):
    infoChanged = Signal()
    drivesChanged = Signal()
    filesInvalidated = Signal()
    pathsRemoved = Signal(list)
    toast = Signal(str, str)  # mensaje, tipo ("ok" | "error")

    _snapshot = Signal(int, object)
    _done = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._io = ThreadPoolExecutor(max_workers=2, thread_name_prefix="dka-io")
        self._lock = threading.Lock()
        self._gen = 0
        self._store: ScanStore | None = None
        self._cancel: threading.Event | None = None
        self._duplicates: dict = {}
        self._info = _empty_info()
        self._drives: list[dict] = []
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

    def run(self, fn: Callable, callback: Callable | None = None) -> None:
        """Ejecuta fn en segundo plano y llama a callback(resultado) en el hilo principal."""
        fut = self._io.submit(fn)
        fut.add_done_callback(lambda f: self._done.emit((callback, f)))

    @Slot(object)
    def _deliver(self, payload) -> None:
        callback, fut = payload
        fut: Future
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

    def _update(self, **changes) -> None:
        self._info = {**self._info, **changes}
        self.infoChanged.emit()

    @property
    def store(self) -> ScanStore | None:
        return self._store

    # ── propiedades QML ──────────────────────────────────────────────────

    @Property("QVariantMap", notify=infoChanged)
    def info(self):
        return self._info

    @Property("QVariantList", notify=drivesChanged)
    def drives(self):
        return self._drives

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
            self._io.submit(self._close_store, old)

    @staticmethod
    def _close_store(store: ScanStore) -> None:
        try:
            store.close(delete=True)
        except Exception:
            log.exception("closing scan store failed")

    def shutdown(self) -> None:
        self._stop_current()
        self._io.shutdown(wait=True, cancel_futures=True)

    def _consume(self, gen, root, q, cancel, store, scanner) -> None:
        cats: dict = defaultdict(lambda: {"files": 0, "bytes": 0})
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
                        entries = msg["entries"]
                        store.add_files(entries)
                        for e in entries:
                            c = cats[e["category"]]
                            c["files"] += 1
                            c["bytes"] += e["size"]
                            total += e["size"]
                            if e["is_cache"]:
                                cache += e["size"]
                        files += len(entries)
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

        if done_msg is None:
            # Cancelado o el escáner terminó sin "done": se conserva lo indexado.
            self._snapshot.emit(gen, {
                "scanning": False, "cancelled": cancel.is_set(), "hasResult": files > 0,
                "files": files, "bytes": float(total), "cacheBytes": float(cache),
                "errors": errors, "elapsed": time.monotonic() - t0,
                "categories": _categories_list(cats), "current": "", "finishedAt": time.time(),
                "_refresh": True,
            })
            return

        try:
            agg = store.aggregate()
            duplicates = done_msg.get("duplicates", {})
            dup_bytes, dup_groups = _duplicate_waste(duplicates)
            self._snapshot.emit(gen, {
                "scanning": False, "hasResult": True, "progress": 1.0, "current": "",
                "files": agg["files"], "bytes": float(agg["bytes"]),
                "cacheBytes": float(agg["cache_bytes"]),
                "categories": _categories_list(agg["categories"]),
                "elapsed": float(done_msg.get("elapsed", time.monotonic() - t0)),
                "errors": int(done_msg.get("errors", errors)),
                "dupBytes": dup_bytes, "dupGroups": dup_groups,
                "finishedAt": time.time(), "_duplicates": duplicates, "_refresh": True,
            })
            insight = _compute_insight(store)
            temp = sum(scan_temp_dir(label, path)["total_size"] for label, path in get_temp_roots())
            self._snapshot.emit(gen, {"insight": insight, "tempBytes": float(temp)})
        except StoreClosedError:
            return

    @Slot(int, object)
    def _apply_snapshot(self, gen: int, data: dict) -> None:
        if gen != self._gen:
            return
        refresh = data.pop("_refresh", False)
        if "_duplicates" in data:
            self._duplicates = data.pop("_duplicates")
        self._update(**data)
        if refresh:
            self.filesInvalidated.emit()

    # ── acciones sobre archivos ──────────────────────────────────────────

    @Slot(str)
    def openInExplorer(self, path: str) -> None:
        if path:
            open_in_explorer(os.path.normpath(path))

    @Slot(list)
    def trashPaths(self, paths: list) -> None:
        if self._info["scanning"]:
            self.toast.emit("Espera a que termine el análisis para borrar archivos", "error")
            return
        store, gen = self._store, self._gen
        if store is None or not paths:
            return

        def work():
            moved, freed, errors = [], 0, []
            for raw in paths:
                path = os.path.normpath(str(raw))
                if _is_protected(path):
                    errors.append(f"{os.path.basename(path)} es un archivo protegido del sistema")
                    continue
                ok, err = send_to_recycle_bin(path)
                if not ok:
                    errors.append(err or f"No se pudo mover {os.path.basename(path)}")
                    continue
                _, size = store.remove_path_measured(path)
                moved.append(path)
                freed += size
            return moved, freed, errors, store.aggregate(), _compute_insight(store)

        def done(result) -> None:
            if gen != self._gen:
                return
            moved, freed, errors, agg, insight = result
            if moved:
                gone = {os.path.normcase(p) for p in moved}
                self._duplicates = {
                    k: kept for k, v in self._duplicates.items()
                    if len(kept := [p for p in v if os.path.normcase(p) not in gone]) > 1
                }
                dup_bytes, dup_groups = _duplicate_waste(self._duplicates)
                usage = disk_usage(self._info["root"]) or {}
                self._update(
                    files=agg["files"], bytes=float(agg["bytes"]),
                    cacheBytes=float(agg["cache_bytes"]),
                    categories=_categories_list(agg["categories"]),
                    dupBytes=dup_bytes, dupGroups=dup_groups, insight=insight,
                    diskUsed=usage.get("used", self._info["diskUsed"]),
                    diskFree=usage.get("free", self._info["diskFree"]),
                )
                self.pathsRemoved.emit(moved)
                self.filesInvalidated.emit()
                self.refreshDrives()
                noun = "elemento" if len(moved) == 1 else "elementos"
                self.toast.emit(f"{len(moved)} {noun} en la papelera, {fmt.size(freed)} liberados", "ok")
            if errors:
                extra = f" (y {len(errors) - 1} más)" if len(errors) > 1 else ""
                self.toast.emit(errors[0] + extra, "error")

        self.run(work, done)
