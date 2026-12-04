"""Newline-delimited JSON service used by the native macOS application."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from typing import Any

from . import __version__
from .discussion import build_discussion_canvas, canvas_to_markdown
from .gigaam_engine import GigaAMEngine
from .models import TranscriptionSession, session_from_dict

Event = dict[str, Any]
Emitter = Callable[[Event], None]


class TranscriptionService:
    def __init__(self, engine: GigaAMEngine | None = None) -> None:
        self.engine = engine or GigaAMEngine(
            model_name=os.environ.get("CANVAS_MODEL", "v4_rnnt"),
            device=os.environ.get("CANVAS_DEVICE", "cpu"),
            future_context_ms=int(os.environ.get("CANVAS_FUTURE_CONTEXT_MS", "320")),
            language=os.environ.get("CANVAS_LANGUAGE", "ru"),
        )
        self.last_session: TranscriptionSession | None = None

    def handle(self, request: dict[str, Any], emit: Emitter) -> bool:
        command = request.get("command")
        request_id = request.get("id")

        def send(event_type: str, **payload: Any) -> None:
            emit({"type": event_type, "id": request_id, **payload})

        try:
            if command == "ping":
                send(
                    "pong",
                    version=__version__,
                    model_loaded=self.engine.model_loaded,
                )
            elif command == "load_model":
                send("status", message="Загрузка и инициализация GigaAM…")
                send("model_ready", **self.engine.load())
            elif command == "transcribe_file":
                send("status", message="Расшифровываю файл…")
                session = self.engine.transcribe_file(request["path"])
                if bool(request.get("diarize", False)):
                    from .diarization import diarize_session

                    try:
                        session = diarize_session(
                            session,
                            request["path"],
                            num_speakers=int(request.get("num_speakers", -1)),
                            status=lambda message: send("status", message=message),
                            progress=lambda value: send(
                                "progress", operation="diarization", value=value
                            ),
                        )
                    except Exception as exc:  # noqa: BLE001 - preserve completed ASR result
                        warning = f"Расшифровка сохранена, но голоса не разделены: {exc}"
                        session.warnings.append(warning)
                        send("warning", message=warning)
                self.last_session = session
                send("session", session=session.to_dict())
            elif command == "start_stream":
                context = int(
                    request.get("future_context_ms", self.engine.future_context_ms)
                )
                if context not in (160, 320, 640):
                    raise ValueError("future_context_ms must be 160, 320, or 640")
                self.engine.future_context_ms = context
                source = request.get("source") or {"kind": "microphone"}
                self.engine.start_stream(source)
                send("stream_started", source=source)
            elif command == "audio":
                partial = self.engine.push_audio_base64(request["audio_base64"])
                # Audio arrival is independent of speech output: always report it so
                # the UI timer and input meter cannot stall during silence.
                send(
                    "audio_progress",
                    received_seconds=partial.get("received_seconds", 0.0),
                    input_peak=partial.get("input_peak", 0.0),
                    input_db=partial.get("input_db", -100.0),
                )
                if partial["text"] or partial["words"]:
                    send("partial", **partial)
            elif command == "stop_stream":
                send("status", message="Завершаю распознавание…")
                session = self.engine.stop_stream()
                self.last_session = session
                send("session", session=session.to_dict())
            elif command == "build_canvas":
                raw_session = request.get("session")
                if raw_session is not None:
                    if not isinstance(raw_session, dict):
                        raise ValueError("session must be a JSON object")
                    session = session_from_dict(raw_session)
                    self.last_session = session
                elif self.last_session is not None:
                    session = self.last_session
                else:
                    raise ValueError("No completed transcript is available for canvas analysis")
                send("status", message="Строю доказательное полотно обсуждения…")
                canvas = build_discussion_canvas(
                    session,
                    backend=str(request.get("backend", "auto")),
                    model=request.get("model"),
                )
                send("canvas", canvas=canvas.to_dict(), markdown=canvas_to_markdown(canvas))
            elif command == "cancel_stream":
                self.engine.cancel_stream()
                send("stream_cancelled")
            elif command == "shutdown":
                send("bye")
                return False
            else:
                raise ValueError(f"Unknown command: {command!r}")
        except Exception as exc:  # noqa: BLE001 - the process survives request errors
            send("error", message=str(exc), error_type=type(exc).__name__)
        return True


def serve() -> None:
    service = TranscriptionService()

    def emit(event: Event) -> None:
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    emit({"type": "ready", "version": __version__})
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise TypeError("Request must be a JSON object")
        except (json.JSONDecodeError, TypeError) as exc:
            emit({"type": "error", "message": str(exc), "error_type": "BadRequest"})
            continue
        if not service.handle(request, emit):
            break


if __name__ == "__main__":
    serve()
