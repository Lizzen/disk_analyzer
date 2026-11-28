"""Pruebas unitarias de los adaptadores HTTP de los LLM locales."""

import json
from unittest.mock import patch

import httpx
import pytest

from chatbot.providers.base import Message
from chatbot.providers.lmstudio import LMStudioProvider
from chatbot.providers.local_http import (
    local_error_code,
    to_ollama_messages,
    to_openai_messages,
)
from chatbot.providers.ollama import OllamaProvider
from chatbot.providers.registry import PROVIDER_IDS, create_provider


class _Response:
    def __init__(self, payload=None, lines=(), status_code=200):
        self.status_code = status_code
        self._payload = payload
        self._lines = list(lines)
        self.text = json.dumps(payload or {})

    def json(self):
        if self._payload is None:
            raise ValueError("invalid json")
        return self._payload

    def iter_lines(self):
        return iter(self._lines)


class _Stream:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self.response

    def __exit__(self, *_args):
        return False


class _Client:
    def __init__(self, discovery, non_stream=None, stream=None):
        self.discovery = discovery
        self.non_stream = non_stream
        self.stream_response = stream

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, _url):
        return self.discovery

    def post(self, _url, json=None):  # noqa: A002 - imita la API de httpx
        return self.non_stream

    def stream(self, _method, _url, json=None):  # noqa: A002 - imita la API de httpx
        return _Stream(self.stream_response)


def test_message_conversion_preserves_text_and_images():
    messages = [Message(
        role="user",
        content=[
            {"type": "text", "text": "qué ves"},
            {"type": "image", "media_type": "image/png", "data": "abc123"},
        ],
    )]

    ollama = to_ollama_messages(messages)
    assert ollama[0]["content"] == "qué ves"
    assert ollama[0]["images"] == ["abc123"]

    openai = to_openai_messages(messages)
    assert openai[0]["content"][0] == {"type": "text", "text": "qué ves"}
    assert openai[0]["content"][1]["image_url"]["url"] == "data:image/png;base64,abc123"


def test_ollama_discovers_and_streams_without_python_sdk():
    client = _Client(
        discovery=_Response({"models": [{"name": "llama3.2:latest"}]}),
        stream=_Response(lines=[
            json.dumps({"message": {"content": "hola "}}),
            json.dumps({"message": {"content": "mundo"}, "done": True}),
        ]),
    )
    chunks = []
    provider = OllamaProvider("llama3.2", base_url="http://ollama.test")

    with patch("chatbot.providers.ollama.httpx.Client", return_value=client):
        assert provider.available_models() == ["llama3.2:latest"]
        assert provider.is_available() == (True, "")
        assert provider.send([Message("user", "hola")], on_chunk=chunks.append) == "hola mundo"

    assert chunks == ["hola ", "mundo"]


def test_lm_studio_discovers_and_streams_openai_sse():
    client = _Client(
        discovery=_Response({"data": [{"id": "qwen2.5-7b-instruct"}]}),
        stream=_Response(lines=[
            "data: " + json.dumps({"choices": [{"delta": {"content": "respuesta"}}]}),
            "data: [DONE]",
        ]),
    )
    chunks = []
    provider = LMStudioProvider(base_url="http://lmstudio.test/v1")

    with patch("chatbot.providers.lmstudio.httpx.Client", return_value=client):
        assert provider.available_models() == ["qwen2.5-7b-instruct"]
        assert provider.is_available() == (True, "")
        assert provider.send([Message("user", "hola")], on_chunk=chunks.append) == "respuesta"

    assert chunks == ["respuesta"]


def test_local_provider_explains_missing_model():
    client = _Client(discovery=_Response({"models": [{"name": "mistral"}]}))
    provider = OllamaProvider("llama3.2", base_url="http://ollama.test")

    with patch("chatbot.providers.ollama.httpx.Client", return_value=client):
        ok, reason = provider.is_available()

    assert ok is False
    assert "no está instalado" in reason


def test_local_errors_are_classified_for_the_ui():
    request = httpx.Request("GET", "http://127.0.0.1")
    assert local_error_code(httpx.ConnectTimeout("slow", request=request)) == "timeout"
    assert local_error_code(httpx.ConnectError("offline", request=request)) == "service_unavailable"
    assert local_error_code(RuntimeError("El modelo no está cargado")) == "model_not_found"
    assert local_error_code(RuntimeError("respuesta no válida")) == "invalid_response"


def test_provider_registry_is_complete_and_rejects_unknown_ids():
    assert {create_provider(provider_id).info.id for provider_id in PROVIDER_IDS} == set(PROVIDER_IDS)
    with pytest.raises(ValueError, match="Proveedor desconocido"):
        create_provider("unknown")
