"""Índice SQLite temporal para el último escaneo completo."""

from __future__ import annotations

import os
import sys
import re
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable
from urllib.parse import quote


_SORT_COLUMNS = {
    "name": "name COLLATE NOCASE",
    "size": "size",
    "mtime": "mtime",
    "atime": "atime",
    "category": "category COLLATE NOCASE",
    "extension": "extension COLLATE NOCASE",
    "path": "path COLLATE NOCASE",
}

_ROW_COLUMNS = (
    "path, name, size, category, extension, is_cache, parent_dir, mtime, atime"
)

# Nombre de fichero que genera ScanStore: "<scan_id>.sqlite3" (+ "-wal"/"-shm").
_SCAN_FILE_RE = re.compile(r"^[0-9a-f-]+\.sqlite3(?:-wal|-shm)?$", re.IGNORECASE)

# En Windows las rutas no distinguen mayúsculas/minúsculas.
_CASE_INSENSITIVE_PATHS = os.name == "nt"

# Carácter de escape para LIKE. No usamos "\" porque es el separador de rutas
# en Windows y convertiría "\%" en un porcentaje literal.
_LIKE_ESCAPE = "!"

# Función SQL con la semántica de str.lower() de Python. lower()/NOCASE/LIKE
# de SQLite solo pliegan ASCII, así que "Á" y "á" serían distintos.
_PY_LOWER = "py_lower"

# Lectores: varias conexiones de solo lectura (WAL permite leer en paralelo con
# el escritor). Se reutilizan hasta este número de conexiones ociosas.
_MAX_IDLE_READERS = 4
# Espera de SQLite ante SQLITE_BUSY (segundos).
_BUSY_TIMEOUT_S = 5.0
# close() espera como mucho esto a que terminen las lecturas interrumpidas.
_CLOSE_WAIT_S = 2.0

DAY = 86400
TIMELINE_LABELS = (
    "Última semana",
    "Último mes",
    "Último año",
    "1–3 años",
    "Más de 3 años",
    "Sin fecha",
)
_TIMELINE_TOP_FILES = 5


class StoreClosedError(RuntimeError):
    """El índice se cerró (p. ej. empezó otro escaneo) mientras se usaba."""


def _py_lower(value):
    return value.lower() if isinstance(value, str) else value


def default_scan_dir() -> Path:
    if sys.platform != "win32":
        from core.linux.paths import scan_dir
        return scan_dir()          # ~/.cache/DiskAnalyzer/scans
    root = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    return root / "DiskAnalyzer" / "scans"


def _escape_like(value: str) -> str:
    return (
        value.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
        .replace("%", f"{_LIKE_ESCAPE}%")
        .replace("_", f"{_LIKE_ESCAPE}_")
    )


def _dir_prefix(path: str) -> str:
    """Ruta con separador final (no lo duplica si ya lo tiene, p. ej. 'C:\\')."""
    if path.endswith(os.sep) or (os.altsep and path.endswith(os.altsep)):
        return path
    return path + os.sep


def _path_equals(column: str, value: str) -> tuple[str, list]:
    if _CASE_INSENSITIVE_PATHS:
        return f"{column} = ? COLLATE NOCASE", [value]
    return f"{column} = ?", [value]


def _path_startswith(column: str, prefix: str) -> tuple[str, list]:
    if _CASE_INSENSITIVE_PATHS:
        return f"{column} LIKE ? ESCAPE '{_LIKE_ESCAPE}'", [_escape_like(prefix) + "%"]
    return f"substr({column}, 1, ?) = ?", [len(prefix), prefix]


def _strip_trailing_sep(path: str) -> str:
    """Quita el separador final salvo en raíces ('C:\\', '/'), donde es significativo."""
    seps = os.sep + (os.altsep or "")
    stripped = path.rstrip(seps)
    if not stripped or stripped.endswith(":"):
        return path
    return stripped


