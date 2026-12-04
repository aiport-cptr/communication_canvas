"""Command-line entry points, also useful for engine verification without the UI."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

import numpy as np

from .discussion import build_discussion_canvas, canvas_to_markdown
from .gigaam_engine import GigaAMEngine
from .models import (
    TranscriptionSession,
    session_from_dict,
    session_to_srt,
    session_to_txt,
)
from .service import serve


def _save_outputs(
    session: TranscriptionSession,
    args: argparse.Namespace,
) -> None:
    if args.output:
        session.save(args.output)
    if args.txt:
        Path(args.txt).write_text(
            session_to_txt(session, timestamps=args.timestamps), encoding="utf-8"
        )
    if args.srt:
        Path(args.srt).write_text(session_to_srt(session), encoding="utf-8")
    if not (args.output or args.txt or args.srt):
        print(session_to_txt(session, timestamps=args.timestamps), end="")


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default="v4_rnnt")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--context", type=int, choices=(160, 320, 640), default=320)
    parser.add_argument("--cache", default=None, help="GigaAM model cache directory")


def _add_outputs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-o", "--output", help="Save the schema-v1 JSON session")
    parser.add_argument("--txt", help="Save plain text")
    parser.add_argument("--srt", help="Save subtitles")
    parser.add_argument("--timestamps", action="store_true", help="Timestamps in TXT")


def _decode_audio(path: str) -> np.ndarray:
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        path,
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-",
    ]
    payload = subprocess.check_output(command)
    return np.frombuffer(payload, dtype="<f4")


def main() -> None:
    parser = argparse.ArgumentParser(prog="canvas-transcribe")
    subparsers = parser.add_subparsers(dest="action", required=True)

    file_parser = subparsers.add_parser("file", help="Transcribe an audio/video file")
    file_parser.add_argument("path")
    _add_common(file_parser)
    _add_outputs(file_parser)

    stream_parser = subparsers.add_parser(
        "stream-file", help="Exercise stateful streaming with an existing file"
    )
    stream_parser.add_argument("path")
    stream_parser.add_argument("--realtime", action="store_true")
    _add_common(stream_parser)
    _add_outputs(stream_parser)

    canvas_parser = subparsers.add_parser(
        "canvas", help="Build an evidence-linked discussion canvas from transcript JSON"
    )
    canvas_parser.add_argument("path", help="communication-canvas/transcript@1 JSON")
    canvas_parser.add_argument("-o", "--output", help="Save discussion@1 JSON")
    canvas_parser.add_argument("--markdown", help="Save human/agent-readable Markdown")
    canvas_parser.add_argument("--backend", choices=("rules", "auto", "ollama"), default="auto")
    canvas_parser.add_argument("--ollama-model", default=None, help="Local Ollama model tag")

    serve_parser = subparsers.add_parser("serve", help="Run the JSON-lines service")
    serve_parser.set_defaults(action="serve")

    args = parser.parse_args()
    if args.action == "serve":
        serve()
        return
    if args.action == "canvas":
        payload = json.loads(Path(args.path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Transcript JSON must contain an object")
        canvas = build_discussion_canvas(
            session_from_dict(payload),
            backend=args.backend,
            model=args.ollama_model,
        )
        if args.output:
            canvas.save(args.output)
        if args.markdown:
            Path(args.markdown).write_text(canvas_to_markdown(canvas), encoding="utf-8")
        if not (args.output or args.markdown):
            print(canvas_to_markdown(canvas), end="")
        return

    engine = GigaAMEngine(args.model, args.device, args.context, args.cache)
    if args.action == "file":
        session = engine.transcribe_file(args.path)
        _save_outputs(session, args)
        return

    engine.start_stream({"kind": "file-stream", "name": Path(args.path).name})
    audio = _decode_audio(args.path)
    packet_size = 2560  # 160 ms at 16 kHz
    for offset in range(0, len(audio), packet_size):
        packet = audio[offset : offset + packet_size]
        started = time.monotonic()
        partial = engine.push_audio(packet)
        if partial["text"]:
            print(partial["text"], end="", flush=True)
        if args.realtime:
            time.sleep(max(0.0, len(packet) / 16_000 - (time.monotonic() - started)))
    print()
    session = engine.stop_stream()
    _save_outputs(session, args)


if __name__ == "__main__":
    main()
