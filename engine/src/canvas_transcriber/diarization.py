"""Offline file diarization with sherpa-onnx speaker models."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import urllib.request
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .models import Segment, Speaker, TranscriptionSession, Word

SEGMENTATION_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
)
EMBEDDING_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-recongition-models/"
    "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
)
StatusCallback = Callable[[str], None]
ProgressCallback = Callable[[float], None]


@dataclass(slots=True)
class DiarizationTurn:
    start: float
    end: float
    speaker_id: str


def model_cache() -> Path:
    configured = os.environ.get("CANVAS_DIARIZATION_CACHE")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".cache" / "communication-canvas" / "diarization"


def _download(url: str, destination: Path, status: StatusCallback | None) -> None:
    if destination.exists() and destination.stat().st_size > 0:
        return
    if status:
        status(f"Загружаю модель разделения голосов: {destination.name}…")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, temporary.open("wb") as output:
        shutil.copyfileobj(response, output)
    temporary.replace(destination)


def ensure_models(status: StatusCallback | None = None) -> tuple[Path, Path]:
    cache = model_cache()
    archive = cache / "sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
    segmentation_dir = cache / "sherpa-onnx-pyannote-segmentation-3-0"
    segmentation = segmentation_dir / "model.onnx"
    embedding = cache / "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
    _download(SEGMENTATION_URL, archive, status)
    _download(EMBEDDING_URL, embedding, status)
    if not segmentation.exists():
        if status:
            status("Распаковываю модель сегментации…")
        with tarfile.open(archive) as bundle:
            # This pinned archive is a known upstream model artifact, not user input.
            bundle.extractall(cache, filter="data")
    if not segmentation.exists():
        raise RuntimeError(f"Segmentation model was not found after extraction: {segmentation}")
    return segmentation, embedding


def decode_file(path: str | Path) -> np.ndarray:
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
        "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1",
    ]
    try:
        payload = subprocess.check_output(command)
    except FileNotFoundError as exc:
        raise RuntimeError("Для разделения голосов нужен FFmpeg") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("FFmpeg не смог прочитать аудиодорожку") from exc
    return np.frombuffer(payload, dtype="<f4").copy()


def diarize_file(
    path: str | Path,
    *,
    num_speakers: int = -1,
    status: StatusCallback | None = None,
    progress: ProgressCallback | None = None,
) -> list[DiarizationTurn]:
    import sherpa_onnx as sherpa

    segmentation, embedding = ensure_models(status)
    threads = max(1, min(4, os.cpu_count() or 1))
    segmentation_config = sherpa.OfflineSpeakerSegmentationModelConfig(
        pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(
            model=str(segmentation),
        ),
        num_threads=threads,
        debug=False,
        provider="cpu",
    )
    embedding_extractor = sherpa.SpeakerEmbeddingExtractor(
        sherpa.SpeakerEmbeddingExtractorConfig(
            model=str(embedding), num_threads=threads, debug=False, provider="cpu"
        )
    )
    clustering = sherpa.FastClusteringConfig(num_clusters=num_speakers, threshold=0.5)
    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=segmentation_config,
        embedding=embedding_extractor,
        clustering=clustering,
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    if not config.validate():
        raise RuntimeError("Invalid sherpa-onnx diarization configuration")
    diarizer = sherpa.OfflineSpeakerDiarization(config)
    if status:
        status("Разделяю речь по голосам…")
    samples = decode_file(path)

    def on_progress(processed: int, total: int) -> int:
        if progress and total:
            progress(max(0.0, min(1.0, processed / total)))
        return 0

    result = diarizer.process(samples, callback=on_progress).sort_by_start_time()
    if progress:
        progress(1.0)
    return [
        DiarizationTurn(start=segment.start, end=segment.end, speaker_id=f"speaker-{segment.speaker:02}")
        for segment in result
    ]


def _turn_at(turns: list[DiarizationTurn], seconds: float) -> DiarizationTurn | None:
    candidates = [turn for turn in turns if turn.start <= seconds < turn.end]
    if not candidates:
        return None
    return min(candidates, key=lambda turn: turn.end - turn.start)


def apply_diarization(
    session: TranscriptionSession,
    turns: list[DiarizationTurn],
) -> TranscriptionSession:
    if not turns:
        session.warnings.append("Модель не выделила речевые сегменты; имена говорящих не назначены.")
        return session

    speakers = sorted({turn.speaker_id for turn in turns})
    session.speakers = [
        Speaker(id=speaker_id, name=f"Спикер {index}")
        for index, speaker_id in enumerate(speakers, start=1)
    ]
    new_segments: list[Segment] = []
    for segment in session.segments:
        if not segment.words:
            midpoint = (segment.start + segment.end) / 2
            turn = _turn_at(turns, midpoint)
            segment.speaker_id = turn.speaker_id if turn else None
            new_segments.append(segment)
            continue

        pieces: list[list[Word]] = []
        current: list[Word] = []
        current_speaker: str | None = None
        for word in segment.words:
            turn = _turn_at(turns, (word.start + word.end) / 2)
            speaker_id = turn.speaker_id if turn else None
            word.speaker_id = speaker_id
            if current and speaker_id != current_speaker:
                pieces.append(current)
                current = []
            current.append(word)
            current_speaker = speaker_id
        if current:
            pieces.append(current)

        for words in pieces:
            votes = Counter(word.speaker_id for word in words if word.speaker_id is not None)
            speaker_id = votes.most_common(1)[0][0] if votes else None
            text = " ".join(word.text for word in words).strip()
            new_segments.append(Segment(
                text=text,
                start=words[0].start,
                end=words[-1].end,
                words=words,
                status=segment.status,
                speaker_id=speaker_id,
            ))
    session.segments = new_segments
    session.metadata["diarization"] = {
        "backend": "sherpa-onnx",
        "segmentation": "pyannote-segmentation-3-0",
        "embedding": "3dspeaker-eres2net-base",
        "num_speakers": len(session.speakers),
        "automatic": True,
    }
    return session


def diarize_session(
    session: TranscriptionSession,
    path: str | Path,
    *,
    num_speakers: int = -1,
    status: StatusCallback | None = None,
    progress: ProgressCallback | None = None,
) -> TranscriptionSession:
    turns = diarize_file(path, num_speakers=num_speakers, status=status, progress=progress)
    return apply_diarization(session, turns)