def _like_fold_pattern(value: str) -> str:
    """Patrón LIKE (escapado, sin '%' final) que acepta, como mínimo, toda
    cadena `s` con ``s.lower().startswith(value.lower())``.

    Es el filtro previo nativo (barato) de la comparación exacta con
    py_lower; debe ser conservador (nunca descartar una coincidencia real).
    Se construye sobre value.lower(): LIKE ya pliega ASCII; los caracteres no
    ASCII pasan a '_' (un carácter cualquiera) y también 'k', porque el signo
    Kelvin (U+212A) se convierte en 'k'. 'İ' (U+0130) es el único carácter
    cuya minúscula tiene dos caracteres ("i" + U+0307) y, con el Kelvin, el
    único no ASCII cuya minúscula empieza por ASCII. Por eso:

    * Se corta antes de "i" + U+0307 del patrón (puede venir de 'İ').
    * Una 'İ' de la fila solo puede alinearse con una "i" del patrón que sea
      la última (si no, tras ella el patrón tendría que seguir con U+0307 y ya
      se habría cortado): esa "i" final pasa a '_' (p. ej. el prefijo
      ``C:\\Users\\Bi`` debe aceptar la fila ``C:\\Users\\Bİ\\a.exe``).
    """
    lowered = value.lower()
    cut = lowered.find("i\u0307")
    if cut >= 0:
        lowered = lowered[:cut]
    chars = [
        "_" if (not char.isascii() or char == "k") else _escape_like(char)
        for char in lowered
    ]
    if lowered.endswith("i"):
        chars[-1] = "_"
    return "".join(chars)


def _same_or_under(column: str, path: str) -> tuple[str, list]:
    """Cláusula: column es exactamente path o está dentro de la carpeta path.

    En Windows la comparación no distingue mayúsculas. NOCASE/LIKE de SQLite
    solo pliegan ASCII: bastan (con SQL nativo) mientras la ruta sea ASCII, y
    aciertan siempre con la ruta tal cual está en el índice (lo habitual: la
    ruta que el usuario pulsa sale del propio índice). Si la ruta tiene letras
    no ASCII se añade una comparación con str.lower() de Python (``py_lower``),
    filtrada antes con un LIKE nativo (``_like_fold_pattern``) para que la
    función solo se evalúe en las pocas filas candidatas. Casos no ASCII
    válidos: borrar ``C:\\Users\\Ángel\\x`` con filas ``C:\\USERS\\ÁNGEL\\x\\...``.
    También se añade si la ruta tiene una "k": una fila con el signo Kelvin
    (U+212A, cuya minúscula es "k") no la casa ningún NOCASE/LIKE nativo.
    """
    path = _strip_trailing_sep(path)
    prefix = _dir_prefix(path)
    eq_sql, eq_params = _path_equals(column, path)
    under_sql, under_params = _path_startswith(column, prefix)
    clauses = [eq_sql, under_sql]
    params = [*eq_params, *under_params]
    if _CASE_INSENSITIVE_PATHS and (not path.isascii() or "k" in path.lower()):
        lower_prefix = prefix.lower()
        # py_lower(col) || sep empieza por "<ruta>" + sep  <=>  col es la ruta
        # o cuelga de ella (una sola llamada a la función por fila).
        clauses.append(
            f"({column} LIKE ? ESCAPE '{_LIKE_ESCAPE}' AND "
            f"substr({_PY_LOWER}({column}) || ?, 1, ?) = ?)"
        )
        params.extend(
            [_like_fold_pattern(path) + "%", os.sep, len(lower_prefix), lower_prefix]
        )
    return f"({' OR '.join(clauses)})", params


def _timeline_bucket_sql() -> str:
    # Índices de TIMELINE_LABELS. El parámetro es "now" (repetido 4 veces).
    return (
        "CASE WHEN mtime IS NULL OR mtime <= 0 THEN 5 "
        f"WHEN ? - mtime < {7 * DAY} THEN 0 "
        f"WHEN ? - mtime < {30 * DAY} THEN 1 "
        f"WHEN ? - mtime < {365 * DAY} THEN 2 "
        f"WHEN ? - mtime < {3 * 365 * DAY} THEN 3 "
        "ELSE 4 END"
    )


