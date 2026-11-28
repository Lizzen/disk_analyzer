"""Proveedor llama.cpp (llama-server): descubrimiento, errores, streaming y config.

Todas las llamadas HTTP se simulan; no se contacta ningún servidor real.
"""

import json
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from chatbot import config as cfg
from chatbot.providers.base import Message
from chatbot.providers.llamacpp import LlamaCppProvider
from chatbot.providers.local_http import (
    LLAMACPP_DEFAULT_URL,
    LLAMACPP_LEGACY_URL,
    llamacpp_url,
    local_error_code,
)
from chatbot.providers.registry import LOCAL_PROVIDER_IDS, PROVIDER_IDS, create_provider


BASE = "http://llama.test:9931"
_REQUEST = httpx.Request("GET", BASE)


@pytest.fixture(autouse=True)
def _no_llamacpp_env(monkeypatch):
    for name in ("LLAMACPP_URL", "LLAMA_SERVER_URL", "LLAMACPP_API_KEY", "LLAMA_API_KEY"):
        monkeypatch.delenv(name, raising=False)


class _Response:
    def __init__(self, payload=None, status_code=200, lines=None):
        self.status_code = status_code
        self._payload = payload
        self._lines = lines or []
        self.text = json.dumps(payload) if payload is not None else ""
        self.read_called = False

    def json(self):
        if self._payload is None:
            raise ValueError("invalid json")
        return self._payload

    def read(self):
        self.read_called = True
        return self.text.encode()

    def iter_lines(self):
        yield from self._lines

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _FakeClient:
    """Imita ``httpx.Client``: responde según la URL y registra las peticiones."""

    instances: list["_FakeClient"] = []

    def __init__(self, routes, chat=None):
        self.routes = routes
        self.chat = chat
        self.requested: list[str] = []
        self.posted: list[dict] = []
        self.headers_seen: list[dict] = []
        self.client_headers: dict = {}

    def __call__(self, *args, **kwargs):  # httpx.Client(...) devuelve este mismo objeto
        self.client_headers = dict(kwargs.get("headers") or {})
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, url, headers=None):
        self.requested.append(url)
        self.headers_seen.append(dict(headers or {}))
        route = self.routes.get(url)
        if route is None:
            raise httpx.ConnectError("connection refused", request=_REQUEST)
        if isinstance(route, Exception):
            raise route
        return route

    def post(self, url, json=None):  # noqa: A002 - imita la API de httpx
        self.requested.append(url)
        self.posted.append(json)
        return self.chat

    def stream(self, _method, url, json=None):  # noqa: A002 - imita la API de httpx
        self.requested.append(url)
        self.posted.append(json)
        return self.chat


def _models(*items):
    data = []
    for item in items:
        data.append({"id": item, "object": "model"} if isinstance(item, str) else item)
    return _Response({"object": "list", "data": data})


def _ready_routes(base=BASE, models=None):
    return {
        f"{base}/health": _Response({"status": "ok"}),
        f"{base}/v1/models": models or _models("qwen3-8b-q4_k_m.gguf"),
    }


def _patched(client):
    return patch("chatbot.providers.llamacpp._client", client)


# ── Disponibilidad ───────────────────────────────────────────────────────────

def test_available_when_server_ready_and_lists_single_model():
    client = _FakeClient(_ready_routes())
    with _patched(client):
        provider = LlamaCppProvider(base_url=BASE)
        assert provider.is_available() == (True, "")
        assert provider.list_models() == ["qwen3-8b-q4_k_m.gguf"]
    assert f"{BASE}/health" in client.requested


def test_model_still_loading_returns_503_message():
    client = _FakeClient({
        f"{BASE}/health": _Response(
            {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}},
            status_code=503,
        ),
    })
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False
    assert "cargando el modelo" in reason
    assert local_error_code(RuntimeError(reason)) == "model_loading"
    # Con el modelo cargando no se llega a consultar /v1/models.
    assert f"{BASE}/v1/models" not in client.requested


def test_v1_models_503_is_also_reported_as_loading():
    client = _FakeClient({
        f"{BASE}/health": _Response({"status": "ok"}),
        f"{BASE}/v1/models": _Response({"error": {"code": 503}}, status_code=503),
    })
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False and "cargando el modelo" in reason


