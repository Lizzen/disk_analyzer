"""Catálogo de modelos cloud, migración de ids retirados y llamadas a los SDK.

No se hace ninguna llamada de red: los SDK de Anthropic, Google y Groq se
sustituyen por dobles de prueba.
"""

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chatbot import config as cfg
from chatbot.model_catalog import (
    CLOUD_MODELS,
    DEFAULT_MODELS,
    RETIRED_MODELS,
    migrate_model,
    migrate_settings,
)
from chatbot.providers.base import Message


@pytest.fixture(autouse=True)
def _no_cloud_keys_in_env(monkeypatch):
    for name in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)


# ── Catálogo y tabla de migración ────────────────────────────────────────────

def test_defaults_are_current_selectable_models():
    assert DEFAULT_MODELS == {
        "gemini": "gemini-3.5-flash-lite",
        "groq": "openai/gpt-oss-120b",
        "claude": "claude-haiku-5-5",
    }
    for provider, model in DEFAULT_MODELS.items():
        assert model in CLOUD_MODELS[provider]


def test_no_selectable_model_is_retired():
    for provider, models in CLOUD_MODELS.items():
        retired = set(RETIRED_MODELS[provider])
        assert not retired & set(models), provider


def test_every_migration_target_is_active():
    for provider, table in RETIRED_MODELS.items():
        for old in table:
            new = migrate_model(provider, old)
            assert new not in table, (provider, old, new)
            assert new in CLOUD_MODELS[provider], (provider, old, new)


@pytest.mark.parametrize(("provider", "old", "new"), [
    ("gemini", "gemini-2.0-flash-lite", "gemini-3.1-flash-lite"),
    ("gemini", "gemini-2.0-flash", "gemini-3.6-flash"),
    ("gemini", "gemini-2.5-flash", "gemini-3.5-flash-lite"),
    ("gemini", "gemini-2.5-pro", "gemini-3.8-flash"),
    ("gemini", "gemini-1.5-flash", "gemini-3.6-flash"),
    ("gemini", "gemini-3.1-flash-lite-preview", "gemini-3.1-flash-lite"),
    ("gemini", "models/gemini-2.0-flash", "gemini-3.6-flash"),
    ("groq", "llama-3.1-70b-versatile", "openai/gpt-oss-120b"),
    ("groq", "llama-3.3-70b-versatile", "openai/gpt-oss-120b"),
    ("groq", "llama-3.1-8b-instant", "openai/gpt-oss-20b"),
    ("groq", "mixtral-8x7b-32768", "openai/gpt-oss-120b"),
    ("groq", "qwen/qwen3.6-27b", "qwen/qwen3.8-27b"),
    ("claude", "claude-3-5-haiku-20241022", "claude-haiku-5-5"),
    ("claude", "claude-3-7-sonnet-20250219", "claude-sonnet-5-5"),
    ("claude", "claude-sonnet-4-5", "claude-sonnet-5-5"),
    ("claude", "claude-3-opus-20240229", "claude-opus-4-8"),
    ("claude", "claude-opus-4-5-20251101", "claude-opus-5-5"),
])
def test_retired_ids_are_mapped(provider, old, new):
    assert migrate_model(provider, old) == new


def test_current_unknown_and_empty_ids():
    assert migrate_model("claude", "claude-haiku-4-5-20251001") == "claude-haiku-4-5-20251001"
    assert migrate_model("gemini", "gemini-2.5-flash-lite") == "gemini-2.5-flash-lite"
    assert migrate_model("groq", "modelo-privado") == "modelo-privado"
    assert migrate_model("groq", "") == DEFAULT_MODELS["groq"]
    assert migrate_model("gemini", None) == DEFAULT_MODELS["gemini"]


def test_migrate_settings_reports_changes_and_ignores_local_models():
    data = {
        "GEMINI_MODEL": "gemini-2.0-flash-lite",
        "GROQ_MODEL": "openai/gpt-oss-20b",
        "CLAUDE_MODEL": "claude-3-5-haiku-20241022",
        "OLLAMA_MODEL": "llama3.1:8b",
        "LM_STUDIO_MODEL": "",
    }
    changes = migrate_settings(data)
    assert changes == {
        "GEMINI_MODEL": ("gemini-2.0-flash-lite", "gemini-3.1-flash-lite"),
        "CLAUDE_MODEL": ("claude-3-5-haiku-20241022", "claude-haiku-5-5"),
    }
    assert data["GROQ_MODEL"] == "openai/gpt-oss-20b"
    assert data["OLLAMA_MODEL"] == "llama3.1:8b"