def _readonly_uri(path: Path) -> str:
    """URI SQLite ``file:`` de solo lectura (``mode=ro``) para ``path``.

    Con mode=ro, sqlite3.connect falla si el fichero no existe en lugar de
    crear una base vacía. Se construye a mano (y no con Path.as_uri()) porque
    as_uri() genera ``file://servidor/...`` para rutas UNC y SQLite rechaza
    las URI con autoridad: aquí la autoridad siempre va vacía
    (``file:///C:/...`` o ``file:////servidor/recurso/...``). quote() escapa
    '%', '#', '?', espacios y caracteres no ASCII (UTF-8), que SQLite decodifica.
    """
    absolute = os.path.abspath(os.fspath(path))
    if os.sep != "/":
        absolute = absolute.replace(os.sep, "/")
    if os.altsep and os.altsep != "/":
        absolute = absolute.replace(os.altsep, "/")
    if not absolute.startswith("/"):
        absolute = "/" + absolute  # "C:/x" -> "/C:/x"
    return f"file://{quote(absolute, safe='/:')}?mode=ro"


def _rows_to_dicts(rows) -> list[dict]:
    files = [dict(row) for row in rows]
    for item in files:
        item["is_cache"] = bool(item["is_cache"])
    return files


def cleanup_stale_scans(
    base_dir: Path | None = None,
    *,
    keep: Iterable[str | Path] = (),
    min_age_seconds: float = 600,
    now: float | None = None,
) -> int:
    """Borra índices de escaneos anteriores que quedaron huérfanos.

    Solo toca ficheros con el patrón de nombre de ScanStore, ignora los
    modificados recientemente (otra instancia podría estar usándolos) y los
    que no se pueden borrar (bloqueados en Windows). Devuelve cuántos borró.
    """
    directory = Path(base_dir or default_scan_dir())
    if not directory.is_dir():
        return 0
    now = time.time() if now is None else now
    keep_names: set[str] = set()
    for item in keep:
        name = Path(item).name
        keep_names.update({name, f"{name}-wal", f"{name}-shm"})
    keep_names = {n.lower() for n in keep_names}

    removed = 0
    try:
        candidates = list(directory.iterdir())
    except OSError:
        return 0
    for candidate in candidates:
        name = candidate.name
        if not _SCAN_FILE_RE.match(name) or name.lower() in keep_names:
            continue
        try:
            if not candidate.is_file():
                continue
            if now - candidate.stat().st_mtime < min_age_seconds:
                continue
            candidate.unlink()
            removed += 1
        except OSError:
            continue
    return removed


_TABLE_SQL = """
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
"""

# Carga masiva: sin clave primaria. Insertar en un B-tree de rutas en orden
# aleatorio es lo más caro de la carga (≈10× más lento); el índice único sobre
# la ruta se crea al final, de una vez, en finish_bulk().
_BULK_TABLE_SQL = _TABLE_SQL.replace("path TEXT PRIMARY KEY", "path TEXT NOT NULL")

_PATH_INDEX_SQL = "CREATE UNIQUE INDEX IF NOT EXISTS ux_files_path ON files(path)"

