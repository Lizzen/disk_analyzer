"""Proveedor llama.cpp (``llama-server``) mediante su API compatible con OpenAI.

Referencia: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md

* URL por defecto ``http://127.0.0.1:9931`` (llama-server usaba 8080 hasta
  octubre de 2026). Si no hay ninguna URL configurada y el puerto nuevo no
  responde se prueba el antiguo, pero solo se adopta si lo que contesta es
  llama-server. Configurable con el ajuste ``LLAMACPP_BASE_URL`` o la
  variable ``LLAMACPP_URL``; una URL configurada nunca se sustituye.
* ``GET /health``: 200 ``{"status":"ok"}`` cuando el modelo está listo y 503
  ``{"error":{"code":503,"message":"Loading model",...}}`` mientras carga.
* ``GET /v1/models``: en modo de un solo modelo devuelve siempre un único
  elemento; en modo router (``llama-server`` sin ``-m``) cada modelo incluye
  ``status.value`` (``loaded``/``loading``/``unloaded``...).
* ``POST /v1/chat/completions`` con ``stream: true`` envía SSE ``data: ...``
  terminado en ``data: [DONE]``.
* Si el servidor se lanzó con ``--api-key``, la clave se toma de
  ``LLAMACPP_API_KEY`` (o ``LLAMA_API_KEY``) y se envía como ``Bearer``.
"""

from __future__ import annotations

import os
from typing import Any, Callable

import httpx

from .base import AIProvider, Message, ProviderInfo
from .local_http import (
    LLAMACPP_DEFAULT_URL,
    LLAMACPP_LEGACY_URL,
    extract_openai_text,
    llamacpp_url,
    response_error,
    stream_openai_sse,
    to_openai_messages,
)


SERVICE = "llama.cpp"
_DISCOVERY_TIMEOUT = 3.0
_CHAT_TIMEOUT = httpx.Timeout(connect=5.0, read=None, write=15.0, pool=5.0)
_LOADING_MESSAGE = (
    "llama.cpp está cargando el modelo todavía (HTTP 503). "
    "Espera a que termine de cargar e inténtalo de nuevo."
)


def _client(**kwargs: Any) -> httpx.Client:
    """Punto único de creación del cliente HTTP (facilita los tests)."""
    return httpx.Client(**kwargs)


def _saved_base_url() -> str:
    from chatbot import config as cfg

    return str(getattr(cfg, "LLAMACPP_BASE_URL", "") or "").strip()


def _env_url_set() -> bool:
    return any(os.environ.get(name, "").strip() for name in ("LLAMACPP_URL", "LLAMA_SERVER_URL"))


def _json_or_none(response: Any) -> Any:
    try:
        return response.json()
    except Exception:
        return None