# ── Migración en la carga de chatbot.config ──────────────────────────────────

def _load_isolated_config(appdata: Path, monkeypatch):
    """Ejecuta chatbot/config.py como un módulo nuevo con APPDATA temporal."""
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(appdata))   # Linux
    path = Path(cfg.__file__)
    spec = importlib.util.spec_from_file_location("chatbot_config_isolated", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_config_load_migrates_and_persists_retired_models(tmp_path, monkeypatch):
    settings = tmp_path / "DiskAnalyzer" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({
        "DEFAULT_PROVIDER": "groq",
        "GEMINI_MODEL": "gemini-2.0-flash-lite",
        "GROQ_MODEL": "llama-3.1-70b-versatile",
        "CLAUDE_MODEL": "claude-3-haiku-20240307",
        "OLLAMA_MODEL": "llama3.2",
    }), encoding="utf-8")

    module = _load_isolated_config(tmp_path, monkeypatch)

    assert module._CONFIG_FILE == settings
    assert module.GEMINI_MODEL == "gemini-3.1-flash-lite"
    assert module.GROQ_MODEL == "openai/gpt-oss-120b"
    assert module.CLAUDE_MODEL == "claude-haiku-5-5"
    assert module.OLLAMA_MODEL == "llama3.2"
    assert module.DEFAULT_PROVIDER == "groq"
    saved = json.loads(settings.read_text(encoding="utf-8"))
    assert saved["GROQ_MODEL"] == "openai/gpt-oss-120b"
    assert saved["CLAUDE_MODEL"] == "claude-haiku-5-5"


def test_config_load_without_settings_uses_new_defaults(tmp_path, monkeypatch):
    module = _load_isolated_config(tmp_path, monkeypatch)
    assert module.GEMINI_MODEL == DEFAULT_MODELS["gemini"]
    assert module.GROQ_MODEL == DEFAULT_MODELS["groq"]
    assert module.CLAUDE_MODEL == DEFAULT_MODELS["claude"]
    assert module.LLAMACPP_MODEL == "" and module.LLAMACPP_BASE_URL == ""
    assert not (tmp_path / "DiskAnalyzer" / "settings.json").exists()


def test_set_keys_and_get_config_translate_retired_ids(monkeypatch):
    cfg.set_keys({}, groq_model="llama3-70b-8192", claude_model="claude-sonnet-4-20250514")
    assert cfg.GROQ_MODEL == "openai/gpt-oss-120b"
    assert cfg.CLAUDE_MODEL == "claude-sonnet-5-5"

    monkeypatch.setitem(cfg._saved, "GEMINI_MODEL", "gemini-2.5-pro")
    assert cfg.get_config()["GEMINI_MODEL"] == "gemini-3.8-flash"


# ── Claude ───────────────────────────────────────────────────────────────────

class _FakeAnthropicStream:
    def __init__(self, texts):
        self.text_stream = iter(texts)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _install_fake_anthropic(monkeypatch, calls, response_blocks=None, stream_texts=None):
    class _Messages:
        def create(self, **kwargs):
            calls.append(("create", kwargs))
            return types.SimpleNamespace(content=response_blocks or [])

        def stream(self, **kwargs):
            calls.append(("stream", kwargs))
            return _FakeAnthropicStream(stream_texts or [])

    class _Models:
        def list(self, **kwargs):
            calls.append(("models.list", kwargs))
            return [types.SimpleNamespace(id="claude-haiku-5-5"),
                    types.SimpleNamespace(id="claude-sonnet-5-5")]

    class _Client:
        def __init__(self, **kwargs):
            calls.append(("client", kwargs))
            self.messages = _Messages()
            self.models = _Models()

    fake = types.ModuleType("anthropic")
    fake.Anthropic = _Client
    monkeypatch.setitem(sys.modules, "anthropic", fake)


