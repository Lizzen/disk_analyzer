"""Selección de modelo en LM Studio y borrado del modelo configurado."""

import json
from unittest.mock import patch

import httpx
import pytest

from chatbot import config as cfg
from chatbot.providers.base import Message
from chatbot.providers.lmstudio import LMStudioProvider
from chatbot.providers.local_http import local_error_code
from chatbot.providers.registry import create_provider


BASE = "http://lmstudio.test/v1"
V1_MODELS = "http://lmstudio.test/v1/models"
V0_MODELS = "http://lmstudio.test/api/v0/models"
CHAT_URL = "http://lmstudio.test/v1/chat/completions"


class _Response:
    def __init__(self, payload=None, status_code=200):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload) if payload is not None else "not json"

    def json(self):
        if self._payload is None:
            raise ValueError("invalid json")
        return self._payload


class _RoutingClient:
    """Imita ``httpx.Client`` respondiendo según la URL pedida."""

    def __init__(self, routes, chat_response=None):
        self.routes = routes
        self.chat_response = chat_response
        self.requested: list[str] = []
        self.posted: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, url):
        self.requested.append(url)
        route = self.routes.get(url)
        if route is None:
            return _Response({"error": "Unexpected endpoint"}, status_code=404)
        if isinstance(route, Exception):
            raise route
        return route

    def post(self, url, json=None):  # noqa: A002 - imita la API de httpx
        self.requested.append(url)
        self.posted.append(json)
        return self.chat_response


def _v1(*ids):
    return _Response({"object": "list", "data": [{"id": i, "object": "model"} for i in ids]})


def _v0(*items):
    return _Response({
        "object": "list",
        "data": [{"id": i, "type": t, "state": s} for i, t, s in items],
    })


def _patched(client):
    return patch("chatbot.providers.lmstudio.httpx.Client", return_value=client)


# ── Bug 9: no elegir modelos de embeddings ───────────────────────────────────

def test_native_api_picks_loaded_llm_over_embedding_listed_first():
    client = _RoutingClient(
        {
            V1_MODELS: _v1("text-embedding-nomic-embed-text-v1.5", "qwen2.5-7b", "llama-3.2-3b"),
            V0_MODELS: _v0(
                ("text-embedding-nomic-embed-text-v1.5", "embeddings", "loaded"),
                ("qwen2.5-7b", "llm", "not-loaded"),
                ("llama-3.2-3b", "llm", "loaded"),
            ),
        },
        chat_response=_Response({"choices": [{"message": {"content": "hola"}}]}),
    )
    provider = LMStudioProvider(base_url=BASE)

    with _patched(client):
        assert provider.is_available() == (True, "")
        assert provider.list_models() == ["qwen2.5-7b", "llama-3.2-3b"]
        assert provider.send([Message("user", "hola")]) == "hola"

    # La API nativa se construye desde la raíz, no desde /v1.
    assert V0_MODELS in client.requested
    assert "http://lmstudio.test/v1/api/v0/models" not in client.requested
    assert client.posted[-1]["model"] == "llama-3.2-3b"


def test_vlm_type_counts_as_chat_model():
    client = _RoutingClient({
        V1_MODELS: _v1("nomic-embed-text", "qwen2-vl-7b"),
        V0_MODELS: _v0(
            ("nomic-embed-text", "embeddings", "loaded"),
            ("qwen2-vl-7b", "vlm", "loaded"),
        ),
    })
    provider = LMStudioProvider(base_url=BASE)
    with _patched(client):
        assert provider._resolve_model(*provider._discover()) == "qwen2-vl-7b"


@pytest.mark.parametrize("v0_route", [
    None,                                             # 404: LM Studio antiguo
    _Response(None),                                  # JSON inválido
    _Response({"error": "boom"}, status_code=500),    # error HTTP
    httpx.ConnectError("offline"),                    # error de red
    _Response(["not", "a", "dict"]),                  # forma inesperada
])
def test_falls_back_to_name_heuristic_when_native_api_fails(v0_route):
    routes = {V1_MODELS: _v1("text-embedding-nomic-embed-text-v1.5", "qwen2.5-7b-instruct")}
    if v0_route is not None:
        routes[V0_MODELS] = v0_route
    client = _RoutingClient(
        routes, chat_response=_Response({"choices": [{"message": {"content": "ok"}}]})
    )
    provider = LMStudioProvider(base_url=BASE)

    with _patched(client):
        assert provider.is_available() == (True, "")
        assert provider.available_models() == ["qwen2.5-7b-instruct"]
        assert provider.send([Message("user", "hola")]) == "ok"

    assert client.posted[-1]["model"] == "qwen2.5-7b-instruct"


