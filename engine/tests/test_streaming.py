import sys
from types import SimpleNamespace

import numpy as np
import pytest
from canvas_transcriber.gigaam_engine import GigaAMEngine


def test_stream_uses_russian_and_reports_audio_without_text(monkeypatch):
    captured = {}

    class FakeStreaming:
        def __init__(self, model, **kwargs):
            captured.update(kwargs)

        def transcribe_partial(self, audio):
            return SimpleNamespace(text="", words=[])

        def flush(self):
            return SimpleNamespace(text="", words=[])

    monkeypatch.setitem(sys.modules, "gigaam", SimpleNamespace(GigaAMStreaming=FakeStreaming))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(from_numpy=lambda value: value))
    engine = GigaAMEngine(language="ru")
    engine._model = object()
    engine.start_stream({"kind": "microphone"})

    silent = engine.push_audio(np.zeros(1600, dtype=np.float32))

    assert captured["language"] == "ru"
    assert captured["word_timestamps"] is True
    assert silent["received_seconds"] == 0.1
    assert silent["input_peak"] == 0.0
    assert silent["input_db"] == -100.0
    assert silent["full_text"] == ""

    loud = engine.push_audio(np.full(1600, 0.25, dtype=np.float32))
    assert loud["received_seconds"] == 0.2
    assert loud["input_peak"] == 0.25
    assert loud["input_db"] == pytest.approx(-12.04, abs=0.01)

    session = engine.stop_stream()
    assert session.language == "ru"
    assert session.duration == 0.2
    assert session.text == ""
