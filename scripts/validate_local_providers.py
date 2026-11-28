"""Validación manual de Ollama, LM Studio y llama.cpp, activos o detenidos."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chatbot.providers.base import Message
from chatbot.providers.llamacpp import LlamaCppProvider
from chatbot.providers.local_http import local_error_code
from chatbot.providers.lmstudio import LMStudioProvider
from chatbot.providers.ollama import OllamaProvider


def build_provider(provider_id: str, model: str):
    if provider_id == "ollama":
        return OllamaProvider(model=model) if model else OllamaProvider()
    if provider_id == "llamacpp":
        return LlamaCppProvider(model=model)
    return LMStudioProvider(model=model)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=("ollama", "lmstudio", "llamacpp"))
    parser.add_argument("--model", default="", help="Modelo a validar; LM Studio y llama.cpp usan el cargado si se omite.")
    parser.add_argument("--expect", choices=("up", "down"), default="up")
    parser.add_argument("--send", action="store_true", help="Ejecuta además una generación corta.")
    args = parser.parse_args()

    provider = build_provider(args.provider, args.model)
    ok, error = provider.is_available()
    result: dict[str, object] = {
        "provider": args.provider,
        "available": ok,
        "expected": args.expect,
        "error": error or None,
        "error_code": local_error_code(RuntimeError(error)) if error else None,
    }

    if ok:
        result["models"] = provider.list_models()
        if args.send:
            result["reply"] = provider.send(
                [Message(role="user", content="Reply with exactly OK. Do not explain.")],
                temperature=0,
                max_tokens=128,
            )

    result["valid"] = ok == (args.expect == "up")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
