from canvas_transcriber.diarization import DiarizationTurn, apply_diarization
from canvas_transcriber.models import (
    Segment,
    TranscriptionSession,
    Word,
    session_from_dict,
    session_to_srt,
    session_to_txt,
)


def test_diarization_splits_words_and_survives_round_trip():
    words = [
        Word("Добрый", 0.0, 0.4),
        Word("день", 0.45, 0.8),
        Word("Привет", 2.0, 2.4),
        Word("коллеги", 2.45, 2.9),
    ]
    session = TranscriptionSession(
        source={"kind": "file"},
        model="fake",
        text="Добрый день Привет коллеги",
        duration=3.0,
        segments=[Segment(
            text="Добрый день Привет коллеги",
            start=0.0,
            end=3.0,
            words=words,
        )],
    )

    apply_diarization(session, [
        DiarizationTurn(start=0.0, end=1.0, speaker_id="speaker-00"),
        DiarizationTurn(start=1.8, end=3.0, speaker_id="speaker-01"),
    ])

    assert [speaker.name for speaker in session.speakers] == ["Спикер 1", "Спикер 2"]
    assert [segment.speaker_id for segment in session.segments] == ["speaker-00", "speaker-01"]
    assert session.segments[0].text == "Добрый день"
    assert session.segments[1].text == "Привет коллеги"
    assert session_to_txt(session) == "Спикер 1: Добрый день\nСпикер 2: Привет коллеги\n"
    assert "Спикер 2: Привет коллеги" in session_to_srt(session)

    restored = session_from_dict(session.to_dict())
    assert restored == session
    assert restored.segments[1].words[0].speaker_id == "speaker-01"


def test_wordless_segment_gets_dominant_midpoint_speaker():
    session = TranscriptionSession(
        source={"kind": "file"},
        model="fake",
        text="Короткая реплика",
        duration=2.0,
        segments=[Segment(text="Короткая реплика", start=1.0, end=2.0)],
    )
    apply_diarization(session, [
        DiarizationTurn(start=0.0, end=1.2, speaker_id="speaker-00"),
        DiarizationTurn(start=1.2, end=3.0, speaker_id="speaker-01"),
    ])
    assert session.segments[0].speaker_id == "speaker-01"


def test_empty_diarization_preserves_original_segments():
    session = TranscriptionSession(
        source={"kind": "file"},
        model="fake",
        text="Текст сохранён",
        duration=1.0,
        segments=[Segment(text="Текст сохранён", start=0.0, end=1.0)],
    )
    apply_diarization(session, [])
    assert session.segments[0].text == "Текст сохранён"
    assert not session.speakers
    assert session.warnings
