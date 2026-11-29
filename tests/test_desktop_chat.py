import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer  # noqa: E402

from desktop import chat_controller  # noqa: E402
from desktop.fake_provider import FakeProvider  # noqa: E402


class _FakeScan(QObject):
    scan_result = None


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


def _wait_until(pred, timeout_ms=5000):
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(lambda: pred() and loop.quit())
    timer.start()
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return pred()


def test_chat_streams_reply_into_last_message(qapp, monkeypatch):
    fake = FakeProvider(reply="hola desde el asistente")
    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: fake)
    chat = chat_controller.ChatController(_FakeScan())

    chat.send("¿qué ocupa más?")
    assert chat.busy is True
    assert _wait_until(lambda: not chat.busy)

    msgs = chat.messages
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["text"] == "¿qué ocupa más?"
    assert msgs[1]["text"].strip() == "hola desde el asistente"
    assert msgs[1]["error"] is False
    # el contexto del sistema y la pregunta llegan al proveedor
    assert fake.last_messages[0].role == "system"
    assert fake.last_messages[-1].content == "¿qué ocupa más?"

    # el historial se reenvía en la siguiente pregunta
    chat.send("¿y después?")
    assert _wait_until(lambda: not chat.busy)
    assert [m.role for m in fake.last_messages[1:]] == ["user", "assistant", "user"]
    chat.shutdown()


def test_chat_reports_unavailable_provider(qapp, monkeypatch):
    class Down(FakeProvider):
        def is_available(self):
            return False, "Falta la clave de API"

    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: Down())
    chat = chat_controller.ChatController(_FakeScan())
    chat.send("hola")
    assert _wait_until(lambda: not chat.busy)
    assert chat.messages[-1]["error"] is True
    assert chat.messages[-1]["text"] == "Falta la clave de API"
    chat.shutdown()


def test_chat_edit_replaces_question_and_drops_later_turns(qapp, monkeypatch):
    fake = FakeProvider(reply="vale")
    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: fake)
    chat = chat_controller.ChatController(_FakeScan())
    for q in ("primera", "segunda"):
        chat.send(q)
        assert _wait_until(lambda: not chat.busy)
    assert len(chat.messages) == 4

    chat.editMessage(0, "  primera corregida ")
    assert _wait_until(lambda: not chat.busy)
    assert [m["text"].strip() for m in chat.messages] == ["primera corregida", "vale"]
    # el historial descartado no llega al proveedor
    assert [m.content for m in fake.last_messages[1:]] == ["primera corregida"]

    chat.editMessage(5, "fuera de rango")   # se ignora
    chat.editMessage(0, "   ")              # vacío: reenvía el texto original
    assert _wait_until(lambda: not chat.busy)
    assert chat.messages[0]["text"] == "primera corregida"
    chat.shutdown()


def test_chat_resend_from_reply_keeps_question_and_risk(qapp, monkeypatch):
    fake = FakeProvider(reply="respuesta")
    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: fake)
    seen = []
    real_build = __import__("chatbot.context_builder", fromlist=["build_messages"]).build_messages

    def spy(**kw):
        seen.append(kw.get("alert_risk"))
        return real_build(**kw)

    monkeypatch.setattr("chatbot.context_builder.build_messages", spy)
    chat = chat_controller.ChatController(_FakeScan())
    chat.askAboutRisk({"title": "Disco casi lleno"})
    assert _wait_until(lambda: not chat.busy)
    chat.send("otra")
    assert _wait_until(lambda: not chat.busy)

    chat.resend(1)   # índice de la primera respuesta: regenera desde su pregunta
    assert _wait_until(lambda: not chat.busy)
    assert [m["role"] for m in chat.messages] == ["user", "assistant"]
    assert "Disco casi lleno" in chat.messages[0]["text"]
    assert seen[-1] == {"title": "Disco casi lleno"}
    chat.shutdown()


def test_chat_edit_while_busy_discards_old_reply(qapp, monkeypatch):
    slow = FakeProvider(reply="uno dos tres cuatro cinco seis", delay=0.05)
    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: slow)
    chat = chat_controller.ChatController(_FakeScan())
    chat.send("lenta")
    assert chat.busy
    chat.editMessage(0, "nueva")
    assert _wait_until(lambda: not chat.busy)
    _wait_until(lambda: False, 400)          # deja llegar trozos tardíos de la petición vieja
    assert [m["role"] for m in chat.messages] == ["user", "assistant"]
    assert chat.messages[0]["text"] == "nueva"
    assert "detenida" not in chat.messages[1]["text"]
    assert chat.messages[1]["text"].split() == "uno dos tres cuatro cinco seis".split()
    chat.shutdown()


def test_chat_ask_about_file_puts_details_in_question(qapp, monkeypatch):
    fake = FakeProvider(reply="es un instalador")
    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: fake)
    chat = chat_controller.ChatController(_FakeScan())
    chat.askAboutFile({"path": r"C:\Users\x\Downloads\setup.exe", "name": "setup.exe",
                       "size": 1536.0 * 1024 * 1024, "category": "Ejecutables", "when": "hace 3 meses"})
    assert _wait_until(lambda: not chat.busy)
    question = chat.messages[0]["text"]
    assert "setup.exe" in question
    assert r"C:\Users\x\Downloads\setup.exe" in question
    assert "1,5 GB" in question
    assert fake.last_messages[-1].content == question
    chat.askAboutFile({})                          # sin ruta: no hace nada
    assert len(chat.messages) == 2
    chat.shutdown()


def test_chat_ask_about_duplicates_lists_paths_and_status(qapp, monkeypatch):
    fake = FakeProvider(reply="conserva la de Documentos")
    monkeypatch.setattr(chat_controller, "create_provider", lambda pid: fake)
    chat = chat_controller.ChatController(_FakeScan())
    chat.askAboutDuplicates({"name": "video.mp4", "size": 1024.0 * 1024 * 1024, "verified": "same",
                             "paths": [r"C:\Users\x\Videos\video.mp4", r"C:\Users\x\Downloads\video.mp4"]})
    assert _wait_until(lambda: not chat.busy)
    question = chat.messages[0]["text"]
    assert "2 copias de «video.mp4»" in question
    assert r"C:\Users\x\Downloads\video.mp4" in question
    assert "mismo contenido" in question
    assert "(1,0 GB de más)" in question
    assert fake.last_messages[-1].content == question
    chat.askAboutDuplicates({"paths": ["solo-una"]})   # menos de 2 copias: no hace nada
    assert len(chat.messages) == 2
    chat.shutdown()