def test_claude_omits_temperature_and_reserves_thinking_budget(monkeypatch):
    from chatbot.providers.claude import THINKING_HEADROOM_TOKENS, ClaudeProvider

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(cfg, "CLAUDE_MODEL", "claude-haiku-5-5")
    calls: list = []
    _install_fake_anthropic(monkeypatch, calls, stream_texts=["Ho", "la"])
    chunks: list[str] = []

    reply = ClaudeProvider().send(
        [Message(role="system", content="Sistema"), Message(role="user", content="hola")],
        on_chunk=chunks.append, temperature=0.2, max_tokens=512,
    )

    assert reply == "Hola" and chunks == ["Ho", "la"]
    kind, kwargs = calls[-1]
    assert kind == "stream"
    assert "temperature" not in kwargs and "top_p" not in kwargs
    assert kwargs["model"] == "claude-haiku-5-5"
    assert kwargs["max_tokens"] == 512 + THINKING_HEADROOM_TOKENS
    assert kwargs["system"] == "Sistema"
    assert kwargs["messages"] == [{"role": "user", "content": "hola"}]


def test_claude_non_streaming_skips_thinking_blocks(monkeypatch):
    from chatbot.providers.claude import ClaudeProvider

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    calls: list = []
    blocks = [
        types.SimpleNamespace(type="thinking", thinking=""),
        types.SimpleNamespace(type="text", text="hola "),
        types.SimpleNamespace(type="text", text="mundo"),
    ]
    _install_fake_anthropic(monkeypatch, calls, response_blocks=blocks)

    assert ClaudeProvider().send([Message(role="user", content="di hola")], max_tokens=10) == "hola mundo"
    assert "system" not in calls[-1][1]


def test_claude_list_models(monkeypatch):
    from chatbot.providers.claude import ClaudeProvider

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    calls: list = []
    _install_fake_anthropic(monkeypatch, calls)
    assert ClaudeProvider().list_models() == ["claude-haiku-5-5", "claude-sonnet-5-5"]


# ── Gemini ───────────────────────────────────────────────────────────────────

def test_gemini_request_uses_default_temperature_and_thinking_budget(monkeypatch):
    from google import genai

    from chatbot.providers.gemini import THINKING_HEADROOM_TOKENS, GeminiProvider

    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test")
    monkeypatch.setattr(cfg, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    calls: list = []

    class _Models:
        def generate_content_stream(self, **kwargs):
            calls.append(kwargs)
            return iter([types.SimpleNamespace(text="Hola"), types.SimpleNamespace(text=None),
                         types.SimpleNamespace(text=" mundo")])

    class _Client:
        def __init__(self, **_kwargs):
            self.models = _Models()

    monkeypatch.setattr(genai, "Client", _Client)
    chunks: list[str] = []
    reply = GeminiProvider().send(
        [Message(role="system", content="Sistema"), Message(role="user", content="hola")],
        on_chunk=chunks.append, temperature=0.1, max_tokens=256,
    )

    assert reply == "Hola mundo" and chunks == ["Hola", " mundo"]
    config = calls[-1]["config"]
    assert calls[-1]["model"] == "gemini-3.5-flash-lite"
    assert config.temperature is None
    assert config.max_output_tokens == 256 + THINKING_HEADROOM_TOKENS
    assert config.system_instruction == "Sistema"


def test_gemini_chat_model_filter():
    from chatbot.providers.gemini import is_chat_model

    assert is_chat_model("models/gemini-4-hydrogen", ["generateContent", "countTokens"])
    assert is_chat_model("models/gemini-3.5-flash-lite", None)
    assert not is_chat_model("models/gemini-embedding-2", ["embedContent"])
    assert not is_chat_model("models/gemini-3.8-flash-tts", ["generateContent"])
    assert not is_chat_model("models/gemini-3.1-flash-image", ["generateContent"])
    assert not is_chat_model("models/imagen-4.0-generate-001", ["predict"])


# ── Groq ─────────────────────────────────────────────────────────────────────

def test_groq_reasoning_models_get_low_effort_and_headroom():
    from chatbot.providers.groq_p import REASONING_HEADROOM_TOKENS, build_request

    req = build_request("openai/gpt-oss-120b", [], 0.7, 1024)
    assert req["max_completion_tokens"] == 1024 + REASONING_HEADROOM_TOKENS
    assert req["reasoning_effort"] == "low"
    assert req["include_reasoning"] is False
    assert "max_tokens" not in req

    qwen = build_request("qwen/qwen3.8-27b", [], 0.5, 100)
    assert qwen["reasoning_effort"] == "none"

    plain = build_request("minimaxai/minimax-m2.7", [], 0.5, 100)
    assert plain["max_completion_tokens"] == 100
    assert "reasoning_effort" not in plain and "include_reasoning" not in plain


def test_groq_streaming_uses_new_parameters(monkeypatch):
    import groq

    from chatbot.providers.groq_p import GroqProvider

    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    monkeypatch.setattr(cfg, "GROQ_MODEL", "openai/gpt-oss-20b")
    calls: list = []

    def _chunk(text):
        return types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=text))])

    class _Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return iter([_chunk("Ho"), types.SimpleNamespace(choices=[]), _chunk(None), _chunk("la")])

    class _Client:
        def __init__(self, **_kwargs):
            self.chat = types.SimpleNamespace(completions=_Completions())

    monkeypatch.setattr(groq, "Groq", _Client)
    chunks: list[str] = []
    assert GroqProvider().send([Message(role="user", content="hola")], on_chunk=chunks.append) == "Hola"
    assert chunks == ["Ho", "la"]
    assert calls[-1]["stream"] is True
    assert calls[-1]["model"] == "openai/gpt-oss-20b"
    assert "max_tokens" not in calls[-1]


