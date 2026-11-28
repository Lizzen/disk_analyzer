"""
Proveedor Groq — modelos abiertos (GPT-OSS, Qwen...) con inferencia muy rápida.
Tier gratuito disponible. API key gratis en: https://console.groq.com
Instalar: pip install groq   (cliente de la API OpenAI-compatible
https://api.groq.com/openai/v1).

Notas (console.groq.com/docs, nov. 2026):
* Los Llama 3.x se retiraron del free/developer tier el 16/08/2026; los
  sustitutos oficiales son openai/gpt-oss-120b y openai/gpt-oss-20b.
* ``max_tokens`` está deprecado en favor de ``max_completion_tokens``.
* GPT-OSS razona antes de responder (``reasoning_effort`` low/medium/high, por
  defecto medium) y ese razonamiento cuenta en ``max_completion_tokens``: se
  pide esfuerzo ``low`` y se reserva margen para que la respuesta no quede vacía.
"""

from __future__ import annotations
from typing import Callable

from .base import AIProvider, Message, ProviderInfo
from chatbot.config import get_key

REASONING_HEADROOM_TOKENS = 2048

# Ids de /openai/v1/models que no son modelos de chat.
_NON_CHAT_MARKERS = (
    "whisper", "tts", "orpheus", "playai", "guard", "safeguard", "compound",
)


def is_reasoning_model(model: str) -> bool:
    return model.startswith("openai/gpt-oss") or model.startswith("qwen/")


def is_chat_model(model_id: str) -> bool:
    lowered = model_id.lower()
    return not any(marker in lowered for marker in _NON_CHAT_MARKERS)


def build_request(model: str, api_msgs: list, temperature: float, max_tokens: int) -> dict:
    request: dict = {
        "model": model,
        "messages": api_msgs,
        "temperature": temperature,
        "max_completion_tokens": max(1, int(max_tokens or 0)),
    }
    if is_reasoning_model(model):
        request["max_completion_tokens"] += REASONING_HEADROOM_TOKENS
        if model.startswith("openai/gpt-oss"):
            request["reasoning_effort"] = "low"
            request["include_reasoning"] = False
        else:
            # Qwen: "none" desactiva el razonamiento en Groq.
            request["reasoning_effort"] = "none"
    return request


class GroqProvider(AIProvider):

    @property
    def info(self) -> ProviderInfo:
        from chatbot import config as cfg
        model = cfg.GROQ_MODEL
        return ProviderInfo(
            id="groq",
            name="Groq",
            model=model,
            free_tier=True,
            requires_key=True,
            description=f"{model} · tier gratuito · ultra-rápido",
            color="#f7b731",
        )

    def is_available(self) -> tuple[bool, str]:
        try:
            import groq  # noqa: F401
        except ImportError:
            return False, "Instala groq:  pip install groq"
        key = get_key("GROQ_API_KEY")
        if not key:
            return False, "Falta GROQ_API_KEY — obtén una gratis en console.groq.com"
        return True, ""

    def list_models(self) -> list[str]:
        """Modelos de chat activos para la clave (GET /openai/v1/models)."""
        from groq import Groq

        key = get_key("GROQ_API_KEY")
        if not key:
            raise RuntimeError("Falta GROQ_API_KEY")
        client = Groq(api_key=key, timeout=10.0, max_retries=0)
        models = []
        for m in client.models.list().data:
            model_id = str(getattr(m, "id", "") or "")
            if not model_id or getattr(m, "active", True) is False:
                continue
            if is_chat_model(model_id):
                models.append(model_id)
        return sorted(models)

    def send(
        self,
        messages: list[Message],
        on_chunk: Callable[[str], None] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        from groq import Groq
        from chatbot import config as cfg

        key = get_key("GROQ_API_KEY")
        model = cfg.GROQ_MODEL
        client = Groq(api_key=key)

        def _to_content(content):
            if isinstance(content, str):
                return content
            # Groq vision: formato OpenAI image_url con data URI
            parts = []
            for p in content:
                if p.get("type") == "text":
                    parts.append({"type": "text", "text": p["text"]})
                elif p.get("type") == "image":
                    parts.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{p['media_type']};base64,{p['data']}"},
                    })
            return parts if parts else ""

        api_msgs = [{"role": m.role, "content": _to_content(m.content)} for m in messages]
        request = build_request(model, api_msgs, temperature, max_tokens)

        try:
            if on_chunk:
                stream = client.chat.completions.create(**request, stream=True)
                full = []
                for chunk in stream:
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta.content or ""
                    if delta:
                        full.append(delta)
                        on_chunk(delta)
                return "".join(full)
            else:
                resp = client.chat.completions.create(**request)
                return resp.choices[0].message.content or ""
        except Exception as exc:
            raise RuntimeError(f"Groq error: {exc}") from exc