_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_files_size ON files(size DESC);
CREATE INDEX IF NOT EXISTS idx_files_name ON files(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_files_category ON files(category);
CREATE INDEX IF NOT EXISTS idx_files_cache ON files(is_cache);
CREATE INDEX IF NOT EXISTS idx_files_parent ON files(parent_dir);
CREATE INDEX IF NOT EXISTS idx_files_ext ON files(lower(extension));
"""


class ScanStore:
    """Almacena todos los archivos de un escaneo sin cargar el índice en RAM.

    Concurrencia: las escrituras (add_files, remove_path) se serializan sobre
    una única conexión. Las lecturas usan conexiones propias de solo lectura
    (un pequeño pool); en modo WAL no bloquean al escritor ni entre sí, así que
    una consulta lenta (p. ej. /api/risks) no deja esperando a /files.

    Las lecturas de varias sentencias (query, timeline, summarize) van dentro
    de una transacción de lectura explícita: ven una única instantánea aunque
    el escritor confirme entre medias.

    Tras close() cualquier operación lanza StoreClosedError; close() interrumpe
    las lecturas en curso y no espera indefinidamente.
    """

    def __init__(
        self, scan_id: str, root_path: str, base_dir: Path | None = None, *, bulk: bool = False
    ):
        if not scan_id or any(c not in "0123456789abcdef-" for c in scan_id.lower()):
            raise ValueError("scan_id no válido")
        self.scan_id = scan_id
        self.root_path = root_path
        self.base_dir = Path(base_dir or default_scan_dir())
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.base_dir / f"{scan_id}.sqlite3"
        self._write_lock = threading.RLock()
        # Protege _closed, los pools de lectores y _delete_pending.
        self._state = threading.Condition(threading.Lock())
        self._closed = False
        self._delete_pending = False
        self._idle_readers: list[sqlite3.Connection] = []
        self._busy_readers: set[sqlite3.Connection] = set()
        # Lectores que pasaron la comprobación de _closed y aún están abriendo
        # su conexión: close(delete=True) también los espera.
        self._connecting = 0
        self._conn = self._connect()
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_BULK_TABLE_SQL if bulk else _TABLE_SQL)
        self._bulk = bulk
        if bulk:
            # Carga masiva: el índice es una caché desechable (se borra al cerrar),
            # así que no hace falta sincronizar con disco en cada lote, y los
            # índices secundarios se crean de una vez en finish_bulk(), mucho
            # más rápido que mantenerlos fila a fila.
            self._conn.execute("PRAGMA synchronous=OFF")
            self._conn.execute("PRAGMA cache_size=-131072")
            self._conn.execute("PRAGMA temp_store=MEMORY")
        else:
            self._conn.executescript(_INDEX_SQL)
        self._conn.commit()

    # ── Conexiones ───────────────────────────────────────────────────────────

    def _connect(self, *, readonly: bool = False) -> sqlite3.Connection:
        if readonly:
            # mode=ro: si close(delete=True) ya borró el índice, conectar falla
            # en vez de recrear un <id>.sqlite3 vacío y huérfano.
            conn = sqlite3.connect(
                _readonly_uri(self.path), uri=True,
                timeout=_BUSY_TIMEOUT_S, check_same_thread=False,
            )
        else:
            conn = sqlite3.connect(self.path, timeout=_BUSY_TIMEOUT_S, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.create_function(_PY_LOWER, 1, _py_lower, deterministic=True)
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        return conn

    def _closed_error(self) -> StoreClosedError:
        return StoreClosedError(f"scan store {self.scan_id} is closed")

    @contextmanager
    def _writer(self):
        with self._write_lock:
            # close() toma este mismo lock antes de cerrar la conexión, así que
            # una escritura que ya empezó termina antes del cierre.
            if self._closed:
                raise self._closed_error()
            yield self._conn

    @contextmanager
    def _reader(self):
        with self._state:
            if self._closed:
                raise self._closed_error()
            conn = self._idle_readers.pop() if self._idle_readers else None
            if conn is None:
                self._connecting += 1
            else:
                self._busy_readers.add(conn)
        if conn is None:
            conn = self._open_reader()
        try:
            yield conn
        except sqlite3.Error as exc:
            # close() interrumpe las lecturas en curso ("interrupted").
            if self._closed:
                raise self._closed_error() from exc
            raise
        finally:
            self._release_reader(conn)

    def _open_reader(self) -> sqlite3.Connection:
        """Abre una conexión de lectura nueva (con _connecting ya incrementado)."""
        conn = None
        error: BaseException | None = None
        try:
            conn = self._connect(readonly=True)
        except BaseException as exc:  # noqa: BLE001 - se relanza abajo
            error = exc
        with self._state:
            self._connecting -= 1
            closed = self._closed
            if conn is not None and not closed:
                self._busy_readers.add(conn)
        if conn is not None and not closed:
            return conn
        if conn is not None:
            _close_quietly(conn)
        self._after_reader_gone()
        if closed:
            raise self._closed_error() from error
        assert error is not None
        raise error

    def _no_readers_left(self) -> bool:
        return not self._busy_readers and not self._connecting

    def _after_reader_gone(self) -> None:
        """Si el índice está cerrado y no quedan lectores, avisa a close() y
        hace el borrado pendiente."""
        delete_now = False
        with self._state:
            if self._closed and self._no_readers_left():
                self._state.notify_all()
                delete_now, self._delete_pending = self._delete_pending, False
        if delete_now:
            self._delete_files()

    def _release_reader(self, conn: sqlite3.Connection) -> None:
        if conn.in_transaction:
            # Nunca se devuelve al pool una conexión con una lectura abierta
            # (fijaría una instantánea antigua y el WAL no podría reciclarse).
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
        with self._state:
            self._busy_readers.discard(conn)
            if (
                self._closed
                or conn.in_transaction
                or len(self._idle_readers) >= _MAX_IDLE_READERS
            ):
                _close_quietly(conn)
            else:
                self._idle_readers.append(conn)
        self._after_reader_gone()

    @contextmanager
    def _snapshot(self):
        """Lector dentro de una transacción de lectura: todas sus sentencias
        ven la misma instantánea (WAL) aunque el escritor confirme entre medias.

        Con el control de transacciones por defecto del módulo sqlite3
        (``autocommit == LEGACY_TRANSACTION_CONTROL`` también en Python 3.14)
        no se abren transacciones implícitas para SELECT y un BEGIN explícito
        se respeta. La transacción se termina siempre (ROLLBACK: solo lee),
        también si hay una excepción o close() interrumpe la lectura.
        """
        with self._reader() as conn:
            if self._closed:
                raise self._closed_error()
            conn.execute("BEGIN")
            try:
                yield conn
            finally:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass

    def _fetch(self, conn: sqlite3.Connection, sql: str, params=()) -> list:
        """Ejecuta y consume el resultado entero (no deja la lectura abierta)."""
        if self._closed:
            raise self._closed_error()
        return conn.execute(sql, params).fetchall()

    @property
    def closed(self) -> bool:
        return self._closed

    # ── Escritura ────────────────────────────────────────────────────────────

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
        with self._writer() as conn:
            try:
                conn.executemany(
                    f"""
                    INSERT {"" if self._bulk else "OR REPLACE "}INTO files
                    (path, name, size, category, extension, is_cache, parent_dir, mtime, atime)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                conn.commit()
            except BaseException:
                # Sin esto un fallo a mitad de lote (disco lleno...) dejaría la
                # transacción implícita abierta y el siguiente commit la volcaría.
                conn.rollback()
                raise

    def remove_path_measured(
        self, path: str, *, categories: dict[str, int] | None = None
    ) -> tuple[int, int]:
        """Como remove_path(), pero devuelve (filas borradas, bytes que sumaban).

        La medición y el borrado van en la misma transacción de escritura.
        """
        if not path:
            return 0, 0
        sql, params = _same_or_under("path", path)
        with self._writer() as conn:
            try:
                if categories is None:
                    measured_bytes = conn.execute(
                        f"SELECT COALESCE(SUM(size), 0) AS bytes FROM files WHERE {sql}",
                        params,
                    ).fetchone()["bytes"]
                else:
                    by_category = {
                        row["category"]: row["bytes"] for row in conn.execute(
                            f"SELECT category, SUM(size) AS bytes FROM files WHERE {sql} GROUP BY category",
                            params,
                        )
                    }
                    measured_bytes = sum(by_category.values())
                cur = conn.execute(f"DELETE FROM files WHERE {sql}", params)
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        if categories is not None:
            categories.update(by_category)
        return int(cur.rowcount or 0), int(measured_bytes)

    def remove_path(self, path: str) -> int:
        """Elimina la fila de `path` y, si era carpeta, todas las que cuelgan de ella."""
        return self.remove_path_measured(path)[0]

    def remove_files(self, paths: Iterable[str]) -> int:
        """Quita del índice una lista de archivos (ruta exacta). Devuelve cuántos había."""
        rows = [(str(p),) for p in paths if p]
        if not rows:
            return 0
        with self._writer() as conn:
            try:
                before = conn.total_changes
                conn.executemany("DELETE FROM files WHERE path = ?", rows)
                conn.commit()
                return conn.total_changes - before
            except BaseException:
                conn.rollback()
                raise

    @property
    def bulk(self) -> bool:
        return self._bulk

    def finish_bulk(self) -> None:
        """Termina la carga masiva: índice único de rutas e índices secundarios (idempotente).

        Si una ruta llegó repetida se conserva su última versión, igual que
        hacía INSERT OR REPLACE fuera del modo masivo.
        """
        if not self._bulk:
            return
        with self._writer() as conn:
            try:
                conn.execute(_PATH_INDEX_SQL)
            except sqlite3.IntegrityError:
                conn.execute(
                    "DELETE FROM files WHERE rowid NOT IN (SELECT MAX(rowid) FROM files GROUP BY path)"
                )
                conn.execute(_PATH_INDEX_SQL)
            conn.executescript(_INDEX_SQL)
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.commit()
            self._bulk = False

    # ── Lectura ──────────────────────────────────────────────────────────────

    def count(self) -> int:
        with self._reader() as conn:
            row = self._fetch(conn, "SELECT COUNT(*) AS n FROM files")[0]
        return int(row["n"])

    @staticmethod
    def _build_where(
        *,
        query: str = "",
        category: str = "",
        cache: bool | None = None,
        parent: str = "",
        min_size: int = 0,
        accessed_before: int = 0,
    ) -> tuple[list[str], list[object]]:
        """Filtros comunes de query()/timeline(). Devuelve (cláusulas, parámetros)."""
        clauses: list[str] = []
        params: list[object] = []
        if query:
            clauses.append(
                f"(name LIKE ? ESCAPE '{_LIKE_ESCAPE}' OR path LIKE ? ESCAPE '{_LIKE_ESCAPE}')"
            )
            escaped = _escape_like(query)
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
            sql, extra = _same_or_under("parent_dir", parent)
            clauses.append(sql)
            params.extend(extra)
        return clauses, params

    @staticmethod
    def _where_sql(clauses: list[str]) -> str:
        return f" WHERE {' AND '.join(clauses)}" if clauses else ""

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
        clauses, params = self._build_where(
            query=query,
            category=category,
            cache=cache,
            parent=parent,
            min_size=min_size,
            accessed_before=accessed_before,
        )
        where = self._where_sql(clauses)
        sort_sql = _SORT_COLUMNS.get(sort, _SORT_COLUMNS["size"])
        order_sql = "ASC" if order.lower() == "asc" else "DESC"
        offset = max(0, int(offset))
        limit = max(1, int(limit))

        with self._snapshot() as conn:
            total_row = self._fetch(conn, f"SELECT COUNT(*) AS n FROM files{where}", params)[0]
            rows = self._fetch(
                conn,
                f"""
                SELECT {_ROW_COLUMNS}
                FROM files{where}
                ORDER BY {sort_sql} {order_sql}, path COLLATE NOCASE ASC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            )

        return {
            "scan_id": self.scan_id,
            "root": self.root_path,
            "offset": offset,
            "limit": limit,
            "total": int(total_row["n"]),
            "files": _rows_to_dicts(rows),
        }

    def timeline(
        self,
        *,
        now: int | None = None,
        query: str = "",
        category: str = "",
        cache: bool | None = None,
        parent: str = "",
        min_size: int = 0,
        accessed_before: int = 0,
    ) -> dict:
        """Agrupa todo el índice (filtrado) por antigüedad de modificación."""
        now = int(time.time() if now is None else now)
        clauses, params = self._build_where(
            query=query,
            category=category,
            cache=cache,
            parent=parent,
            min_size=min_size,
            accessed_before=accessed_before,
        )
        where = self._where_sql(clauses)
        bucket_sql = _timeline_bucket_sql()
        bucket_params = [now] * 4

        with self._snapshot() as conn:
            grouped = self._fetch(
                conn,
                f"""
                SELECT {bucket_sql} AS bucket, COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes
                FROM files{where}
                GROUP BY bucket
                """,
                [*bucket_params, *params],
            )
            stats = {int(r["bucket"]): (int(r["n"]), int(r["bytes"])) for r in grouped}

            buckets = []
            for idx, label in enumerate(TIMELINE_LABELS):
                if idx not in stats or stats[idx][0] == 0:
                    continue
                top_clauses = [*clauses, f"({bucket_sql}) = ?"]
                rows = self._fetch(
                    conn,
                    f"""
                    SELECT {_ROW_COLUMNS}
                    FROM files{self._where_sql(top_clauses)}
                    ORDER BY size DESC, path COLLATE NOCASE ASC
                    LIMIT ?
                    """,
                    [*params, *bucket_params, idx, _TIMELINE_TOP_FILES],
                )
                count, total = stats[idx]
                buckets.append(
                    {
                        "label": label,
                        "count": count,
                        "bytes": total,
                        "files": _rows_to_dicts(rows),
                    }
                )

        return {
            "scan_id": self.scan_id,
            "total_count": sum(c for c, _ in stats.values()),
            "total_bytes": sum(b for _, b in stats.values()),
            "buckets": buckets,
        }

    def summarize(
        self,
        *,
        extensions: Iterable[str] | None = None,
        path_prefixes: Iterable[str] | None = None,
        no_extension: bool = False,
        size_above: int = 0,
        top: int = 10,
        exclude_paths: Iterable[str] | None = None,
    ) -> dict:
        """Conteo, bytes y los `top` archivos más grandes que cumplen el filtro.

        - extensions: extensiones admitidas (comparación sin mayúsculas).
        - path_prefixes: la ruta empieza por alguno de ellos, sin distinguir
          mayúsculas con la semántica de Python, también para letras no ASCII:
          equivale a ``path.lower().startswith(prefix.lower())``. Una lista
          vacía no coincide con nada.
        - no_extension: solo archivos sin extensión.
        - size_above: tamaño estrictamente mayor que este valor.
        - exclude_paths: rutas exactas que no cuentan (p. ej. el archivo de
          intercambio de Linux, que no es un archivo sospechoso).
        Memoria acotada por `top`, independientemente del tamaño del índice.

        Rendimiento: el filtro de extensión usa idx_files_ext y el de tamaño
        idx_files_size; la comparación exacta de prefijos (función Python) solo
        se evalúa sobre las filas que ya pasaron esos filtros y un LIKE previo. Las coincidencias se
        ordenan aparte (``ORDER BY +size``) para que SQLite no recorra el
        índice de tamaño completo buscando unas pocas filas.
        """
        clauses: list[str] = []
        params: list[object] = []
        if extensions is not None:
            exts = sorted({e.lower() for e in extensions})
            if not exts:
                return {"count": 0, "bytes": 0, "top": []}
            clauses.append(f"lower(extension) IN ({', '.join('?' * len(exts))})")
            params.extend(exts)
        if no_extension:
            clauses.append("extension = ''")
        if size_above > 0:
            clauses.append("size > ?")
            params.append(int(size_above))
        excluded = sorted(set(exclude_paths or ()))
        if excluded:
            clauses.append(f"path NOT IN ({', '.join('?' * len(excluded))})")
            params.extend(excluded)
        if path_prefixes is not None:
            prefixes = sorted({p.lower() for p in path_prefixes if p})
            if not prefixes:
                return {"count": 0, "bytes": 0, "top": []}
            # Última cláusula y con un LIKE nativo delante: la función Python
            # solo se llama en las filas candidatas que ya cumplen lo anterior.
            clauses.append(
                "("
                + " OR ".join(
                    f"(path LIKE ? ESCAPE '{_LIKE_ESCAPE}' AND "
                    f"substr({_PY_LOWER}(path), 1, ?) = ?)"
                    for _ in prefixes
                )
                + ")"
            )
            for prefix in prefixes:
                params.extend([_like_fold_pattern(prefix) + "%", len(prefix), prefix])
        where = self._where_sql(clauses)

        with self._snapshot() as conn:
            agg = self._fetch(
                conn,
                f"SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes FROM files{where}",
                params,
            )[0]
            rows = self._fetch(
                conn,
                f"""
                SELECT {_ROW_COLUMNS}
                FROM files{where}
                ORDER BY +size DESC, path COLLATE NOCASE ASC
                LIMIT ?
                """,
                [*params, max(0, int(top))],
            )
        return {
            "count": int(agg["n"]),
            "bytes": int(agg["bytes"]),
            "top": _rows_to_dicts(rows),
        }

    def aggregate(self) -> dict:
        """Totales del índice: por categoría y de archivos dentro de carpetas de caché.

        Devuelve ``{"files", "bytes", "cache_files", "cache_bytes",
        "categories": {categoría: {"files", "bytes"}}}``.
        """
        with self._snapshot() as conn:
            rows = self._fetch(
                conn,
                """
                SELECT category, is_cache, COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes
                FROM files
                GROUP BY category, is_cache
                """,
            )
        categories: dict[str, dict[str, int]] = {}
        files = total = cache_files = cache_bytes = 0
        for row in rows:
            n, size = int(row["n"]), int(row["bytes"])
            cat = categories.setdefault(row["category"], {"files": 0, "bytes": 0})
            cat["files"] += n
            cat["bytes"] += size
            files += n
            total += size
            if row["is_cache"]:
                cache_files += n
                cache_bytes += size
        return {
            "files": files,
            "bytes": total,
            "cache_files": cache_files,
            "cache_bytes": cache_bytes,
            "categories": categories,
        }

    def measure_path(self, path: str) -> tuple[int, int]:
        """(número de archivos, bytes) en `path` o dentro de él si es carpeta."""
        if not path:
            return 0, 0
        sql, params = _same_or_under("path", path)
        with self._reader() as conn:
            row = self._fetch(
                conn,
                f"SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes FROM files WHERE {sql}",
                params,
            )[0]
        return int(row["n"]), int(row["bytes"])

    # ── Cierre ───────────────────────────────────────────────────────────────

    def close(self, *, delete: bool = False, wait: float = _CLOSE_WAIT_S) -> None:
        """Cierra el índice (idempotente y seguro con lecturas en curso).

        Las lecturas en curso se interrumpen (reciben StoreClosedError). Si hay
        que borrar los ficheros y alguna lectura no ha soltado su conexión tras
        `wait` segundos, el borrado lo hace la última lectura al terminar.
        """
        with self._state:
            already_closed = self._closed
            self._closed = True
            idle, self._idle_readers = self._idle_readers, []
            for conn in self._busy_readers:
                # interrupt() es seguro desde otro hilo; bajo _state para que
                # no coincida con el close() que hace el hilo lector al soltarla.
                try:
                    conn.interrupt()
                except sqlite3.Error:
                    pass
            for conn in idle:
                _close_quietly(conn)
        if not already_closed:
            with self._write_lock:
                _close_quietly(self._conn)
        if not delete:
            return
        with self._state:
            if not self._no_readers_left():
                self._state.wait_for(self._no_readers_left, timeout=max(0.0, wait))
            if not self._no_readers_left():
                self._delete_pending = True
                return
        self._delete_files()

    def _delete_files(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{self.path}{suffix}")
            try:
                candidate.unlink(missing_ok=True)
            except OSError:
                pass


def _close_quietly(conn: sqlite3.Connection) -> None:
    try:
        conn.close()
    except sqlite3.Error:
        pass
