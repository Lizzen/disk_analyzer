"""Modelo de la lista de archivos para QML: paginado, filtrado y con marcas."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import (
    Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal, Slot,
)

from . import fmt

PAGE = 200
MAX_KEEP = 3000  # filas que se mantienen al refrescar durante el escaneo

_ROLES = (
    "path", "name", "category", "dir", "size", "sizeText", "when", "frac", "marked",
)
_ROLE_IDS = {name: Qt.UserRole + 1 + i for i, name in enumerate(_ROLES)}

_SORTS = {
    "size": ("size", "desc"),
    "old": ("atime", "asc"),
    "name": ("name", "asc"),
}


class FileListModel(QAbstractListModel):
    totalChanged = Signal()
    marksChanged = Signal()
    loadingChanged = Signal()
    filterChanged = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctl = controller
        self._rows: list[dict] = []
        self._total = 0
        self._max = 1
        self._loading = False
        self._req = 0
        self._marks: dict[str, float] = {}
        self._query = ""
        self._category = ""
        self._sort = "size"
        self._old_only = False
        self._parent = ""
        controller.filesInvalidated.connect(self.refresh)
        controller.pathsRemoved.connect(self._forget_marks)

    # ── Qt model ─────────────────────────────────────────────────────────

    def roleNames(self):
        return {rid: QByteArray(name.encode()) for name, rid in _ROLE_IDS.items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        if role == _ROLE_IDS["marked"]:
            return row["path"] in self._marks
        if role == _ROLE_IDS["frac"]:
            return row["size"] / self._max if self._max else 0.0
        for name, rid in _ROLE_IDS.items():
            if rid == role:
                return row.get(name)
        return None

    def canFetchMore(self, parent=QModelIndex()):
        return not parent.isValid() and not self._loading and len(self._rows) < self._total

    def fetchMore(self, parent=QModelIndex()):
        if self.canFetchMore(parent):
            self._load(offset=len(self._rows), limit=PAGE, append=True)

    # ── propiedades ──────────────────────────────────────────────────────

    @Property(int, notify=totalChanged)
    def total(self):
        return self._total

    @Property(bool, notify=loadingChanged)
    def loading(self):
        return self._loading

    @Property(int, notify=marksChanged)
    def markedCount(self):
        return len(self._marks)

    @Property(float, notify=marksChanged)
    def markedBytes(self):
        return float(sum(self._marks.values()))

    @Property(str, notify=filterChanged)
    def category(self):
        return self._category

    @Property(str, notify=filterChanged)
    def sort(self):
        return self._sort

    @Property(bool, notify=filterChanged)
    def oldOnly(self):
        return self._old_only

    @Property(str, notify=filterChanged)
    def query(self):
        return self._query

    @Property(str, notify=filterChanged)
    def parentPath(self):
        return self._parent

    # ── filtros ──────────────────────────────────────────────────────────

    @Slot(str)
    def setQuery(self, text: str) -> None:
        if text != self._query:
            self._query = text
            self._filters_changed()

    @Slot(str)
    def setCategory(self, category: str) -> None:
        if category != self._category:
            self._category = category
            self._filters_changed()

    @Slot(str)
    def setSort(self, sort: str) -> None:
        if sort in _SORTS and sort != self._sort:
            self._sort = sort
            self._filters_changed()

    @Slot(str)
    def setParentPath(self, path: str) -> None:
        """Limita la lista a una carpeta (y sus subcarpetas); "" = todo el disco."""
        if path != self._parent:
            self._parent = path
            self._filters_changed()

    @Slot(bool)
    def setOldOnly(self, value: bool) -> None:
        if value != self._old_only:
            self._old_only = value
            self._filters_changed()

    def _filters_changed(self) -> None:
        self.filterChanged.emit()
        self._load(offset=0, limit=PAGE, append=False, reset=True)

    @Slot()
    def refresh(self) -> None:
        if self._ctl.store is None:
            self._apply([], 0, append=False, reset=True)
            return
        keep = min(max(PAGE, len(self._rows)), MAX_KEEP)
        self._load(offset=0, limit=keep, append=False)

    # ── marcas ───────────────────────────────────────────────────────────

    @Slot(int)
    def toggleMark(self, row: int) -> None:
        if not 0 <= row < len(self._rows):
            return
        item = self._rows[row]
        if item["path"] in self._marks:
            del self._marks[item["path"]]
        else:
            self._marks[item["path"]] = float(item["size"])
        idx = self.index(row)
        self.dataChanged.emit(idx, idx, [_ROLE_IDS["marked"]])
        self.marksChanged.emit()

    @Slot()
    def clearMarks(self) -> None:
        if self._marks:
            self._marks.clear()
            self._emit_all([_ROLE_IDS["marked"]])
            self.marksChanged.emit()

    @Slot(result=list)
    def markedPaths(self) -> list:
        return list(self._marks)

    @Slot(int, result=str)
    def pathAt(self, row: int) -> str:
        return self._rows[row]["path"] if 0 <= row < len(self._rows) else ""

    @Slot(int, result=float)
    def sizeAt(self, row: int) -> float:
        return float(self._rows[row]["size"]) if 0 <= row < len(self._rows) else 0.0

    def _forget_marks(self, paths: list) -> None:
        gone = {os.path.normcase(p) for p in paths}
        before = len(self._marks)
        self._marks = {p: s for p, s in self._marks.items() if os.path.normcase(p) not in gone}
        if len(self._marks) != before:
            self.marksChanged.emit()

    # ── carga ────────────────────────────────────────────────────────────

    def _set_loading(self, value: bool) -> None:
        if value != self._loading:
            self._loading = value
            self.loadingChanged.emit()

    def _load(self, *, offset: int, limit: int, append: bool, reset: bool = False) -> None:
        store = self._ctl.store
        if store is None:
            return
        self._req += 1
        req = self._req
        sort, order = _SORTS[self._sort]
        params = dict(
            offset=offset, limit=limit, query=self._query.strip(), category=self._category,
            parent=self._parent, sort=sort, order=order,
        )
        if self._old_only:
            params["accessed_before"] = int(time.time() - 180 * 86400)
            params["min_size"] = 100 * 1024**2
        self._set_loading(True)

        def work():
            res = store.query(**params)
            now = time.time()
            rows = [
                {
                    "path": f["path"],
                    "name": f["name"],
                    "category": f["category"],
                    "dir": fmt.short_path(f["parent_dir"]),
                    "size": float(f["size"]),
                    "sizeText": fmt.size(f["size"]),
                    "when": fmt.relative(f["mtime"], now),
                }
                for f in res["files"]
            ]
            return rows, int(res["total"])

        def done(result):
            if req != self._req:
                return
            rows, total = result
            self._apply(rows, total, append=append, reset=reset)

        self._ctl.run(work, done)

    def _apply(self, rows: list[dict], total: int, *, append: bool, reset: bool) -> None:
        self._set_loading(False)
        if append:
            if rows:
                start = len(self._rows)
                self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
                self._rows.extend(rows)
                self.endInsertRows()
        elif reset:
            self.beginResetModel()
            self._rows = rows
            self.endResetModel()
        else:
            # Actualización in situ: conserva el scroll y la fila actual.
            old_n, new_n = len(self._rows), len(rows)
            common = min(old_n, new_n)
            if new_n < old_n:
                self.beginRemoveRows(QModelIndex(), new_n, old_n - 1)
                self._rows = self._rows[:new_n]
                self.endRemoveRows()
            self._rows[:common] = rows[:common]
            if common:
                self.dataChanged.emit(self.index(0), self.index(common - 1))
            if new_n > old_n:
                self.beginInsertRows(QModelIndex(), old_n, new_n - 1)
                self._rows.extend(rows[old_n:])
                self.endInsertRows()

        biggest = max((r["size"] for r in self._rows), default=1.0)
        if biggest != self._max:
            self._max = biggest or 1.0
            self._emit_all([_ROLE_IDS["frac"]])
        if total != self._total:
            self._total = total
            self.totalChanged.emit()

    def _emit_all(self, roles: list[int]) -> None:
        if self._rows:
            self.dataChanged.emit(self.index(0), self.index(len(self._rows) - 1), roles)
