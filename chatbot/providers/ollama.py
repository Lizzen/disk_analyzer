"""Proveedor Ollama usando directamente su API HTTP local.

No requiere el paquete Python ``ollama``. Ollama debe estar ejecutándose y
tener al menos un modelo descargado, por ejemplo ``ollama pull llama3.2``.
"""

from __future__ import annotations

import json
from typing import Any, Callable

import httpx

from .base import AIProvider, Message, ProviderInfo
from .local_http import (
    ollama_url,
    response_error,
    to_ollama_messages,
)


_DEFAULT_MODEL = "llama3.2"
_DISCOVERY_TIMEOUT = 3.0


class OllamaProvider(AIProvider):

    def __init__(self, model: str = _DEFAULT_MODEL, base_url: str | None = None):
        self._model = (model or "").strip()
        self._base_url = (base_url or ollama_url()).rstrip("/")

    @property
    def info(self) -> ProviderInfo:
        model = self._model or "auto"
        return ProviderInfo(
            id="ollama",
            name=f"Ollama ({model})",
            model=model,
            free_tier=True,
            requires_key=False,
            description=f"Modelo local '{model}' · privado · sin internet",
            color="#4ecdc4",
        )

    def _fetch_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=_DISCOVERY_TIMEOUT) as client:
                response = client.get(f"{self._base_url}/api/tags")
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"No se puede conectar con Ollama en {self._base_url}. "
                "Abre Ollama o ejecuta `ollama serve`."
            ) from exc

        if response.status_code >= 400:
            raise response_error(response, "Ollama")

        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError("Ollama devolvió una respuesta no válida al listar modelos.") from exc

        models = []
        for item in payload.get("models", []) if isinstance(payload, dict) else []:
            if isinstance(item, dict):
                name = item.get("name") or item.get("model")
                if name:
                    models.append(str(name))
        return models

    def available_models(self) -> list[str]:
        """Lista los modelos instalados en el servidor Ollama local."""
        try:
            return self.list_models()
        except Exception:
            return []

    def list_models(self) -> list[str]:
        """Lista modelos y conserva el error de conexión para la API/UI."""
        return self._fetch_models()

    def _resolve_model(self, models: list[str]) -> str:
        requested = self._model.strip()
        if requested:
            if requested in models:
                return requested
            # Ollama suele devolver ``modelo:latest`` aunque el usuario haya
            # escrito simplemente ``modelo``.
            tagged = next((m for m in models if m.startswith(f"{requested}:")), None)
            if tagged:
                return tagged
            raise RuntimeError(
                f"El modelo Ollama '{requested}' no está instalado. "
                f"Modelos disponibles: {', '.join(models) or 'ninguno'}."
            )
        if models:
            return models[0]
        raise RuntimeError(
            "Ollama está activo, pero no hay modelos instalados. "
            "Ejecuta `ollama pull llama3.2` y vuelve a detectar."
        )

    def is_available(self) -> tuple[bool, str]:
        try:
            models = self._fetch_models()
            self._resolve_model(models)
            return True, ""
        except Exception as exc:
            return False, str(exc)

    @staticmethod
    def _stream_text(response: Any, on_chunk: Callable[[str], None] | None) -> str:
        full: list[str] = []
        for raw_line in response.iter_lines():
            if isinstance(raw_line, bytes):
                raw_line = raw_line.decode("utf-8", errors="replace")
            line = str(raw_line).strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = payload.get("message") or {}
            text = message.get("content", "") if isinstance(message, dict) else ""
            # Algunas versiones/compatibilidad de Ollama usan `response`.
            text = text or payload.get("response", "")
            if text:
                full.append(str(text))
                if on_chunk:
                    on_chunk(str(text))
        return "".join(full)

    def send(
        self,
        messages: list[Message],
        on_chunk: Callable[[str], None] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        try:
            model = self._resolve_model(self._fetch_models())
        except Exception as exc:
            if isinstance(exc, RuntimeError):
                raise
            raise RuntimeError(f"Ollama no está disponible: {exc}") from exc

        payload = {
            "model": model,
            "messages": to_ollama_messages(messages),
            "stream": bool(on_chunk),
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        try:
            if on_chunk:
                timeout = httpx.Timeout(connect=5.0, read=None, write=15.0, pool=5.0)
                with httpx.Client(timeout=timeout) as client:
                    with client.stream("POST", f"{self._base_url}/api/chat", json=payload) as response:
                        if response.status_code >= 400:
                            raise response_error(response, "Ollama")
                        return self._stream_text(response, on_chunk)

            with httpx.Client(timeout=httpx.Timeout(connect=5.0, read=None, write=15.0, pool=5.0)) as client:
                response = client.post(f"{self._base_url}/api/chat", json=payload)
            if response.status_code >= 400:
                raise response_error(response, "Ollama")
            data = response.json()
            message = data.get("message") or {}
            return str(message.get("content", "") if isinstance(message, dict) else "")
        except RuntimeError:
            raise
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Error de conexión con Ollama en {self._base_url}: {exc}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Error de Ollama: {exc}") from exc
