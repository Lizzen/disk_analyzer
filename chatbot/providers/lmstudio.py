"""Proveedor LM Studio mediante su API compatible con OpenAI.

LM Studio debe tener un modelo cargado y el servidor local activado. La URL
por defecto es ``http://127.0.0.1:1234/v1``; se puede cambiar con
``LM_STUDIO_URL`` o ``LMSTUDIO_URL``.
"""

from __future__ import annotations

import json
from typing import Any, Callable

import httpx

from .base import AIProvider, Message, ProviderInfo
from .local_http import (
    extract_openai_text,
    lm_studio_url,
    response_error,
    to_openai_messages,
)


_DISCOVERY_TIMEOUT = 3.0


class LMStudioProvider(AIProvider):

    def __init__(self, model: str = "", base_url: str | None = None):
        self._model = (model or "").strip()
        self._base_url = (base_url or lm_studio_url()).rstrip("/")

    @property
    def info(self) -> ProviderInfo:
        model = self._model or "auto"
        return ProviderInfo(
            id="lmstudio",
            name=f"LM Studio ({model})",
            model=model,
            free_tier=True,
            requires_key=False,
            description=f"Modelo local '{model}' · servidor OpenAI-compatible",
            color="#a78bfa",
        )

    def _fetch_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=_DISCOVERY_TIMEOUT) as client:
                response = client.get(f"{self._base_url}/models")
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"No se puede conectar con LM Studio en {self._base_url}. "
                "Abre LM Studio, carga un modelo y activa el servidor local."
            ) from exc

        if response.status_code >= 400:
            raise response_error(response, "LM Studio")

        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError("LM Studio devolvió una respuesta no válida al listar modelos.") from exc

        models = []
        for item in payload.get("data", []) if isinstance(payload, dict) else []:
            if isinstance(item, dict) and item.get("id"):
                models.append(str(item["id"]))
        return models

    def available_models(self) -> list[str]:
        """Lista los modelos que LM Studio expone en su servidor local."""
        try:
            return self.list_models()
        except Exception:
            return []

    def list_models(self) -> list[str]:
        """Lista modelos y conserva el error de conexión para la API/UI."""
        return self._fetch_models()

    def _resolve_model(self, models: list[str]) -> str:
        if self._model:
            if self._model in models:
                return self._model
            raise RuntimeError(
                f"El modelo de LM Studio '{self._model}' no está cargado. "
                f"Modelos disponibles: {', '.join(models) or 'ninguno'}."
            )
        if models:
            return models[0]
        raise RuntimeError(
            "LM Studio está activo, pero no expone ningún modelo. "
            "Carga un modelo y activa el servidor local."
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
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = payload.get("choices") or []
            if not choices or not isinstance(choices[0], dict):
                continue
            delta = choices[0].get("delta") or {}
            text = extract_openai_text(delta.get("content", "")) if isinstance(delta, dict) else ""
            if text:
                full.append(text)
                if on_chunk:
                    on_chunk(text)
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
            raise RuntimeError(f"LM Studio no está disponible: {exc}") from exc

        payload = {
            "model": model,
            "messages": to_openai_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": bool(on_chunk),
        }

        try:
            if on_chunk:
                timeout = httpx.Timeout(connect=5.0, read=None, write=15.0, pool=5.0)
                with httpx.Client(timeout=timeout) as client:
                    with client.stream(
                        "POST", f"{self._base_url}/chat/completions", json=payload
                    ) as response:
                        if response.status_code >= 400:
                            raise response_error(response, "LM Studio")
                        return self._stream_text(response, on_chunk)

            with httpx.Client(timeout=httpx.Timeout(connect=5.0, read=None, write=15.0, pool=5.0)) as client:
                response = client.post(
                    f"{self._base_url}/chat/completions", json=payload
                )
            if response.status_code >= 400:
                raise response_error(response, "LM Studio")
            data = response.json()
            choices = data.get("choices") or []
            if not choices or not isinstance(choices[0], dict):
                return ""
            message = choices[0].get("message") or {}
            return extract_openai_text(message.get("content", ""))
        except RuntimeError:
            raise
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Error de conexión con LM Studio en {self._base_url}: {exc}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Error de LM Studio: {exc}") from exc
