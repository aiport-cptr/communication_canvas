from canvas_transcriber.diarization import DiarizationTurn, apply_diarization
from canvas_transcriber.models import (
    Segment,
    TranscriptionSession,
    Word,
    session_from_dict,
    session_to_srt,
    session_to_txt,
)


def meeting() -> TranscriptionSession:
    words = [
        Word("Привет", 0.0, 0.8),
        Word("Анна", 1.0, 1.8),
        Word("Привет", 2.2, 2.8),
        Word("Борис", 3.0, 3.8),
    ]
    return TranscriptionSession(
        source={"kind": "file", "name": "meeting.wav"},
        model="fake",
        text="Привет, Анна. Привет, Борис.",
        duration=4.0,
        segments=[Segment(text="Привет, Анна. Привет, Борис.", start=0.0, end=3.8, words=words)],
    )


def test_diarization_splits_words_by_speaker_and_round_trips():
    session = apply_diarization(
        meeting(),
        [
            DiarizationTurn(0.0, 2.0, "speaker-00"),
            DiarizationTurn(2.0, 4.0, "speaker-01"),
        ],
    )

    assert [speaker.name for speaker in session.speakers] == ["Спикер 1", "Спикер 2"]
    assert [segment.speaker_id for segment in session.segments] == ["speaker-00", "speaker-01"]
    assert [segment.text for segment in session.segments] == ["Привет Анна", "Привет Борис"]
    assert session.metadata["diarization"]["speaker_count"] == 2

    restored = session_from_dict(session.to_dict())
    assert restored.speakers == session.speakers
    assert restored.segments[1].words[0].speaker_id == "speaker-01"
    assert "Спикер 1: Привет Анна" in session_to_txt(restored)
    assert "Спикер 2: Привет Борис" in session_to_srt(restored)


def test_segments_without_words_receive_dominant_speaker():
    session = meeting()
    session.segments[0].words = []
    apply_diarization(
        session,
        [
            DiarizationTurn(0.0, 3.0, "speaker-00"),
            DiarizationTurn(3.0, 4.0, "speaker-01"),
        ],
    )
    assert session.segments[0].speaker_id == "speaker-00"


def test_no_detected_turns_preserves_transcript_and_warns():
    session = apply_diarization(meeting(), [])
    assert session.text == "Привет, Анна. Привет, Борис."
    assert len(session.segments) == 1
    assert session.warnings
