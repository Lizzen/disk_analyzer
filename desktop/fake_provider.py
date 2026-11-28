"""Proveedor de IA falso para pruebas y capturas (no hace llamadas de red)."""

from __future__ import annotations

import time

from chatbot.providers.base import AIProvider, ProviderInfo

REPLY = (
    "Lo que más ocupa son **máquinas virtuales** y **juegos**. Sin riesgo puedes:\n\n"
    "1. Vaciar los temporales de Windows (2,6 GB).\n"
    "2. Borrar `node_modules` de proyectos que ya no uses.\n"
    "3. Revisar las ISO antiguas de *Descargas*.\n\n"
    "Antes de borrar una máquina virtual, comprueba que no la necesitas."
)


class FakeProvider(AIProvider):
    def __init__(self, reply: str = REPLY, delay: float = 0.0):
        self._reply = reply
        self._delay = delay
        self.last_messages = None

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(id="fake", name="Falso", model="fake", free_tier=True,
                            requires_key=False, description="Pruebas")

    def is_available(self) -> tuple[bool, str]:
        return True, ""

    def send(self, messages, on_chunk=None, temperature=0.7, max_tokens=1024) -> str:
        self.last_messages = messages
        for word in self._reply.split(" "):
            if on_chunk:
                on_chunk(word + " ")
            if self._delay:
                time.sleep(self._delay)
        return self._reply
