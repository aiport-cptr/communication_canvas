import json

from canvas_transcriber.models import (
    TranscriptionSession,
    Word,
    caption_segments,
    format_srt_time,
    session_to_srt,
    session_to_txt,
)


def test_caption_segments_split_on_silence_and_keep_words():
    words = [
        Word("Первый", 0.0, 0.4),
        Word("вопрос", 0.4, 0.8),
        Word("Вторая", 2.0, 2.4),
        Word("тема", 2.4, 2.8),
    ]
    segments = caption_segments("Первый вопрос Вторая тема", words, 3.0)
    assert len(segments) == 2
    assert segments[0].text == "Первый вопрос"
    assert segments[1].start == 2.0
    assert segments[1].words == words[2:]


def test_exports_are_readable_and_json_is_agent_readable():
    session = TranscriptionSession(
        source={"kind": "microphone"},
        model="v4_rnnt",
        text="Привет мир",
        duration=1.2,
        segments=caption_segments(
            "Привет мир", [Word("Привет", 0, 0.5), Word("мир", 0.6, 1.2)], 1.2
        ),
    )
    assert session_to_txt(session) == "Привет мир\n"
    assert "00:00:00,000 --> 00:00:01,200" in session_to_srt(session)
    restored = json.loads(json.dumps(session.to_dict(), ensure_ascii=False))
    assert restored["schema"] == "communication-canvas/transcript@1"
    assert restored["segments"][0]["words"][0]["text"] == "Привет"


def test_srt_time_rounding_and_clamping():
    assert format_srt_time(-1) == "00:00:00,000"
    assert format_srt_time(3661.025) == "01:01:01,025"