def test_server_not_running_explains_and_classifies_error():
    client = _FakeClient({})  # toda petición → ConnectError
    with _patched(client):
        provider = LlamaCppProvider(base_url=BASE)
        ok, reason = provider.is_available()
        with pytest.raises(RuntimeError) as excinfo:
            provider.list_models()
    assert ok is False
    assert "No se puede conectar con llama.cpp" in reason
    assert "llama-server" in reason
    assert local_error_code(RuntimeError(reason)) == "service_unavailable"
    # La excepción conserva la causa httpx para clasificarla.
    assert local_error_code(excinfo.value) == "service_unavailable"
    # Con una URL explícita no se prueba el puerto antiguo.
    assert all(LLAMACPP_LEGACY_URL not in url for url in client.requested)


def test_timeout_is_classified_as_timeout():
    client = _FakeClient({f"{BASE}/health": httpx.ReadTimeout("slow", request=_REQUEST)})
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False
    assert local_error_code(RuntimeError(reason)) == "timeout"


def test_default_url_falls_back_to_legacy_port_8080():
    client = _FakeClient(_ready_routes(base=LLAMACPP_LEGACY_URL))
    with _patched(client):
        provider = LlamaCppProvider()
        assert provider.base_url == LLAMACPP_DEFAULT_URL
        assert provider.is_available() == (True, "")
        assert provider.base_url == LLAMACPP_LEGACY_URL
    assert client.requested[0] == f"{LLAMACPP_DEFAULT_URL}/health"
    assert f"{LLAMACPP_LEGACY_URL}/v1/models" in client.requested


LEGACY = LLAMACPP_LEGACY_URL


@pytest.mark.parametrize("routes", [
    # Otro servicio en 8080 que responde 404 a todo.
    {f"{LEGACY}/health": _Response({"detail": "Not Found"}, status_code=404),
     f"{LEGACY}/v1/models": _Response({"detail": "Not Found"}, status_code=404)},
    # 200 sin {"status": "ok"} y /v1/models que no es una lista OpenAI.
    {f"{LEGACY}/health": _Response({"healthy": True}),
     f"{LEGACY}/v1/models": _Response({"models": ["x"]})},
    # 503 que no es el «Loading model» de llama-server.
    {f"{LEGACY}/health": _Response({"error": "maintenance"}, status_code=503),
     f"{LEGACY}/v1/models": _Response(None, status_code=503)},
    # HTML (respuesta no JSON) en /health y /v1/models caído.
    {f"{LEGACY}/health": _Response(None, status_code=200)},
    # Timeout del puerto antiguo.
    {f"{LEGACY}/health": httpx.ReadTimeout("slow", request=_REQUEST)},
])
def test_legacy_port_with_other_service_is_not_adopted(routes):
    client = _FakeClient(routes)
    with _patched(client):
        provider = LlamaCppProvider()
        ok, reason = provider.is_available()
        with pytest.raises(RuntimeError) as excinfo:
            provider.list_models()
    assert ok is False
    assert provider.base_url == LLAMACPP_DEFAULT_URL
    assert f"No se puede conectar con llama.cpp en {LLAMACPP_DEFAULT_URL}" in reason
    assert "HTTP" not in reason
    assert local_error_code(RuntimeError(reason)) == "service_unavailable"
    assert local_error_code(excinfo.value) == "service_unavailable"
    assert isinstance(excinfo.value.__cause__, httpx.ConnectError)


def test_legacy_port_health_404_but_openai_models_is_adopted():
    # Builds antiguas sin /health: basta con que /v1/models sea una lista OpenAI.
    client = _FakeClient({
        f"{LEGACY}/health": _Response({"error": "not found"}, status_code=404),
        f"{LEGACY}/v1/models": _models("viejo.gguf"),
    })
    with _patched(client):
        provider = LlamaCppProvider()
        assert provider.is_available() == (True, "")
        assert provider.base_url == LEGACY
        assert provider.list_models() == ["viejo.gguf"]


def test_legacy_port_loading_model_is_adopted_and_reported_as_loading():
    client = _FakeClient({
        f"{LEGACY}/health": _Response(
            {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}},
            status_code=503,
        ),
    })
    with _patched(client):
        provider = LlamaCppProvider()
        ok, reason = provider.is_available()
    assert ok is False and "cargando el modelo" in reason
    assert provider.base_url == LEGACY