def _is_loading_response(response: Any) -> bool:
    """503 de llama-server mientras carga: ``{"error": {"message": "Loading model"}}``."""
    if response.status_code != 503:
        return False
    payload = _json_or_none(response)
    error = payload.get("error") if isinstance(payload, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return isinstance(message, str) and "loading model" in message.lower()


def _is_health_ok(response: Any) -> bool:
    if response.status_code != 200:
        return False
    payload = _json_or_none(response)
    return isinstance(payload, dict) and str(payload.get("status", "")).lower() == "ok"


def _is_chat_entry(item: dict[str, Any]) -> bool:
    """Descarta embeddings, TTS y modelos de decisión nativos."""
    model_id = str(item.get("id", ""))
    architecture = item.get("architecture")
    if isinstance(architecture, dict):
        outputs = architecture.get("output_modalities")
        if isinstance(outputs, list) and outputs and "text" not in outputs:
            return False
    return "embed" not in model_id.lower()


def _entry_status(item: dict[str, Any]) -> str:
    status = item.get("status")
    if isinstance(status, dict):
        return str(status.get("value") or "").lower()
    if isinstance(status, str):
        return status.lower()
    return ""


class LlamaCppProvider(AIProvider):

    def __init__(self, model: str = "", base_url: str | None = None,
                 api_key: str | None = None):
        self._model = (model or "").strip()
        if base_url:
            self._base_url = llamacpp_url(base_url)
            self._url_configured = True
        else:
            saved = _saved_base_url()
            self._base_url = llamacpp_url(saved)
            # Una URL guardada (aunque sea la por defecto) o en el entorno es
            # una elección explícita: no se sustituye por el puerto antiguo.
            self._url_configured = bool(saved) or _env_url_set()
        if api_key is None:
            api_key = os.environ.get("LLAMACPP_API_KEY") or os.environ.get("LLAMA_API_KEY") or ""
        self._api_key = api_key.strip()

    # ── metadatos ────────────────────────────────────────────────────────────

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def info(self) -> ProviderInfo:
        model = self._model or "auto"
        return ProviderInfo(
            id="llamacpp",
            name=f"llama.cpp ({model})",
            model=model,
            free_tier=True,
            requires_key=False,
            description=f"Modelo local '{model}' · llama-server OpenAI-compatible",
            color="#f97316",
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

    def _legacy_fallback_allowed(self) -> bool:
        """Solo se prueba el puerto antiguo si no hay ninguna URL configurada."""
        return (
            not self._url_configured
            and not _env_url_set()
            and self._base_url == LLAMACPP_DEFAULT_URL
        )

    def _candidate_urls(self) -> list[str]:
        urls = [self._base_url]
        if self._legacy_fallback_allowed():
            urls.append(LLAMACPP_LEGACY_URL)
        return urls

    # ── descubrimiento ───────────────────────────────────────────────────────

    def _connection_error(self, cause: Exception | None) -> RuntimeError:
        error = RuntimeError(
            f"No se puede conectar con llama.cpp en {self._base_url}. "
            "Inicia llama-server (p. ej. «llama-server -m modelo.gguf»); por defecto "
            "escucha en 127.0.0.1:9931 (las versiones anteriores a octubre de 2026 "
            "usaban el puerto 8080). Puedes cambiar la URL en Ajustes › Modelos."
        )
        error.__cause__ = cause
        return error

    def _looks_like_llama_server(self, client: httpx.Client, url: str,
                                 health: Any) -> bool:
        """¿Lo que responde en el puerto antiguo es llama-server?

        Sí si ``/health`` da 200 ``{"status": "ok"}`` o 503 «Loading model», o
        si ``/v1/models`` devuelve una lista ``data``. Cualquier otro servicio
        que escuche en 8080 (p. ej. con un 404) no se adopta.
        """
        if _is_health_ok(health) or _is_loading_response(health):
            return True
        try:
            response = client.get(f"{url}/v1/models", headers=self._headers())
        except httpx.HTTPError:
            return False
        if response.status_code != 200:
            return False
        payload = _json_or_none(response)
        return isinstance(payload, dict) and isinstance(payload.get("data"), list)

    def _check_health(self, client: httpx.Client) -> None:
        """Comprueba ``/health`` probando el puerto antiguo si hace falta."""
        primary = self._base_url
        try:
            response = client.get(f"{primary}/health")
        except httpx.TimeoutException as exc:
            raise RuntimeError(
                f"llama.cpp no respondió a tiempo en {primary}. "
                "Comprueba que llama-server esté arrancado y no bloqueado."
            ) from exc
        except httpx.HTTPError as exc:
            primary_exc = exc
        else:
            if response.status_code == 503:
                raise RuntimeError(_LOADING_MESSAGE)
            # 200 = listo. Otros códigos (p. ej. 404 en builds antiguas) no son
            # concluyentes: se continúa con /v1/models.
            return

        if self._legacy_fallback_allowed():
            legacy = LLAMACPP_LEGACY_URL
            try:
                response = client.get(f"{legacy}/health")
            except httpx.HTTPError:
                response = None
            if response is not None and self._looks_like_llama_server(client, legacy, response):
                self._base_url = legacy
                if response.status_code == 503:
                    raise RuntimeError(_LOADING_MESSAGE)
                return
        # Se informa del fallo de la URL principal (no de lo que haya en 8080).
        raise self._connection_error(primary_exc)

    def _fetch_entries(self) -> list[dict[str, Any]]:
        with _client(timeout=_DISCOVERY_TIMEOUT) as client:
            self._check_health(client)
            try:
                response = client.get(f"{self._base_url}/v1/models", headers=self._headers())
            except httpx.TimeoutException as exc:
                raise RuntimeError(
                    f"llama.cpp no respondió a tiempo al listar modelos en {self._base_url}."
                ) from exc
            except httpx.HTTPError as exc:
                raise RuntimeError(
                    f"No se puede conectar con llama.cpp en {self._base_url}."
                ) from exc

        if response.status_code == 503:
            raise RuntimeError(_LOADING_MESSAGE)
        if response.status_code == 401:
            raise RuntimeError(
                "llama.cpp rechazó la petición (HTTP 401): el servidor usa --api-key. "
                "Define LLAMACPP_API_KEY con esa clave."
            )
        if response.status_code >= 400:
            raise response_error(response, SERVICE)

        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError(
                "llama.cpp devolvió una respuesta no válida al listar modelos."
            ) from exc

        items = payload.get("data", []) if isinstance(payload, dict) else []
        return [
            item for item in (items if isinstance(items, list) else [])
            if isinstance(item, dict) and item.get("id")
        ]

    def _discover(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        entries = self._fetch_entries()
        return entries, [e for e in entries if _is_chat_entry(e)]

    def list_models(self) -> list[str]:
        """Ids de chat expuestos por llama-server (conserva el error de conexión)."""
        return [str(e["id"]) for e in self._discover()[1]]

    def available_models(self) -> list[str]:
        try:
            return self.list_models()
        except Exception:
            return []

    def _resolve_model(self, entries: list[dict[str, Any]],
                       chat_entries: list[dict[str, Any]]) -> str:
        all_ids = [str(e["id"]) for e in entries]
        chat_ids = [str(e["id"]) for e in chat_entries]

        if self._model:
            if self._model in chat_ids:
                return self._model
            if self._model in all_ids:
                raise RuntimeError(
                    f"El modelo de llama.cpp '{self._model}' no es un modelo de chat "
                    "y no está disponible para conversar. Elige otro o deja el modelo "
                    "en «Automático»."
                )
            raise RuntimeError(
                f"El modelo de llama.cpp '{self._model}' no está cargado en el servidor. "
                f"Modelos disponibles: {', '.join(chat_ids) or 'ninguno'}. "
                "Deja el modelo en «Automático» para usar el que tenga cargado."
            )

        if chat_entries:
            for entry in chat_entries:
                if _entry_status(entry) == "loaded":
                    return str(entry["id"])
            return chat_ids[0]
        if entries:
            raise RuntimeError(
                "llama.cpp no tiene ningún modelo de chat cargado: solo expone "
                f"modelos de embeddings/audio ({', '.join(all_ids)}). "
                "Arranca llama-server con un modelo de chat (LLM)."
            )
        raise RuntimeError(
            "llama.cpp está activo, pero no expone ningún modelo. Arranca "
            "llama-server con «-m modelo.gguf» o carga uno en modo router."
        )

    def is_available(self) -> tuple[bool, str]:
        try:
            self._resolve_model(*self._discover())
            return True, ""
        except Exception as exc:
            return False, str(exc)

    # ── chat ─────────────────────────────────────────────────────────────────

    def _raise_for_status(self, response: Any) -> None:
        if response.status_code < 400:
            return
        try:
            response.read()
        except Exception:
            pass
        if response.status_code == 503:
            raise RuntimeError(_LOADING_MESSAGE)
        raise response_error(response, SERVICE)

    def send(
        self,
        messages: list[Message],
        on_chunk: Callable[[str], None] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        try:
            model = self._resolve_model(*self._discover())
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"llama.cpp no está disponible: {exc}") from exc

        payload = {
            "model": model,
            "messages": to_openai_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": bool(on_chunk),
        }
        url = f"{self._base_url}/v1/chat/completions"

        try:
            with _client(timeout=_CHAT_TIMEOUT, headers=self._headers()) as client:
                if on_chunk:
                    with client.stream("POST", url, json=payload) as response:
                        self._raise_for_status(response)
                        return stream_openai_sse(response, on_chunk, SERVICE)
                response = client.post(url, json=payload)
            self._raise_for_status(response)
            data = response.json()
            choices = (data.get("choices") or []) if isinstance(data, dict) else []
            if not choices or not isinstance(choices[0], dict):
                return ""
            message = choices[0].get("message") or {}
            return extract_openai_text(message.get("content", ""))
        except RuntimeError:
            raise
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Error de conexión con llama.cpp en {self._base_url}: {exc}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Error de llama.cpp: {exc}") from exc
