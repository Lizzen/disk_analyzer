"""Smoke test del ejecutable PyInstaller sin abrir una ventana."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "dist" / "DiskAnalyzer.exe"
HEALTH_URL = "http://127.0.0.1:8000/api/health"
INDEX_URL = "http://127.0.0.1:8000/"


def _port_is_open() -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", 8000)) == 0


def main() -> int:
    if not EXE.is_file():
        raise SystemExit(f"No existe el ejecutable: {EXE}")
    if _port_is_open():
        raise SystemExit("El puerto 8000 ya está ocupado")

    env = os.environ.copy()
    env["DISK_ANALYZER_SKIP_ADMIN"] = "1"
    env["DISK_ANALYZER_HEADLESS"] = "1"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen([str(EXE)], env=env, creationflags=creationflags)
    try:
        health = None
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                with urllib.request.urlopen(HEALTH_URL, timeout=1) as response:
                    health = json.load(response)
                break
            except Exception:
                time.sleep(0.5)

        if not health:
            raise SystemExit(
                f"El ejecutable no respondió; código={process.poll()}"
            )

        with urllib.request.urlopen(INDEX_URL, timeout=5) as response:
            index_status = response.status
            content_type = response.headers.get("Content-Type", "")

        print(
            json.dumps(
                {
                    "pid": process.pid,
                    "health": health,
                    "index_status": index_status,
                    "content_type": content_type,
                    "exe_bytes": EXE.stat().st_size,
                },
                ensure_ascii=False,
            )
        )
        return 0
    finally:
        if process.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=False,
                    capture_output=True,
                    creationflags=creationflags,
                )
            else:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
