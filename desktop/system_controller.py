"""Información del sistema para la sección "Sistema": equipo, CPU, RAM, GPU,
discos físicos y procesos (reutiliza core.system_info, igual que la API web)."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from core import system_info

log = logging.getLogger("dka.desktop")

PROCESS_LIMIT = 60


class SystemController(QObject):
    changed = Signal()
    liveChanged = Signal()
    _result = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._io = ThreadPoolExecutor(max_workers=3, thread_name_prefix="dka-sys")
        self._info: dict = {}
        self._disks: list = []
        self._procs: list = []
        self._loading: set[str] = set()
        self._live = {"cpu": 0.0, "perCore": [], "ram": 0.0, "ramUsed": 0.0, "ramTotal": 0.0}
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._sample)
        self._result.connect(self._apply)

    # ── propiedades ──────────────────────────────────────────────────────

    @Property("QVariantMap", notify=changed)
    def info(self):
        return self._info

    @Property("QVariantList", notify=changed)
    def disks(self):
        return self._disks

    @Property("QVariantList", notify=changed)
    def processes(self):
        return self._procs

    @Property(bool, notify=changed)
    def loading(self):
        return bool(self._loading)

    @Property("QVariantMap", notify=liveChanged)
    def live(self):
        return self._live

    # ── carga ────────────────────────────────────────────────────────────

    @Slot()
    def refresh(self) -> None:
        """Carga todo (WMI/PowerShell tarda unos segundos)."""
        self._load("info", system_info.get_system_info)
        self._load("disks", system_info.get_disk_health)
        self.refreshProcesses()

    @Slot()
    def refreshProcesses(self) -> None:
        # Solo nombre, PID y memoria: es lo que muestra la página (3 veces más rápido)
        self._load("procs", lambda: system_info.get_processes(detailed=False))

    @Slot()
    def prefetch(self) -> None:
        """Carga en segundo plano equipo y discos (no cambian) para que la página
        Sistema aparezca ya rellena cuando se abra."""
        if not self._info:
            self._load("info", system_info.get_system_info)
        if not self._disks:
            self._load("disks", system_info.get_disk_health)

    def _load(self, kind: str, fn) -> None:
        if kind in self._loading:
            return
        self._loading.add(kind)
        self.changed.emit()
        fut = self._io.submit(fn)
        fut.add_done_callback(lambda f: self._result.emit(kind, f))

    @Slot(str, object)
    def _apply(self, kind: str, fut) -> None:
        self._loading.discard(kind)
        try:
            data = fut.result()
        except Exception:
            log.exception("system info %s failed", kind)
            data = {}
        if kind == "info":
            self._info = data or {}
        elif kind == "disks":
            self._disks = list((data or {}).get("disks", []))
        elif kind == "procs":
            procs = (data or {}).get("processes", [])
            self._procs = [
                {**p, "mem": float(p.get("mem", 0))} for p in procs[:PROCESS_LIMIT]
            ]
        self.changed.emit()

    # ── uso en vivo (barato: psutil) ─────────────────────────────────────

    @Slot(bool)
    def setActive(self, active: bool) -> None:
        """La página está visible: muestrea CPU y RAM cada 2 s."""
        if active:
            self.prefetch()            # no repite lo ya cargado ni lo que está cargándose
            self.refreshProcesses()    # los procesos sí cambian: se leen en cada visita
            self._sample()
            self._timer.start()
        else:
            self._timer.stop()

    def _sample(self) -> None:
        try:
            import psutil

            vm = psutil.virtual_memory()
            self._live = {
                "cpu": float(psutil.cpu_percent(interval=None)),
                "perCore": [float(x) for x in psutil.cpu_percent(interval=None, percpu=True)],
                "ram": float(vm.percent),
                "ramUsed": float(vm.used),
                "ramTotal": float(vm.total),
            }
            self.liveChanged.emit()
        except Exception:
            log.exception("psutil sample failed")

    def shutdown(self) -> None:
        self._timer.stop()
        self._io.shutdown(wait=False, cancel_futures=True)
