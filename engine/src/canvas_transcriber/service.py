"""Newline-delimited JSON service used by the native UI and automation tests."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from typing import Any, TextIO

from . import __version__
from .discussion import build_discussion_canvas, canvas_to_markdown
from .gigaam_engine import GigaAMEngine, configure_local_ssl
from .models import TranscriptionSession, session_from_dict

EventSink = Callable[[dict[str, Any]], None]


class TranscriptionService:
    def __init__(self, engine: GigaAMEngine | None = None) -> None:
        self.engine = engine or GigaAMEngine(
            model_name=os.environ.get("CANVAS_MODEL", "v4_rnnt"),
            device=os.environ.get("CANVAS_DEVICE", "cpu"),
            future_context_ms=int(os.environ.get("CANVAS_CONTEXT_MS", "320")),
            download_root=os.environ.get("CANVAS_MODEL_CACHE"),
            language=os.environ.get("CANVAS_LANGUAGE", "ru"),
        )
        self.last_session: TranscriptionSession | None = None
        self.last_canvas = None

    def handle(self, request: dict[str, Any], send: EventSink) -> bool:
        command = request.get("command")
        if command == "shutdown":
            self.engine.cancel_stream()
            send({"type": "bye"})
            return False
        if command == "ping":
            send({
                "type": "pong", "id": request.get("id"), "version": __version__,
                "protocol": 1, "model_loaded": self.engine._model is not None,
            })
            return True
        if command == "load_model":
            send({"type": "status", "message": "Загружаю GigaAM…"})
            send({"type": "model_ready", **self.engine.load()})
            return True
        if command == "transcribe_file":
            send({"type": "status", "message": "Расшифровываю файл…"})
            self.last_session = self.engine.transcribe_file(request["path"])
            self.last_canvas = None
            if request.get("diarize", False):
                try:
                    from .diarization import diarize_session

                    self.last_session = diarize_session(
                        self.last_session,
                        request["path"],
                        num_speakers=int(request.get("num_speakers", -1)),
                        status=lambda message: send({"type": "status", "message": message}),
                        progress=lambda value: send({
                            "type": "progress", "operation": "diarization", "value": value,
                        }),
                    )
                except Exception as exc:  # noqa: BLE001 - preserve completed ASR result
                    warning = f"Расшифровка сохранена, но голоса не разделены: {exc}"
                    self.last_session.warnings.append(warning)
                    send({"type": "warning", "message": warning})
            send({"type": "session", "session": self.last_session.to_dict()})
            return True
        if command == "start_stream":
            self.engine.start_stream(request.get("source", {"kind": "unknown"}))
            send({"type": "stream_started", "context_ms": self.engine.future_context_ms})
            return True
        if command == "audio":
            partial = self.engine.push_audio_base64(request["audio_base64"])
            send({
                "type": "audio_progress",
                "received_seconds": partial.get("received_seconds", 0.0),
                "input_peak": partial.get("input_peak", 0.0),
                "input_db": partial.get("input_db", -100.0),
            })
            if partial["text"] or partial["words"]:
                send({"type": "partial", **partial})
            return True
        if command == "stop_stream":
            send({"type": "status", "message": "Завершаю распознавание…"})
            self.last_session = self.engine.stop_stream()
            self.last_canvas = None
            send({"type": "session", "session": self.last_session.to_dict()})
            return True
        if command == "cancel_stream":
            self.engine.cancel_stream()
            send({"type": "stream_cancelled"})
            return True
        if command == "build_canvas":
            raw_session = request.get("session")
            if raw_session is not None:
                if not isinstance(raw_session, dict):
                    raise TypeError("session must be a JSON object")
                self.last_session = session_from_dict(raw_session)
            if self.last_session is None:
                raise ValueError("No completed transcription session")
            backend = request.get("backend", "auto")
            send({
                "type": "status",
                "message": "Строю полотно обсуждения локально…"
                if backend != "rules" else "Строю полотно по правилам…",
            })
            self.last_canvas = build_discussion_canvas(
                self.last_session,
                backend=backend,
                model=request.get("model"),
            )
            send({
                "type": "canvas",
                "canvas": self.last_canvas.to_dict(),
                "markdown": canvas_to_markdown(self.last_canvas),
            })
            return True
        raise ValueError(f"Unknown command: {command}")


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    configure_local_ssl()
    service = TranscriptionService()

    def send(event: dict[str, Any]) -> None:
        stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
        stdout.flush()

    send({"type": "ready", "protocol": 1, "version": __version__})
    for line in stdin:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise TypeError("Request must be a JSON object")
            keep_running = service.handle(request, send)
        except Exception as exc:  # noqa: BLE001 - protocol boundary must report every error
            send({"type": "error", "message": str(exc), "error_kind": type(exc).__name__})
            keep_running = True
        if not keep_running:
            break
