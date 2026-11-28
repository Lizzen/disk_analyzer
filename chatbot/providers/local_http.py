"""Helpers compartidos para proveedores LLM locales.

Ollama y LM Studio exponen APIs HTTP locales. Mantener la integración aquí
evita depender de SDKs opcionales que no siempre están instalados junto a la
aplicación empaquetada.
"""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx


def env_url(*names: str, default: str, default_port: int | None = None) -> str:
    """Devuelve la primera URL no vacía de las variables indicadas."""
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            if "://" not in value:
                value = f"http://{value}"
            parts = urlsplit(value)
            if default_port and parts.netloc:
                try:
                    has_port = parts.port is not None
                except ValueError:
                    has_port = True
                if not has_port:
                    value = urlunsplit(
                        (parts.scheme, f"{parts.netloc}:{default_port}",
                         parts.path, parts.query, parts.fragment)
                    )
            return value.rstrip("/")
    return default.rstrip("/")


def ollama_url() -> str:
    """URL de Ollama para el cliente.

    ``OLLAMA_HOST=0.0.0.0`` es una configuración de escucha válida para el
    servidor, pero no una dirección ideal para conectarse desde la aplicación;
    en ese caso usamos loopback y el puerto estándar.
    """
    base = env_url(
        "OLLAMA_HOST", default="http://127.0.0.1:11434", default_port=11434
    )
    parts = urlsplit(base)
    if parts.hostname in {"0.0.0.0", "::"}:
        port = f":{parts.port}" if parts.port else ":11434"
        base = urlunsplit((parts.scheme, f"127.0.0.1{port}", parts.path, parts.query, parts.fragment))
    return base.rstrip("/")


def lm_studio_url() -> str:
    """URL base OpenAI-compatible de LM Studio.

    Se acepta tanto ``http://host:1234`` como ``http://host:1234/v1`` para
    que la configuración sea tolerante a las dos formas habituales.
    """
    base = env_url(
        "LM_STUDIO_URL", "LMSTUDIO_URL",
        default="http://127.0.0.1:1234/v1",
        default_port=1234,
    )
    return base if base.lower().endswith("/v1") else f"{base}/v1"


# llama-server cambió su puerto por defecto de 8080 a 9931 en octubre de 2026
# (ggml-org/llama.cpp#30159); se prueba el antiguo si el nuevo no responde.
LLAMACPP_DEFAULT_URL = "http://127.0.0.1:9931"
LLAMACPP_LEGACY_URL = "http://127.0.0.1:8080"


def _strip_v1(url: str) -> str:
    url = url.rstrip("/")
    return url[:-3].rstrip("/") if url.lower().endswith("/v1") else url


def llamacpp_url(configured: str = "") -> str:
    """URL raíz (sin ``/v1``) de llama-server.

    Prioridad: ``LLAMACPP_URL``/``LLAMA_SERVER_URL`` > ajuste guardado >
    ``http://127.0.0.1:9931``. Se acepta la URL con o sin ``/v1``.
    """
    base = env_url("LLAMACPP_URL", "LLAMA_SERVER_URL", default="", default_port=9931)
    if not base:
        value = (configured or "").strip()
        if value and "://" not in value:
            value = f"http://{value}"
        base = value or LLAMACPP_DEFAULT_URL
    return _strip_v1(base)


def stream_openai_sse(response: Any, on_chunk: Any, service: str) -> str:
    """Lee un stream SSE ``/v1/chat/completions`` y devuelve el texto completo.

    Ignora ``reasoning_content`` (razonamiento) y eleva los errores que el
    servidor envía dentro del stream (``data: {"error": ...}``).
    """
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
        if not isinstance(payload, dict):
            continue
        if payload.get("error"):
            error = payload["error"]
            detail = error.get("message", "") if isinstance(error, dict) else str(error)
            raise RuntimeError(f"{service} devolvió un error: {detail}".rstrip(": "))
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


def _part_image_data(part: dict[str, Any]) -> str | None:
    """Extrae los datos base64 de los formatos de imagen usados por el chat."""
    if part.get("type") == "image":
        if part.get("data"):
            return str(part["data"])
        source = part.get("source") or {}
        if source.get("data"):
            return str(source["data"])

    if part.get("type") == "image_url":
        image_url = part.get("image_url") or {}
        url = image_url.get("url", "") if isinstance(image_url, dict) else ""
        if isinstance(url, str) and url.startswith("data:"):
            return url.split(",", 1)[-1]
    return None


