"""
Proveedor Anthropic Claude (Messages API).
Modelos: claude-haiku-5-5 (más rápido y barato), claude-sonnet-5-5,
claude-opus-5-5 (ver chatbot/model_catalog.py).
Instalar: pip install anthropic
Tier: créditos de trial gratuitos al registrarse; luego de pago.

Notas de la API (platform.claude.com/docs, nov. 2026):
* Los modelos Claude 4.7+ rechazan ``temperature``/``top_p``/``top_k`` con
  valores no por defecto, y la versión de API ``2026-10-21`` los elimina en
  todos los modelos: aquí no se envían nunca.
* El pensamiento adaptativo está activo por defecto en los modelos actuales y
  sus tokens cuentan dentro de ``max_tokens``; se reserva margen extra para
  que la respuesta visible no quede vacía.
"""

from __future__ import annotations
from typing import Callable

from .base import AIProvider, Message, ProviderInfo
from chatbot.config import get_key

# Margen para los tokens de pensamiento adaptativo (se facturan solo los
# tokens realmente generados, así que el margen no encarece las respuestas).
THINKING_HEADROOM_TOKENS = 4096


def output_budget(max_tokens: int) -> int:
    return max(1, int(max_tokens or 0)) + THINKING_HEADROOM_TOKENS


class ClaudeProvider(AIProvider):

    @property
    def info(self) -> ProviderInfo:
        from chatbot import config as cfg
        model = cfg.CLAUDE_MODEL
        return ProviderInfo(
            id="claude",
            name="Claude (Anthropic)",
            model=model,
            free_tier=False,
            requires_key=True,
            description=f"{model} · créditos trial al registrarse",
            color="#e94560",
        )

    def is_available(self) -> tuple[bool, str]:
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False, "Instala anthropic:  pip install anthropic"
        key = get_key("ANTHROPIC_API_KEY")
        if not key:
            return False, "Falta ANTHROPIC_API_KEY en chatbot/config.py o variable de entorno"
        return True, ""

    def list_models(self) -> list[str]:
        """Modelos disponibles para la clave configurada (GET /v1/models)."""
        import anthropic

        key = get_key("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("Falta ANTHROPIC_API_KEY")
        client = anthropic.Anthropic(api_key=key, timeout=10.0, max_retries=0)
        return [m.id for m in client.models.list(limit=100) if getattr(m, "id", "")]

    def send(
        self,
        messages: list[Message],
        on_chunk: Callable[[str], None] | None = None,
        temperature: float = 0.7,  # noqa: ARG002 — no admitido por los modelos actuales
        max_tokens: int = 1024,
    ) -> str:
        import anthropic
        from chatbot import config as cfg

        key = get_key("ANTHROPIC_API_KEY")
        model = cfg.CLAUDE_MODEL
        client = anthropic.Anthropic(api_key=key)

        def _to_content(content):
            if isinstance(content, str):
                return content
            result = []
            for p in content:
                if p.get("type") == "text":
                    result.append({"type": "text", "text": p["text"]})
                elif p.get("type") == "image":
                    result.append({
                        "type": "image",
                        "source": {"type": "base64", "media_type": p["media_type"], "data": p["data"]},
                    })
            return result

        system = ""
        api_msgs = []
        for m in messages:
            if m.role == "system":
                system = m.content if isinstance(m.content, str) else ""
            else:
                api_msgs.append({"role": m.role, "content": _to_content(m.content)})

        request = {
            "model": model,
            "max_tokens": output_budget(max_tokens),
            "messages": api_msgs,
        }
        if system:
            request["system"] = system

        try:
            if on_chunk:
                full = []
                with client.messages.stream(**request) as stream:
                    for text in stream.text_stream:
                        if text:
                            full.append(text)
                            on_chunk(text)
                return "".join(full)
            resp = client.messages.create(**request)
            # Con pensamiento adaptativo el primer bloque puede ser "thinking".
            return "".join(
                getattr(block, "text", "") or ""
                for block in resp.content
                if getattr(block, "type", "") == "text"
            )
        except Exception as exc:
            raise RuntimeError(f"Claude error: {exc}") from exc
