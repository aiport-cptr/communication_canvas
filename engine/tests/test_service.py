from canvas_transcriber.models import TranscriptionSession
from canvas_transcriber.service import TranscriptionService


class FakeEngine:
    def __init__(self):
        self.model_loaded = False
        self.future_context_ms = 320
        self.cancelled = False

    def load(self):
        self.model_loaded = True
        return {"model": "fake", "device": "cpu"}

    def start_stream(self, source):
        self.source = source

    def push_audio_base64(self, encoded):
        return {"text": "Привет", "full_text": "Привет", "words": [], "received_seconds": 0.16}

    def stop_stream(self):
        return TranscriptionSession(
            source=self.source, model="fake", text="Привет", duration=0.16
        )

    def cancel_stream(self):
        self.cancelled = True


def collect(service, request):
    events = []
    keep_running = service.handle(request, events.append)
    return events, keep_running


def test_ping_load_and_stream_lifecycle():
    engine = FakeEngine()
    service = TranscriptionService(engine=engine)
    events, _ = collect(service, {"command": "ping", "id": "1"})
    assert events[0]["type"] == "pong"
    assert events[0]["id"] == "1"

    events, _ = collect(service, {"command": "load_model"})
    assert [event["type"] for event in events] == ["status", "model_ready"]

    events, _ = collect(
        service,
        {"command": "start_stream", "source": {"kind": "microphone"}},
    )
    assert events[0]["type"] == "stream_started"

    events, _ = collect(service, {"command": "audio", "audio_base64": "AAAAAA=="})
    assert events[0]["full_text"] == "Привет"

    events, _ = collect(service, {"command": "stop_stream"})
    assert events[-1]["session"]["text"] == "Привет"
    session_id = events[-1]["session"]["id"]

    events, _ = collect(service, {"command": "build_canvas", "backend": "rules"})
    assert [event["type"] for event in events] == ["status", "canvas"]
    assert events[-1]["canvas"]["schema"] == "communication-canvas/discussion@1"
    assert events[-1]["canvas"]["transcript_id"] == session_id
    assert "# Полотно обсуждения" in events[-1]["markdown"]


def test_request_errors_do_not_stop_service():
    service = TranscriptionService(engine=FakeEngine())
    events, keep_running = collect(service, {"command": "unknown"})
    assert keep_running
    assert events[0]["type"] == "error"

    events, keep_running = collect(service, {"command": "shutdown"})
    assert not keep_running
    assert events[0]["type"] == "bye"
