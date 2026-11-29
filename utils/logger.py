"""
Sistema de logging para Disk Analyzer.

- Escribe en logs/dka_YYYY-MM-DD.log (rotación diaria)
- Niveles: DEBUG, INFO, WARNING, ERROR
- Thread-safe
- Se activa con la variable de entorno DKA_DEBUG=1 o llamando a enable_debug()
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ── Directorio de logs ────────────────────────────────────────────────────────

_ROOT = Path(__file__).parent.parent          # raíz del proyecto
if sys.platform == "win32":
    LOGS_DIR = _ROOT / "logs"
else:
    # En Linux la carpeta del programa puede ser de solo lectura (AppImage, /opt)
    from core.linux.paths import log_dir
    LOGS_DIR = log_dir()
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# ── Configuración del logger ──────────────────────────────────────────────────

_DEBUG = os.environ.get("DKA_DEBUG") == "1"

_logger = logging.getLogger("dka")
# Sin DKA_DEBUG=1 los mensajes DEBUG se descartan en la propia llamada: el
# escáner emite uno por carpeta (cientos de miles por análisis) y escribirlos
# en disco ralentizaba el escaneo y forzaba rotaciones continuas del log.
_logger.setLevel(logging.DEBUG if _DEBUG else logging.INFO)
_initialized = False
_lock = threading.Lock()


def _init():
    global _initialized
    with _lock:
        if _initialized:
            return
        _initialized = True

        # ── Handler de archivo (siempre activo) ────────────────────────
        log_file = LOGS_DIR / f"dka_{datetime.now():%Y-%m-%d}.log"
        fh = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,   # 10 MB
            backupCount=5,
            encoding="utf-8",
        )
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter(
            "%(asctime)s.%(msecs)03d  %(levelname)-7s  [%(threadName)s]  %(message)s",
            datefmt="%H:%M:%S",
        ))
        _logger.addHandler(fh)

        # ── Handler de consola (solo si DKA_DEBUG=1) ───────────────────
        if _DEBUG:
            sh = logging.StreamHandler(sys.stdout)
            sh.setLevel(logging.DEBUG)
            sh.setFormatter(logging.Formatter(
                "%(asctime)s  %(levelname)-7s  %(message)s",
                datefmt="%H:%M:%S",
            ))
            _logger.addHandler(sh)


_init()


# ── API pública ───────────────────────────────────────────────────────────────

def debug(msg: str, *args):
    _logger.debug(msg, *args)

def info(msg: str, *args):
    _logger.info(msg, *args)

def warning(msg: str, *args):
    _logger.warning(msg, *args)

def error(msg: str, *args):
    _logger.error(msg, *args)

def enable_debug():
    """Activa los mensajes DEBUG y su salida por consola en tiempo de ejecución."""
    _logger.setLevel(logging.DEBUG)
    if not any(isinstance(h, logging.StreamHandler) and h.stream is sys.stdout
               for h in _logger.handlers):
        sh = logging.StreamHandler(sys.stdout)
        sh.setLevel(logging.DEBUG)
        sh.setFormatter(logging.Formatter(
            "%(asctime)s  %(levelname)-7s  %(message)s", datefmt="%H:%M:%S"
        ))
        _logger.addHandler(sh)

def get_log_path() -> Path:
    return LOGS_DIR / f"dka_{datetime.now():%Y-%m-%d}.log"
