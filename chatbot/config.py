"""
Configuración de API keys y proveedor activo.

Las claves se guardan en el Administrador de Credenciales de Windows (keyring).
Los ajustes no sensibles (proveedor, modelos) se guardan en JSON:
  %APPDATA%/DiskAnalyzer/settings.json

También se pueden sobreescribir con variables de entorno.
Prioridad: variable de entorno > keyring > archivo de configuración > valor por defecto.
"""

import os
import sys
import json
import tempfile
import time
from pathlib import Path

from chatbot.model_catalog import DEFAULT_MODELS, migrate_model, migrate_settings

try:
    import keyring
    _KEYRING_AVAILABLE = True
except ImportError:
    _KEYRING_AVAILABLE = False

# ── Rutas de configuración ────────────────────────────────────────────────────

if sys.platform == "win32":
    _CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / "DiskAnalyzer"
else:
    from core.linux.paths import config_dir
    _CONFIG_DIR = config_dir()     # ~/.config/DiskAnalyzer
_CONFIG_FILE = _CONFIG_DIR / "settings.json"
_LEGACY_FILE = _CONFIG_DIR / "api_keys.json"   # archivo antiguo a migrar

_KEYRING_SERVICE = "DiskAnalyzer"
_KEY_NAMES = {"GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY"}

# os.replace en Windows falla con PermissionError si otro proceso (antivirus,
# indexador, otra instancia leyendo) tiene el destino abierto: se reintenta.
_REPLACE_RETRIES = 10
_REPLACE_RETRY_DELAY_S = 0.05


def _atomic_write_text(path: Path, text: str) -> None:
    """Escribe ``text`` en ``path`` de forma atómica.

    Se escribe en un temporal del mismo directorio, se fuerza a disco y se
    sustituye el destino con os.replace: si el proceso muere a mitad, el
    archivo anterior queda intacto (nunca truncado). Si falla, el temporal se
    borra y se propaga la excepción.
    """
    path = Path(path)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(_REPLACE_RETRIES):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == _REPLACE_RETRIES - 1:
                    raise
                time.sleep(_REPLACE_RETRY_DELAY_S)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _migrate_legacy() -> None:
    """Migra claves en texto plano del archivo legacy al keyring (una sola vez)."""
    if not _KEYRING_AVAILABLE or not _LEGACY_FILE.exists():
        return
    try:
        data = json.loads(_LEGACY_FILE.read_text(encoding="utf-8"))
        migrated = False
        for k in _KEY_NAMES:
            v = data.get(k, "")
            if v:
                try:
                    keyring.set_password(_KEYRING_SERVICE, k, v)
                    migrated = True
                except Exception:
                    pass  # keyring no disponible en este entorno
        if migrated:
            # Reescribir el archivo legacy sin las claves
            safe = {k: v for k, v in data.items() if k not in _KEY_NAMES}
            _atomic_write_text(_LEGACY_FILE, json.dumps(safe, indent=2))
    except Exception:
        pass


