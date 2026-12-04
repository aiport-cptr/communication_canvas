"""Optional local speaker diarization for file-based transcriptions."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from .models import Segment, Speaker, TranscriptionSession, Word, _clean_caption_text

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


def _cache_root() -> Path:
    configured = os.environ.get("CANVAS_DIARIZATION_CACHE")
    root = Path(configured).expanduser() if configured else (
        Path.home() / ".cache" / "communication-canvas" / "diarization"
    )
    root.mkdir(parents=True, exist_ok=True)
    return root


def _download(url: str, target: Path, status: StatusCallback) -> None:
    if target.is_file() and target.stat().st_size > 0:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".part")
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            status(f"Скачиваю модель разделения голосов ({attempt}/3)…")
            with urlopen(url, timeout=90) as response, temporary.open("wb") as output:
                shutil.copyfileobj(response, output, length=1024 * 1024)
            temporary.replace(target)
            return
        except Exception as exc:  # noqa: BLE001 - network errors are retried and reported
            last_error = exc
            temporary.unlink(missing_ok=True)
            if attempt < 3:
                time.sleep(attempt)
    raise RuntimeError(f"Не удалось скачать модель диаризации: {last_error}") from last_error


def _prepare_models(status: StatusCallback) -> tuple[Path, Path]:
    root = _cache_root()
    archive = root / "pyannote-segmentation-3-0.tar.bz2"
    segmentation = root / "pyannote-segmentation-3-0" / "model.onnx"
    embedding = root / "3dspeaker-eres2net-16k.onnx"
    _download(SEGMENTATION_URL, archive, status)
    _download(EMBEDDING_URL, embedding, status)
    if not segmentation.is_file():
        status("Распаковываю модель сегментации говорящих…")
        segmentation.parent.mkdir(parents=True, exist_ok=True)
        temporary = segmentation.with_suffix(".onnx.part")
        with tarfile.open(archive, "r:bz2") as bundle:
            members = [item for item in bundle.getmembers() if item.name.endswith("/model.onnx")]
            if len(members) != 1:
                raise RuntimeError("Архив сегментации не содержит ожидаемый model.onnx")
            source = bundle.extractfile(members[0])
            if source is None:
                raise RuntimeError("Не удалось прочитать модель сегментации")
            with source, temporary.open("wb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
        temporary.replace(segmentation)
    return segmentation, embedding


def _load_mono_16k(path: str | Path) -> np.ndarray:
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(Path(path).expanduser().resolve()),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "f32le",
        "pipe:1",
    ]
    result = subprocess.run(command, capture_output=True, check=False)
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg не смог подготовить звук для диаризации: {message}")
    return np.frombuffer(result.stdout, dtype="<f4").copy()


def diarize_file(
    path: str | Path,
    *,
    num_speakers: int = -1,
    status: StatusCallback | None = None,
    progress: ProgressCallback | None = None,
) -> list[DiarizationTurn]:
    """Return speaker turns; all model inference stays on the local CPU."""
    notify = status or (lambda _: None)
    report = progress or (lambda _: None)
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise RuntimeError(
            "Диаризация не установлена. Выполните bash macos/Scripts/setup.sh повторно."
        ) from exc

    segmentation, embedding = _prepare_models(notify)
    notify("Загружаю локальную модель разделения голосов…")
    config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(segmentation),
                window_shift_ratio=0.1,
            ),
            num_threads=max(1, min(4, os.cpu_count() or 2)),
            provider="cpu",
        ),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(embedding),
            num_threads=max(1, min(4, os.cpu_count() or 2)),
            provider="cpu",
        ),
        clustering=sherpa_onnx.FastClusteringConfig(
            num_clusters=num_speakers,
            threshold=0.5,
        ),
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    if not config.validate():
        raise RuntimeError("Не удалось проверить конфигурацию моделей диаризации")
    diarizer = sherpa_onnx.OfflineSpeakerDiarization(config)
    notify("Подготавливаю звук для разделения голосов…")
    samples = _load_mono_16k(path)
    if not samples.size:
        raise RuntimeError("В файле не найден звук для диаризации")
    if diarizer.sample_rate != 16_000:
        raise RuntimeError(f"Модель ожидает {diarizer.sample_rate} Гц вместо 16000 Гц")

    def on_progress(processed: int, total: int) -> int:
        if total > 0:
            report(max(0.0, min(1.0, processed / total)))
        return 0

    notify("Разделяю речь по голосам…")
    result = diarizer.process(samples, callback=on_progress).sort_by_start_time()
    report(1.0)
    return [
        DiarizationTurn(float(item.start), float(item.end), f"speaker-{int(item.speaker):02}")
        for item in result
    ]


def _overlap(start: float, end: float, turn: DiarizationTurn) -> float:
    return max(0.0, min(end, turn.end) - max(start, turn.start))


def _speaker_at(start: float, end: float, turns: list[DiarizationTurn]) -> str | None:
    if not turns:
        return None
    midpoint = (start + end) / 2
    containing = [turn for turn in turns if turn.start <= midpoint <= turn.end]
    candidates = containing or turns
    best = max(
        candidates,
        key=lambda turn: (
            _overlap(start, end, turn),
            -abs(midpoint - (turn.start + turn.end) / 2),
        ),
    )
    return best.speaker_id


def _dominant_speaker(start: float, end: float, turns: list[DiarizationTurn]) -> str | None:
    if not turns:
        return None
    totals: dict[str, float] = {}
    for turn in turns:
        totals[turn.speaker_id] = totals.get(turn.speaker_id, 0.0) + _overlap(start, end, turn)
    if max(totals.values(), default=0.0) <= 0:
        return _speaker_at(start, end, turns)
    return max(totals, key=totals.get)


def apply_diarization(
    session: TranscriptionSession,
    turns: list[DiarizationTurn],
) -> TranscriptionSession:
    """Assign speaker labels to words and split captions at speaker changes."""
    speaker_ids = sorted({turn.speaker_id for turn in turns})
    if not speaker_ids:
        session.speakers = []
        session.metadata["diarization"] = {
            "engine": "sherpa-onnx",
            "speaker_count": 0,
        }
        session.warnings.append("Диаризация не нашла речевых фрагментов с говорящими.")
        return session

    session.speakers = [
        Speaker(id=speaker_id, name=f"Спикер {index}")
        for index, speaker_id in enumerate(speaker_ids, start=1)
    ]
    updated_segments: list[Segment] = []
    for segment in session.segments:
        if not segment.words:
            segment.speaker_id = _dominant_speaker(segment.start, segment.end, turns)
            updated_segments.append(segment)
            continue

        runs: list[tuple[str | None, list[Word]]] = []
        for word in segment.words:
            speaker_id = _speaker_at(word.start, word.end, turns)
            word.speaker_id = speaker_id
            if runs and runs[-1][0] == speaker_id:
                runs[-1][1].append(word)
            else:
                runs.append((speaker_id, [word]))
        for speaker_id, words in runs:
            updated_segments.append(
                Segment(
                    text=_clean_caption_text(words),
                    start=words[0].start,
                    end=words[-1].end,
                    words=words,
                    status=segment.status,
                    speaker_id=speaker_id,
                )
            )
    session.segments = updated_segments
    session.metadata["diarization"] = {
        "engine": "sherpa-onnx",
        "segmentation": "pyannote-segmentation-3-0",
        "embedding": "3dspeaker-eres2net-16k",
        "speaker_count": len(speaker_ids),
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
    turns = diarize_file(
        path,
        num_speakers=num_speakers,
        status=status,
        progress=progress,
    )
    return apply_diarization(session, turns)
