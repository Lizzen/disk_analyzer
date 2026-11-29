"""Chat con el asistente de IA para la interfaz QML.

Reutiliza chatbot/ (proveedores, configuración con keyring y constructor de
contexto) igual que la API web; el contexto del disco sale del último escaneo
de ScanController.
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Property, QObject, QSettings, Signal, Slot

from chatbot import config as cfg
from chatbot.model_catalog import CLOUD_MODELS
from chatbot.providers.registry import LOCAL_PROVIDER_IDS, PROVIDER_IDS, create_provider

log = logging.getLogger("dka.desktop")

PROVIDER_LABELS = {
    "gemini": "Google Gemini",
    "groq": "Groq",
    "claude": "Claude",
    "ollama": "Ollama (local)",
    "lmstudio": "LM Studio (local)",
    "llamacpp": "llama.cpp (local)",
}
KEY_NAMES = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "claude": "ANTHROPIC_API_KEY"}
MODEL_ARGS = {
    "gemini": "gemini_model", "groq": "groq_model", "claude": "claude_model",
    "ollama": "ollama_model", "lmstudio": "lm_studio_model", "llamacpp": "llamacpp_model",
}
CHUNK_FLUSH_S = 0.05
DUP_PATHS_MAX = 12        # rutas de un grupo de duplicados que van en la pregunta


def _current_model(pid: str) -> str:
    return {
        "gemini": cfg.GEMINI_MODEL, "groq": cfg.GROQ_MODEL, "claude": cfg.CLAUDE_MODEL,
        "ollama": cfg.OLLAMA_MODEL, "lmstudio": cfg.LM_STUDIO_MODEL, "llamacpp": cfg.LLAMACPP_MODEL,
    }.get(pid, "")


class ChatController(QObject):
    messagesChanged = Signal()
    busyChanged = Signal()
    configChanged = Signal()
    toast = Signal(str, str)
    _chunk = Signal(int, str)
    _finished = Signal(int, str)
    _bg = Signal(object, object)

    paramsChanged = Signal()

    def __init__(self, scan_controller, settings: QSettings | None = None, parent=None):
        super().__init__(parent)
        self._scan = scan_controller
        self._settings = settings
        self._temperature = self._read("chat/temperature", 0.7, float)
        self._max_tokens = self._read("chat/maxTokens", 2048, int)
        self._loading_models: set[str] = set()
        self._io = ThreadPoolExecutor(max_workers=3, thread_name_prefix="dka-chat")
        self._messages: list[dict] = []
        self._busy = False
        self._req = 0
        self._status: dict[str, dict] = {}
        self._local_models: dict[str, list[str]] = {}
        self._provider = cfg.DEFAULT_PROVIDER if cfg.DEFAULT_PROVIDER in PROVIDER_IDS else "gemini"
        self._chunk.connect(self._on_chunk)
        self._finished.connect(self._on_finished)
        self._bg.connect(self._deliver)

    def _read(self, key, default, cast):
        if self._settings is None:
            return default
        try:
            return cast(self._settings.value(key, default))
        except (TypeError, ValueError):
            return default

    @Slot(object, object)
    def _deliver(self, callback, value) -> None:
        callback(value)

    def _run(self, fn, callback) -> None:
        def task():
            try:
                value = fn()
            except Exception as exc:  # noqa: BLE001
                log.exception("chat background task failed")
                value = exc
            self._bg.emit(callback, value)
        self._io.submit(task)

    # ── propiedades ──────────────────────────────────────────────────────

    @Property("QVariantList", notify=messagesChanged)
    def messages(self):
        return self._messages

    @Property(bool, notify=busyChanged)
    def busy(self):
        return self._busy

    @Property(str, notify=configChanged)
    def provider(self):
        return self._provider

    @Property(float, notify=paramsChanged)
    def temperature(self):
        return self._temperature

    @Property(int, notify=paramsChanged)
    def maxTokens(self):
        return self._max_tokens

    @Slot(float)
    def setTemperature(self, value: float) -> None:
        value = round(max(0.0, min(2.0, float(value))), 1)
        if value != self._temperature:
            self._temperature = value
            if self._settings is not None:
                self._settings.setValue("chat/temperature", value)
            self.paramsChanged.emit()

    @Slot(int)
    def setMaxTokens(self, value: int) -> None:
        value = max(256, min(8192, int(value)))
        if value != self._max_tokens:
            self._max_tokens = value
            if self._settings is not None:
                self._settings.setValue("chat/maxTokens", value)
            self.paramsChanged.emit()

    @Property("QVariantList", notify=configChanged)
    def providers(self):
        saved = cfg.get_config()
        out = []
        for pid in PROVIDER_IDS:
            st = self._status.get(pid, {})
            local = pid in LOCAL_PROVIDER_IDS
            models = [] if local else list(CLOUD_MODELS.get(pid, ()))
            models += [m for m in self._local_models.get(pid, []) if m not in models]
            out.append({
                "id": pid,
                "label": PROVIDER_LABELS.get(pid, pid),
                "local": local,
                "needsKey": pid in KEY_NAMES,
                "hasKey": bool(saved.get(KEY_NAMES.get(pid, ""), "")),
                "model": _current_model(pid),
                "models": models,
                "available": st.get("available"),   # None = sin comprobar
                "reason": st.get("reason", ""),
                "fromApi": pid in self._local_models,
                "loadingModels": pid in self._loading_models,
                "baseUrl": saved.get("LLAMACPP_BASE_URL", "") if pid == "llamacpp" else "",
            })
        return out

    # ── conversación ─────────────────────────────────────────────────────

    def _set_busy(self, value: bool) -> None:
        if value != self._busy:
            self._busy = value
            self.busyChanged.emit()

    @Slot(str)
    def send(self, text: str) -> None:
        self._send(text.strip(), None)

    @Slot("QVariantMap")
    def askAboutRisk(self, risk: dict) -> None:
        title = risk.get("title", "esta alerta")
        self._send(f"¿Qué hago con esta alerta: {title}?", dict(risk))

    @Slot("QVariantMap")
    def askAboutFile(self, item: dict) -> None:
        """Pregunta por un archivo de la lista: los datos van en el propio mensaje."""
        from desktop import fmt

        path = str(item.get("path", ""))
        if not path:
            return
        lines = [f"¿Qué es «{item.get('name') or path}» y puedo borrarlo sin riesgo?", "", f"Ruta: {path}"]
        if item.get("size"):
            lines.append(f"Tamaño: {fmt.size(float(item['size']))}")
        if item.get("category"):
            lines.append(f"Tipo: {item['category']}")
        if item.get("when"):
            lines.append(f"Fecha: {item['when']}")
        self._send("\n".join(lines), None)

    @Slot("QVariantMap")
    def askAboutDuplicates(self, group: dict) -> None:
        """Pregunta por un grupo de duplicados: rutas, tamaño y si se ha comprobado."""
        from desktop import fmt

        paths = [str(p) for p in group.get("paths") or []]
        if len(paths) < 2:
            return
        name = group.get("name") or paths[0]
        size = float(group.get("size") or 0)
        lines = [f"Tengo {len(paths)} copias de «{name}». ¿Cuál conservo y puedo borrar las demás sin riesgo?", ""]
        if size:
            lines.append(f"Tamaño de cada copia: {fmt.size(size)} ({fmt.size(size * (len(paths) - 1))} de más)")
        status = {
            "same": "comprobado: todas tienen el mismo contenido",
            "partial": "comprobado: solo algunas tienen el mismo contenido",
            "different": "comprobado: el contenido es distinto, no son copias",
        }.get(str(group.get("verified", "")), "sin comprobar el contenido (solo coinciden nombre y tamaño)")
        lines.append(f"Contenido: {status}")
        if group.get("program"):
            lines.append("Están en carpetas de programas o de datos de aplicaciones.")
        shown = paths[:DUP_PATHS_MAX]
        lines += ["", "Rutas:", *(f"- {p}" for p in shown)]
        if len(paths) > len(shown):
            lines.append(f"- … y {len(paths) - len(shown)} más")
        self._send("\n".join(lines), None)

    def _send(self, text: str, alert_risk: dict | None) -> None:
        if not text or self._busy:
            return
        history = [
            {"role": m["role"], "content": m["text"]}
            for m in self._messages if m["role"] in ("user", "assistant") and not m.get("error") and m["text"]
        ]
        user = {"role": "user", "text": text, "error": False}
        if alert_risk:
            user["risk"] = alert_risk   # se conserva para reenviar con el mismo contexto
        self._messages = [*self._messages, user,
                          {"role": "assistant", "text": "", "error": False, "pending": True}]
        self.messagesChanged.emit()
        self._set_busy(True)
        self._req += 1
        req, pid = self._req, self._provider
        scan = self._scan.scan_result
        temperature, max_tokens = self._temperature, self._max_tokens

        def worker():
            from chatbot.context_builder import build_messages

            try:
                provider = create_provider(pid)
                ok, reason = provider.is_available()
                if not ok:
                    self._finished.emit(req, reason or "El proveedor no está disponible.")
                    return
                messages = build_messages(history=history, user_input=text, scan=scan, alert_risk=alert_risk)
                buf, last = [], time.monotonic()

                def on_chunk(piece: str) -> None:
                    nonlocal last
                    buf.append(piece)
                    now = time.monotonic()
                    if now - last >= CHUNK_FLUSH_S:
                        self._chunk.emit(req, "".join(buf))
                        buf.clear()
                        last = now

                provider.send(messages, on_chunk=on_chunk, temperature=temperature, max_tokens=max_tokens)
                if buf:
                    self._chunk.emit(req, "".join(buf))
                self._finished.emit(req, "")
            except Exception as exc:  # noqa: BLE001
                log.exception("chat request failed")
                self._finished.emit(req, str(exc) or "Error al generar la respuesta.")

        threading.Thread(target=worker, daemon=True, name="dka-chat-send").start()

    @Slot(int, str)
    def _on_chunk(self, req: int, piece: str) -> None:
        if req != self._req or not self._messages:
            return
        last = self._messages[-1]
        self._messages = [*self._messages[:-1], {**last, "text": last["text"] + piece, "pending": False}]
        self.messagesChanged.emit()

    @Slot(int, str)
    def _on_finished(self, req: int, error: str) -> None:
        if req != self._req:
            return
        if self._messages:
            last = self._messages[-1]
            if error:
                last = {**last, "text": error, "error": True}
            elif not last["text"]:
                last = {**last, "text": "No hubo respuesta del modelo.", "error": True}
            self._messages = [*self._messages[:-1], {**last, "pending": False}]
            self.messagesChanged.emit()
        self._set_busy(False)

    @Slot()
    def stop(self) -> None:
        """Deja de mostrar la respuesta en curso (el proveedor no se puede interrumpir)."""
        if self._busy:
            self._req += 1
            if self._messages and self._messages[-1]["role"] == "assistant":
                last = self._messages[-1]
                text = last["text"] + ("\n\n_(respuesta detenida)_" if last["text"] else "Respuesta detenida.")
                self._messages = [*self._messages[:-1], {**last, "text": text, "pending": False}]
                self.messagesChanged.emit()
            self._set_busy(False)

    @Slot(int, str)
    def editMessage(self, index: int, text: str) -> None:
        """Sustituye la pregunta `index` por `text` y la vuelve a enviar.

        Lo que venía después en la conversación se descarta.
        """
        self._resend_from(index, text.strip())

    @Slot(int)
    def resend(self, index: int) -> None:
        """Vuelve a enviar la pregunta `index` (o la que originó la respuesta `index`)."""
        self._resend_from(index, "")

    def _resend_from(self, index: int, text: str) -> None:
        if not 0 <= index < len(self._messages):
            return
        while index >= 0 and self._messages[index]["role"] != "user":
            index -= 1
        if index < 0:
            return
        original = self._messages[index]
        text = text or original["text"]
        self.stop()
        self._messages = self._messages[:index]
        self.messagesChanged.emit()
        self._send(text, original.get("risk"))

    @Slot()
    def clear(self) -> None:
        self.stop()
        self._messages = []
        self.messagesChanged.emit()

    # ── configuración ────────────────────────────────────────────────────

    @Slot(str)
    def setProvider(self, pid: str) -> None:
        if pid in PROVIDER_IDS and pid != self._provider:
            self._provider = pid
            cfg.set_keys({}, default_provider=pid)
            self.configChanged.emit()

    @Slot(str, str)
    def saveKey(self, pid: str, key: str) -> None:
        name = KEY_NAMES.get(pid)
        if not name:
            return
        cfg.set_keys({name: key.strip()})
        self._status.pop(pid, None)
        self.configChanged.emit()
        from desktop.platform_text import TEXTS
        self.toast.emit("Clave guardada en el " + TEXTS["keyStore"] if key.strip()
                        else "Clave eliminada", "ok")

    @Slot(str, str)
    def saveModel(self, pid: str, model: str) -> None:
        arg = MODEL_ARGS.get(pid)
        if arg:
            cfg.set_keys({}, **{arg: model})
            self.configChanged.emit()

    @Slot()
    def refreshStatus(self) -> None:
        def done(result):
            if isinstance(result, Exception):
                return
            self._status = {pid: {"available": ok, "reason": msg} for pid, (ok, msg) in result.items()}
            self.configChanged.emit()
        self._run(cfg.all_providers_status, done)

    @Slot(str)
    def loadModels(self, pid: str) -> None:
        """Consulta los modelos disponibles: API del proveedor (nube) o servidor local."""
        if pid not in PROVIDER_IDS or pid in self._loading_models:
            return
        self._loading_models.add(pid)
        self.configChanged.emit()

        def done(result):
            self._loading_models.discard(pid)
            label = PROVIDER_LABELS[pid]
            if isinstance(result, Exception):
                self.configChanged.emit()
                self.toast.emit(f"No se pudo consultar {label}: {result}", "error")
                return
            self._local_models[pid] = [str(m) for m in result]
            self.configChanged.emit()
            self.toast.emit(f"{label}: {len(result)} modelos disponibles" if result
                            else f"{label} no tiene modelos cargados", "ok" if result else "info")
        self._run(lambda: create_provider(pid).list_models(), done)

    @Slot(str)
    def saveBaseUrl(self, url: str) -> None:
        """URL del servidor de llama.cpp ("" = la predeterminada)."""
        cfg.set_keys({}, llamacpp_base_url=url)
        self._status.pop("llamacpp", None)
        self._local_models.pop("llamacpp", None)
        self.configChanged.emit()
        self.toast.emit("Dirección de llama.cpp guardada", "ok")

    @Slot(str)
    def testProvider(self, pid: str) -> None:
        from chatbot.providers.base import Message

        def work():
            p = create_provider(pid)
            ok, reason = p.is_available()
            if not ok:
                return False, reason
            reply = p.send([Message(role="user", content="di hola mundo")], temperature=0.0, max_tokens=10)
            return True, reply.strip()

        def done(result):
            if isinstance(result, Exception):
                ok, text = False, str(result)
            else:
                ok, text = result
            self._status[pid] = {"available": ok, "reason": "" if ok else text}
            self.configChanged.emit()
            label = PROVIDER_LABELS.get(pid, pid)
            self.toast.emit(f"{label} responde: «{text[:60]}»" if ok else f"{label}: {text}", "ok" if ok else "error")

        self.toast.emit(f"Probando {PROVIDER_LABELS.get(pid, pid)}…", "info")
        self._run(work, done)

    def shutdown(self) -> None:
        self._io.shutdown(wait=False, cancel_futures=True)