def test_only_embedding_models_is_reported_as_unavailable():
    client = _RoutingClient({
        V1_MODELS: _v1("text-embedding-nomic-embed-text-v1.5"),
        V0_MODELS: _v0(("text-embedding-nomic-embed-text-v1.5", "embeddings", "loaded")),
    })
    provider = LMStudioProvider(base_url=BASE)

    with _patched(client):
        ok, reason = provider.is_available()
        assert provider.list_models() == []
        with pytest.raises(RuntimeError, match="ningún modelo de chat") as excinfo:
            provider.send([Message("user", "hola")])

    assert ok is False
    assert "embeddings" in reason
    assert "ningún modelo de chat" in reason
    assert local_error_code(excinfo.value) == "model_not_found"
    assert CHAT_URL not in client.requested


def test_only_embedding_models_without_native_api():
    client = _RoutingClient({V1_MODELS: _v1("nomic-embed-text-v1.5")})
    with _patched(client):
        ok, reason = LMStudioProvider(base_url=BASE).is_available()
    assert ok is False
    assert "embeddings" in reason


def test_explicit_embedding_model_gets_clear_error():
    client = _RoutingClient({
        V1_MODELS: _v1("text-embedding-nomic-embed-text-v1.5", "qwen2.5-7b"),
        V0_MODELS: _v0(
            ("text-embedding-nomic-embed-text-v1.5", "embeddings", "loaded"),
            ("qwen2.5-7b", "llm", "loaded"),
        ),
    })
    provider = LMStudioProvider("text-embedding-nomic-embed-text-v1.5", base_url=BASE)

    with _patched(client):
        ok, reason = provider.is_available()
        with pytest.raises(RuntimeError, match="embeddings"):
            provider.send([Message("user", "hola")])

    assert ok is False
    assert "no está disponible para chat" in reason
    assert CHAT_URL not in client.requested


def test_native_type_wins_over_name_heuristic():
    # Un LLM cuyo nombre contiene "embed" no debe descartarse si la API nativa
    # dice que es un LLM.
    client = _RoutingClient({
        V1_MODELS: _v1("embedder-chat-7b"),
        V0_MODELS: _v0(("embedder-chat-7b", "llm", "loaded")),
    })
    with _patched(client):
        assert LMStudioProvider(base_url=BASE).list_models() == ["embedder-chat-7b"]


def test_missing_configured_model_lists_only_chat_models():
    client = _RoutingClient({V1_MODELS: _v1("nomic-embed-text", "qwen2.5-7b")})
    with _patched(client):
        ok, reason = LMStudioProvider("gone-model", base_url=BASE).is_available()
    assert ok is False
    assert "no está cargado" in reason
    assert "qwen2.5-7b" in reason
    assert "nomic-embed-text" not in reason


def test_base_url_without_v1_suffix_builds_native_url_from_root():
    client = _RoutingClient({
        "http://root.test/models": _v1("qwen2.5-7b"),
        "http://root.test/api/v0/models": _v0(("qwen2.5-7b", "llm", "loaded")),
    })
    with _patched(client):
        assert LMStudioProvider(base_url="http://root.test/").list_models() == ["qwen2.5-7b"]
    assert "http://root.test/api/v0/models" in client.requested


# ── Bug 6: poder volver al modo automático ───────────────────────────────────

@pytest.fixture
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg, "_CONFIG_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cfg, "_saved", {"LM_STUDIO_MODEL": "old-model", "OLLAMA_MODEL": "mistral"})
    monkeypatch.setattr(cfg, "LM_STUDIO_MODEL", "old-model")
    monkeypatch.setattr(cfg, "OLLAMA_MODEL", "mistral")
    return tmp_path / "settings.json"


def _stored(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_set_keys_none_leaves_lm_studio_model_unchanged(isolated_config):
    cfg.set_keys({}, default_provider="lmstudio")
    assert cfg.LM_STUDIO_MODEL == "old-model"
    assert _stored(isolated_config)["LM_STUDIO_MODEL"] == "old-model"
    assert cfg.get_config()["LM_STUDIO_MODEL"] == "old-model"


@pytest.mark.parametrize("cleared", ["", "   "])
def test_set_keys_empty_clears_lm_studio_model(isolated_config, cleared):
    cfg.set_keys({}, lm_studio_model=cleared)
    assert cfg.LM_STUDIO_MODEL == ""
    assert _stored(isolated_config)["LM_STUDIO_MODEL"] == ""
    assert cfg.get_config()["LM_STUDIO_MODEL"] == ""
    # Los proveedores creados después usan el modo automático.
    provider = create_provider("lmstudio")
    assert provider.info.model == "auto"


def test_set_keys_sets_lm_studio_model(isolated_config):
    cfg.set_keys({}, lm_studio_model="  llama-3.2-3b ")
    assert cfg.LM_STUDIO_MODEL == "llama-3.2-3b"
    assert _stored(isolated_config)["LM_STUDIO_MODEL"] == "llama-3.2-3b"
    assert create_provider("lmstudio").info.model == "llama-3.2-3b"


def test_set_keys_empty_other_models_still_mean_unchanged(isolated_config):
    cfg.set_keys({}, ollama_model="", lm_studio_model=None)
    assert cfg.OLLAMA_MODEL == "mistral"
    assert _stored(isolated_config)["OLLAMA_MODEL"] == "mistral"
