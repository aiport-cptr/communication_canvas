"""Stable, agent-readable transcription document model (schema v1)."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "communication-canvas/transcript@1"


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


@dataclass(slots=True)
class Speaker:
    id: str
    name: str


@dataclass(slots=True)
class Word:
    text: str
    start: float
    end: float
    speaker_id: str | None = None


@dataclass(slots=True)
class Segment:
    text: str
    start: float
    end: float
    words: list[Word] = field(default_factory=list)
    status: str = "final"
    speaker_id: str | None = None


@dataclass(slots=True)
class TranscriptionSession:
    source: dict[str, Any]
    model: str
    language: str = "ru"
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    schema: str = SCHEMA_VERSION
    created_at: str = field(default_factory=utc_now)
    sample_rate: int = 16_000
    status: str = "final"
    text: str = ""
    duration: float = 0.0
    segments: list[Segment] = field(default_factory=list)
    speakers: list[Speaker] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def session_from_dict(payload: dict[str, Any]) -> TranscriptionSession:
    """Restore a session received over the local protocol without mutating it."""
    if payload.get("schema") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported transcript schema: {payload.get('schema')!r}")
    segments = []
    for raw_segment in payload.get("segments", []):
        segments.append(
            Segment(
                text=str(raw_segment.get("text", "")),
                start=float(raw_segment.get("start", 0.0)),
                end=float(raw_segment.get("end", 0.0)),
                words=[
                    Word(
                        text=str(word.get("text", "")),
                        start=float(word.get("start", 0.0)),
                        end=float(word.get("end", 0.0)),
                        speaker_id=(
                            str(word["speaker_id"]) if word.get("speaker_id") is not None else None
                        ),
                    )
                    for word in raw_segment.get("words", [])
                ],
                status=str(raw_segment.get("status", "final")),
                speaker_id=(
                    str(raw_segment["speaker_id"])
                    if raw_segment.get("speaker_id") is not None
                    else None
                ),
            )
        )
    return TranscriptionSession(
        id=str(payload["id"]),
        source=dict(payload.get("source", {})),
        model=str(payload.get("model", "unknown")),
        language=str(payload.get("language", "ru")),
        created_at=str(payload.get("created_at", utc_now())),
        sample_rate=int(payload.get("sample_rate", 16_000)),
        status=str(payload.get("status", "final")),
        text=str(payload.get("text", "")),
        duration=float(payload.get("duration", 0.0)),
        segments=segments,
        speakers=[
            Speaker(id=str(speaker["id"]), name=str(speaker.get("name", speaker["id"])))
            for speaker in payload.get("speakers", [])
        ],
        warnings=[str(warning) for warning in payload.get("warnings", [])],
        metadata=dict(payload.get("metadata", {})),
    )


def words_from_raw(raw_words: Iterable[Any] | None) -> list[Word]:
    result: list[Word] = []
    for item in raw_words or []:
        if isinstance(item, dict):
            text, start, end = item["text"], item["start"], item["end"]
        else:
            text, start, end = item.text, item.start, item.end
        result.append(Word(str(text), float(start), float(end)))
    return result


def _clean_caption_text(words: list[Word]) -> str:
    text = " ".join(word.text.strip() for word in words if word.text.strip())
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s+([,.!?…:;)\]])", r"\1", text).strip()


def caption_segments(
    text: str,
    words: list[Word],
    duration: float,
    *,
    max_duration: float = 7.0,
    max_chars: int = 84,
) -> list[Segment]:
    """Split timestamped text into readable captions without losing word data."""
    if not words:
        return [Segment(text=text.strip(), start=0.0, end=max(0.0, duration))]

    groups: list[list[Word]] = []
    current: list[Word] = []
    for word in words:
        if current:
            gap = word.start - current[-1].end
            elapsed = word.end - current[0].start
            plain = _clean_caption_text(current)
            sentence_end = plain.endswith((".", "!", "?", "…"))
            if (
                gap >= 0.8
                or elapsed >= max_duration
                or len(plain) >= max_chars
                or (sentence_end and elapsed >= 2.0)
            ):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)

    segments = [
        Segment(
            text=_clean_caption_text(group),
            start=max(0.0, group[0].start),
            end=max(group[0].start, group[-1].end),
            words=group,
        )
        for group in groups
        if _clean_caption_text(group)
    ]
    return segments or [Segment(text=text.strip(), start=0.0, end=duration)]


def speaker_names(session: TranscriptionSession) -> dict[str, str]:
    return {speaker.id: speaker.name for speaker in session.speakers}


def _with_speaker(session: TranscriptionSession, segment: Segment, text: str) -> str:
    if segment.speaker_id is None:
        return text
    name = speaker_names(session).get(segment.speaker_id, segment.speaker_id)
    return f"{name}: {text}"


def format_srt_time(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{milliseconds:03}"


def session_to_srt(session: TranscriptionSession) -> str:
    blocks = []
    for index, segment in enumerate(session.segments, start=1):
        if not segment.text.strip():
            continue
        blocks.append(
            f"{index}\n{format_srt_time(segment.start)} --> "
            f"{format_srt_time(segment.end)}\n"
            f"{_with_speaker(session, segment, segment.text.strip())}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def session_to_txt(session: TranscriptionSession, timestamps: bool = False) -> str:
    if not timestamps and not session.speakers:
        return session.text.strip() + "\n"
    lines = []
    for segment in session.segments:
        text = _with_speaker(session, segment, segment.text.strip())
        if timestamps:
            text = (
                f"[{format_srt_time(segment.start)[:-4]} → "
                f"{format_srt_time(segment.end)[:-4]}] {text}"
            )
        lines.append(text)
    return "\n".join(lines) + ("\n" if lines else "")