def _load_saved() -> dict:
    """Carga ajustes no sensibles desde disco. Fusiona settings.json y legacy si existe."""
    result = {}
    # Intentar leer el archivo legacy para ajustes no sensibles
    if _LEGACY_FILE.exists():
        try:
            data = json.loads(_LEGACY_FILE.read_text(encoding="utf-8"))
            result.update({k: v for k, v in data.items() if k not in _KEY_NAMES})
        except Exception:
            pass
    # El archivo nuevo sobreescribe si existe
    if _CONFIG_FILE.exists():
        try:
            result.update(json.loads(_CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return result


def _save_settings(data: dict) -> None:
    """Guarda ajustes no sensibles. Las claves NO se escriben en disco."""
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    safe = {k: v for k, v in data.items() if k not in _KEY_NAMES}
    _atomic_write_text(_CONFIG_FILE, json.dumps(safe, indent=2))


# Migrar claves legacy al importar el módulo (operación idempotente)
_migrate_legacy()

def _migrate_saved_models(data: dict) -> dict:
    """Sustituye en ``data`` los modelos cloud retirados por su reemplazo.

    Si hay cambios se persisten (best effort) para que la UI muestre el modelo
    nuevo. Devuelve ``{clave: (antes, después)}``.
    """
    changes = migrate_settings(data)
    if changes:
        try:
            _save_settings(data)
        except Exception:
            pass
    return changes


# Cache en memoria
_saved: dict = _load_saved()
_migrate_saved_models(_saved)


# ── Claves de API ─────────────────────────────────────────────────────────────

# ── Proveedor por defecto ─────────────────────────────────────────────────────
DEFAULT_PROVIDER = _saved.get("DEFAULT_PROVIDER", "gemini")

# ── Modelos por proveedor ─────────────────────────────────────────────────────
DEFAULT_GEMINI_MODEL = DEFAULT_MODELS["gemini"]
DEFAULT_GROQ_MODEL   = DEFAULT_MODELS["groq"]
DEFAULT_CLAUDE_MODEL = DEFAULT_MODELS["claude"]


def _effective_model(provider: str, key: str) -> str:
    """Modelo cloud efectivo: el guardado (migrado) o el por defecto si falta,
    está vacío o no es texto. Lo usan tanto los globales como get_config()."""
    value = _saved.get(key)
    return migrate_model(provider, value if isinstance(value, str) else "")


GEMINI_MODEL  = _effective_model("gemini", "GEMINI_MODEL")
GROQ_MODEL    = _effective_model("groq", "GROQ_MODEL")
CLAUDE_MODEL  = _effective_model("claude", "CLAUDE_MODEL")
OLLAMA_MODEL  = _saved.get("OLLAMA_MODEL",  "llama3.2")
LM_STUDIO_MODEL = _saved.get("LM_STUDIO_MODEL", "")
# llama.cpp (llama-server): "" = usar el modelo que tenga cargado el servidor;
# URL "" = valor por defecto (http://127.0.0.1:9931) o variable LLAMACPP_URL.
LLAMACPP_MODEL    = _saved.get("LLAMACPP_MODEL", "")
LLAMACPP_BASE_URL = _saved.get("LLAMACPP_BASE_URL", "")

# ── Comportamiento del chat ───────────────────────────────────────────────────
MAX_HISTORY_MESSAGES = 20
STREAM_RESPONSES     = True


# ── Función de acceso ─────────────────────────────────────────────────────────

def get_key(name: str) -> str:
    """
    Retorna la API key para `name`.
    Prioridad: variable de entorno > keyring > fallback en memoria (si keyring falló al migrar).
    """
    env_val = os.environ.get(name, "")
    if env_val:
        return env_val
    if name in _KEY_NAMES:
        if _KEYRING_AVAILABLE:
            try:
                return keyring.get_password(_KEYRING_SERVICE, name) or ""
            except Exception:
                pass
        # Fallback: si keyring no está disponible, buscar en _saved (puede tener el valor legacy)
        return _saved.get(name, "")
    return _saved.get(name, "")


def set_keys(keys: dict[str, str], default_provider: str = "",
             gemini_model: str = "", groq_model: str = "",
             claude_model: str = "", ollama_model: str = "",
             lm_studio_model: str | None = None,
             llamacpp_model: str | None = None,
             llamacpp_base_url: str | None = None) -> None:
    """
    Guarda las claves y configuración.
    Las claves de API van al keyring; los ajustes de modelo/proveedor van al JSON.

    Para los modelos de Gemini/Groq/Claude/Ollama un valor vacío significa
    "no cambiar". ``lm_studio_model``, ``llamacpp_model`` y
    ``llamacpp_base_url`` distinguen ambos casos porque en los servidores
    locales el valor vacío tiene significado propio (modo automático = modelo
    cargado; URL por defecto):

    * ``None``: no modificar el valor guardado.
    * ``""`` (o solo espacios): borrar el valor y volver al modo automático.
    * cualquier otro texto: guardar ese valor (sin espacios sobrantes).

    Los modelos cloud retirados se traducen a su sustituto actual.
    """
    global _saved, DEFAULT_PROVIDER, GEMINI_MODEL, GROQ_MODEL, CLAUDE_MODEL
    global OLLAMA_MODEL, LM_STUDIO_MODEL, LLAMACPP_MODEL, LLAMACPP_BASE_URL
    gemini_model = migrate_model("gemini", gemini_model) if gemini_model else ""
    groq_model = migrate_model("groq", groq_model) if groq_model else ""
    claude_model = migrate_model("claude", claude_model) if claude_model else ""
    new_data = dict(_saved)

    for k, v in keys.items():
        if v is None:
            continue
        if k in _KEY_NAMES:
            if _KEYRING_AVAILABLE:
                try:
                    keyring.set_password(_KEYRING_SERVICE, k, v)
                    continue  # guardada en keyring, no escribir en JSON
                except Exception:
                    pass
            # Fallback: guardar en _saved si keyring no está disponible
            new_data[k] = v
        else:
            new_data[k] = v

    if default_provider:
        new_data["DEFAULT_PROVIDER"] = default_provider
    if gemini_model:
        new_data["GEMINI_MODEL"] = gemini_model
    if groq_model:
        new_data["GROQ_MODEL"] = groq_model
    if claude_model:
        new_data["CLAUDE_MODEL"] = claude_model
    if ollama_model:
        new_data["OLLAMA_MODEL"] = ollama_model
    if lm_studio_model is not None:
        lm_studio_model = lm_studio_model.strip()
        new_data["LM_STUDIO_MODEL"] = lm_studio_model
    if llamacpp_model is not None:
        llamacpp_model = llamacpp_model.strip()
        new_data["LLAMACPP_MODEL"] = llamacpp_model
    if llamacpp_base_url is not None:
        llamacpp_base_url = llamacpp_base_url.strip().rstrip("/")
        new_data["LLAMACPP_BASE_URL"] = llamacpp_base_url

    _save_settings(new_data)
    _saved = new_data

    if default_provider:
        DEFAULT_PROVIDER = default_provider
    if gemini_model:
        GEMINI_MODEL = gemini_model
    if groq_model:
        GROQ_MODEL = groq_model
    if claude_model:
        CLAUDE_MODEL = claude_model
    if ollama_model:
        OLLAMA_MODEL = ollama_model
    if lm_studio_model is not None:
        LM_STUDIO_MODEL = lm_studio_model
    if llamacpp_model is not None:
        LLAMACPP_MODEL = llamacpp_model
    if llamacpp_base_url is not None:
        LLAMACPP_BASE_URL = llamacpp_base_url


def get_config() -> dict:
    """Devuelve la configuración actual como dict.
    Las claves de API se leen del keyring (no del archivo JSON)."""
    return {
        "GEMINI_API_KEY":    get_key("GEMINI_API_KEY"),
        "ANTHROPIC_API_KEY": get_key("ANTHROPIC_API_KEY"),
        "GROQ_API_KEY":      get_key("GROQ_API_KEY"),
        "DEFAULT_PROVIDER":  _saved.get("DEFAULT_PROVIDER", "gemini"),
        "GEMINI_MODEL":      _effective_model("gemini", "GEMINI_MODEL"),
        "GROQ_MODEL":        _effective_model("groq", "GROQ_MODEL"),
        "CLAUDE_MODEL":      _effective_model("claude", "CLAUDE_MODEL"),
        "OLLAMA_MODEL":      _saved.get("OLLAMA_MODEL",  "llama3.2"),
        "LM_STUDIO_MODEL":   _saved.get("LM_STUDIO_MODEL", ""),
        "LLAMACPP_MODEL":    _saved.get("LLAMACPP_MODEL", ""),
        "LLAMACPP_BASE_URL": _saved.get("LLAMACPP_BASE_URL", ""),
    }


def all_providers_status() -> dict[str, tuple[bool, str]]:
    """
    Devuelve el estado de disponibilidad de todos los providers.
    Retorna dict {provider_id: (disponible, mensaje)}.
    """
    from concurrent.futures import ThreadPoolExecutor
    from chatbot.providers.registry import iter_providers

    providers = iter_providers()
    with ThreadPoolExecutor(max_workers=len(providers)) as executor:
        results = list(executor.map(lambda provider: provider.is_available(), providers))
    return {
        provider.info.id: result
        for provider, result in zip(providers, results, strict=True)
    }
