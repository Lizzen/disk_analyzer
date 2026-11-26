"""Catálogo de modelos de los proveedores cloud y migración de ids retirados.

Fuentes oficiales consultadas el 2026-11-26:

* Gemini:  https://ai.google.dev/gemini-api/docs/models  y  /deprecations
  (ahora servidas desde aistudio.google.com/docs/...)
* Claude:  https://platform.claude.com/docs/en/about-claude/models/overview
           https://platform.claude.com/docs/en/about-claude/model-deprecations
* Groq:    https://console.groq.com/docs/models  y  /docs/deprecations

Las listas estáticas sirven de valor por defecto y de respaldo cuando no se
puede consultar la API del proveedor (sin clave, sin red...). La tabla
``RETIRED_MODELS`` traduce los ids retirados (o deprecados con sustituto
anunciado) al modelo actual más cercano para que una configuración guardada
antigua siga funcionando sin intervención del usuario.
"""

from __future__ import annotations

# ── Modelos por defecto ───────────────────────────────────────────────────────
# Gemini: la guía de modelos recomienda "Gemini 4 Hydrogen o 3.5 Flash-Lite"
#   para proyectos nuevos; Flash-Lite es el más rápido/barato y tiene free tier.
# Groq: gpt-oss-120b es el sustituto oficial de los Llama 70B retirados.
# Claude: Haiku 5.5 es el modelo más rápido y económico de la gama actual.
DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-3.5-flash-lite",
    "groq": "openai/gpt-oss-120b",
    "claude": "claude-haiku-5-5",
}

# ── Modelos de chat seleccionables (orden = orden de la UI) ───────────────────
CLOUD_MODELS: dict[str, tuple[str, ...]] = {
    "gemini": (
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-3.1-flash-lite",
        "gemini-4-argon",
        "gemini-4-carbon",
        "gemini-4-neon",
        "gemini-3.1-pro-preview",
    ),
    "groq": (
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        # Preview (solo evaluación según Groq).
        "qwen/qwen3.8-27b",
        "minimaxai/minimax-m2.7",
    ),
    "claude": (
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-fable-5-2",
        "claude-sonnet-5",
        "claude-opus-5",
        "claude-opus-4-8",
        "claude-sonnet-4-6",
        "claude-haiku-4-5-20251001",
    ),
}