def _part_image_url(part: dict[str, Any]) -> str | None:
    """Convierte una imagen interna a una data URI OpenAI-compatible."""
    if part.get("type") == "image_url":
        image_url = part.get("image_url") or {}
        url = image_url.get("url", "") if isinstance(image_url, dict) else ""
        return str(url) if url else None

    if part.get("type") == "image" and part.get("data"):
        mime = part.get("media_type", "image/jpeg")
        return f"data:{mime};base64,{part['data']}"

    if part.get("type") == "image" and isinstance(part.get("source"), dict):
        source = part["source"]
        if source.get("data"):
            mime = source.get("media_type", "image/jpeg")
            return f"data:{mime};base64,{source['data']}"
    return None


def _text_from_content(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content or "")
    return " ".join(
        str(part.get("text", ""))
        for part in content
        if isinstance(part, dict) and part.get("type") == "text"
    ).strip()


def to_ollama_messages(messages: list[Any]) -> list[dict[str, Any]]:
    """Convierte mensajes internos al formato ``/api/chat`` de Ollama."""
    result: list[dict[str, Any]] = []
    for message in messages:
        content = message.content
        if not isinstance(content, list):
            result.append({"role": message.role, "content": str(content or "")})
            continue

        entry: dict[str, Any] = {
            "role": message.role,
            "content": _text_from_content(content),
        }
        images = [
            data for part in content
            if isinstance(part, dict)
            for data in [_part_image_data(part)]
            if data
        ]
        if images:
            entry["images"] = images
        result.append(entry)
    return result


def to_openai_messages(messages: list[Any]) -> list[dict[str, Any]]:
    """Convierte mensajes internos al formato OpenAI usado por LM Studio."""
    result: list[dict[str, Any]] = []
    for message in messages:
        content = message.content
        if not isinstance(content, list):
            result.append({"role": message.role, "content": str(content or "")})
            continue

        parts: list[dict[str, Any]] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                parts.append({"type": "text", "text": str(part.get("text", ""))})
            elif part.get("type") in ("image", "image_url"):
                url = _part_image_url(part)
                if url:
                    parts.append({"type": "image_url", "image_url": {"url": url}})
        result.append({"role": message.role, "content": parts or ""})
    return result


def response_error(response: Any, service: str) -> RuntimeError:
    """Construye un error legible sin perder el detalle devuelto por el servidor."""
    detail = ""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            error = payload.get("error", payload.get("message", ""))
            if isinstance(error, dict):
                detail = str(error.get("message", error.get("detail", "")))
            else:
                detail = str(error or "")
    except Exception:
        pass
    if not detail:
        try:
            detail = response.text.strip()
        except Exception:
            detail = ""
    suffix = f": {detail[:300]}" if detail else ""
    return RuntimeError(f"{service} respondió HTTP {response.status_code}{suffix}")


def extract_openai_text(value: object) -> str:
    """Normaliza contenido string o multimodal devuelto por un servidor local."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(
            str(item.get("text", ""))
            for item in value
            if isinstance(item, dict) and item.get("type") in ("text", "output_text")
        )
    return str(value or "")


def local_error_code(exc: BaseException) -> str:
    """Clasifica errores locales para que la UI pueda mostrar ayuda específica."""
    current: BaseException | None = exc
    while current is not None:
        if isinstance(current, httpx.TimeoutException):
            return "timeout"
        if isinstance(current, httpx.ConnectError):
            return "service_unavailable"
        current = current.__cause__

    message = str(exc).lower()
    if "cargando el modelo" in message:
        return "model_loading"
    if "no respondió a tiempo" in message or "no respondio a tiempo" in message:
        return "timeout"
    if "modelo" in message and (
        "no está" in message or "no esta" in message or "ningún modelo" in message
    ):
        return "model_not_found"
    if "respuesta no válida" in message or "respuesta no valida" in message:
        return "invalid_response"
    if "no se puede conectar" in message or "conexión" in message or "conexion" in message:
        return "service_unavailable"
    return "provider_error"
