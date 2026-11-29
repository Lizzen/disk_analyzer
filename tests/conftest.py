"""Aislamiento de los tests respecto a la configuración y los datos reales.

Sin esto, los tests que hacen POST /api/config sobrescriben
%APPDATA%\\DiskAnalyzer\\settings.json del usuario, leen/escriben sus claves
reales en el Administrador de Credenciales (keyring) y los índices de escaneo
acaban en %LOCALAPPDATA%\\DiskAnalyzer\\scans.
"""

from __future__ import annotations

import logging
import os
import socket
import sys
import tempfile
import types
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# api.py configura al importarse un FileHandler en
# %LOCALAPPDATA%\DiskAnalyzer\logs: que los tests escriban en un temporal.
_TEST_LOG_DIR = tempfile.mkdtemp(prefix="dka-tests-logs-")
os.environ["DISK_ANALYZER_LOG_DIR"] = _TEST_LOG_DIR

# chatbot.config calcula sus rutas, migra el archivo legacy y lee settings.json
# al importarse: que lo haga contra un APPDATA temporal, no el real. Solo
# durante la importación (core.trash usa APPDATA para sus rutas protegidas).
_IMPORT_APPDATA = tempfile.mkdtemp(prefix="dka-tests-appdata-")
# En Linux la carpeta sale de XDG_CONFIG_HOME en lugar de APPDATA.
_real_env = {var: os.environ.get(var) for var in ("APPDATA", "XDG_CONFIG_HOME")}
os.environ["APPDATA"] = os.environ["XDG_CONFIG_HOME"] = _IMPORT_APPDATA
try:
    import chatbot.config as _cfg  # noqa: E402
finally:
    for _var, _value in _real_env.items():
        if _value is None:
            os.environ.pop(_var, None)
        else:
            os.environ[_var] = _value

import core.scan_store as _scan_store  # noqa: E402

def _cfg_settings_globals() -> list[str]:
    """Globales de ajustes de chatbot.config (DEFAULT_PROVIDER, *_MODEL, *_URL...)
    que set_keys() reasigna; se detectan dinámicamente para cubrir los nuevos."""
    return [
        name for name, value in vars(_cfg).items()
        if name.isupper() and not name.startswith("_") and isinstance(value, str)
    ]


def _fake_keyring(store: dict) -> types.SimpleNamespace:
    def get_password(service, name):
        return store.get((service, name))

    def set_password(service, name, value):
        store[(service, name)] = value

    def delete_password(service, name):
        store.pop((service, name), None)

    return types.SimpleNamespace(
        get_password=get_password,
        set_password=set_password,
        delete_password=delete_password,
    )


def _blocked_http(self, request, *args, **kwargs):
    raise httpx.ConnectError(
        f"red desactivada en los tests: {request.url}", request=request
    )


async def _blocked_http_async(self, request, *args, **kwargs):
    _blocked_http(self, request)


def _blocked_create_connection(address, *args, **kwargs):
    raise ConnectionRefusedError(f"red desactivada en los tests: {address}")


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch):
    """Ningún test contacta servidores reales (Ollama, LM Studio, llama.cpp en
    9931/8080, APIs cloud): toda petición httpx real falla como «servidor no
    arrancado». Los tests que simulan respuestas sustituyen el cliente antes
    (p. ej. ``_client``) y no llegan al transporte real. El TestClient de
    Starlette usa su propio transporte y no se ve afectado."""
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked_http)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _blocked_http_async)
    monkeypatch.setattr(socket, "create_connection", _blocked_create_connection)


@pytest.fixture(autouse=True)
def _isolate_user_data(tmp_path_factory, monkeypatch):
    """Redirige settings, keyring e índices de escaneo a directorios temporales."""
    config_dir = tmp_path_factory.mktemp("appdata") / "DiskAnalyzer"
    scans_dir = tmp_path_factory.mktemp("scans")

    # ── chatbot.config ────────────────────────────────────────────────────────
    monkeypatch.setattr(_cfg, "_CONFIG_DIR", config_dir)
    monkeypatch.setattr(_cfg, "_CONFIG_FILE", config_dir / "settings.json")
    monkeypatch.setattr(_cfg, "_LEGACY_FILE", config_dir / "api_keys.json")
    # monkeypatch restaura los valores al terminar el test, aunque el test (o
    # set_keys) los reasigne; _saved se copia para no compartir el dict.
    for name in _cfg_settings_globals():
        monkeypatch.setattr(_cfg, name, getattr(_cfg, name))
    monkeypatch.setattr(_cfg, "_saved", dict(_cfg._saved))
    keyring_data: dict = {}
    monkeypatch.setattr(_cfg, "keyring", _fake_keyring(keyring_data), raising=False)
    monkeypatch.setattr(_cfg, "_KEYRING_AVAILABLE", True)

    # ── índices de escaneo ───────────────────────────────────────────────────
    monkeypatch.setattr(_scan_store, "default_scan_dir", lambda: scans_dir)
    api = sys.modules.get("api")
    if api is not None:
        # api importó default_scan_dir por nombre (lifespan/cleanup lo usan).
        monkeypatch.setattr(api, "default_scan_dir", lambda: scans_dir)

    yield types.SimpleNamespace(
        config_file=config_dir / "settings.json",
        keyring=keyring_data,
        scans_dir=scans_dir,
    )


def pytest_sessionfinish(session, exitstatus):
    # Que el atexit de api.py no cierre/borre nada fuera de los temporales.
    api = sys.modules.get("api")
    if api is not None:
        try:
            api._shutdown_scan_store()
        except Exception:
            pass
    import shutil
    shutil.rmtree(_IMPORT_APPDATA, ignore_errors=True)
    # Cerrar el FileHandler de api.py (en Windows no se puede borrar abierto).
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, logging.FileHandler) and os.path.abspath(
            handler.baseFilename
        ).startswith(os.path.abspath(_TEST_LOG_DIR)):
            root.removeHandler(handler)
            handler.close()
    shutil.rmtree(_TEST_LOG_DIR, ignore_errors=True)
