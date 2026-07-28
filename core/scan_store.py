"""Índice SQLite temporal para el último escaneo completo."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Iterable


_SORT_COLUMNS = {
    "name": "name COLLATE NOCASE",
    "size": "size",
    "mtime": "mtime",
    "atime": "atime",
    "category": "category COLLATE NOCASE",
    "extension": "extension COLLATE NOCASE",
    "path": "path COLLATE NOCASE",
}


def default_scan_dir() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    return root / "DiskAnalyzer" / "scans"


class ScanStore:
    """Almacena todos los archivos de un escaneo sin cargar el índice en RAM."""

    def __init__(self, scan_id: str, root_path: str, base_dir: Path | None = None):
        if not scan_id or any(c not in "0123456789abcdef-" for c in scan_id.lower()):
            raise ValueError("scan_id no válido")
        self.scan_id = scan_id
        self.root_path = root_path
        self.base_dir = Path(base_dir or default_scan_dir())
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.base_dir / f"{scan_id}.sqlite3"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS files (
                path TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                size INTEGER NOT NULL,
                category TEXT NOT NULL,
                extension TEXT NOT NULL,
                is_cache INTEGER NOT NULL,
                parent_dir TEXT NOT NULL,
                mtime INTEGER NOT NULL,
                atime INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_files_size ON files(size DESC);
            CREATE INDEX IF NOT EXISTS idx_files_name ON files(name COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_files_category ON files(category);
            CREATE INDEX IF NOT EXISTS idx_files_cache ON files(is_cache);
            CREATE INDEX IF NOT EXISTS idx_files_parent ON files(parent_dir);
            """
        )
        self._conn.commit()

    def add_files(self, entries: Iterable[dict]) -> None:
        rows = [
            (
                str(e.get("path", "")),
                str(e.get("name", "")),
                int(e.get("size", 0)),
                str(e.get("category", "Otros")),
                str(e.get("extension", "")),
                1 if e.get("is_cache", False) else 0,
                str(e.get("parent_dir", "")),
                int(e.get("mtime", 0)),
                int(e.get("atime", 0)),
            )
            for e in entries
            if e.get("path")
        ]
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO files
                (path, name, size, category, extension, is_cache, parent_dir, mtime, atime)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            self._conn.commit()

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM files").fetchone()
        return int(row["n"])

    def query(
        self,
        *,
        offset: int = 0,
        limit: int = 1000,
        query: str = "",
        category: str = "",
        cache: bool | None = None,
        parent: str = "",
        min_size: int = 0,
        accessed_before: int = 0,
        sort: str = "size",
        order: str = "desc",
    ) -> dict:
        clauses: list[str] = []
        params: list[object] = []
        if query:
            clauses.append("(name LIKE ? ESCAPE '\\' OR path LIKE ? ESCAPE '\\')")
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.extend([f"%{escaped}%", f"%{escaped}%"])
        if category:
            clauses.append("category = ?")
            params.append(category)
        if cache is not None:
            clauses.append("is_cache = ?")
            params.append(1 if cache else 0)
        if min_size > 0:
            clauses.append("size >= ?")
            params.append(int(min_size))
        if accessed_before > 0:
            clauses.append("(atime = 0 OR atime <= ?)")
            params.append(int(accessed_before))
        if parent:
            clauses.append("(parent_dir = ? OR parent_dir LIKE ? ESCAPE '\\')")
            escaped_parent = parent.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.extend([parent, f"{escaped_parent}{os.sep}%"])

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        sort_sql = _SORT_COLUMNS.get(sort, _SORT_COLUMNS["size"])
        order_sql = "ASC" if order.lower() == "asc" else "DESC"
        offset = max(0, int(offset))
        limit = max(1, int(limit))

        with self._lock:
            total_row = self._conn.execute(
                f"SELECT COUNT(*) AS n FROM files{where}", params
            ).fetchone()
            rows = self._conn.execute(
                f"""
                SELECT path, name, size, category, extension, is_cache,
                       parent_dir, mtime, atime
                FROM files{where}
                ORDER BY {sort_sql} {order_sql}, path COLLATE NOCASE ASC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

        files = [dict(row) for row in rows]
        for item in files:
            item["is_cache"] = bool(item["is_cache"])
        return {
            "scan_id": self.scan_id,
            "root": self.root_path,
            "offset": offset,
            "limit": limit,
            "total": int(total_row["n"]),
            "files": files,
        }

    def all_files(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT path, name, size, category, extension, is_cache,
                       parent_dir, mtime, atime
                FROM files
                """
            ).fetchall()
        files = [dict(row) for row in rows]
        for item in files:
            item["is_cache"] = bool(item["is_cache"])
        return files

    def close(self, *, delete: bool = False) -> None:
        with self._lock:
            self._conn.close()
        if delete:
            for suffix in ("", "-wal", "-shm"):
                candidate = Path(f"{self.path}{suffix}")
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass
