"""GigaAM v4 adapter for long-form files and stateful 16 kHz PCM streams."""

from __future__ import annotations

import base64
import os
import ssl
import time
from pathlib import Path
from typing import Any

import certifi
import numpy as np

from .models import (
    TranscriptionSession,
    caption_segments,
    utc_now,
    words_from_raw,
)


class GigaAMEngine:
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
        self.download_root = download_root
        self.language = language
        self._model: Any = None
        self._stream: Any = None
        self._stream_source: dict[str, Any] = {}
        self._stream_started = ""
        self._stream_received = 0
        self._stream_input_peak = 0.0
        self._stream_input_db = -100.0

    def load(self) -> dict[str, Any]:
        if self._model is not None:
            return self.model_info()
        import gigaam

        self._model = gigaam.load_model(
            self.model_name,
            device=self.device,
            download_root=self.download_root,
        )
        return self.model_info()

    def model_info(self) -> dict[str, Any]:
        return {
            "model": self.model_name,
            "device": self.device,
            "future_context_ms": self.future_context_ms,
            "sample_rate": 16_000,
        }

    def transcribe_file(self, path: str) -> TranscriptionSession:
        if self._model is None:
            self.load()
        started = time.monotonic()
        # GigaAM owns VAD, utterance splitting, and long-form decoding.
        segments = self._model.transcribe_longform(path)
        texts: list[str] = []
        words = []
        duration = 0.0
        for item in segments:
            # Supported v4 models expose e2e boundaries; raw remains a compatibility fallback.
            transcription = item.get("transcription") or item.get("transcript") or ""
            boundaries = item.get("boundaries")
            if boundaries is not None:
                start, end = float(boundaries[0]), float(boundaries[1])
            else:
                start = float(item.get("start", 0.0))
                end = float(item.get("end", start))
            texts.append(str(transcription))
            duration = max(duration, end)
            for word in item.get("words", []) or []:
                word_text, offsets = word[0], word[1]
                words.append((str(word_text), start + float(offsets[0]), start + float(offsets[1])))
        text = " ".join(part.strip() for part in texts if part.strip())
        return self._session(
            source={"kind": "file", "name": Path(path).name, "path": path},
            text=text,
            words=words,
            duration=duration,
            elapsed=time.monotonic() - started,
        )

    def start_stream(self, source: dict[str, Any]) -> None:
        if self._model is None:
            self.load()
        import gigaam

        self.cancel_stream()
        self._stream = gigaam.GigaAMStreaming(
            self._model,
            future_context_ms=self.future_context_ms,
            language=self.language,
            word_timestamps=True,
        )
        self._stream_source = source
        self._stream_started = utc_now()
        self._stream_received = 0
        self._stream_input_peak = 0.0
        self._stream_input_db = -100.0

    def push_audio_base64(self, encoded: str) -> dict[str, Any]:
        payload = base64.b64decode(encoded, validate=True)
        if len(payload) % 4:
            raise ValueError("PCM float32 payload length must be divisible by four")
        audio = np.frombuffer(payload, dtype="<f4")
        return self.push_audio(audio)

    def push_audio(self, audio: np.ndarray) -> dict[str, Any]:
        if self._stream is None:
            raise RuntimeError("Stream is not active")
        import torch

        samples = np.ascontiguousarray(audio, dtype=np.float32)
        self._stream_received += len(samples)
        if len(samples):
            self._stream_input_peak = float(np.max(np.abs(samples)))
            rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
            self._stream_input_db = 20.0 * np.log10(max(rms, 1e-5))
        else:
            self._stream_input_peak = 0.0
            self._stream_input_db = -100.0
        result = self._stream.transcribe_partial(torch.from_numpy(samples))
        delta_words = words_from_raw(result.words)
        partial = {
            "text": result.text,
            "full_text": self._stream.full_transcript,
            "words": [
                {"text": word.text, "start": word.start, "end": word.end}
                for word in delta_words
            ],
            "received_seconds": self._stream_received / 16_000,
            "input_peak": self._stream_input_peak,
            "input_db": self._stream_input_db,
        }
        return partial

    def stop_stream(self) -> TranscriptionSession:
        if self._stream is None:
            raise RuntimeError("Stream is not active")
        result = self._stream.flush()
        text = str(self._stream.full_transcript)
        all_words = words_from_raw(self._stream.all_word_timestamps)
        final_words = words_from_raw(result.words)
        if final_words and not all_words:
            all_words = final_words
        source = self._stream_source
        created = self._stream_started or utc_now()
        duration = self._stream_received / 16_000
        self._stream = None
        return self._session(
            source=source,
            text=text,
            words=[(word.text, word.start, word.end) for word in all_words],
            duration=duration,
            elapsed=None,
            created_at=created,
        )

    def cancel_stream(self) -> None:
        if self._stream is not None:
            close = getattr(self._stream, "close", None)
            if close is not None:
                close()
        self._stream = None

    def _session(
        self,
        *,
        source: dict[str, Any],
        text: str,
        words: list[tuple[str, float, float]],
        duration: float,
        elapsed: float | None,
        created_at: str | None = None,
    ) -> TranscriptionSession:
        word_models = words_from_raw(words)
        metadata: dict[str, Any] = {
            "future_context_ms": self.future_context_ms,
            "engine": "gigaam-v4-streaming",
        }
        if elapsed is not None:
            metadata["elapsed_seconds"] = round(elapsed, 3)
        kwargs = {"created_at": created_at} if created_at else {}
        return TranscriptionSession(
            source=source,
            model=self.model_name,
            text=text.strip(),
            duration=duration,
            segments=caption_segments(text, word_models, duration),
            metadata=metadata,
            **kwargs,
        )


def configure_local_ssl() -> None:
    """Use certifi without disabling certificate verification."""
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    ssl.create_default_context(cafile=certifi.where())