# ── Ids retirados → sustituto ─────────────────────────────────────────────────
# Se usa el sustituto que recomienda la documentación del proveedor salvo que
# ese sustituto también esté retirado/deprecado; en ese caso se resuelve la
# cadena hasta un modelo activo.
RETIRED_MODELS: dict[str, dict[str, str]] = {
    "gemini": {
        # Gemini 1.x (retirados antes de 2026; ya no figuran en la tabla).
        "gemini-pro": "gemini-3.6-flash",
        "gemini-1.0-pro": "gemini-3.6-flash",
        "gemini-1.5-flash": "gemini-3.6-flash",
        "gemini-1.5-flash-8b": "gemini-3.5-flash-lite",
        "gemini-1.5-pro": "gemini-3.8-flash",
        # Gemini 2.0 (apagados el 2026-06-01 / 2025-12-09).
        "gemini-2.0-flash": "gemini-3.6-flash",
        "gemini-2.0-flash-001": "gemini-3.6-flash",
        "gemini-2.0-flash-exp": "gemini-3.6-flash",
        "gemini-2.0-flash-lite": "gemini-3.1-flash-lite",
        "gemini-2.0-flash-lite-001": "gemini-3.1-flash-lite",
        "gemini-2.0-flash-lite-preview": "gemini-3.1-flash-lite",
        "gemini-2.0-flash-lite-preview-02-05": "gemini-3.1-flash-lite",
        # Gemini 2.5 (Pro y Flash se apagan el 2026-12-01 con auto-ruteo).
        "gemini-2.5-pro": "gemini-3.8-flash",
        "gemini-2.5-pro-preview-03-25": "gemini-3.8-flash",
        "gemini-2.5-pro-preview-05-06": "gemini-3.8-flash",
        "gemini-2.5-pro-preview-06-05": "gemini-3.8-flash",
        "gemini-2.5-flash": "gemini-3.5-flash-lite",
        "gemini-2.5-flash-preview-05-20": "gemini-3.6-flash",
        "gemini-2.5-flash-preview-09-2025": "gemini-3.6-flash",
        "gemini-2.5-flash-lite-preview-09-2025": "gemini-3.1-flash-lite",
        # Gemini 3 preview / versiones con auto-ruteo.
        "gemini-3-pro-preview": "gemini-3.1-pro-preview",
        "gemini-3.1-flash-lite-preview": "gemini-3.1-flash-lite",
        "gemini-3.5-flash": "gemini-3.6-flash",
        "gemini-3.7-flash": "gemini-3.8-flash",
    },
    "groq": {
        # Llama 3.x / 3.1 / 3.2 (retirados en 2024-2025).
        "llama-3.1-70b-versatile": "openai/gpt-oss-120b",
        "llama-3.1-70b-specdec": "openai/gpt-oss-120b",
        "llama-3.3-70b-specdec": "openai/gpt-oss-120b",
        "llama3-70b-8192": "openai/gpt-oss-120b",
        "llama3-8b-8192": "openai/gpt-oss-20b",
        "llama3-groq-70b-8192-tool-use-preview": "openai/gpt-oss-120b",
        "llama3-groq-8b-8192-tool-use-preview": "openai/gpt-oss-20b",
        "llama-3.2-1b-preview": "openai/gpt-oss-20b",
        "llama-3.2-3b-preview": "openai/gpt-oss-20b",
        "llama-3.2-11b-text-preview": "openai/gpt-oss-20b",
        "llama-3.2-90b-text-preview": "openai/gpt-oss-120b",
        "llama-3.2-11b-vision-preview": "openai/gpt-oss-120b",
        "llama-3.2-90b-vision-preview": "openai/gpt-oss-120b",
        # Retirados el 2026-08-16 (free/developer tier).
        "llama-3.3-70b-versatile": "openai/gpt-oss-120b",
        "llama-3.1-8b-instant": "openai/gpt-oss-20b",
        # Llama 4 (retirados el 2026-03-09 y 2026-07-17).
        "meta-llama/llama-4-scout-17b-16e-instruct": "openai/gpt-oss-120b",
        "meta-llama/llama-4-maverick-17b-128e-instruct": "openai/gpt-oss-120b",
        # Otros modelos de chat retirados.
        "mixtral-8x7b-32768": "openai/gpt-oss-120b",
        "gemma-7b-it": "openai/gpt-oss-20b",
        "gemma2-9b-it": "openai/gpt-oss-20b",
        "mistral-saba-24b": "openai/gpt-oss-120b",
        "qwen-qwq-32b": "openai/gpt-oss-120b",
        "qwen-2.5-32b": "openai/gpt-oss-120b",
        "qwen-2.5-coder-32b": "openai/gpt-oss-120b",
        "qwen-2.5-72b-instruct": "openai/gpt-oss-120b",
        "qwen-2.5-coder-32b-instruct": "openai/gpt-oss-120b",
        "qwen/qwen3-32b": "openai/gpt-oss-120b",
        "qwen/qwen3.6-27b": "qwen/qwen3.8-27b",
        "deepseek-r1-distill-llama-70b": "openai/gpt-oss-120b",
        "deepseek-r1-distill-llama-70b-specdec": "openai/gpt-oss-120b",
        "deepseek-r1-distill-qwen-32b": "openai/gpt-oss-120b",
        "moonshotai/kimi-k2-instruct": "openai/gpt-oss-120b",
        "moonshotai/kimi-k2-instruct-0905": "openai/gpt-oss-120b",
        # Groq Compound (retirado el 2026-09-21, sin sustituto oficial).
        "groq/compound": "openai/gpt-oss-120b",
        "groq/compound-mini": "openai/gpt-oss-20b",
        # Modelos de moderación que nunca sirvieron para chat.
        "llama-guard-3-8b": "openai/gpt-oss-120b",
        "meta-llama/llama-guard-4-12b": "openai/gpt-oss-120b",
        "meta-llama-guard-4-12b": "openai/gpt-oss-120b",
    },
    "claude": {
        "claude-instant-1.0": "claude-haiku-5-5",
        "claude-instant-1.1": "claude-haiku-5-5",
        "claude-instant-1.2": "claude-haiku-5-5",
        "claude-1.0": "claude-haiku-5-5",
        "claude-1.1": "claude-haiku-5-5",
        "claude-1.2": "claude-haiku-5-5",
        "claude-1.3": "claude-haiku-5-5",
        "claude-2.0": "claude-opus-4-8",
        "claude-2.1": "claude-opus-4-8",
        "claude-3-sonnet-20240229": "claude-sonnet-5-5",
        "claude-3-opus-20240229": "claude-opus-4-8",
        "claude-3-opus-latest": "claude-opus-4-8",
        # La documentación propone Haiku 4.5 para los Haiku 3.x; usamos la
        # generación actual (Haiku 5.5), que es igual de rápida y más barata.
        "claude-3-haiku-20240307": "claude-haiku-5-5",
        "claude-3-5-haiku-20241022": "claude-haiku-5-5",
        "claude-3-5-haiku-latest": "claude-haiku-5-5",
        "claude-3-5-sonnet-20240620": "claude-sonnet-5-5",
        "claude-3-5-sonnet-20241022": "claude-sonnet-5-5",
        "claude-3-5-sonnet-latest": "claude-sonnet-5-5",
        "claude-3-7-sonnet-20250219": "claude-sonnet-5-5",
        "claude-3-7-sonnet-latest": "claude-sonnet-5-5",
        "claude-sonnet-4-20250514": "claude-sonnet-5-5",
        "claude-sonnet-4-0": "claude-sonnet-5-5",
        "claude-opus-4-20250514": "claude-opus-4-8",
        "claude-opus-4-0": "claude-opus-4-8",
        "claude-opus-4-1-20250805": "claude-opus-4-8",
        "claude-opus-4-1": "claude-opus-4-8",
        # Deprecados con fecha de retirada (2026-11-30 y 2027-01-22).
        "claude-sonnet-4-5-20250929": "claude-sonnet-5-5",
        "claude-sonnet-4-5": "claude-sonnet-5-5",
        "claude-opus-4-5-20251101": "claude-opus-5-5",
        "claude-opus-4-5": "claude-opus-5-5",
    },
}

