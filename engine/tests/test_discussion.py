import json

import pytest
from canvas_transcriber.discussion import (
    CANVAS_SCHEMA,
    build_discussion_canvas,
    build_rule_canvas,
    canvas_to_markdown,
)
from canvas_transcriber.models import (
    Segment,
    Speaker,
    TranscriptionSession,
    Word,
    session_from_dict,
)
from canvas_transcriber.ollama import enrich_with_ollama


def meeting_session():
    texts = [
        "Начнём с запуска приложения. Нужно подготовить сборку к пятнице.",
        "Договорились: выпускаем macOS-версию первой.",
        "Кто проверит микрофон?",
        "Проверю на своём Mac и пришлю результат.",
        "Перейдём к Android. Нужно выбрать ONNX Runtime.",
        "Когда сможем начать?",
        "Вернёмся к запуску приложения. Нужно закрыть вопрос с подписью.",
        "Я понимаю иначе требование к подписи, нужно уточнить формулировку.",
    ]
    segments = [
        Segment(text=text, start=index * 10.0, end=index * 10.0 + 8.0)
        for index, text in enumerate(texts)
    ]
    return TranscriptionSession(
        id="meeting-test",
        source={"kind": "test"},
        model="fake",
        text=" ".join(texts),
        duration=78.0,
        segments=segments,
    )


def test_rule_canvas_links_topics_items_transitions_and_agents():
    canvas = build_rule_canvas(meeting_session())
    canvas.validate()

    assert canvas.schema == CANVAS_SCHEMA
    assert canvas.transcript_id == "meeting-test"
    assert len(canvas.topics) >= 2
    assert any(item["kind"] == "decision" for item in canvas.items)
    questions = [item for item in canvas.items if item["kind"] == "question"]
    assert {item["status"] for item in questions} == {"answered", "open"}
    assert any(transition["kind"] == "shift" for transition in canvas.transitions)
    assert any(transition["kind"] == "return" for transition in canvas.transitions)
    assert {item["agent_id"] for item in canvas.interpretations} == {
        "facilitator", "continuity", "skeptic"
    }
    assert canvas.awareness_board["hypotheses"]
    assert canvas.awareness_board["hypotheses"][0]["confidence"] == "low"
    assert not any("_unit_indices" in topic for topic in canvas.topics)

    segment_ids = {segment["id"] for segment in canvas.segments}
    for item in canvas.items:
        assert item["evidence"]
        assert all(evidence["segment_id"] in segment_ids for evidence in item["evidence"])


def test_markdown_is_human_and_agent_readable():
    markdown = canvas_to_markdown(build_rule_canvas(meeting_session()))
    assert "# Полотно обсуждения" in markdown
    assert "## Темы и ветки" in markdown
    assert "## Независимые интерпретации агентов" in markdown
    assert "## Табло различий представлений" in markdown
    assert "segment-0001" in markdown
    assert "Возврат" in markdown


def test_transcript_round_trip_preserves_words_and_metadata():
    session = meeting_session()
    session.metadata["future_context_ms"] = 320
    session.segments[0].words = [Word("Начнём", 0.0, 0.4)]
    restored = session_from_dict(json.loads(json.dumps(session.to_dict(), ensure_ascii=False)))
    assert restored == session
    assert restored.segments[0].words[0].text == "Начнём"


def test_empty_transcript_is_rejected():
    session = TranscriptionSession(source={"kind": "test"}, model="fake")
    with pytest.raises(ValueError, match="no text"):
        build_rule_canvas(session)


def test_ollama_enrichment_discards_unknown_evidence(monkeypatch):
    payload = {
        "summary": "Проверенная сводка",
        "topics": [{"topic_id": "topic-001", "title": "Запуск", "status": "unresolved"}],
        "items": [
            {
                "kind": "decision",
                "text": "Сначала выпускаем macOS",
                "status": "confirmed",
                "topic_id": "topic-001",
                "segment_ids": ["segment-0002"],
                "confidence": 0.9,
            },
            {
                "kind": "question",
                "text": "Недопустимый элемент",
                "segment_ids": ["segment-does-not-exist"],
            },
        ],
        "interpretations": [{
            "agent_id": "facilitator",
            "lens": "decisions_and_next_steps",
            "summary": "Отдельная интерпретация",
            "observations": [{
                "statement": "Решение одно",
                "evidence_segment_ids": ["segment-0002"],
                "confidence": 0.8,
            }],
        }],
        "awareness_hypotheses": [{
            "statement": "Возможно различие в понимании подписи",
            "evidence_segment_ids": ["segment-0008"],
            "alternative_explanations": ["Неоднозначная формулировка"],
        }],
    }
    monkeypatch.setattr(
        "canvas_transcriber.ollama._request_analysis",
        lambda canvas, model: (payload, model or "qwen3:8b"),
    )
    canvas = build_rule_canvas(meeting_session())
    enrich_with_ollama(canvas)

    assert canvas.summary == "Проверенная сводка"
    assert canvas.analyzer["backend"] == "ollama"
    assert len(canvas.items) == 1
    assert canvas.items[0]["evidence"][0]["segment_id"] == "segment-0002"
    assert canvas.interpretations[0]["observations"][0]["statement"] == "Решение одно"
    assert canvas.awareness_board["hypotheses"][0]["confidence"] == "low"
    canvas.validate()


def test_auto_backend_has_working_offline_fallback(monkeypatch):
    from canvas_transcriber.ollama import OllamaError

    def unavailable(canvas, model):
        raise OllamaError("test offline")

    monkeypatch.setattr("canvas_transcriber.ollama._request_analysis", unavailable)
    canvas = build_discussion_canvas(meeting_session(), backend="auto")
    assert canvas.analyzer["backend"] == "rules"
    assert any("test offline" in warning for warning in canvas.warnings)


def test_canvas_preserves_speaker_names_in_segments_and_evidence():
    session = TranscriptionSession(
        id="speaker-test",
        source={"kind": "test"},
        model="fake",
        text="Договорились проверить запись.",
        duration=2.0,
        segments=[Segment(
            text="Договорились проверить запись.",
            start=0.0,
            end=2.0,
            speaker_id="speaker-00",
        )],
        speakers=[Speaker(id="speaker-00", name="Анна")],
    )

    canvas = build_rule_canvas(session)

    assert canvas.speakers == [{"id": "speaker-00", "name": "Анна"}]
    assert canvas.segments[0]["speaker_id"] == "speaker-00"
    assert canvas.segments[0]["speaker_name"] == "Анна"
    decision = next(item for item in canvas.items if item["kind"] == "decision")
    assert decision["evidence"][0]["speaker_name"] == "Анна"
    assert "говорящий: Анна" in canvas_to_markdown(canvas)
    assert not any("Говорящие не разделены" in warning for warning in canvas.warnings)
    assert not any("Без диаризации" in item for item in canvas.awareness_board["limitations"])
    canvas.validate()
