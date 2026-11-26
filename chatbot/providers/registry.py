"""Registro único y lazy de proveedores de IA."""

from __future__ import annotations

from collections.abc import Iterable

from .base import AIProvider


PROVIDER_IDS = ("gemini", "groq", "claude", "ollama", "lmstudio", "llamacpp")
LOCAL_PROVIDER_IDS = frozenset({"ollama", "lmstudio", "llamacpp"})
CLOUD_PROVIDER_IDS = ("gemini", "groq", "claude")


def create_provider(provider_id: str) -> AIProvider:
    """Crea un proveedor por id sin importar SDKs innecesarios al arrancar."""
    from chatbot import config as cfg

    if provider_id == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider()
    if provider_id == "groq":
        from .groq_p import GroqProvider

        return GroqProvider()
    if provider_id == "claude":
        from .claude import ClaudeProvider

        return ClaudeProvider()
    if provider_id == "ollama":
        from .ollama import OllamaProvider

        return OllamaProvider(cfg.OLLAMA_MODEL)
    if provider_id == "lmstudio":
        from .lmstudio import LMStudioProvider

        return LMStudioProvider(cfg.LM_STUDIO_MODEL)
    if provider_id == "llamacpp":
        from .llamacpp import LlamaCppProvider

        return LlamaCppProvider(cfg.LLAMACPP_MODEL)
    raise ValueError(f"Proveedor desconocido: {provider_id}")


def iter_providers(ids: Iterable[str] = PROVIDER_IDS) -> list[AIProvider]:
    return [create_provider(provider_id) for provider_id in ids]

