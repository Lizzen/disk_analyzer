"""chatbot.config: escritura atómica de settings.json/api_keys.json y modelos
cloud efectivos (los globales coinciden con get_config())."""

import importlib.util
import json
import os
from pathlib import Path

import pytest

import chatbot.config as cfg
from chatbot.model_catalog import DEFAULT_MODELS


def _load_isolated_config(appdata: Path, monkeypatch):
    """Ejecuta chatbot/config.py como un módulo nuevo con APPDATA temporal."""
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(appdata))   # Linux
    spec = importlib.util.spec_from_file_location("chatbot_config_persist", Path(cfg.__file__))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _leftovers(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.name.endswith(".tmp"))


# ── 8b: escritura atómica ────────────────────────────────────────────────────

def test_save_settings_is_atomic_when_write_fails_midway(_isolate_user_data, monkeypatch):
    cfg.set_keys({}, default_provider="groq")
    settings = _isolate_user_data.config_file
    before = settings.read_bytes()

    def crash(_fd):
        raise OSError(28, "No space left on device")   # muere tras escribir el temporal

    monkeypatch.setattr(cfg.os, "fsync", crash)
    with pytest.raises(OSError):
        cfg.set_keys({}, default_provider="claude")
    assert settings.read_bytes() == before                  # nunca truncado
    assert json.loads(before)["DEFAULT_PROVIDER"] == "groq"
    assert _leftovers(settings.parent) == []
    assert cfg.DEFAULT_PROVIDER == "groq"                   # memoria coherente con disco


def test_save_settings_retries_permission_error_on_windows_replace(_isolate_user_data, monkeypatch):
    real_replace = os.replace
    attempts = {"n": 0}

    def flaky_replace(src, dst):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise PermissionError(13, "Access is denied (archivo abierto por otro proceso)")
        return real_replace(src, dst)

    monkeypatch.setattr(cfg, "_REPLACE_RETRY_DELAY_S", 0)
    monkeypatch.setattr(cfg.os, "replace", flaky_replace)
    cfg.set_keys({}, default_provider="ollama")
    assert attempts["n"] == 3
    settings = _isolate_user_data.config_file
    assert json.loads(settings.read_text(encoding="utf-8"))["DEFAULT_PROVIDER"] == "ollama"
    assert _leftovers(settings.parent) == []


def test_save_settings_gives_up_after_retries_and_keeps_old_file(_isolate_user_data, monkeypatch):
    cfg.set_keys({}, default_provider="groq")
    settings = _isolate_user_data.config_file
    before = settings.read_bytes()

    def always_denied(src, dst):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(cfg, "_REPLACE_RETRY_DELAY_S", 0)
    monkeypatch.setattr(cfg.os, "replace", always_denied)
    with pytest.raises(PermissionError):
        cfg.set_keys({}, default_provider="claude")
    assert settings.read_bytes() == before
    assert _leftovers(settings.parent) == []


def test_import_time_migration_write_is_best_effort_and_atomic(tmp_path, monkeypatch):
    settings = tmp_path / "DiskAnalyzer" / "settings.json"
    settings.parent.mkdir(parents=True)
    original = json.dumps({"GROQ_MODEL": "llama-3.1-70b-versatile", "OLLAMA_MODEL": "x"})
    settings.write_text(original, encoding="utf-8")

    def disk_full(src, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", disk_full)
    module = _load_isolated_config(tmp_path, monkeypatch)   # no lanza
    assert module.GROQ_MODEL == "openai/gpt-oss-120b"         # migrado en memoria
    assert settings.read_text(encoding="utf-8") == original   # archivo intacto
    assert _leftovers(settings.parent) == []


def test_legacy_rewrite_is_atomic(_isolate_user_data, monkeypatch):
    legacy = cfg._LEGACY_FILE
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(json.dumps({"GROQ_API_KEY": "gsk-test", "OLLAMA_MODEL": "m"}), encoding="utf-8")
    cfg._migrate_legacy()
    assert json.loads(legacy.read_text(encoding="utf-8")) == {"OLLAMA_MODEL": "m"}
    assert _isolate_user_data.keyring[("DiskAnalyzer", "GROQ_API_KEY")] == "gsk-test"
    assert _leftovers(legacy.parent) == []

    # Si el reemplazo falla, el archivo legacy no queda truncado.
    legacy.write_text(json.dumps({"GROQ_API_KEY": "gsk-2", "OLLAMA_MODEL": "m"}), encoding="utf-8")
    before = legacy.read_bytes()
    monkeypatch.setattr(cfg.os, "replace", lambda s, d: (_ for _ in ()).throw(OSError(28, "full")))
    cfg._migrate_legacy()                                    # best effort: no lanza
    assert legacy.read_bytes() == before
    assert _leftovers(legacy.parent) == []


# ── 8c: modelo vacío en settings.json → mismo valor efectivo en todas partes ─

@pytest.mark.parametrize("value", ["", "   ", None, 123])
def test_empty_or_invalid_cloud_model_uses_default_everywhere(tmp_path, monkeypatch, value):
    settings = tmp_path / "DiskAnalyzer" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({
        "GEMINI_MODEL": value, "GROQ_MODEL": value, "CLAUDE_MODEL": value,
    }), encoding="utf-8")
    module = _load_isolated_config(tmp_path, monkeypatch)
    # get_config() lee las claves: que no consulte el keyring real.
    monkeypatch.setattr(module, "_KEYRING_AVAILABLE", False)
    config = module.get_config()
    for key, provider in (("GEMINI_MODEL", "gemini"), ("GROQ_MODEL", "groq"),
                          ("CLAUDE_MODEL", "claude")):
        assert getattr(module, key) == DEFAULT_MODELS[provider]
        assert config[key] == getattr(module, key)
