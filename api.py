import asyncio
import atexit
import itertools
import json
import logging
import queue
import threading
import os
import sys
import time
import uuid
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Optional

# Ensure project root is in path so chatbot/* imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ── Logging ───────────────────────────────────────────────────────────────────
def _resolve_log_dir(environ=os.environ) -> Path:
    """Carpeta del log: DISK_ANALYZER_LOG_DIR si está definida (los tests la
    apuntan a un temporal); si no, %LOCALAPPDATA%\\DiskAnalyzer\\logs."""
    override = environ.get("DISK_ANALYZER_LOG_DIR", "").strip()
    if override:
        return Path(override)
    return Path(environ.get("LOCALAPPDATA", Path.home())) / "DiskAnalyzer" / "logs"


_LOG_DIR = _resolve_log_dir()
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOG_FILE = str(_LOG_DIR / "disk_analyzer.log")
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(_LOG_FILE, encoding="utf-8", mode="a"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("api")
log.info("=" * 60)
log.info("API STARTED — pid=%d", os.getpid())

from core.scanner import DiskScanner
from core.models import ScanResult, FileEntry, FolderNode
from core.scan_store import (
    ScanStore,
    StoreClosedError,
    cleanup_stale_scans,
    default_scan_dir,
    _dir_prefix,
)
from chatbot.providers.registry import LOCAL_PROVIDER_IDS, PROVIDER_IDS, create_provider


def _cleanup_stale_scan_files() -> int:
    """Borra índices SQLite huérfanos de sesiones anteriores (no el actual)."""
    keep = [current_scan_store.path] if current_scan_store else []
    try:
        removed = cleanup_stale_scans(default_scan_dir(), keep=keep)
    except Exception:
        log.exception("cleanup_stale_scans failed")
        return 0
    if removed:
        log.info("Removed %d stale scan index file(s)", removed)
    return removed


def _shutdown_scan_store() -> None:
    """Cierra y borra el índice del escaneo actual (idempotente)."""
    global current_scan_store, current_scan_id, _current_scan_stream
    store = current_scan_store
    _current_scan_stream = None
    current_scan_store = None
    current_scan_id = ""
    if current_cancel_event:
        current_cancel_event.set()
    if store is not None:
        try:
            store.close(delete=True)
        except Exception:
            log.exception("closing scan store on shutdown failed")


@asynccontextmanager
async def _lifespan(_app):
    _cleanup_stale_scan_files()
    try:
        yield
    finally:
        _shutdown_scan_store()


# app_web.py ejecuta uvicorn en un hilo daemon: al cerrar la ventana el proceso
# termina sin pasar por el shutdown de FastAPI, así que también usamos atexit.
atexit.register(_shutdown_scan_store)

app = FastAPI(lifespan=_lifespan)
APP_VERSION = "1.1.0"

app.add_middleware(
    CORSMiddleware,
    # Restringimos CORS a orígenes loopback (localhost/127.0.0.1) en cualquier puerto.
    # Esto sigue funcionando con el puerto dinámico de pywebview, pero evita que
    # páginas web arbitrarias puedan hacer requests cross-origin a la API local.
    allow_origins=[],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    expose_headers=["X-Scan-Id", "X-Scan-Delete-Streamed"],
)


@app.get("/api/health")
def health():
    """Estado mínimo para smoke tests y supervisión del ejecutable."""
    return {
        "ok": True,
        "version": APP_VERSION,
        "frozen": bool(getattr(sys, "frozen", False)),
    }

# ── Estado global ──────────────────────────────────────────────────────────────

current_scan_thread:  Optional[threading.Thread] = None
current_cancel_event: Optional[threading.Event]  = None
last_scan_result:     Optional[ScanResult]        = None   # persiste el último scan
current_scan_store:   Optional[ScanStore]         = None
current_scan_id:      str                         = ""
_current_scan_stream = None

# Protege las mutaciones de last_scan_result (folders, heavy_folders,
# duplicates, files, total_bytes): el bucle de flush del escaneo las modifica
# en el hilo del event loop y los endpoints síncronos (borrado, riesgos,
# exportación) las leen/modifican desde el threadpool.
_scan_result_lock = threading.Lock()

# Serializa la parte en memoria de _forget_deleted_path (borrados simultáneos).
# Así, mientras un borrado calcula fuera de _scan_result_lock, solo el flush
# modifica folders/heavy_folders, y solo añadiendo al final.
# También serializa la lectura y publicación de los archivos para el chat.
_forget_lock = threading.Lock()

# Máximo de entradas de archivo guardadas en last_scan_result para el contexto del chat.
# No afecta al streaming al frontend (que recibe todos los archivos en tiempo real).
_MAX_RESULT_FILES = 50_000


# ── Modelos ────────────────────────────────────────────────────────────────────

_VALID_PROVIDERS = set(PROVIDER_IDS)


class ChatRequest(BaseModel):
    message:       str           = Field(..., min_length=1, max_length=8000)
    provider:      str           = Field("gemini", pattern=r"^(gemini|groq|claude|ollama|lmstudio|llamacpp)$")
    selected_path: str           = Field("", max_length=1000)
    history:       list[dict]    = Field(default_factory=list, max_length=40)
    temperature:   float         = Field(0.7, ge=0.0, le=2.0)
    max_tokens:    int           = Field(1024, ge=10, le=8192)
    image_b64:     Optional[str] = Field(None, max_length=5_000_000)  # ~3.7 MB imagen
    image_mime:    Optional[str] = Field(None, pattern=r"^image/(png|jpeg|webp)$")
    alert_risk:    Optional[dict] = Field(None)  # alerta de riesgo completa del frontend


class ConfigRequest(BaseModel):
    GEMINI_API_KEY:    Optional[str] = Field(None, max_length=500)
    ANTHROPIC_API_KEY: Optional[str] = Field(None, max_length=500)
    GROQ_API_KEY:      Optional[str] = Field(None, max_length=500)
    DEFAULT_PROVIDER:  Optional[str] = Field(None, pattern=r"^(gemini|groq|claude|ollama|lmstudio|llamacpp)?$")
    GEMINI_MODEL:      Optional[str] = Field(None, max_length=100)
    GROQ_MODEL:        Optional[str] = Field(None, max_length=100)
    CLAUDE_MODEL:      Optional[str] = Field(None, max_length=100)
    OLLAMA_MODEL:      Optional[str] = Field(None, max_length=100)
    LM_STUDIO_MODEL:   Optional[str] = Field(None, max_length=200)
    LLAMACPP_MODEL:    Optional[str] = Field(None, max_length=200)
    LLAMACPP_BASE_URL: Optional[str] = Field(None, max_length=300, pattern=r"^((https?://)?[^\s/]+(/[^\s]*)?)?$")


# ── Helpers ────────────────────────────────────────────────────────────────────

def _get_provider(provider_id: str):
    """Instancia el provider solicitado."""
    return create_provider(provider_id)


def _build_scan_result_from_ws_data(data: dict) -> ScanResult:
    """
    Reconstruye un ScanResult a partir del dict acumulado en el WebSocket
    (mensaje 'done' contiene totales; las carpetas/archivos se acumulan en last_scan_result).
    """
    return last_scan_result or ScanResult(root_path="")


class ScanMessageQueue(queue.Queue):
    """Cola acotada que libera al productor cuando el escaneo se cancela."""

    def __init__(self, cancel_event: threading.Event, maxsize: int = 128):
        super().__init__(maxsize=maxsize)
        self._cancel_event = cancel_event

    def put(self, item, block=True, timeout=None):
        while not self._cancel_event.is_set():
            try:
                return super().put(item, block=True, timeout=0.2)
            except queue.Full:
                continue
        return None


class _ScanStream:
    """Coordina las escrituras del flush y los borrados del mismo escaneo."""

    def __init__(self, result: ScanResult, store: ScanStore):
        self.result = result
        self.store = store
        self.lock = threading.Lock()
        self.active = True
        self.deleted_paths: set[str] = set()
        self.deleted_prefixes: tuple[str, ...] = ()
        self.removed_by_ancestor: dict[str, tuple[int, int]] = {}
        self.removed_files = 0
        self.removed_bytes = 0
        self.pending_deletions: list[dict] = []

    def contains_deleted_path(self, path: str) -> bool:
        key = os.path.normcase(path)
        return key in self.deleted_paths or key.startswith(self.deleted_prefixes)

    def count_removed(self, path: str, files: int, size: int) -> None:
        self.removed_files += files
        self.removed_bytes += size
        current = os.path.dirname(os.path.normcase(os.path.normpath(path)))
        while current:
            prev_files, prev_bytes = self.removed_by_ancestor.get(current, (0, 0))
            self.removed_by_ancestor[current] = (prev_files + files, prev_bytes + size)
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent

    def take_deletions(self, *, finish: bool = False) -> list[dict]:
        with self.lock:
            if finish:
                self.active = False
            pending, self.pending_deletions = self.pending_deletions, []
            return pending


def run_scanner(
    path: str,
    q: queue.Queue,
    cancel_event: threading.Event,
    scan_id: str,
):
    log.info("SCANNER THREAD START  path=%s", path)
    scanner = DiskScanner(q, cancel_event, scan_id=scan_id)
    try:
        scanner.scan(path)
        log.info("SCANNER THREAD DONE  path=%s  queue_size=%d", path, q.qsize())
    except Exception as e:
        log.exception("SCANNER THREAD EXCEPTION  path=%s", path)
        q.put({"type": "error", "path": path, "msg": str(e)})


# ── WebSocket: escaneo ─────────────────────────────────────────────────────────

def _is_loopback_origin(origin: str) -> bool:
    """Devuelve True si el Origin viene de loopback (cualquier puerto) o está vacío (pywebview prod)."""
    if not origin:
        return True
    # Permitir cualquier puerto en 127.0.0.1 o localhost (pywebview usa puerto dinámico)
    return origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:")


@app.websocket("/ws/scan")
async def scan_socket(websocket: WebSocket):
    global current_scan_thread, current_cancel_event, last_scan_result
    global current_scan_store, current_scan_id, _current_scan_stream

    origin = websocket.headers.get("origin", "")
    if not _is_loopback_origin(origin):
        await websocket.close(code=1008, reason="Unauthorized origin")
        log.warning("WS rejected non-loopback origin: %s", origin)
        return

    await websocket.accept()
    log.info("WS /ws/scan accepted  client=%s", websocket.client)

    try:
        while True:
            data = await websocket.receive_json()
            command = data.get("action")
            log.info("WS command=%s  action=%s", command, data.get("action"))

            if command == "start":
                path = data.get("path", "C:/")
                # Normalizar y validar que sea una ruta absoluta real
                path = os.path.abspath(path)
                path = os.path.normpath(path)
                if not os.path.isabs(path) or not os.path.exists(path):
                    await websocket.send_json(
                        [
                            {
                                "type": "done",
                                "msg": "Ruta inválida o no existe",
                                "errors": ["Ruta inválida o no existe"],
                            }
                        ]
                    )
                    continue

                if current_cancel_event:
                    log.info("WS cancelling previous scan")
                    current_cancel_event.set()
                if current_scan_thread:
                    # Fuera del event loop: join() bloquearía al resto de peticiones.
                    await asyncio.to_thread(current_scan_thread.join, 1.0)

                previous_store = current_scan_store
                scan_id = uuid.uuid4().hex
                stream = _ScanStream(ScanResult(root_path=path), ScanStore(scan_id, path))
                last_scan_result = stream.result
                current_scan_id = scan_id
                current_scan_store = stream.store
                _current_scan_stream = stream
                if previous_store is not None:
                    # close() puede esperar a una escritura en curso o a que se
                    # suelten lecturas interrumpidas: en un hilo aparte.
                    asyncio.get_running_loop().run_in_executor(
                        None, _close_store_quietly, previous_store
                    )

                current_cancel_event = threading.Event()
                q = ScanMessageQueue(current_cancel_event)
                current_scan_thread = threading.Thread(
                    target=run_scanner,
                    args=(path, q, current_cancel_event, scan_id),
                    daemon=True,
                )
                current_scan_thread.start()
                log.info("WS scanner thread started  path=%s", path)
                asyncio.create_task(
                    flush_queue_to_ws(
                        q,
                        websocket,
                        current_cancel_event,
                        current_scan_thread,
                        last_scan_result,
                        current_scan_store,
                        stream,
                    )
                )

            elif command == "cancel":
                log.info("WS cancel received")
                if current_cancel_event:
                    current_cancel_event.set()

    except WebSocketDisconnect:
        log.warning("WS disconnected — cancelling scan")
        if current_cancel_event:
            current_cancel_event.set()


def _close_store_quietly(store: ScanStore) -> None:
    try:
        store.close(delete=True)
    except Exception:
        log.exception("closing previous scan store failed")


def _sanitize_msg(m: dict) -> dict:
    """
    Convierte el mensaje del scanner a un dict JSON-serializable.
    El problema principal: el mensaje 'done' tiene duplicates con claves tuple (name, size),
    que no son serializables en JSON. Las convertimos a [name, size].
    """
    if m.get("type") != "done":
        return m
    raw_dups = m.get("duplicates", {})
    safe_dups = [
        {"name": k[0], "size": k[1], "paths": v}
        for k, v in raw_dups.items()
    ]
    return {**m, "duplicates": safe_dups}


def _populate_result_files(
    scan_result: ScanResult | None,
    scan_store: ScanStore | None,
) -> bool:
    """Rellena scan_result.files (contexto del chat) con los mayores archivos del índice."""
    if scan_result is None or scan_store is None or scan_store.closed:
        return False
    try:
        with _forget_lock:
            files = scan_store.query(
                limit=_MAX_RESULT_FILES,
                sort="size",
                order="desc",
            )["files"]
            with _scan_result_lock:
                scan_result.files = files
        return True
    except Exception:
        # El índice puede haberse cerrado si empezó otro escaneo entretanto.
        log.warning("could not populate scan_result.files from store", exc_info=True)
        return False


def _apply_folder_msg(scan_result: ScanResult, m: dict) -> None:
    """Aplica un mensaje 'folder'/'heavy_folder'. Llamar con _scan_result_lock."""
    if m.get("type") == "folder":
        path   = m.get("path", "")
        parent = m.get("parent", "")
        size   = m.get("size", 0)
        fc     = m.get("file_count", 0)
        node = scan_result.folders.get(path)
        if node is not None:
            node.size       += size
            node.file_count += fc
        else:
            scan_result.folders[path] = FolderNode(
                path=path,
                name=os.path.basename(path) or path,
                size=size,
                parent=parent,
                file_count=fc,
            )
    else:
        scan_result.heavy_folders.append({
            "path":   m.get("path", ""),
            "name":   m.get("name", ""),
            "parent": m.get("parent", ""),
            "size":   m.get("size", 0),
        })


def _apply_scan_messages(
    msgs: list[dict], scan_result: ScanResult | None, scan_store: ScanStore | None,
    stream: _ScanStream | None,
) -> tuple[list[dict], int]:
    if scan_result is None:
        return msgs, 0

    with stream.lock if stream is not None else nullcontext():
        outgoing = []
        if stream is not None:
            outgoing, stream.pending_deletions = stream.pending_deletions, []
        files = 0
        for message in msgs:
            t = message.get("type")
            if stream is not None and stream.deleted_paths:
                if t == "file_batch":
                    entries = []
                    for entry in message.get("entries", []):
                        path = entry.get("path", "")
                        if stream.contains_deleted_path(path):
                            stream.count_removed(path, 1, entry.get("size", 0))
                        else:
                            entries.append(entry)
                    if not entries:
                        continue
                    message = {**message, "entries": entries}
                elif t in ("folder", "heavy_folder"):
                    path = message.get("path", "")
                    if stream.contains_deleted_path(path):
                        continue
                    removed, size = stream.removed_by_ancestor.get(os.path.normcase(path), (0, 0))
                    if removed:
                        message = {
                            **message,
                            "size": max(0, message.get("size", 0) - size),
                            "file_count": max(0, message.get("file_count", 0) - removed),
                        }
            if t == "file_batch":
                entries = message.get("entries", [])
                files += len(entries)
                if scan_store:
                    scan_store.add_files(entries)
            elif t in ("folder", "heavy_folder"):
                with _scan_result_lock:
                    _apply_folder_msg(scan_result, message)
            outgoing.append(message)
        return outgoing, files


def _finalize_scan_messages(outgoing: list[dict], done_index: int,
                            scan_result: ScanResult | None, stream: _ScanStream | None) -> None:
    message = outgoing[done_index]
    with stream.lock if stream is not None else nullcontext():
        if stream is not None and stream.deleted_paths:
            duplicates = message.get("duplicates", {}).copy()
            _apply_duplicate_changes(
                duplicates, _duplicate_changes(duplicates.items(), stream.contains_deleted_path)
            )
            message = {**message, "duplicates": duplicates}
            for key, removed in (("total_bytes", stream.removed_bytes), ("bytes_scanned", stream.removed_bytes),
                                 ("files_scanned", stream.removed_files)):
                if key in message:
                    message[key] = max(0, message[key] - removed)
            outgoing[done_index:done_index + 1] = [*stream.pending_deletions, message]
            stream.pending_deletions = []
        if scan_result is not None:
            # El borrado puede modificar el resultado mientras se serializa 'done'.
            with _scan_result_lock:
                scan_result.total_bytes = message.get("total_bytes", 0)
                scan_result.elapsed = message.get("elapsed", 0.0)
                scan_result.duplicates = message.get("duplicates", {}).copy()


async def flush_queue_to_ws(
    q: queue.Queue,
    websocket: WebSocket,
    cancel_event: threading.Event,
    scan_thread: threading.Thread | None = None,
    scan_result: ScanResult | None = None,
    scan_store: ScanStore | None = None,
    stream: _ScanStream | None = None,
):
    # Parámetros opcionales para conservar compatibilidad con pruebas y llamadas antiguas.
    scan_result = scan_result or last_scan_result
    scan_store = scan_store or current_scan_store
    populated = False
    try:
        populated = await _flush_queue_loop(
            q, websocket, cancel_event, scan_thread, scan_result, scan_store, stream
        )
    finally:
        if stream is not None:
            pending = await asyncio.to_thread(stream.take_deletions, finish=True)
            if pending:
                try:
                    await websocket.send_json(pending)
                except Exception:
                    log.info("could not send pending scan deletions", exc_info=True)
        # Termine como termine (cancelación, scanner muerto, error raíz o
        # excepción) el contexto del chat refleja lo que hay en el índice.
        # En 'done' ya se rellenó antes de enviar el mensaje.
        if not populated:
            await asyncio.to_thread(_populate_result_files, scan_result, scan_store)


async def _flush_queue_loop(
    q: queue.Queue,
    websocket: WebSocket,
    cancel_event: threading.Event,
    scan_thread: threading.Thread | None,
    scan_result: ScanResult | None,
    scan_store: ScanStore | None,
    stream: _ScanStream | None,
):
    msgs_sent   = 0
    files_sent  = 0
    t_start     = time.time()
    last_log    = t_start

    log.info("FLUSH START")

    while not cancel_event.is_set():
        try:
            if q.empty():
                if stream is not None and stream.pending_deletions:
                    pending = await asyncio.to_thread(stream.take_deletions)
                    if pending:
                        await websocket.send_json(pending)
                # Log periódico cada 5s para saber que el flush sigue vivo
                now = time.time()
                if now - last_log >= 5:
                    log.debug("FLUSH alive  msgs_sent=%d  files_sent=%d  elapsed=%.1fs  queue_empty=True  scanner_alive=%s",
                              msgs_sent, files_sent, now - t_start,
                              scan_thread.is_alive() if scan_thread else "N/A")
                    last_log = now
                # Si el scanner terminó y la queue está vacía, salimos
                if scan_thread and not scan_thread.is_alive() and q.empty():
                    log.warning("FLUSH scanner thread dead but no 'done' msg — queue empty, exiting flush")
                    break
                await asyncio.sleep(0.05)
                continue

            msgs = []
            while not q.empty() and len(msgs) < 500:
                msgs.append(q.get_nowait())

            if msgs:
                types_in_batch = [m.get("type") for m in msgs]
                log.debug("FLUSH batch=%d  types=%s", len(msgs), types_in_batch)

                outgoing, files = await asyncio.to_thread(
                    _apply_scan_messages, msgs, scan_result, scan_store, stream
                )
                files_sent += files
                done_index = next((i for i, msg in enumerate(outgoing) if msg.get("type") == "done"), None)
                if done_index is not None:
                    # Antes de enviar 'done' para que el chat ya lo vea.
                    await asyncio.to_thread(_populate_result_files, scan_result, scan_store)
                    await asyncio.to_thread(_finalize_scan_messages, outgoing, done_index, scan_result, stream)
                if cancel_event.is_set():
                    outgoing = [m for m in outgoing if m.get("type") == "deleted"]
                if outgoing:
                    await websocket.send_json([_sanitize_msg(m) for m in outgoing])
                    msgs_sent += len(outgoing)
                if cancel_event.is_set():
                    return done_index is not None

                for msg in outgoing:
                    if msg.get("type") == "done":
                        log.info("FLUSH complete  total_msgs=%d  files=%d  elapsed=%.1fs",
                                 msgs_sent, files_sent, time.time() - t_start)
                        return True
                    if (
                        msg.get("type") == "error"
                        and scan_result is not None
                        and msg.get("path") == scan_result.root_path
                    ):
                        log.error("FLUSH root error: %s", msg.get("msg"))
                        return False

        except StoreClosedError:
            # Empezó otro escaneo y cerró este índice: este flush ya no aplica.
            log.info("FLUSH scan store closed — exiting")
            break
        except Exception:
            log.exception("FLUSH exception — exiting")
            break

    log.info("FLUSH ended  cancelled=%s  msgs_sent=%d", cancel_event.is_set(), msgs_sent)
    return False


# ── Chat SSE ───────────────────────────────────────────────────────────────────

@app.post("/api/chat")
async def chat(req: ChatRequest):
    """
    Endpoint de chat con streaming SSE.
    Devuelve text/event-stream con chunks de la respuesta del LLM.
    """
    from chatbot.context_builder import build_messages
    from chatbot import config as cfg

    # Seleccionar provider
    pid = req.provider or cfg.DEFAULT_PROVIDER
    try:
        provider = _get_provider(pid)
    except Exception as e:
        log.exception("chat: provider init failed")
        async def _err():
            yield f"data: {json.dumps({'error': 'Error al inicializar el proveedor de IA.'})}\n\n"
        return StreamingResponse(_err(), media_type="text/event-stream")

    # Verificar disponibilidad
    ok, reason = provider.is_available()
    if not ok:
        async def _unavail():
            yield f"data: {json.dumps({'error': reason})}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(_unavail(), media_type="text/event-stream")

    # Validar imagen si se adjunta
    image_b64  = None
    image_mime = None
    if req.image_b64 and req.image_mime:
        import base64 as _b64
        try:
            decoded = _b64.b64decode(req.image_b64, validate=True)
            if len(decoded) > 5 * 1024 * 1024:
                async def _img_too_large():
                    yield f"data: {json.dumps({'error': 'La imagen supera los 5 MB permitidos.'})}\n\n"
                    yield "data: [DONE]\n\n"
                return StreamingResponse(_img_too_large(), media_type="text/event-stream")
            image_b64  = req.image_b64
            image_mime = req.image_mime
        except Exception:
            pass  # imagen inválida — ignorar silenciosamente

    # Si el índice tiene filas pero el contexto aún no (p. ej. escaneo en curso),
    # usamos los archivos más grandes del índice.
    scan = last_scan_result
    if scan is not None and not scan.files:
        await asyncio.to_thread(_populate_result_files, scan, current_scan_store)

    messages = build_messages(
        history=req.history,
        user_input=req.message,
        scan=scan,
        selected_path=req.selected_path,
        image_b64=image_b64,
        image_mime=image_mime,
        alert_risk=req.alert_risk,
    )

    # Streaming en thread aparte (los providers son síncronos)
    chunk_queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_event_loop()

    def _run():
        try:
            def on_chunk(text: str):
                loop.call_soon_threadsafe(chunk_queue.put_nowait, {"chunk": text})
            provider.send(messages, on_chunk=on_chunk,
                          temperature=req.temperature, max_tokens=req.max_tokens)
        except Exception as e:
            log.exception("chat: streaming thread error")
            error = (str(e) or "Error al generar respuesta.") if pid in LOCAL_PROVIDER_IDS else "Error al generar respuesta."
            loop.call_soon_threadsafe(chunk_queue.put_nowait, {"error": error})
        finally:
            loop.call_soon_threadsafe(chunk_queue.put_nowait, None)  # sentinel

    threading.Thread(target=_run, daemon=True).start()

    async def _stream():
        while True:
            item = await chunk_queue.get()
            if item is None:
                yield "data: [DONE]\n\n"
                break
            yield f"data: {json.dumps(item)}\n\n"

    return StreamingResponse(_stream(), media_type="text/event-stream")


# ── Config ─────────────────────────────────────────────────────────────────────

@app.get("/api/config")
def get_config():
    """Devuelve la configuración guardada (sin las API keys completas por seguridad)."""
    from chatbot import config as cfg
    saved = cfg.get_config()
    # Enmascarar keys: mostrar solo si tienen valor
    def _mask(key: str) -> bool:
        return bool(saved.get(key, ""))
    return {
        "has_gemini_key":    _mask("GEMINI_API_KEY"),
        "has_anthropic_key": _mask("ANTHROPIC_API_KEY"),
        "has_groq_key":      _mask("GROQ_API_KEY"),
        "DEFAULT_PROVIDER":  saved.get("DEFAULT_PROVIDER", "gemini"),
        "GEMINI_MODEL":      saved.get("GEMINI_MODEL", cfg.DEFAULT_GEMINI_MODEL),
        "GROQ_MODEL":        saved.get("GROQ_MODEL", cfg.DEFAULT_GROQ_MODEL),
        "CLAUDE_MODEL":      saved.get("CLAUDE_MODEL", cfg.DEFAULT_CLAUDE_MODEL),
        "OLLAMA_MODEL":      saved.get("OLLAMA_MODEL", "llama3.2"),
        "LM_STUDIO_MODEL":   saved.get("LM_STUDIO_MODEL", ""),
        "LLAMACPP_MODEL":    saved.get("LLAMACPP_MODEL", ""),
        "LLAMACPP_BASE_URL": saved.get("LLAMACPP_BASE_URL", ""),
    }


@app.post("/api/config")
def save_config(req: ConfigRequest):
    """Guarda la configuración de API keys y modelos."""
    from chatbot import config as cfg
    keys = {}
    if req.GEMINI_API_KEY    is not None: keys["GEMINI_API_KEY"]    = req.GEMINI_API_KEY
    if req.ANTHROPIC_API_KEY is not None: keys["ANTHROPIC_API_KEY"] = req.ANTHROPIC_API_KEY
    if req.GROQ_API_KEY      is not None: keys["GROQ_API_KEY"]      = req.GROQ_API_KEY

    cfg.set_keys(
        keys=keys,
        default_provider=req.DEFAULT_PROVIDER or "",
        gemini_model=req.GEMINI_MODEL  or "",
        groq_model=req.GROQ_MODEL      or "",
        claude_model=req.CLAUDE_MODEL  or "",
        ollama_model=req.OLLAMA_MODEL  or "",
        # None = no cambiar; "" = volver a modo automático.
        lm_studio_model=req.LM_STUDIO_MODEL,
        llamacpp_model=req.LLAMACPP_MODEL,
        # None = no cambiar; "" = URL por defecto (http://127.0.0.1:9931).
        llamacpp_base_url=req.LLAMACPP_BASE_URL,
    )
    return {"ok": True}


@app.get("/api/providers/status")
def providers_status():
    """Devuelve el estado de disponibilidad de cada provider."""
    from chatbot.config import all_providers_status
    from chatbot.providers.local_http import local_error_code

    status = all_providers_status()
    result = {}
    for pid, (ok, msg) in status.items():
        item = {"available": ok, "reason": msg}
        if not ok and pid in LOCAL_PROVIDER_IDS:
            item["error_code"] = local_error_code(RuntimeError(msg))
        result[pid] = item
    return result


class TestProviderRequest(BaseModel):
    provider: str = Field(
        ...,
        pattern="^(gemini|groq|claude|ollama|lmstudio|llamacpp)$",
        max_length=20,
        description="Proveedor a probar: gemini, groq, claude, ollama, lmstudio o llamacpp.",
    )


@app.post("/api/providers/test")
def test_provider(body: TestProviderRequest):
    """Hace una llamada real mínima al proveedor y devuelve la respuesta."""
    from chatbot.providers.base   import Message

    if body.provider not in _VALID_PROVIDERS:
        return {"ok": False, "response": "", "error": f"Proveedor desconocido: {body.provider}"}

    try:
        p = _get_provider(body.provider)
    except Exception as exc:
        return {"ok": False, "response": "", "error": str(exc)}

    ok, reason = p.is_available()
    if not ok:
        payload = {"ok": False, "response": "", "error": reason}
        if body.provider in LOCAL_PROVIDER_IDS:
            from chatbot.providers.local_http import local_error_code

            payload["error_code"] = local_error_code(RuntimeError(reason))
        return payload

    try:
        reply = p.send(
            messages=[Message(role="user", content="di hola mundo")],
            temperature=0.0,
            max_tokens=10,
        )
        return {"ok": True, "response": reply.strip(), "error": ""}
    except Exception as exc:
        payload = {"ok": False, "response": "", "error": str(exc)}
        if body.provider in LOCAL_PROVIDER_IDS:
            from chatbot.providers.local_http import local_error_code

            payload["error_code"] = local_error_code(exc)
        return payload


@app.get("/api/ollama/models")
def ollama_models():
    """Lista los modelos Ollama instalados localmente."""
    try:
        from chatbot.providers.ollama import OllamaProvider
        provider = OllamaProvider()
        return {"models": provider.list_models(), "ok": True}
    except Exception as e:
        log.warning("ollama_models error: %s", e)
        from chatbot.providers.local_http import local_error_code

        return {
            "models": [],
            "ok": False,
            "error": str(e),
            "error_code": local_error_code(e),
        }


@app.get("/api/lmstudio/models")
def lmstudio_models():
    """Lista los modelos expuestos por el servidor local de LM Studio."""
    try:
        from chatbot.providers.lmstudio import LMStudioProvider
        provider = LMStudioProvider()
        return {"models": provider.list_models(), "ok": True}
    except Exception as e:
        log.warning("lmstudio_models error: %s", e)
        from chatbot.providers.local_http import local_error_code

        return {
            "models": [],
            "ok": False,
            "error": str(e),
            "error_code": local_error_code(e),
        }


@app.get("/api/llamacpp/models")
def llamacpp_models():
    """Lista los modelos de chat expuestos por llama-server (llama.cpp)."""
    try:
        from chatbot import config as cfg
        from chatbot.providers.llamacpp import LlamaCppProvider
        provider = LlamaCppProvider(cfg.LLAMACPP_MODEL)
        return {"models": provider.list_models(), "ok": True, "base_url": provider.base_url}
    except Exception as e:
        log.warning("llamacpp_models error: %s", e)
        from chatbot.providers.local_http import local_error_code

        return {
            "models": [],
            "ok": False,
            "error": str(e),
            "error_code": local_error_code(e),
        }


@app.get("/api/models/{provider_id}")
def cloud_models(provider_id: str):
    """Modelos de chat de un proveedor cloud consultados a su API.

    Sin clave o ante cualquier error devuelve la lista estática del catálogo
    (``source: "static"``) para que la UI siempre tenga opciones válidas.
    """
    from chatbot.model_catalog import CLOUD_MODELS
    from chatbot.providers.registry import CLOUD_PROVIDER_IDS

    if provider_id not in CLOUD_PROVIDER_IDS:
        raise HTTPException(status_code=404, detail="Proveedor cloud desconocido")
    static = list(CLOUD_MODELS.get(provider_id, ()))
    try:
        provider = _get_provider(provider_id)
        ok, reason = provider.is_available()
        if not ok:
            return {"models": static, "ok": False, "source": "static", "error": reason}
        models = provider.list_models()
        if not models:
            return {"models": static, "ok": False, "source": "static",
                    "error": "La API no devolvió modelos de chat."}
        return {"models": models, "ok": True, "source": "api"}
    except Exception as e:
        log.warning("cloud_models(%s) error: %s", provider_id, e)
        return {"models": static, "ok": False, "source": "static", "error": str(e)[:300]}


def _validate_file_path(path: str) -> tuple[bool, str]:
    """
    Valida que una ruta sea segura para operar:
    - No vacía ni demasiado larga
    - Ruta absoluta y normalizada
    - Pertenece a una unidad del sistema reconocida
    Devuelve (ok, error_msg).
    """
    if not path or not isinstance(path, str):
        return False, "path requerido"
    if len(path) > 1000:
        return False, "path demasiado largo"
    norm = os.path.normpath(os.path.abspath(path))
    # Debe ser ruta absoluta
    if not os.path.isabs(norm):
        return False, "path debe ser absoluto"
    # La unidad debe ser una unidad del sistema reconocida
    drive = os.path.splitdrive(norm)[0].upper()
    known = [d.upper() for d in _get_system_drives()]
    if sys.platform == "win32" and drive not in known:
        return False, "unidad no reconocida"
    return True, norm


@app.post("/api/open-in-explorer")
def open_in_explorer_endpoint(body: dict):
    """Abre un archivo/carpeta en el Explorador de Windows."""
    ok, result = _validate_file_path(body.get("path", ""))
    if not ok:
        return {"ok": False, "error": result}
    try:
        from core.trash import open_in_explorer
        open_in_explorer(result)
        return {"ok": True}
    except Exception:
        log.exception("open_in_explorer failed for: %s", result)
        return {"ok": False, "error": "No se pudo abrir en el explorador"}


def _forget_deleted_path(
    path: str, *, stream: _ScanStream | None = None, categories: dict[str, int] | None = None,
) -> tuple[int, int]:
    """
    Quita del índice y de last_scan_result un archivo/carpeta ya borrado del disco
    para que no reaparezca en la lista, la exportación ni los riesgos.
    Devuelve (archivos quitados, bytes que sumaban).

    El archivo ya no existe cuando se llama: los fallos (índice cerrado por un
    escaneo nuevo, etc.) se registran pero no se propagan.
    """
    target = os.path.normcase(path)
    prefix = os.path.normcase(_dir_prefix(path))

    def _under(candidate: str) -> bool:
        key = os.path.normcase(candidate or "")
        return key == target or key.startswith(prefix)

    removed = 0
    removed_bytes = 0
    store = stream.store if stream is not None else current_scan_store
    scan = stream.result if stream is not None else last_scan_result
    if store is not None:
        try:
            if categories is None:
                removed, removed_bytes = store.remove_path_measured(path)
            else:
                removed, removed_bytes = store.remove_path_measured(path, categories=categories)
        except StoreClosedError:
            log.info("scan store closed while forgetting deleted path: %s", path)
            store = None
            removed = removed_bytes = 0
        except Exception:
            log.exception("could not remove deleted path from scan store: %s", path)

    if scan is None:
        return removed, removed_bytes

    with _forget_lock:
        mem_removed, mem_bytes = _forget_in_memory(
            scan, path, _under, removed, removed_bytes, use_memory_counts=store is None
        )
    if store is None:
        removed, removed_bytes = mem_removed, mem_bytes
    return removed, removed_bytes


def _fget(f, key, default=None):
    return f.get(key, default) if isinstance(f, dict) else getattr(f, key, default)


def _split_files(files, under) -> tuple[list, int, int]:
    kept = []
    removed = 0
    removed_bytes = 0
    for f in files:
        if under(_fget(f, "path", "")):
            removed += 1
            removed_bytes += int(_fget(f, "size", 0) or 0)
        else:
            kept.append(f)
    return kept, removed, removed_bytes


def _duplicate_changes(items, under) -> dict:
    """{clave: rutas que quedan, o None si el grupo deja de ser duplicado}."""
    changes = {}
    for key, paths in items:
        kept = [p for p in paths if not under(p)]
        if len(kept) == len(paths):
            continue
        changes[key] = kept if len(kept) >= 2 else None
    return changes


def _apply_duplicate_changes(duplicates: dict, changes: dict) -> None:
    for key, kept in changes.items():
        if kept is None:
            duplicates.pop(key, None)
        elif key in duplicates:
            duplicates[key] = kept


def _forget_in_memory(scan: ScanResult, path: str, under, removed: int,
                      removed_bytes: int, *, use_memory_counts: bool) -> tuple[int, int]:
    """Quita `path` de last_scan_result. Llamar con _forget_lock.

    Para no bloquear el bucle de flush (que toma _scan_result_lock por cada
    mensaje) durante O(archivos + carpetas + duplicados), bajo el lock solo se
    hace una instantánea y luego se aplican los cambios; el recorrido con
    normcase va fuera. Las inserciones concurrentes del flush se respetan:

    * folders/heavy_folders solo crecen por el final (el flush añade; borrar
      solo lo hace esta función, serializada por _forget_lock): lo añadido
      entre la instantánea y la aplicación se revisa bajo el lock (es poco).
    * files/duplicates se sustituyen enteros (_populate_result_files, 'done'):
      si cambió el objeto se recalcula bajo el lock (raro).

    Devuelve (archivos, bytes) quitados de scan.files.
    """
    # 1) Instantánea (breve) bajo el lock.
    with _scan_result_lock:
        files_ref = scan.files
        files_len = len(files_ref)
        folder_keys = list(scan.folders)
        heavy_ref = scan.heavy_folders
        heavy_snapshot = list(heavy_ref)
        dups_ref = scan.duplicates
        dup_items = list(dups_ref.items()) if isinstance(dups_ref, dict) else None

    # 2) Cálculo sin lock.
    kept_files, mem_removed, mem_bytes = _split_files(files_ref, under)
    folders_to_remove = [k for k in folder_keys if under(k)]
    heavy_drop = {
        i for i, h in enumerate(heavy_snapshot)
        if under(h.get("path", "") if isinstance(h, dict) else "")
    }
    dup_changes = _duplicate_changes(dup_items, under) if dup_items is not None else {}

    def _heavy_under(h) -> bool:
        return under(h.get("path", "") if isinstance(h, dict) else "")

    # 3) Aplicación bajo el lock.
    with _scan_result_lock:
        if scan.files is not files_ref or len(scan.files) != files_len:
            kept_files, mem_removed, mem_bytes = _split_files(scan.files, under)
        if mem_removed:
            scan.files = kept_files
        if use_memory_counts:
            removed, removed_bytes = mem_removed, mem_bytes

        # Carpetas: quitar la borrada y sus subcarpetas, descontar de los ancestros.
        popped = 0
        for key in folders_to_remove:
            if scan.folders.pop(key, None) is not None:
                popped += 1
        added = len(scan.folders) - (len(folder_keys) - popped)
        if added > 0:
            # Insertadas por el flush tras la instantánea: son las últimas.
            late = [k for k in itertools.islice(reversed(scan.folders), added) if under(k)]
            for key in late:
                del scan.folders[key]
        elif added < 0:
            # No debería pasar (otro borrado fuera de _forget_lock): repaso completo.
            for key in [k for k in scan.folders if under(k)]:
                del scan.folders[key]
        if removed_bytes or removed:
            current = os.path.dirname(path)
            while current:
                node = scan.folders.get(current)
                if node is not None:
                    node.size = max(0, node.size - removed_bytes)
                    node.file_count = max(0, node.file_count - removed)
                parent = os.path.dirname(current)
                if parent == current:
                    break
                current = parent
            scan.total_bytes = max(0, scan.total_bytes - removed_bytes)

        heavy_now = scan.heavy_folders
        if heavy_now is heavy_ref and len(heavy_now) >= len(heavy_snapshot):
            if heavy_drop or len(heavy_now) > len(heavy_snapshot):
                n = len(heavy_snapshot)
                scan.heavy_folders = [
                    h for i, h in enumerate(heavy_now[:n]) if i not in heavy_drop
                ] + [h for h in heavy_now[n:] if not _heavy_under(h)]
        else:
            scan.heavy_folders = [h for h in heavy_now if not _heavy_under(h)]

        if isinstance(scan.duplicates, dict):
            if scan.duplicates is dups_ref:
                _apply_duplicate_changes(scan.duplicates, dup_changes)
            else:
                # 'done' sustituyó los duplicados entretanto: recalcular.
                _apply_duplicate_changes(
                    scan.duplicates,
                    _duplicate_changes(list(scan.duplicates.items()), under),
                )

    return mem_removed, mem_bytes


def _delete_response(ok: bool, error, removed: int = 0, removed_bytes: int = 0) -> dict:
    return {
        "ok": bool(ok),
        "error": error,
        "removed": int(removed),
        "removed_bytes": int(removed_bytes),
    }


def _delete_and_forget(raw_path, delete_fn, response: Response) -> dict:
    ok, result = _validate_file_path(raw_path)
    if not ok:
        return _delete_response(False, result)
    is_folder = os.path.isdir(result)
    ok2, err = delete_fn(result)
    if not ok2:
        return _delete_response(False, err)
    # El archivo ya se borró: pase lo que pase al actualizar el índice, la
    # respuesta es ok (como mucho con removed=0).
    try:
        stream = _current_scan_stream
        if stream is None or stream.store is not current_scan_store or stream.result is not last_scan_result:
            removed, removed_bytes = _forget_deleted_path(result)
        else:
            response.headers["X-Scan-Id"] = stream.store.scan_id
            path_key = os.path.normcase(result)
            root_key = os.path.normcase(stream.result.root_path)
            with stream.lock:
                streamed = stream.active and (
                    path_key == root_key or path_key.startswith(_dir_prefix(root_key))
                    or root_key.startswith(_dir_prefix(path_key))
                )
                categories = {} if streamed else None
                removed, removed_bytes = _forget_deleted_path(result, stream=stream, categories=categories)
                if streamed:
                    if path_key not in stream.deleted_paths:
                        stream.deleted_paths.add(path_key)
                        stream.deleted_prefixes += (_dir_prefix(path_key),)
                    if removed:
                        stream.count_removed(result, removed, removed_bytes)
                    stream.pending_deletions.append({
                        "type": "deleted", "path": result, "scan_id": stream.store.scan_id,
                        "is_folder": is_folder, "removed": removed, "removed_bytes": removed_bytes,
                        "categories": categories,
                    })
                    response.headers["X-Scan-Delete-Streamed"] = "true"
    except Exception:
        log.exception("forgetting deleted path failed: %s", result)
        removed = removed_bytes = 0
    return _delete_response(True, err, removed, removed_bytes)


@app.post("/api/trash")
def trash_endpoint(body: dict, response: Response):
    """Mueve un archivo/carpeta a la Papelera de reciclaje."""
    from core import trash
    return _delete_and_forget(body.get("path", ""), trash.send_to_recycle_bin, response)


@app.post("/api/delete-permanent")
def delete_permanent_endpoint(body: dict, response: Response):
    """Elimina un archivo/carpeta de forma permanente (sin papelera)."""
    from core import trash
    return _delete_and_forget(body.get("path", ""), trash.delete_permanently, response)


# ── Disco ──────────────────────────────────────────────────────────────────────

def _get_system_drives() -> list[str]:
    """Obtiene las unidades disponibles usando la API de Windows sin shell."""
    drives = []
    if sys.platform == "win32":
        try:
            import ctypes
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                if bitmask & 1:
                    drives.append(f"{letter}:")
                bitmask >>= 1
        except Exception:
            drives = ["C:"]
    else:
        drives = ["/"]
    return drives


@app.get("/api/drives")
def get_drives():
    return {"drives": _get_system_drives()}


@app.get("/api/disk-info")
def get_disk_info(path: str = "C:/"):
    """Devuelve uso de disco para la ruta dada."""
    import shutil

    # Validar que la ruta corresponde a una unidad/raíz conocida del sistema
    norm = os.path.normpath(path)
    known_drives = _get_system_drives()
    # Permitir la raíz de cualquier unidad reconocida (ej: "C:" o "C:\")
    drive_of_path = os.path.splitdrive(norm)[0].upper()
    if drive_of_path not in [d.upper() for d in known_drives] and norm not in ["/", "\\"]:
        return {"error": "Ruta no válida"}

    try:
        total, used, free = shutil.disk_usage(norm)
        pct = round(used / total * 100, 1) if total > 0 else 0
        return {
            "path":  norm,
            "total": total,
            "used":  used,
            "free":  free,
            "pct":   pct,
        }
    except Exception as e:
        log.warning("disk_info error for path %s: %s", norm, e)
        return {"error": "No se pudo obtener información del disco"}


# ── Exportación ────────────────────────────────────────────────────────────────

@app.get("/api/scans/{scan_id}/files")
def scan_files(
    scan_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(1000, ge=1, le=1000),
    query: str = Query("", max_length=300),
    category: str = Query("", max_length=100),
    cache: Optional[bool] = None,
    parent: str = Query("", max_length=1000),
    min_size: int = Query(0, ge=0),
    accessed_before: int = Query(0, ge=0),
    sort: str = Query("size", pattern=r"^(name|size|mtime|atime|category|extension|path)$"),
    order: str = Query("desc", pattern=r"^(asc|desc)$"),
):
    """Consulta paginada del índice completo del escaneo activo."""
    store = current_scan_store
    if not store or scan_id != current_scan_id:
        raise HTTPException(status_code=404, detail="Escaneo no encontrado")
    try:
        return store.query(
            offset=offset,
            limit=limit,
            query=query,
            category=category,
            cache=cache,
            parent=parent,
            min_size=min_size,
            accessed_before=accessed_before,
            sort=sort,
            order=order,
        )
    except StoreClosedError:
        raise HTTPException(status_code=404, detail="Escaneo no encontrado") from None


@app.get("/api/scans/{scan_id}/timeline")
def scan_timeline(
    scan_id: str,
    query: str = Query("", max_length=300),
    category: str = Query("", max_length=100),
    cache: Optional[bool] = None,
    parent: str = Query("", max_length=1000),
    min_size: int = Query(0, ge=0),
    accessed_before: int = Query(0, ge=0),
    now: Optional[int] = Query(None, ge=0),
):
    """Agrupa todo el índice (con los mismos filtros que /files) por antigüedad."""
    store = current_scan_store
    if not store or scan_id != current_scan_id:
        raise HTTPException(status_code=404, detail="Escaneo no encontrado")
    try:
        return store.timeline(
            now=int(time.time()) if now is None else now,
            query=query,
            category=category,
            cache=cache,
            parent=parent,
            min_size=min_size,
            accessed_before=accessed_before,
        )
    except StoreClosedError:
        raise HTTPException(status_code=404, detail="Escaneo no encontrado") from None


class ExportRequest(BaseModel):
    format: str  = Field("csv", pattern=r"^(csv|json|html)$")
    limit:  int  = Field(1000, ge=1, le=100000)


def _fmt_size_py(b: int) -> str:
    """Formatea bytes a string legible (igual que fmtSize en frontend)."""
    if b is None: return "—"
    for unit, thresh in [("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)]:
        if b >= thresh:
            return f"{b/thresh:.1f} {unit}"
    return f"{b} B"


@app.post("/api/export")
def export_scan(req: ExportRequest):
    """
    Exporta los archivos del último escaneo en CSV, JSON o HTML.
    Solo incluye campos primitivos seguros.
    """
    import io, csv, html as _html
    from datetime import datetime, timezone

    if last_scan_result is None:
        return Response(status_code=204)

    def _get(f, key, default=""):
        return f[key] if isinstance(f, dict) else getattr(f, key, default)

    files = None
    store = current_scan_store
    if store is not None:
        try:
            indexed_file_count = store.count()
            if indexed_file_count:
                files = store.query(
                    limit=req.limit,
                    sort="size",
                    order="desc",
                )["files"]
        except StoreClosedError:
            files = None
    if files is None:
        with _scan_result_lock:
            mem_files = list(last_scan_result.files)
        files = sorted(
            mem_files,
            key=lambda f: _get(f, "size", 0),
            reverse=True,
        )[:req.limit]
        indexed_file_count = len(mem_files)
    if not files:
        return Response(status_code=204)
    rows = [
        {
            "name":      _get(f, "name"),
            "size":      _get(f, "size", 0),
            "category":  _get(f, "category"),
            "extension": _get(f, "extension"),
            "is_cache":  _get(f, "is_cache", False),
            "path":      _get(f, "path"),
            "mtime":     _get(f, "mtime", 0),
            "atime":     _get(f, "atime", 0),
        }
        for f in files
    ]

    if req.format == "json":
        body = json.dumps({"scan_root": last_scan_result.root_path,
                           # UTC sin sufijo de zona (mismo formato que utcnow()).
                           "exported_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
                           "total_files": len(rows),
                           "files": rows}, ensure_ascii=False)
        return Response(content=body, media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="scan_export.json"'})

    if req.format == "html":
        # ── Resumen por categoría ──────────────────────────────────────────────
        cat_totals: dict[str, int] = {}
        total_bytes = last_scan_result.total_bytes or 1
        for r in rows:
            cat_totals[r["category"]] = cat_totals.get(r["category"], 0) + r["size"]
        cat_sorted = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)

        # ── Top carpetas ───────────────────────────────────────────────────────
        with _scan_result_lock:
            folder_nodes = list(last_scan_result.folders.values())
        top_folders = sorted(folder_nodes, key=lambda n: n.size, reverse=True)[:20]

        now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
        root_esc = _html.escape(last_scan_result.root_path)

        def row_html(r: dict, idx: int) -> str:
            bg = "#13131e" if idx % 2 == 0 else "#0a0a12"
            cache_tag = ' <span style="color:#f59e0b;font-size:10px">[cache]</span>' if r["is_cache"] else ""
            name_esc = _html.escape(str(r["name"]))
            path_esc = _html.escape(str(r["path"]))
            cat_esc  = _html.escape(str(r["category"]))
            ext_esc  = _html.escape(str(r["extension"]) or "—")
            size_str = _fmt_size_py(r["size"])
            pct      = r["size"] / total_bytes * 100
            bar_w    = min(pct * 8, 120)  # max 120px
            return (
                f'<tr style="background:{bg}">'
                f'<td style="color:#a0a0c0">{_html.escape(str(idx+1))}</td>'
                f'<td>{name_esc}{cache_tag}</td>'
                f'<td style="text-align:right;color:#6366f1;font-family:monospace">{size_str}'
                f'<div style="width:{bar_w:.0f}px;height:3px;background:#6366f1;border-radius:2px;margin-top:2px;float:right"></div></td>'
                f'<td style="color:#94a3b8">{cat_esc}</td>'
                f'<td style="color:#64748b;font-family:monospace;font-size:11px">{ext_esc}</td>'
                f'<td style="color:#475569;font-family:monospace;font-size:10px;max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{path_esc}</td>'
                f'</tr>'
            )

        folder_rows = ""
        max_f = top_folders[0].size if top_folders else 1
        for i, fn in enumerate(top_folders):
            bg = "#13131e" if i % 2 == 0 else "#0a0a12"
            pct = fn.size / total_bytes * 100
            bar_w = fn.size / max_f * 200
            folder_rows += (
                f'<tr style="background:{bg}">'
                f'<td style="color:#a0a0c0">{i+1}</td>'
                f'<td style="font-family:monospace;font-size:11px">{_html.escape(fn.path)}</td>'
                f'<td style="text-align:right;color:#6366f1;font-family:monospace">{_fmt_size_py(fn.size)}'
                f'<div style="width:{bar_w:.0f}px;height:3px;background:#6366f1;border-radius:2px;margin-top:2px;float:right"></div></td>'
                f'<td style="color:#94a3b8">{pct:.1f}%</td>'
                f'<td style="color:#64748b">{fn.file_count:,}</td>'
                f'</tr>'
            )

        cat_rows = ""
        for cat, sz in cat_sorted:
            pct = sz / total_bytes * 100
            cat_rows += (
                f'<tr>'
                f'<td>{_html.escape(cat)}</td>'
                f'<td style="text-align:right;font-family:monospace;color:#6366f1">{_fmt_size_py(sz)}</td>'
                f'<td><div style="width:{pct*3:.0f}px;height:10px;background:#6366f1;border-radius:3px;min-width:2px"></div></td>'
                f'<td style="color:#94a3b8">{pct:.1f}%</td>'
                f'</tr>'
            )

        file_rows = "".join(row_html(r, i) for i, r in enumerate(rows))

        html_body = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Disk Analyzer — {root_esc}</title>
<style>
  body{{margin:0;padding:24px;background:#0a0a0f;color:#e2e8f0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-size:13px}}
  h1{{color:#a5b4fc;margin:0 0 4px}}
  h2{{color:#6366f1;font-size:14px;margin:28px 0 10px;border-bottom:1px solid #1e1e2e;padding-bottom:6px}}
  .meta{{color:#64748b;font-size:11px;margin-bottom:20px}}
  table{{border-collapse:collapse;width:100%;margin-bottom:8px}}
  th{{background:#0f0f1a;color:#64748b;text-transform:uppercase;font-size:10px;letter-spacing:.08em;padding:6px 10px;text-align:left;position:sticky;top:0}}
  td{{padding:5px 10px;vertical-align:middle}}
  tr:hover td{{background:#1a1a2e!important}}
  .badge{{display:inline-block;padding:1px 6px;border-radius:9px;font-size:10px;font-weight:600}}
</style>
</head>
<body>
<h1>📊 Disk Analyzer Report</h1>
<div class="meta">
  Ruta: <strong style="color:#c4b5fd">{root_esc}</strong> &nbsp;·&nbsp;
  {indexed_file_count:,} archivos &nbsp;·&nbsp;
  {_fmt_size_py(last_scan_result.total_bytes)} totales &nbsp;·&nbsp;
  Generado: {now_str}
</div>

<h2>📂 Top carpetas por tamaño</h2>
<table>
<thead><tr><th>#</th><th>Ruta</th><th style="text-align:right">Tamaño</th><th>%</th><th>Archivos</th></tr></thead>
<tbody>{folder_rows}</tbody>
</table>

<h2>🗂 Distribución por categoría</h2>
<table>
<thead><tr><th>Categoría</th><th style="text-align:right">Tamaño</th><th>Gráfico</th><th>%</th></tr></thead>
<tbody>{cat_rows}</tbody>
</table>

<h2>📄 Top {len(rows)} archivos por tamaño</h2>
<table>
<thead><tr><th>#</th><th>Nombre</th><th style="text-align:right">Tamaño</th><th>Categoría</th><th>Ext.</th><th>Ruta</th></tr></thead>
<tbody>{file_rows}</tbody>
</table>
</body>
</html>"""
        return Response(content=html_body.encode("utf-8"),
                        media_type="text/html",
                        headers={"Content-Disposition": 'attachment; filename="disk_report.html"'})

    # CSV
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["name","size","category","extension","is_cache","path","mtime","atime"])
    writer.writeheader()
    writer.writerows(rows)
    return Response(content=buf.getvalue().encode("utf-8-sig"),
                    media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="scan_export.csv"'})


# ── Detección de riesgos ──────────────────────────────────────────────────────

@app.get("/api/risks")
def get_risks():
    """Analiza el último escaneo y devuelve alertas de riesgo proactivas."""
    scan = last_scan_result
    if scan is None:
        return {"alerts": []}
    from core.risk_detector import detect_risks
    # Copia superficial bajo el lock: un escaneo en curso puede estar
    # modificando folders/duplicates mientras detect_risks los recorre.
    with _scan_result_lock:
        snapshot = ScanResult(
            root_path=scan.root_path,
            total_bytes=scan.total_bytes,
            folders=dict(scan.folders),
            files=list(scan.files),
            duplicates=(
                dict(scan.duplicates) if isinstance(scan.duplicates, dict)
                else list(scan.duplicates or [])
            ),
            elapsed=scan.elapsed,
            heavy_folders=list(scan.heavy_folders),
        )
    store = current_scan_store
    try:
        if store is not None and store.count():
            # Las reglas de archivo se resuelven con consultas SQL acotadas sobre el
            # índice completo; nunca se cargan todas las filas en memoria.
            return {"alerts": detect_risks(snapshot, store=store)}
    except StoreClosedError:
        # Empezó otro escaneo entretanto: estas alertas ya no aplican.
        return {"alerts": []}
    if snapshot.files:
        return {"alerts": detect_risks(snapshot)}
    return {"alerts": []}


# ── Limpiador de temporales ────────────────────────────────────────────────────

def _get_temp_roots() -> list[tuple[str, str]]:
    """Devuelve lista de (label, path) para carpetas de archivos temporales."""
    roots = []
    localappdata = os.environ.get("LOCALAPPDATA", "")
    appdata      = os.environ.get("APPDATA", "")

    # %TEMP% / %TMP%
    seen = set()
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


def _scan_temp_dir(label: str, path: str, max_files: int = 3000) -> dict:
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


@app.get("/api/temp-files")
def get_temp_files():
    """Detecta y lista archivos temporales del sistema."""
    roots = _get_temp_roots()
    groups = [_scan_temp_dir(label, path) for label, path in roots]
    groups = [g for g in groups if g["total_files"] > 0]
    grand_total = sum(g["total_size"] for g in groups)
    return {"groups": groups, "grand_total": grand_total}


class TempCleanRequest(BaseModel):
    paths: list[str] = Field(..., max_length=5000)
    mode:  str       = Field("trash", pattern=r"^(trash|permanent)$")


@app.post("/api/temp-clean")
def clean_temp_files(req: TempCleanRequest):
    """Elimina los archivos temporales indicados (papelera o permanente)."""
    from core.trash import send_to_recycle_bin, delete_permanently

    temp_roots = {os.path.normpath(p) for _, p in _get_temp_roots()}

    deleted = []
    errors  = []
    for raw_path in req.paths[:5000]:
        ok, norm = _validate_file_path(raw_path)
        if not ok:
            errors.append({"path": raw_path, "error": norm})
            continue
        # Validar que la ruta pertenece a una raíz temporal conocida
        norm_lower = norm.lower()
        in_temp = any(norm_lower.startswith(r.lower()) for r in temp_roots)
        if not in_temp:
            errors.append({"path": norm, "error": "Ruta no pertenece a un directorio temporal conocido"})
            continue
        try:
            if req.mode == "trash":
                ok2, err = send_to_recycle_bin(norm)
            else:
                # trusted=True: la ruta ya fue validada como perteneciente a un directorio temporal conocido
                ok2, err = delete_permanently(norm, trusted=True)
            if ok2:
                deleted.append(norm)
            else:
                errors.append({"path": norm, "error": err})
        except Exception as e:
            errors.append({"path": norm, "error": str(e)})

    return {"deleted": deleted, "errors": errors}


# ── Salud del disco ────────────────────────────────────────────────────────────

@app.get("/api/disk-health")
def get_disk_health():
    """
    Información de discos físicos via Get-PhysicalDisk + Get-Disk + shutil.
    No requiere permisos de administrador. Funciona con NVMe, SATA y USB.
    Temperatura y datos SMART se intentan via StorageReliabilityCounter (requiere admin);
    si no están disponibles se devuelve null y el frontend lo indica claramente.
    """
    import subprocess, json as _json, shutil

    # ── 1. Get-PhysicalDisk: modelo, serial, salud, tipo ─────────────────────
    ps1 = (
        "$d = Get-PhysicalDisk | Select-Object DeviceId,FriendlyName,HealthStatus,"
        "OperationalStatus,Size,MediaType,BusType,SerialNumber,FirmwareVersion; "
        "$d | ConvertTo-Json -Compress"
    )
    try:
        r1 = subprocess.run(
            ["powershell", "-NonInteractive", "-NoProfile", "-Command", ps1],
            capture_output=True, text=True, timeout=20, creationflags=0x08000000,
        )
        raw1 = _json.loads(r1.stdout.strip() or "[]")
        if isinstance(raw1, dict):
            raw1 = [raw1]
    except Exception:
        raw1 = []

    # ── 2. Get-Disk: partición, estado operacional ────────────────────────────
    ps2 = (
        "$d = Get-Disk | Select-Object Number,HealthStatus,OperationalStatus,"
        "PartitionStyle,IsBoot,IsSystem,LogicalSectorSize,PhysicalSectorSize; "
        "$d | ConvertTo-Json -Compress"
    )
    try:
        r2 = subprocess.run(
            ["powershell", "-NonInteractive", "-NoProfile", "-Command", ps2],
            capture_output=True, text=True, timeout=20, creationflags=0x08000000,
        )
        raw2 = _json.loads(r2.stdout.strip() or "[]")
        if isinstance(raw2, dict):
            raw2 = [raw2]
        gdisk_map = {str(d.get("Number", "")): d for d in raw2}
    except Exception:
        gdisk_map = {}

    # ── 3. StorageReliabilityCounter (temperatura, horas, ciclos) ────────────
    # Requiere admin en muchos equipos; si falla devolvemos None para cada campo
    ps3 = (
        "try { "
        "$r = Get-PhysicalDisk | Get-StorageReliabilityCounter | "
        "Select-Object DeviceId,Temperature,PowerOnHours,StartStopCycleCount,"
        "ReadErrorsTotal,WriteErrorsTotal,Wear; "
        "$r | ConvertTo-Json -Compress "
        "} catch { '[]' }"
    )
    try:
        r3 = subprocess.run(
            ["powershell", "-NonInteractive", "-NoProfile", "-Command", ps3],
            capture_output=True, text=True, timeout=20, creationflags=0x08000000,
        )
        raw3 = _json.loads(r3.stdout.strip() or "[]")
        if isinstance(raw3, dict):
            raw3 = [raw3]
        rel_map = {str(d.get("DeviceId", "")): d for d in raw3 if isinstance(d, dict)}
    except Exception:
        rel_map = {}

    # ── 4. Uso de disco (shutil) por letra de unidad ─────────────────────────
    drives = _get_system_drives()
    usage_map: dict[str, dict] = {}
    for drv in drives:
        try:
            total, used, free = shutil.disk_usage(drv + "\\")
            usage_map[drv.upper()] = {"total": total, "used": used, "free": free,
                                      "pct": round(used / total * 100, 1) if total else 0}
        except Exception:
            pass

    # ── 5. Combinar todo ──────────────────────────────────────────────────────
    health_norm = {"Healthy": "Good", "Warning": "Caution", "Unhealthy": "Bad"}
    disks_out = []

    for disk in raw1:
        dev_id    = str(disk.get("DeviceId", ""))
        model     = disk.get("FriendlyName") or disk.get("Model") or f"Disco {dev_id}"
        serial    = disk.get("SerialNumber") or "—"
        firmware  = disk.get("FirmwareVersion") or "—"
        health_r  = disk.get("HealthStatus", "Unknown")
        health    = health_norm.get(health_r, health_r or "Unknown")
        op_status = disk.get("OperationalStatus", "Unknown")
        size_b    = int(disk.get("Size") or 0)
        media     = disk.get("MediaType", "Unspecified")
        bus       = disk.get("BusType", "Unknown")

        # Datos de Get-Disk complementarios
        gd = gdisk_map.get(dev_id, {})
        partition_style = gd.get("PartitionStyle", "—")
        is_boot         = bool(gd.get("IsBoot", False))
        sector_size     = gd.get("PhysicalSectorSize") or gd.get("LogicalSectorSize")

        # Datos de StorageReliabilityCounter (pueden ser None si no hay permisos)
        rc = rel_map.get(dev_id, {})
        temperature     = rc.get("Temperature")       # °C o None
        power_on_hours  = rc.get("PowerOnHours")      # horas o None
        start_stop      = rc.get("StartStopCycleCount")
        read_errors     = rc.get("ReadErrorsTotal")
        write_errors    = rc.get("WriteErrorsTotal")
        _wear_raw = rc.get("Wear")
        # Wear=0 en NVMe/SSD casi siempre significa "dato no disponible del fabricante",
        # no desgaste real. Solo mostrarlo si es > 0 o si es HDD (donde 0 sí puede ser válido).
        _is_ssd = (media or "").lower() not in ("hdd", "hard disk drive", "unspecified")
        wear_pct = None if (_wear_raw == 0 and _is_ssd) else _wear_raw

        # Uso de disco: tomar la primera unidad del sistema asociada
        disk_usage = None
        for drv_letter, usg in usage_map.items():
            # Aproximación: C: es la unidad de sistema → asignar al disco de boot
            if is_boot and drv_letter == "C:":
                disk_usage = usg
                break
        if disk_usage is None and usage_map:
            disk_usage = next(iter(usage_map.values()))

        disks_out.append({
            "device_id":      dev_id,
            "model":          model,
            "serial":         serial,
            "firmware":       firmware,
            "health":         health,
            "op_status":      op_status,
            "size_bytes":     size_b,
            "media_type":     media,
            "bus_type":       bus,
            "partition_style": partition_style,
            "is_boot":        is_boot,
            "sector_size":    sector_size,
            # Datos de fiabilidad (None si no hay permisos de admin)
            "temperature":        temperature,
            "power_on_hours":     power_on_hours,
            "start_stop_cycles":  start_stop,
            "read_errors":        read_errors,
            "write_errors":       write_errors,
            "wear_pct":           wear_pct,
            # Uso de espacio
            "disk_usage":     disk_usage,
        })

    return {"disks": disks_out, "ok": True}


# ── Información del sistema ────────────────────────────────────────────────────

@app.get("/api/system-info")
def get_system_info():
    """CPU, RAM, GPU y equipo. CPU load/freq via psutil; resto via WMI."""
    import subprocess, json as _json, psutil, datetime

    def _ps(cmd):
        try:
            r = subprocess.run(
                ["powershell", "-NonInteractive", "-NoProfile", "-Command", cmd],
                capture_output=True, text=True, timeout=15, creationflags=0x08000000,
            )
            raw = r.stdout.strip()
            if not raw:
                return None
            return _json.loads(raw)
        except Exception:
            return None

    # ── CPU ──────────────────────────────────────────────────────────────────
    cpu_wmi = _ps(
        "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,"
        "NumberOfLogicalProcessors,MaxClockSpeed,CurrentClockSpeed,LoadPercentage"
        " | ConvertTo-Json -Compress"
    )
    if isinstance(cpu_wmi, list):
        cpu_wmi = cpu_wmi[0] if cpu_wmi else {}
    cpu_wmi = cpu_wmi or {}

    cpu_load   = psutil.cpu_percent(interval=0.5)
    cpu_freq   = psutil.cpu_freq()
    cpu_per_core = psutil.cpu_percent(interval=0.3, percpu=True)

    # Temperatura CPU via MSAcpi_ThermalZoneTemperature (requiere admin)
    cpu_temp = None
    temp_raw = _ps(
        "try { Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature"
        " | Select-Object CurrentTemperature | ConvertTo-Json -Compress } catch { 'null' }"
    )
    if isinstance(temp_raw, dict):
        temp_raw = [temp_raw]
    if isinstance(temp_raw, list) and temp_raw:
        # valor en décimas de Kelvin → Celsius
        raw_val = temp_raw[0].get("CurrentTemperature")
        if raw_val:
            cpu_temp = round((raw_val / 10.0) - 273.15, 1)

    # ── RAM ──────────────────────────────────────────────────────────────────
    vm = psutil.virtual_memory()
    ram_slots_raw = _ps(
        "Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer,"
        "Capacity,Speed,SMBIOSMemoryType | ConvertTo-Json -Compress"
    )
    if isinstance(ram_slots_raw, dict):
        ram_slots_raw = [ram_slots_raw]
    ram_slots = []
    for s in (ram_slots_raw or []):
        mtype = {26: "DDR4", 34: "DDR5", 24: "DDR3", 20: "DDR2"}.get(s.get("SMBIOSMemoryType", 0), "DDR")
        ram_slots.append({
            "manufacturer": s.get("Manufacturer", "—"),
            "capacity":     int(s.get("Capacity") or 0),
            "speed_mhz":    s.get("Speed"),
            "type":         mtype,
        })

    # ── GPU ──────────────────────────────────────────────────────────────────
    gpu_wmi_raw = _ps(
        "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,"
        "CurrentHorizontalResolution,CurrentVerticalResolution,DriverVersion"
        " | ConvertTo-Json -Compress"
    )
    if isinstance(gpu_wmi_raw, dict):
        gpu_wmi_raw = [gpu_wmi_raw]

    # GPU utilización via PerfCounters (no requiere admin)
    gpu_util_raw = _ps(
        "try { $e = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine"
        " -ErrorAction Stop; $e | Select-Object Name,UtilizationPercentage"
        " | ConvertTo-Json -Compress } catch { '[]' }"
    )
    if isinstance(gpu_util_raw, dict):
        gpu_util_raw = [gpu_util_raw]
    # Sumar utilización 3D por LUID
    luid_3d: dict[str, int] = {}
    for e in (gpu_util_raw or []):
        name = e.get("Name", "")
        if "engtype_3D" in name:
            # extraer luid
            parts = name.split("_luid_")
            luid = parts[1].split("_phys_")[0] if len(parts) > 1 else "default"
            luid_3d[luid] = luid_3d.get(luid, 0) + int(e.get("UtilizationPercentage") or 0)

    # GPU temperatura via nvidia-smi (NVIDIA) o MSHybrid/HybridGraphics WMI
    gpu_temps: list[float | None] = []
    try:
        import subprocess as _sp
        r_ns = _sp.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=0x08000000,
        )
        if r_ns.returncode == 0:
            for line in r_ns.stdout.strip().splitlines():
                try:
                    gpu_temps.append(float(line.strip()))
                except ValueError:
                    gpu_temps.append(None)
    except Exception:
        pass

    # GPU memoria dedicada por LUID
    gpu_mem_raw = _ps(
        "try { Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory"
        " | Select-Object Name,DedicatedUsage,SharedUsage | ConvertTo-Json -Compress"
        " } catch { '[]' }"
    )
    if isinstance(gpu_mem_raw, dict):
        gpu_mem_raw = [gpu_mem_raw]
    luid_mem: dict[str, dict] = {}
    for m in (gpu_mem_raw or []):
        name = m.get("Name", "")
        parts = name.split("luid_")
        luid = parts[1].split("_phys_")[0] if len(parts) > 1 else "default"
        luid_mem[luid] = {
            "dedicated_used": int(m.get("DedicatedUsage") or 0),
            "shared_used":    int(m.get("SharedUsage") or 0),
        }

    gpus = []
    for idx, g in enumerate((gpu_wmi_raw or [])):
        name = (g.get("Name") or "GPU").strip()
        adapter_ram = int(g.get("AdapterRAM") or 0)
        # Buscar LUID con mayor uso dedicado (heurística para asociar GPU WMI↔PerfCounter)
        best_luid = max(luid_mem, key=lambda k: luid_mem[k]["dedicated_used"], default=None)
        util_3d   = luid_3d.get(best_luid, 0) if best_luid else 0
        mem_info  = luid_mem.get(best_luid, {}) if best_luid else {}
        gpu_temp = gpu_temps[idx] if idx < len(gpu_temps) else None
        gpus.append({
            "name":             name,
            "vram_bytes":       adapter_ram,
            "resolution":       f"{g.get('CurrentHorizontalResolution')}×{g.get('CurrentVerticalResolution')}"
                                if g.get("CurrentHorizontalResolution") else None,
            "driver":           g.get("DriverVersion"),
            "utilization_pct":  util_3d,
            "vram_used_bytes":  mem_info.get("dedicated_used"),
            "vram_shared_bytes":mem_info.get("shared_used"),
            "temperature":      gpu_temp,
        })

    # ── Equipo ────────────────────────────────────────────────────────────────
    sys_raw = _ps(
        "Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model,"
        "TotalPhysicalMemory | ConvertTo-Json -Compress"
    )
    bios_raw = _ps(
        "Get-CimInstance Win32_BIOS | Select-Object SMBIOSBIOSVersion,ReleaseDate"
        " | ConvertTo-Json -Compress"
    )
    os_raw = _ps(
        "Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,"
        "BuildNumber,LastBootUpTime | ConvertTo-Json -Compress"
    )
    if isinstance(sys_raw,  list): sys_raw  = sys_raw[0]  if sys_raw  else {}
    if isinstance(bios_raw, list): bios_raw = bios_raw[0] if bios_raw else {}
    if isinstance(os_raw,   list): os_raw   = os_raw[0]  if os_raw   else {}
    sys_raw  = sys_raw  or {}
    bios_raw = bios_raw or {}
    os_raw   = os_raw   or {}

    # Parsear fecha de último boot
    uptime_sec = None
    last_boot_str = os_raw.get("LastBootUpTime")
    if last_boot_str:
        try:
            # Formato WMI: /Date(ms)/
            import re
            ms = re.search(r"/Date\((\d+)\)/", last_boot_str)
            if ms:
                boot_ts = int(ms.group(1)) / 1000
                uptime_sec = int(time.time() - boot_ts)
        except Exception:
            pass

    return {
        "ok": True,
        "machine": {
            "manufacturer": sys_raw.get("Manufacturer", "—"),
            "model":        sys_raw.get("Model", "—"),
            "os":           os_raw.get("Caption", "—"),
            "os_version":   os_raw.get("Version"),
            "os_build":     os_raw.get("BuildNumber"),
            "bios_version": bios_raw.get("SMBIOSBIOSVersion"),
            "uptime_sec":   uptime_sec,
        },
        "cpu": {
            "name":         (cpu_wmi.get("Name") or "—").strip(),
            "cores":        cpu_wmi.get("NumberOfCores"),
            "threads":      cpu_wmi.get("NumberOfLogicalProcessors"),
            "max_mhz":      cpu_wmi.get("MaxClockSpeed"),
            "current_mhz":  round(cpu_freq.current) if cpu_freq else cpu_wmi.get("CurrentClockSpeed"),
            "load_pct":     cpu_load,
            "per_core_pct": cpu_per_core,
            "temperature":  cpu_temp,
        },
        "ram": {
            "total":      vm.total,
            "used":       vm.used,
            "available":  vm.available,
            "pct":        vm.percent,
            "slots":      ram_slots,
        },
        "gpus": gpus,
    }


@app.get("/api/processes")
def get_processes():
    """Lista de procesos con CPU%, RAM, PID. Usando psutil."""
    import psutil
    procs = []
    for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_info', 'status', 'username']):
        try:
            info = p.info
            mem = info.get('memory_info')
            procs.append({
                "pid":    info['pid'],
                "name":   info['name'] or "—",
                "cpu":    round(info.get('cpu_percent') or 0, 1),
                "mem":    mem.rss if mem else 0,
                "status": info.get('status', ''),
                "user":   info.get('username', ''),
            })
        except Exception:
            pass
    procs.sort(key=lambda x: x['mem'], reverse=True)
    return {"ok": True, "processes": procs}


# ── Frontend estático (dist/) ──────────────────────────────────────────────────
# En modo frozen (PyInstaller), los datos están en sys._MEIPASS; de lo contrario
# se usa el directorio del archivo fuente.
_BASE = sys._MEIPASS if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
_DIST = os.path.join(_BASE, "frontend", "dist")

if os.path.isdir(_DIST):
    # Servir assets con no-cache para que pywebview siempre cargue la versión nueva
    from starlette.responses import Response as _R
    from starlette.staticfiles import StaticFiles as _SF

    class _NoCacheStaticFiles(_SF):
        async def __call__(self, scope, receive, send):
            # Inyectar no-cache en todos los assets
            async def send_no_cache(msg):
                if msg["type"] == "http.response.start":
                    headers = dict(msg.get("headers", []))
                    headers[b"cache-control"] = b"no-store, no-cache, must-revalidate"
                    headers[b"pragma"]        = b"no-cache"
                    msg = {**msg, "headers": list(headers.items())}
                await send(msg)
            await super().__call__(scope, receive, send_no_cache)

    app.mount("/assets", _NoCacheStaticFiles(directory=os.path.join(_DIST, "assets")), name="assets")

    @app.get("/")
    def serve_index():
        resp = FileResponse(os.path.join(_DIST, "index.html"), media_type="text/html")
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        resp.headers["Pragma"]        = "no-cache"
        return resp

    @app.get("/favicon.svg")
    def serve_favicon():
        f = os.path.join(_DIST, "favicon.svg")
        if os.path.isfile(f):
            return FileResponse(f)
        return Response(status_code=404)

    @app.get("/icons.svg")
    def serve_icons():
        f = os.path.join(_DIST, "icons.svg")
        if os.path.isfile(f):
            return FileResponse(f)
        return Response(status_code=404)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
