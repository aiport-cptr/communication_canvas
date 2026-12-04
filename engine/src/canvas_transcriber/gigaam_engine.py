"""GigaAM-backed file and stateful streaming transcription."""

from __future__ import annotations

import base64
import os
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from .models import (
    Segment,
    TranscriptionSession,
    caption_segments,
    words_from_raw,
)


def _preferred_head(result: Any) -> Any:
    if isinstance(result, dict):
        return result.get("e2e") or result.get("raw") or next(iter(result.values()))
    return result


def audio_duration(path: str | Path) -> float:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    try:
        value = subprocess.check_output(command, text=True, stderr=subprocess.STDOUT)
        return max(0.0, float(value.strip()))
    except (OSError, subprocess.CalledProcessError, ValueError):
        return 0.0


class GigaAMEngine:
    """Lazy model loader; importing this module does not require torch/gigaam."""

    def __init__(
        self,
        model_name: str = "v4_rnnt",
        device: str = "cpu",
        future_context_ms: int = 320,
        download_root: str | None = None,
        language: str = "ru",
    ) -> None:
        if future_context_ms not in (160, 320, 640):
            raise ValueError("future_context_ms must be 160, 320, or 640")
        self.model_name = model_name
        self.device = device
        self.future_context_ms = future_context_ms
        self.language = language
        self.download_root = download_root or os.environ.get("GIGAAM_CACHE")
        self._model: Any = None
        self._stream: Any = None
        self._stream_text: list[str] = []
        self._stream_words: list[Any] = []
        self._stream_samples = 0
        self._stream_input_peak = 0.0
        self._stream_input_db = -100.0
        self._stream_source: dict[str, Any] = {}

    @property
    def model_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> dict[str, Any]:
        if self._model is None:
            try:
                import gigaam
            except ImportError as exc:
                raise RuntimeError(
                    "GigaAM is not installed. Run ./macos/Scripts/setup.sh first."
                ) from exc
            self._model = gigaam.load_model(
                self.model_name,
                device=self.device,
                download_root=self.download_root,
                fp16_encoder=False,
            )
        return {
            "model": self.model_name,
            "device": self.device,
            "future_context_ms": self.future_context_ms,
            "cache": self.download_root or "~/.cache/gigaam",
        }

    def transcribe_file(
        self,
        path: str | Path,
        *,
        word_timestamps: bool = True,
    ) -> TranscriptionSession:
        source_path = Path(path).expanduser().resolve()
        if not source_path.is_file():
            raise FileNotFoundError(f"Audio file not found: {source_path}")
        self.load()
        duration = audio_duration(source_path)
        if duration > 30.0:
            raw = _preferred_head(
                self._model.transcribe_longform(
                    str(source_path), word_timestamps=word_timestamps
                )
            )
            segments = [
                Segment(
                    text=segment.text.strip(),
                    start=float(segment.start),
                    end=float(segment.end),
                    words=words_from_raw(segment.words),
                )
                for segment in raw.segments
                if segment.text.strip()
            ]
            text = raw.text.strip()
            if not duration and segments:
                duration = segments[-1].end
        else:
            raw = _preferred_head(
                self._model.transcribe(
                    str(source_path), word_timestamps=word_timestamps
                )
            )
            words = words_from_raw(raw.words)
            text = raw.text.strip()
            if words:
                duration = max(duration, words[-1].end)
            segments = caption_segments(text, words, duration)

        return TranscriptionSession(
            source={"kind": "file", "name": source_path.name, "path": str(source_path)},
            model=self.model_name,
            language=self.language,
            duration=duration,
            text=text,
            segments=segments,
            metadata={"device": self.device, "word_timestamps": word_timestamps},
        )

    def start_stream(self, source: dict[str, Any]) -> None:
        self.load()
        if self._stream is not None:
            raise RuntimeError("A transcription stream is already active")
        import gigaam

        self._stream = gigaam.GigaAMStreaming(
            self._model,
            future_context_ms=self.future_context_ms,
            language=self.language,
            word_timestamps=True,
        )
        self._stream_text = []
        self._stream_words = []
        self._stream_samples = 0
        self._stream_input_peak = 0.0
        self._stream_input_db = -100.0
        self._stream_source = dict(source)

    def push_audio_base64(self, encoded: str) -> dict[str, Any]:
        try:
            payload = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid base64 audio packet") from exc
        if len(payload) % 4:
            raise ValueError("Audio packet must contain little-endian float32 samples")
        audio = np.frombuffer(payload, dtype="<f4").copy()
        return self.push_audio(audio)

    def push_audio(self, audio: np.ndarray) -> dict[str, Any]:
        if self._stream is None:
            raise RuntimeError("No active transcription stream")
        import torch

        clean = np.nan_to_num(audio.astype(np.float32, copy=False))
        clean = np.clip(clean, -1.0, 1.0)
        self._stream_samples += int(clean.size)
        if clean.size:
            self._stream_input_peak = float(np.max(np.abs(clean)))
            rms = float(np.sqrt(np.mean(np.square(clean, dtype=np.float64))))
            self._stream_input_db = max(-100.0, 20.0 * float(np.log10(max(rms, 1e-5))))
        result = _preferred_head(
            self._stream.transcribe_partial(torch.from_numpy(clean.copy()))
        )
        partial = self._collect_partial(result)
        partial.update(
            input_peak=self._stream_input_peak,
            input_db=self._stream_input_db,
        )
        return partial

    def _collect_partial(self, result: Any) -> dict[str, Any]:
        piece = result.text or ""
        new_words = words_from_raw(result.words)
        if piece:
            self._stream_text.append(piece)
        self._stream_words.extend(new_words)
        return {
            "text": piece,
            "full_text": "".join(self._stream_text).strip(),
            "words": [asdict(word) for word in new_words],
            "received_seconds": self._stream_samples / 16_000,
        }

    def stop_stream(self) -> TranscriptionSession:
        if self._stream is None:
            raise RuntimeError("No active transcription stream")
        try:
            result = _preferred_head(self._stream.flush())
            self._collect_partial(result)
            text = "".join(self._stream_text).strip()
            words = words_from_raw(self._stream_words)
            duration = self._stream_samples / 16_000
            segments = caption_segments(text, words, duration)
            return TranscriptionSession(
                source=self._stream_source or {"kind": "microphone"},
                model=self.model_name,
                language=self.language,
                duration=duration,
                text=text,
                segments=segments,
                metadata={
                    "device": self.device,
                    "future_context_ms": self.future_context_ms,
                    "word_timestamps": True,
                },
            )
        finally:
            self.cancel_stream()

    def cancel_stream(self) -> None:
        self._stream = None
        self._stream_text = []
        self._stream_words = []
        self._stream_samples = 0
        self._stream_input_peak = 0.0
        self._stream_input_db = -100.0
        self._stream_source = {}