def test_groq_chat_model_filter():
    from chatbot.providers.groq_p import is_chat_model

    assert is_chat_model("openai/gpt-oss-120b")
    assert not is_chat_model("whisper-large-v3-turbo")
    assert not is_chat_model("canopylabs/orpheus-v1-english")
    assert not is_chat_model("openai/gpt-oss-safeguard-20b")
    assert not is_chat_model("meta-llama/llama-prompt-guard-2-86m")


# ── /api/models/{provider} ───────────────────────────────────────────────────

@pytest.fixture
def api_client():
    import api

    return TestClient(api.app)


def test_cloud_models_endpoint_without_key_returns_static_list(api_client):
    data = api_client.get("/api/models/groq").json()
    assert data["ok"] is False
    assert data["source"] == "static"
    assert data["models"] == list(CLOUD_MODELS["groq"])
    assert "GROQ_API_KEY" in data["error"]


def test_cloud_models_endpoint_uses_provider_api(api_client, monkeypatch):
    import chatbot.providers.claude as claude_mod

    class _FakeProvider:
        def is_available(self):
            return True, ""

        def list_models(self):
            return ["claude-haiku-5-5", "claude-nuevo"]

    monkeypatch.setattr(claude_mod, "ClaudeProvider", _FakeProvider)
    data = api_client.get("/api/models/claude").json()
    assert data == {"models": ["claude-haiku-5-5", "claude-nuevo"], "ok": True, "source": "api"}


def test_cloud_models_endpoint_falls_back_on_error(api_client, monkeypatch):
    import chatbot.providers.gemini as gemini_mod

    class _FakeProvider:
        def is_available(self):
            return True, ""

        def list_models(self):
            raise RuntimeError("403 PERMISSION_DENIED")

    monkeypatch.setattr(gemini_mod, "GeminiProvider", _FakeProvider)
    data = api_client.get("/api/models/gemini").json()
    assert data["ok"] is False and data["source"] == "static"
    assert data["models"] == list(CLOUD_MODELS["gemini"])
    assert "403" in data["error"]


def test_cloud_models_endpoint_rejects_local_or_unknown(api_client):
    assert api_client.get("/api/models/ollama").status_code == 404
    assert api_client.get("/api/models/nope").status_code == 404


def test_api_config_defaults_are_current(api_client, monkeypatch):
    for key in ("GEMINI_MODEL", "GROQ_MODEL", "CLAUDE_MODEL"):
        monkeypatch.delitem(cfg._saved, key, raising=False)
    data = api_client.get("/api/config").json()
    assert data["GEMINI_MODEL"] == DEFAULT_MODELS["gemini"]
    assert data["GROQ_MODEL"] == DEFAULT_MODELS["groq"]
    assert data["CLAUDE_MODEL"] == DEFAULT_MODELS["claude"]
