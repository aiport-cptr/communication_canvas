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

    def transcribe_file(self, path):
        return TranscriptionSession(
            source={"kind": "file", "name": "meeting.wav", "path": path},
            model="fake",
            text="Договорились проверить запись.",
            duration=2.0,
        )

    def push_audio_base64(self, encoded):
        return {
            "text": "Привет",
            "full_text": "Привет",
            "words": [],
            "received_seconds": 0.16,
            "input_peak": 0.25,
            "input_db": -12.0,
        }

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
    assert events[0]["type"] == "audio_progress"
    assert events[0]["received_seconds"] == 0.16
    assert events[0]["input_db"] == -12.0
    assert events[1]["full_text"] == "Привет"

    events, _ = collect(service, {"command": "stop_stream"})
    assert events[-1]["session"]["text"] == "Привет"
    session_id = events[-1]["session"]["id"]

    events, _ = collect(service, {"command": "build_canvas", "backend": "rules"})
    assert [event["type"] for event in events] == ["status", "canvas"]
    assert events[-1]["canvas"]["schema"] == "communication-canvas/discussion@1"
    assert events[-1]["canvas"]["transcript_id"] == session_id
    assert "# Полотно обсуждения" in events[-1]["markdown"]


def test_audio_progress_is_emitted_even_without_recognized_text():
    class SilentEngine(FakeEngine):
        def push_audio_base64(self, encoded):
            return {
                "text": "",
                "full_text": "",
                "words": [],
                "received_seconds": 2.4,
                "input_peak": 0.0,
                "input_db": -100.0,
            }

    service = TranscriptionService(engine=SilentEngine())
    events, _ = collect(service, {"command": "audio", "audio_base64": "AAAAAA=="})
    assert [event["type"] for event in events] == ["audio_progress"]
    assert events[0]["received_seconds"] == 2.4
    assert events[0]["input_db"] == -100.0


def test_request_errors_do_not_stop_service():
    service = TranscriptionService(engine=FakeEngine())
    events, keep_running = collect(service, {"command": "unknown"})
    assert keep_running
    assert events[0]["type"] == "error"

    events, keep_running = collect(service, {"command": "shutdown"})
    assert not keep_running
    assert events[0]["type"] == "bye"


def test_file_diarization_emits_real_progress_and_session(monkeypatch):
    def fake_diarize(session, path, *, num_speakers, status, progress):
        assert num_speakers == -1
        status("Разделяю речь по голосам…")
        progress(0.4)
        progress(1.0)
        session.speakers = []
        return session

    monkeypatch.setattr("canvas_transcriber.diarization.diarize_session", fake_diarize)
    service = TranscriptionService(engine=FakeEngine())
    events, _ = collect(service, {
        "command": "transcribe_file",
        "path": "/tmp/meeting.wav",
        "diarize": True,
    })

    assert [event["type"] for event in events] == [
        "status", "status", "progress", "progress", "session"
    ]
    assert [event["value"] for event in events if event["type"] == "progress"] == [0.4, 1.0]
    assert events[-1]["session"]["text"] == "Договорились проверить запись."


def test_file_diarization_failure_preserves_transcript(monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("test model unavailable")

    monkeypatch.setattr("canvas_transcriber.diarization.diarize_session", unavailable)
    service = TranscriptionService(engine=FakeEngine())
    events, _ = collect(service, {
        "command": "transcribe_file",
        "path": "/tmp/meeting.wav",
        "diarize": True,
    })

    assert [event["type"] for event in events] == ["status", "warning", "session"]
    assert "test model unavailable" in events[1]["message"]
    assert events[-1]["session"]["text"] == "Договорились проверить запись."
    assert events[-1]["session"]["warnings"] == [events[1]["message"]]