@pytest.mark.parametrize("saved", [
    LLAMACPP_DEFAULT_URL, LLAMACPP_DEFAULT_URL + "/", LLAMACPP_DEFAULT_URL + "/v1",
])
def test_explicitly_saved_default_url_does_not_fall_back(monkeypatch, saved):
    monkeypatch.setattr(cfg, "LLAMACPP_BASE_URL", saved)
    client = _FakeClient(_ready_routes(base=LEGACY))
    with _patched(client):
        provider = LlamaCppProvider()
        assert provider._candidate_urls() == [LLAMACPP_DEFAULT_URL]
        ok, reason = provider.is_available()
    assert ok is False and "No se puede conectar" in reason
    assert provider.base_url == LLAMACPP_DEFAULT_URL
    assert all(LEGACY not in url for url in client.requested)


def test_env_url_equal_to_default_does_not_fall_back(monkeypatch):
    monkeypatch.setenv("LLAMACPP_URL", LLAMACPP_DEFAULT_URL)
    client = _FakeClient(_ready_routes(base=LEGACY))
    with _patched(client):
        ok, _reason = LlamaCppProvider().is_available()
    assert ok is False
    assert all(LEGACY not in url for url in client.requested)


def test_constructor_default_url_does_not_fall_back():
    client = _FakeClient(_ready_routes(base=LEGACY))
    with _patched(client):
        ok, _reason = LlamaCppProvider(base_url=LLAMACPP_DEFAULT_URL).is_available()
    assert ok is False
    assert all(LEGACY not in url for url in client.requested)


def test_primary_non_200_response_is_still_used_without_fallback():
    # La URL principal que responde (aunque sea 404) no se cambia por 8080.
    client = _FakeClient({
        f"{LLAMACPP_DEFAULT_URL}/health": _Response({"x": 1}, status_code=404),
        f"{LLAMACPP_DEFAULT_URL}/v1/models": _models("m.gguf"),
        **_ready_routes(base=LEGACY),
    })
    with _patched(client):
        provider = LlamaCppProvider()
        assert provider.is_available() == (True, "")
    assert provider.base_url == LLAMACPP_DEFAULT_URL
    assert all(LEGACY not in url for url in client.requested)


def test_unauthorized_explains_api_key():
    client = _FakeClient({
        f"{BASE}/health": _Response({"status": "ok"}),
        f"{BASE}/v1/models": _Response(
            {"error": {"code": 401, "message": "Invalid API Key", "type": "authentication_error"}},
            status_code=401,
        ),
    })
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False and "LLAMACPP_API_KEY" in reason


def test_api_key_is_sent_as_bearer(monkeypatch):
    monkeypatch.setenv("LLAMACPP_API_KEY", "secreto")
    client = _FakeClient(_ready_routes())
    with _patched(client):
        LlamaCppProvider(base_url=BASE).list_models()
    models_idx = client.requested.index(f"{BASE}/v1/models")
    assert client.headers_seen[models_idx] == {"Authorization": "Bearer secreto"}


# ── Resolución de modelo ─────────────────────────────────────────────────────

def test_configured_model_is_used_when_present():
    client = _FakeClient(_ready_routes(models=_models("a.gguf", "b.gguf")))
    with _patched(client):
        provider = LlamaCppProvider(model="b.gguf", base_url=BASE)
        assert provider._resolve_model(*provider._discover()) == "b.gguf"


def test_configured_model_missing_reports_model_not_found():
    client = _FakeClient(_ready_routes(models=_models("a.gguf")))
    with _patched(client):
        ok, reason = LlamaCppProvider(model="otro.gguf", base_url=BASE).is_available()
    assert ok is False
    assert "otro.gguf" in reason and "a.gguf" in reason
    assert local_error_code(RuntimeError(reason)) == "model_not_found"


