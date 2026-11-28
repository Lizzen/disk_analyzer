"""
Proveedor Google Gemini.
Tier gratuito disponible (p. ej. gemini-3.5-flash-lite, gemini-3.6-flash,
gemini-4-hydrogen; ver chatbot/model_catalog.py).
Instalar: pip install google-genai   (el SDK antiguo google-generativeai está
deprecado desde el 30/11/2025).

Se usa ``generateContent`` (``client.models.generate_content[_stream]``), que la
documentación mantiene "totalmente soportado" aunque recomiende la nueva
Interactions API para desarrollos nuevos; la Interactions API sigue marcada
como experimental en el SDK fijado en requirements.txt.

Notas (aistudio.google.com/docs, nov. 2026):
* Para Gemini 3+ Google recomienda dejar ``temperature`` en su valor por
  defecto (1.0): valores menores pueden provocar bucles; no se envía.
* Los tokens de razonamiento cuentan dentro de ``max_output_tokens``; se
  reserva margen extra para que la respuesta visible no quede vacía.
"""

from __future__ import annotations
from typing import Callable

from .base import AIProvider, Message, ProviderInfo
from chatbot.config import get_key

THINKING_HEADROOM_TOKENS = 4096

# Modelos que devuelve models.list() pero que no sirven para un chat de texto.
_NON_CHAT_MARKERS = (
    "embedding", "image", "imagen", "tts", "live", "transcribe", "veo",
    "lyria", "robotics", "computer-use", "omni", "genie", "decision",
    "deep-research", "antigravity", "aqa", "learnlm",
)


def output_budget(max_tokens: int) -> int:
    return max(1, int(max_tokens or 0)) + THINKING_HEADROOM_TOKENS


def is_chat_model(name: str, supported_actions: list[str] | None) -> bool:
    model_id = name.removeprefix("models/")
    if supported_actions is not None and "generateContent" not in supported_actions:
        return False
    if not model_id.startswith("gemini-"):
        return False
    return not any(marker in model_id for marker in _NON_CHAT_MARKERS)


class GeminiProvider(AIProvider):

    @property
    def info(self) -> ProviderInfo:
        from chatbot import config as cfg
        model = cfg.GEMINI_MODEL
        return ProviderInfo(
            id="gemini",
            name="Google Gemini",
            model=model,
            free_tier=True,
            requires_key=True,
            description=f"{model} · gratis · requiere API key de Google AI Studio",
            color="#4285f4",
        )

    def is_available(self) -> tuple[bool, str]:
        try:
            import google.genai  # noqa: F401
        except ImportError:
            return False, "Instala google-genai:  pip install google-genai"
        key = get_key("GEMINI_API_KEY")
        if not key:
            return False, "Falta GEMINI_API_KEY en la configuración"
        return True, ""

    def list_models(self) -> list[str]:
        """Modelos de chat disponibles para la clave (models.list)."""
        from google import genai

        key = get_key("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("Falta GEMINI_API_KEY")
        client = genai.Client(api_key=key)
        models = []
        for m in client.models.list():
            name = str(getattr(m, "name", "") or "")
            if is_chat_model(name, getattr(m, "supported_actions", None)):
                models.append(name.removeprefix("models/"))
        return models

    def send(
        self,
        messages: list[Message],
        on_chunk: Callable[[str], None] | None = None,
        temperature: float = 0.7,  # noqa: ARG002 — Gemini 3+: usar el valor por defecto
        max_tokens: int = 1024,
    ) -> str:
        from google import genai
        from google.genai import types
        from chatbot import config as cfg

        key = get_key("GEMINI_API_KEY")
        _MODEL = cfg.GEMINI_MODEL
        client = genai.Client(api_key=key)

        system_content = None
        chat_msgs: list[Message] = []
        for m in messages:
            if m.role == "system":
                system_content = m.content
            else:
                chat_msgs.append(m)

        def _to_parts(content) -> list:
            """Convierte content (str o lista multipart) a lista de types.Part."""
            if isinstance(content, str):
                return [types.Part(text=content)]
            parts = []
            for p in content:
                if p.get("type") == "text":
                    parts.append(types.Part(text=p["text"]))
                elif p.get("type") == "image":
                    import base64
                    parts.append(types.Part(
                        inline_data=types.Blob(
                            mime_type=p["media_type"],
                            data=base64.b64decode(p["data"]),
                        )
                    ))
            return parts

        history = []
        for m in chat_msgs[:-1]:
            role = "user" if m.role == "user" else "model"
            history.append(types.Content(role=role, parts=_to_parts(m.content)))

        last_content = chat_msgs[-1].content if chat_msgs else ""
        last_parts   = _to_parts(last_content)

        config_kwargs: dict = {"max_output_tokens": output_budget(max_tokens)}
        if system_content:
            config_kwargs["system_instruction"] = system_content

        try:
            if on_chunk:
                stream = client.models.generate_content_stream(
                    model=_MODEL,
                    contents=history + [types.Content(role="user", parts=last_parts)],
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                full = []
                for chunk in stream:
                    text = chunk.text or ""
                    if text:
                        full.append(text)
                        on_chunk(text)
                return "".join(full)
            else:
                response = client.models.generate_content(
                    model=_MODEL,
                    contents=history + [types.Content(role="user", parts=last_parts)],
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                return response.text or ""
        except Exception as exc:
            raise RuntimeError(f"Gemini error: {exc}") from exc