# Clave de settings.json → proveedor
MODEL_SETTING_KEYS: dict[str, str] = {
    "GEMINI_MODEL": "gemini",
    "GROQ_MODEL": "groq",
    "CLAUDE_MODEL": "claude",
}


def migrate_model(provider: str, model: str | None) -> str:
    """Devuelve el id vigente para ``model``.

    * Vacío → modelo por defecto del proveedor.
    * Id retirado → sustituto de ``RETIRED_MODELS``.
    * Cualquier otro id (incluidos los desconocidos) se respeta tal cual:
      el usuario puede tener acceso a modelos que no están en la lista.
    """
    value = (model or "").strip()
    if not value:
        return DEFAULT_MODELS.get(provider, "")
    if value.startswith("models/"):
        value = value.removeprefix("models/")
    table = RETIRED_MODELS.get(provider, {})
    seen: set[str] = set()
    while value in table and value not in seen:
        seen.add(value)
        value = table[value]
    return value


def migrate_settings(data: dict) -> dict[str, tuple[str, str]]:
    """Migra en sitio los modelos cloud de ``data``.

    Devuelve ``{clave: (antes, después)}`` con los cambios aplicados.
    """
    changes: dict[str, tuple[str, str]] = {}
    for key, provider in MODEL_SETTING_KEYS.items():
        old = data.get(key)
        if not isinstance(old, str) or not old.strip():
            continue
        new = migrate_model(provider, old)
        if new != old:
            data[key] = new
            changes[key] = (old, new)
    return changes