def test_router_mode_prefers_loaded_model_and_skips_non_chat_models():
    models = _models(
        {"id": "nomic-embed-text", "status": {"value": "loaded"}},
        {"id": "voz-tts", "status": {"value": "loaded"},
         "architecture": {"input_modalities": ["text"], "output_modalities": ["audio"]}},
        {"id": "gemma-3-4b", "status": {"value": "unloaded"}},
        {"id": "qwen3-8b", "status": {"value": "loaded"},
         "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}},
    )
    client = _FakeClient(_ready_routes(models=models))
    with _patched(client):
        provider = LlamaCppProvider(base_url=BASE)
        assert provider.list_models() == ["gemma-3-4b", "qwen3-8b"]
        assert provider._resolve_model(*provider._discover()) == "qwen3-8b"


def test_only_non_chat_models_is_an_error():
    client = _FakeClient(_ready_routes(models=_models("bge-embed-small")))
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False
    assert "ningún modelo de chat" in reason
    assert local_error_code(RuntimeError(reason)) == "model_not_found"


def test_empty_model_list_is_an_error():
    client = _FakeClient(_ready_routes(models=_Response({"object": "list", "data": []})))
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False and "ningún modelo" in reason


def test_invalid_json_is_invalid_response():
    client = _FakeClient({
        f"{BASE}/health": _Response({"status": "ok"}),
        f"{BASE}/v1/models": _Response(None),
    })
    with _patched(client):
        ok, reason = LlamaCppProvider(base_url=BASE).is_available()
    assert ok is False
    assert local_error_code(RuntimeError(reason)) == "invalid_response"


# ── Chat ─────────────────────────────────────────────────────────────────────

def _sse(*events):
    return [f"data: {json.dumps(e)}" for e in events] + ["", "data: [DONE]"]


def test_streaming_chat_completions():
    chat = _Response(lines=_sse(
        {"choices": [{"delta": {"role": "assistant"}}]},
        {"choices": [{"delta": {"reasoning_content": "pensando..."}}]},
        {"choices": [{"delta": {"content": "Hola"}}]},
        {"choices": [{"delta": {"content": " mundo"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ))
    client = _FakeClient(_ready_routes(), chat=chat)
    chunks: list[str] = []
    with _patched(client):
        reply = LlamaCppProvider(base_url=BASE).send(
            [Message(role="system", content="Eres útil."), Message(role="user", content="hola")],
            on_chunk=chunks.append, temperature=0.3, max_tokens=64,
        )
    assert reply == "Hola mundo"
    assert chunks == ["Hola", " mundo"]
    assert client.requested[-1] == f"{BASE}/v1/chat/completions"
    payload = client.posted[-1]
    assert payload["model"] == "qwen3-8b-q4_k_m.gguf"
    assert payload["stream"] is True
    assert payload["max_tokens"] == 64 and payload["temperature"] == 0.3
    assert payload["messages"][0] == {"role": "system", "content": "Eres útil."}


def test_non_streaming_chat():
    chat = _Response({"choices": [{"message": {"role": "assistant", "content": "OK"}}]})
    client = _FakeClient(_ready_routes(), chat=chat)
    with _patched(client):
        reply = LlamaCppProvider(base_url=BASE).send([Message(role="user", content="di OK")])
    assert reply == "OK"
    assert client.posted[-1]["stream"] is False


def test_stream_error_event_raises():
    chat = _Response(lines=_sse({"error": {"code": 500, "message": "context overflow"}}))
    client = _FakeClient(_ready_routes(), chat=chat)
    with _patched(client), pytest.raises(RuntimeError, match="context overflow"):
        LlamaCppProvider(base_url=BASE).send([Message(role="user", content="x")], on_chunk=lambda _t: None)


def test_chat_503_while_loading_reads_body_and_explains():
    chat = _Response({"error": {"code": 503, "message": "Loading model"}}, status_code=503)
    client = _FakeClient(_ready_routes(), chat=chat)
    with _patched(client), pytest.raises(RuntimeError, match="cargando el modelo"):
        LlamaCppProvider(base_url=BASE).send([Message(role="user", content="x")], on_chunk=lambda _t: None)
    assert chat.read_called


def test_chat_http_error_keeps_server_detail():
    chat = _Response({"error": {"code": 400, "message": "bad request: n_ctx"}}, status_code=400)
    client = _FakeClient(_ready_routes(), chat=chat)
    with _patched(client), pytest.raises(RuntimeError, match="HTTP 400: bad request"):
        LlamaCppProvider(base_url=BASE).send([Message(role="user", content="x")])


# ── URL, registro y configuración ────────────────────────────────────────────

def test_url_normalization_and_priority(monkeypatch):
    assert llamacpp_url() == LLAMACPP_DEFAULT_URL
    assert llamacpp_url("http://host:1234/v1/") == "http://host:1234"
    assert llamacpp_url("192.168.1.5:8080") == "http://192.168.1.5:8080"
    monkeypatch.setenv("LLAMACPP_URL", "otrohost")
    assert llamacpp_url("http://ignorado:1") == "http://otrohost:9931"


def test_provider_uses_saved_base_url(monkeypatch):
    monkeypatch.setattr(cfg, "LLAMACPP_BASE_URL", "http://guardado:7000/v1")
    provider = LlamaCppProvider()
    assert provider.base_url == "http://guardado:7000"
    assert provider._candidate_urls() == ["http://guardado:7000"]


def test_registry_includes_llamacpp(monkeypatch):
    assert "llamacpp" in PROVIDER_IDS and "llamacpp" in LOCAL_PROVIDER_IDS
    monkeypatch.setattr(cfg, "LLAMACPP_MODEL", "mi-modelo.gguf")
    provider = create_provider("llamacpp")
    assert isinstance(provider, LlamaCppProvider)
    assert provider.info.id == "llamacpp"
    assert provider.info.model == "mi-modelo.gguf"


def test_set_keys_llamacpp_none_keeps_empty_clears(_isolate_user_data):
    cfg.set_keys({}, llamacpp_model="  a.gguf  ", llamacpp_base_url="http://h:1/")
    assert cfg.LLAMACPP_MODEL == "a.gguf"
    assert cfg.LLAMACPP_BASE_URL == "http://h:1"
    assert cfg.get_config()["LLAMACPP_MODEL"] == "a.gguf"

    cfg.set_keys({}, default_provider="gemini")  # None → sin cambios
    assert cfg.LLAMACPP_MODEL == "a.gguf"
    assert cfg.LLAMACPP_BASE_URL == "http://h:1"

    cfg.set_keys({}, llamacpp_model="", llamacpp_base_url="")  # "" → automático
    assert cfg.LLAMACPP_MODEL == ""
    assert cfg.LLAMACPP_BASE_URL == ""
    saved = json.loads(_isolate_user_data.config_file.read_text(encoding="utf-8"))
    assert saved["LLAMACPP_MODEL"] == "" and saved["LLAMACPP_BASE_URL"] == ""


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def api_client():
    import api

    return TestClient(api.app)


def test_api_config_roundtrip_llamacpp(api_client):
    r = api_client.post("/api/config", json={
        "DEFAULT_PROVIDER": "llamacpp",
        "LLAMACPP_MODEL": "x.gguf",
        "LLAMACPP_BASE_URL": "http://127.0.0.1:8080",
    })
    assert r.status_code == 200
    data = api_client.get("/api/config").json()
    assert data["DEFAULT_PROVIDER"] == "llamacpp"
    assert data["LLAMACPP_MODEL"] == "x.gguf"
    assert data["LLAMACPP_BASE_URL"] == "http://127.0.0.1:8080"

    # "" explícito vuelve a modo automático; omitirlo no cambia nada.
    api_client.post("/api/config", json={"LLAMACPP_MODEL": ""})
    data = api_client.get("/api/config").json()
    assert data["LLAMACPP_MODEL"] == ""
    assert data["LLAMACPP_BASE_URL"] == "http://127.0.0.1:8080"


def test_api_rejects_base_url_with_spaces(api_client):
    r = api_client.post("/api/config", json={"LLAMACPP_BASE_URL": "http://a b"})
    assert r.status_code == 422


def test_api_llamacpp_models_endpoint(api_client):
    client = _FakeClient(_ready_routes(base=LLAMACPP_DEFAULT_URL, models=_models("m.gguf")))
    with _patched(client):
        data = api_client.get("/api/llamacpp/models").json()
    assert data == {"models": ["m.gguf"], "ok": True, "base_url": LLAMACPP_DEFAULT_URL}


def test_api_llamacpp_models_endpoint_reports_error_code(api_client):
    with _patched(_FakeClient({})):
        data = api_client.get("/api/llamacpp/models").json()
    assert data["ok"] is False and data["models"] == []
    assert data["error_code"] == "service_unavailable"


def test_api_provider_test_accepts_llamacpp(api_client):
    with _patched(_FakeClient({})):
        data = api_client.post("/api/providers/test", json={"provider": "llamacpp"}).json()
    assert data["ok"] is False
    assert data["error_code"] == "service_unavailable"


def test_api_status_includes_llamacpp(api_client):
    with _patched(_FakeClient({})):
        data = api_client.get("/api/providers/status").json()
    assert data["llamacpp"]["available"] is False
    assert data["llamacpp"]["error_code"] == "service_unavailable"
