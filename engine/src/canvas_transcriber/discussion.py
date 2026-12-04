"""Evidence-linked discussion canvas built on top of an immutable transcript."""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .models import TranscriptionSession, utc_now

CANVAS_SCHEMA = "communication-canvas/discussion@1"

_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9_]+", re.UNICODE)
_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")
_SHIFT_RE = re.compile(
    r"\b(перейд[её]м|следующая тема|другая тема|сменим тему|теперь о|"
    r"отдельный вопрос|другой вопрос)\b",
    re.IGNORECASE,
)
_RETURN_RE = re.compile(
    r"\b(верн[её]мся|возвращаясь|к предыдущему|к вопросу о|к теме о)\b",
    re.IGNORECASE,
)
_DECISION_RE = re.compile(
    r"\b(договорились|решили|приняли решение|фиксируем|выбираем|"
    r"подтверждаем|итоговый вариант|в итоге решили)\b",
    re.IGNORECASE,
)
_ACTION_RE = re.compile(
    r"\b(нужно|надо|задача|подготовить|сделать|проверить|отправить|"
    r"назначить|реализовать|исправить|уточнить)\b",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"(\?|\b(вопрос|как|что|когда|почему|зачем|кто|нужно ли|можем ли|стоит ли)\b)",
    re.IGNORECASE,
)
_ANSWER_RE = re.compile(
    r"\b(ответ|договорились|решили|да|нет|потому что|проверю|сделаю|"
    r"будем|можно|нужно|подтверждаю)\b",
    re.IGNORECASE,
)
_GAP_RE = re.compile(
    r"\b(не согласен|не согласна|понимаю иначе|понимаю по-другому|"
    r"имел в виду|имела в виду|ты о ч[её]м|это не то|неправильно понял|"
    r"неправильно поняла|мы говорим о разном)\b",
    re.IGNORECASE,
)

_STOP_WORDS = {
    "а", "без", "более", "бы", "был", "была", "были", "быть", "в", "вам",
    "вас", "весь", "во", "вот", "все", "всего", "всё", "вы", "где", "для",
    "до", "его", "ее", "если", "есть", "ещё", "же", "за", "здесь", "и", "из",
    "или", "им", "их", "к", "как", "когда", "кто", "ли", "мне", "мной", "мы",
    "на", "надо", "наш", "наша", "не", "него", "нее", "нет", "ни", "них", "но",
    "ну", "о", "об", "он", "она", "они", "оно", "от", "очень", "по", "под",
    "после", "при", "про", "раз", "с", "сам", "свой", "себя", "со", "так",
    "также", "там", "те", "тем", "то", "того", "тоже", "только", "том", "ты",
    "у", "уже", "что", "чтобы", "эта", "эти", "это", "этого", "этот", "я",
    "the", "a", "an", "and", "are", "for", "in", "is", "it", "of", "on",
    "or", "that", "this", "to", "we", "you",
}


@dataclass(slots=True)
class DiscussionCanvas:
    transcript_id: str
    summary: str
    analyzer: dict[str, Any]
    segments: list[dict[str, Any]]
    speakers: list[dict[str, str]] = field(default_factory=list)
    topics: list[dict[str, Any]] = field(default_factory=list)
    items: list[dict[str, Any]] = field(default_factory=list)
    transitions: list[dict[str, Any]] = field(default_factory=list)
    interpretations: list[dict[str, Any]] = field(default_factory=list)
    awareness_board: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    schema: str = CANVAS_SCHEMA
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def validate(self) -> None:
        segment_ids = {segment["id"] for segment in self.segments}
        topic_ids = {topic["id"] for topic in self.topics}
        if self.transcript_id == "":
            raise ValueError("Canvas transcript_id must not be empty")
        for topic in self.topics:
            unknown = set(topic.get("segment_ids", [])) - segment_ids
            if unknown:
                raise ValueError(f"Unknown segment references: {sorted(unknown)}")
        for item in self.items:
            for evidence in item.get("evidence", []):
                if evidence.get("segment_id") not in segment_ids:
                    raise ValueError("Item evidence references an unknown segment")
            if item.get("topic_id") is not None and item["topic_id"] not in topic_ids:
                raise ValueError("Item references an unknown topic")
        for transition in self.transitions:
            if transition.get("segment_id") not in segment_ids:
                raise ValueError("Transition references an unknown segment")
            if transition.get("from_topic_id") not in topic_ids:
                raise ValueError("Transition references an unknown source topic")
            if transition.get("to_topic_id") not in topic_ids:
                raise ValueError("Transition references an unknown target topic")


@dataclass(slots=True)
class _Unit:
    segment_id: str
    text: str
    start: float
    end: float
    tokens: set[str]


def _tokens(text: str) -> set[str]:
    return {
        match.group(0).lower()
        for match in _WORD_RE.finditer(text)
        if len(match.group(0)) > 2 and match.group(0).lower() not in _STOP_WORDS
    }


def _shorten(text: str, limit: int = 280) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def _segment_records(session: TranscriptionSession) -> list[dict[str, Any]]:
    names = {speaker.id: speaker.name for speaker in session.speakers}
    if session.segments:
        return [
            {
                "id": f"segment-{index:04}",
                "index": index - 1,
                "start": max(0.0, segment.start),
                "end": max(segment.start, segment.end),
                "text": segment.text.strip(),
                "speaker_id": segment.speaker_id,
                "speaker_name": (
                    names.get(segment.speaker_id, segment.speaker_id)
                    if segment.speaker_id is not None
                    else None
                ),
            }
            for index, segment in enumerate(session.segments, start=1)
            if segment.text.strip()
        ]
    if session.text.strip():
        return [{
            "id": "segment-0001",
            "index": 0,
            "start": 0.0,
            "end": max(0.0, session.duration),
            "text": session.text.strip(),
            "speaker_id": None,
            "speaker_name": None,
        }]
    return []


def _analysis_units(segments: list[dict[str, Any]]) -> list[_Unit]:
    units: list[_Unit] = []
    for segment in segments:
        sentences = [
            part.strip()
            for part in _SENTENCE_RE.split(segment["text"])
            if part.strip()
        ] or [segment["text"]]
        total_chars = sum(max(1, len(part)) for part in sentences)
        cursor = float(segment["start"])
        duration = max(0.0, float(segment["end"]) - cursor)
        for index, sentence in enumerate(sentences):
            fraction = max(1, len(sentence)) / total_chars
            end = float(segment["end"]) if index == len(sentences) - 1 else cursor + duration * fraction
            units.append(
                _Unit(
                    segment_id=segment["id"],
                    text=sentence,
                    start=cursor,
                    end=max(cursor, end),
                    tokens=_tokens(sentence),
                )
            )
            cursor = end
    return units


def _new_topic(index: int, unit: _Unit, unit_index: int, parent_id: str | None) -> dict[str, Any]:
    return {
        "id": f"topic-{index:03}",
        "title": f"Фрагмент {index}",
        "summary": "",
        "status": "open",
        "parent_id": parent_id,
        "start": unit.start,
        "end": unit.end,
        "segment_ids": [],
        "keywords": [],
        "_unit_indices": [unit_index],
    }


def _best_return_topic(
    topics: list[dict[str, Any]],
    current_id: str,
    units: list[_Unit],
    unit: _Unit,
) -> dict[str, Any] | None:
    candidates = [topic for topic in topics if topic["id"] != current_id]
    if not candidates:
        return None
    if unit.tokens:
        scored = []
        for topic in candidates:
            topic_tokens = set().union(*(units[index].tokens for index in topic["_unit_indices"]))
            scored.append((len(unit.tokens & topic_tokens), topic))
        best_score, best_topic = max(scored, key=lambda pair: pair[0])
        if best_score > 0:
            return best_topic
    return candidates[-1]


def _finish_topics(topics: list[dict[str, Any]], units: list[_Unit]) -> None:
    for topic in topics:
        topic_units = [units[index] for index in topic["_unit_indices"]]
        frequencies = Counter(token for unit in topic_units for token in unit.tokens)
        keywords = [token for token, _ in frequencies.most_common(4)]
        topic["keywords"] = keywords
        topic["title"] = " · ".join(keywords[:3]) if keywords else _shorten(topic_units[0].text, 64)
        topic["summary"] = _shorten(" ".join(unit.text for unit in topic_units[:2]))
        topic["start"] = min(unit.start for unit in topic_units)
        topic["end"] = max(unit.end for unit in topic_units)
        topic["segment_ids"] = list(dict.fromkeys(unit.segment_id for unit in topic_units))
        topic.pop("_unit_indices")


def _evidence(segment: dict[str, Any]) -> dict[str, Any]:
    return {
        "segment_id": segment["id"],
        "start": segment["start"],
        "end": segment["end"],
        "text": segment["text"],
        "speaker_id": segment.get("speaker_id"),
        "speaker_name": segment.get("speaker_name"),
    }


def evidence_for_ids(canvas: DiscussionCanvas, segment_ids: list[str]) -> list[dict[str, Any]]:
    """Build validated evidence for the optional local semantic backend."""
    by_id = {segment["id"]: segment for segment in canvas.segments}
    return [_evidence(by_id[segment_id]) for segment_id in dict.fromkeys(segment_ids) if segment_id in by_id]


def _is_question(text: str) -> bool:
    if "?" in text:
        return True
    if re.match(
        r"^\s*(вопрос|как|что|когда|почему|зачем|кто|какой|какая|какие)\b",
        text,
        re.IGNORECASE,
    ):
        return True
    return bool(re.search(r"\b(нужно ли|можем ли|стоит ли)\b", text, re.IGNORECASE))


def _build_items(
    units: list[_Unit],
    unit_topic_ids: list[str],
    segment_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for index, unit in enumerate(units):
        kinds = []
        if _DECISION_RE.search(unit.text):
            kinds.append(("decision", "confirmed", 0.78))
        if _ACTION_RE.search(unit.text):
            kinds.append(("action", "open", 0.58))
        if _is_question(unit.text):
            kinds.append(("question", "open", 0.86 if "?" in unit.text else 0.64))
        for kind, status, confidence in kinds:
            items.append({
                "id": f"{kind}-{len(items) + 1:04}",
                "kind": kind,
                "text": unit.text,
                "status": status,
                "topic_id": unit_topic_ids[index],
                "confidence": confidence,
                "evidence": [_evidence(segment_by_id[unit.segment_id])],
                "_unit_index": index,
            })

    for item in items:
        if item["kind"] != "question":
            continue
        question_index = item["_unit_index"]
        for index in range(question_index + 1, min(len(units), question_index + 5)):
            if unit_topic_ids[index] != item["topic_id"]:
                break
            candidate = units[index]
            if _is_question(candidate.text):
                continue
            if _ANSWER_RE.search(candidate.text):
                item["status"] = "answered"
                item["resolution_segment_id"] = candidate.segment_id
                break
    for item in items:
        item.pop("_unit_index")
    return items


def _build_interpretations(
    topics: list[dict[str, Any]],
    items: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    decisions = [item for item in items if item["kind"] == "decision"]
    open_questions = [item for item in items if item["kind"] == "question" and item["status"] == "open"]
    open_actions = [item for item in items if item["kind"] == "action" and item["status"] == "open"]
    unresolved = [topic for topic in topics if topic["status"] == "unresolved"]

    facilitator_observations = []
    if decisions:
        facilitator_observations.append({
            "statement": f"В тексте зафиксировано решений: {len(decisions)}.",
            "evidence_segment_ids": list(dict.fromkeys(
                evidence["segment_id"] for item in decisions for evidence in item["evidence"]
            )),
            "confidence": 0.8,
        })
    if open_actions:
        facilitator_observations.append({
            "statement": f"Остаются открытые действия: {len(open_actions)}; ответственные и сроки не выдумываются.",
            "evidence_segment_ids": list(dict.fromkeys(
                evidence["segment_id"] for item in open_actions for evidence in item["evidence"]
            )),
            "confidence": 0.72,
        })

    continuity_observations = []
    if unresolved or open_questions:
        continuity_observations.append({
            "statement": (
                f"Незавершённых тем: {len(unresolved)}; открытых вопросов: {len(open_questions)}. "
                "Это повод проверить исходные реплики, а не доказательство отсутствия устной договорённости."
            ),
            "evidence_segment_ids": list(dict.fromkeys(
                segment_id
                for topic in unresolved
                for segment_id in topic["segment_ids"]
            )),
            "confidence": 0.66,
        })
    returns = [transition for transition in transitions if transition["kind"] == "return"]
    if returns:
        continuity_observations.append({
            "statement": f"Обнаружены явные возвраты к ранее затронутым веткам: {len(returns)}.",
            "evidence_segment_ids": [transition["segment_id"] for transition in returns],
            "confidence": 0.82,
        })

    skeptic_observations = [{
        "statement": (
            "Наличие решения или ответа определено по языковым маркерам; "
            "перед использованием как протокола формулировки нужно сверить с исходными сегментами."
        ),
        "evidence_segment_ids": list(dict.fromkeys(
            evidence["segment_id"] for item in items for evidence in item["evidence"]
        )),
        "confidence": 0.9,
    }]
    return [
        {
            "agent_id": "facilitator",
            "lens": "decisions_and_next_steps",
            "summary": "Отделяет зафиксированные решения от открытых вопросов и действий.",
            "observations": facilitator_observations,
        },
        {
            "agent_id": "continuity",
            "lens": "threads_and_transitions",
            "summary": "Следит за ветками, перескоками, возвратами и незавершёнными темами.",
            "observations": continuity_observations,
        },
        {
            "agent_id": "skeptic",
            "lens": "evidence_and_uncertainty",
            "summary": "Проверяет доказательность выводов и не выдаёт интерпретацию за факт.",
            "observations": skeptic_observations,
        },
    ]


def _build_awareness_board(units: list[_Unit], *, has_speakers: bool) -> dict[str, Any]:
    hypotheses = []
    for index, unit in enumerate(units, start=1):
        if not _GAP_RE.search(unit.text):
            continue
        hypotheses.append({
            "id": f"representation-gap-{index:03}",
            "kind": "possible_interpretation_difference",
            "statement": (
                "В этой реплике есть явный маркер возможного расхождения интерпретаций. "
                "Содержание различий нужно уточнить у участников."
            ),
            "evidence_segment_ids": [unit.segment_id],
            "confidence": "low",
            "alternative_explanations": [
                "Это может быть просьба уточнить формулировку, а не устойчивое различие позиций.",
                "Расхождение может относиться к отдельному термину, а не к теме целиком.",
            ],
        })
    return {
        "scope": "discussion_not_individual_minds",
        "limitations": [
            *([] if has_speakers else [
                "Без диаризации реплики нельзя достоверно связать с конкретными участниками."
            ]),
            *([
                "Автоматические метки спикеров — оценка модели; спорные реплики нужно сверять со звуком."
            ] if has_speakers else []),
            "Гипотезы строятся только по явным текстовым маркерам и не описывают скрытые мысли или эмоции.",
        ],
        "hypotheses": hypotheses,
    }


def build_rule_canvas(session: TranscriptionSession) -> DiscussionCanvas:
    segments = _segment_records(session)
    if not segments:
        raise ValueError("Transcript has no text to analyze")
    units = _analysis_units(segments)
    segment_by_id = {segment["id"]: segment for segment in segments}

    topics: list[dict[str, Any]] = []
    transitions: list[dict[str, Any]] = []
    unit_topic_ids: list[str] = []
    current: dict[str, Any] | None = None

    for index, unit in enumerate(units):
        target: dict[str, Any] | None = None
        transition_kind: str | None = None
        confidence = 0.9
        if current is None:
            target = _new_topic(1, unit, index, None)
            topics.append(target)
        elif _RETURN_RE.search(unit.text):
            target = _best_return_topic(topics, current["id"], units, unit)
            if target is not None:
                target["_unit_indices"].append(index)
                transition_kind = "return"
            else:
                target = current
        else:
            recent_units = [units[item] for item in current["_unit_indices"][-2:]]
            recent_tokens = set().union(*(item.tokens for item in recent_units))
            automatic_shift = (
                len(current["_unit_indices"]) >= 3
                and len(unit.tokens) >= 2
                and not (unit.tokens & recent_tokens)
            )
            if _SHIFT_RE.search(unit.text) or automatic_shift:
                if not _SHIFT_RE.search(unit.text):
                    confidence = 0.35
                target = _new_topic(len(topics) + 1, unit, index, current["id"])
                topics.append(target)
                transition_kind = "shift"
            else:
                current["_unit_indices"].append(index)
                target = current

        if transition_kind and current is not None and target["id"] != current["id"]:
            transitions.append({
                "id": f"transition-{len(transitions) + 1:03}",
                "kind": transition_kind,
                "from_topic_id": current["id"],
                "to_topic_id": target["id"],
                "segment_id": unit.segment_id,
                "confidence": confidence,
            })
        current = target
        unit_topic_ids.append(current["id"])

    _finish_topics(topics, units)
    items = _build_items(units, unit_topic_ids, segment_by_id)
    for topic in topics:
        topic_items = [item for item in items if item["topic_id"] == topic["id"]]
        has_open = any(
            item["status"] == "open" and item["kind"] in {"question", "action"}
            for item in topic_items
        )
        has_decision = any(item["kind"] == "decision" for item in topic_items)
        topic["status"] = "unresolved" if has_open else "resolved" if has_decision else "open"

    open_questions = sum(item["kind"] == "question" and item["status"] == "open" for item in items)
    open_actions = sum(item["kind"] == "action" and item["status"] == "open" for item in items)
    decisions = sum(item["kind"] == "decision" for item in items)
    topic_titles = ", ".join(topic["title"] for topic in topics[:4])
    summary = (
        f"Выделено тем: {len(topics)} ({topic_titles}). Решений: {decisions}; "
        f"открытых вопросов: {open_questions}; открытых действий: {open_actions}."
    )
    canvas = DiscussionCanvas(
        transcript_id=session.id,
        summary=summary,
        analyzer={"backend": "rules", "model": None, "version": "0.3.0"},
        segments=segments,
        speakers=[{"id": speaker.id, "name": speaker.name} for speaker in session.speakers],
        topics=topics,
        items=items,
        transitions=transitions,
        interpretations=_build_interpretations(topics, items, transitions),
        awareness_board=_build_awareness_board(units, has_speakers=bool(session.speakers)),
        warnings=[
            "Базовый разбор использует языковые маркеры и лексическую близость; смысловые границы тем требуют проверки.",
            *([] if session.speakers else [
                "Говорящие не разделены: полотно описывает обсуждение целиком, а не позиции отдельных участников."
            ]),
        ],
    )
    canvas.validate()
    return canvas


def build_discussion_canvas(
    session: TranscriptionSession,
    *,
    backend: str = "auto",
    model: str | None = None,
) -> DiscussionCanvas:
    """Build locally; auto uses Ollama when available and keeps a rules fallback."""
    if backend not in {"rules", "auto", "ollama"}:
        raise ValueError("Semantic backend must be rules, auto, or ollama")
    canvas = build_rule_canvas(session)
    canvas.analyzer["requested_backend"] = backend
    if backend == "rules":
        return canvas

    from .ollama import OllamaError, enrich_with_ollama

    try:
        enrich_with_ollama(canvas, model=model)
        canvas.analyzer.update({"backend": "ollama", "model": model or canvas.analyzer.get("model")})
        canvas.warnings = [
            warning for warning in canvas.warnings
            if not warning.startswith("Базовый разбор использует")
        ]
    except OllamaError as exc:
        if backend == "ollama":
            raise
        canvas.warnings.append(f"Локальная LLM недоступна, использован базовый разбор: {exc}")
    canvas.validate()
    return canvas


def _clock(seconds: float) -> str:
    value = max(0, int(seconds))
    return f"{value // 60:02}:{value % 60:02}"


def _topic_refs(topic: dict[str, Any]) -> str:
    return f"{_clock(topic['start'])}–{_clock(topic['end'])}; {', '.join(topic['segment_ids'])}"


def canvas_to_markdown(canvas: DiscussionCanvas) -> str:
    """Human-readable report that also serves as a compact agent exchange format."""
    status_labels = {
        "open": "открыто",
        "answered": "отвечено",
        "confirmed": "подтверждено",
        "resolved": "завершено",
        "unresolved": "незавершено",
    }
    kind_labels = {"decision": "Решение", "question": "Вопрос", "action": "Действие"}
    lines = [
        "# Полотно обсуждения",
        "",
        f"- Схема: `{canvas.schema}`",
        f"- Расшифровка: `{canvas.transcript_id}`",
        f"- Полотно: `{canvas.id}`",
        f"- Анализ: `{canvas.analyzer.get('backend')}` / `{canvas.analyzer.get('model') or 'без LLM'}`",
        "",
        "## Краткая сводка",
        "",
        canvas.summary,
        "",
        "## Темы и ветки",
        "",
    ]
    for topic in canvas.topics:
        lines.extend([
            f"### {topic['title']}",
            "",
            f"- ID: `{topic['id']}`",
            f"- Статус: {status_labels.get(topic['status'], topic['status'])}",
            f"- Доказательства: {_topic_refs(topic)}",
            f"- Ключевые слова: {', '.join(topic.get('keywords', [])) or '—'}",
            "",
            topic["summary"],
            "",
        ])

    lines.extend(["## Решения, вопросы и действия", ""])
    if not canvas.items:
        lines.extend(["Явных элементов по языковым маркерам не найдено.", ""])
    for item in canvas.items:
        evidence = item["evidence"][0]
        resolution = f"; ответ: `{item['resolution_segment_id']}`" if item.get("resolution_segment_id") else ""
        speaker = f"; говорящий: {evidence['speaker_name']}" if evidence.get("speaker_name") else ""
        lines.append(
            f"- **{kind_labels.get(item['kind'], item['kind'])} · "
            f"{status_labels.get(item['status'], item['status'])}** "
            f"(`{item['id']}`, `{item['topic_id']}`, `{evidence['segment_id']}` "
            f"{_clock(evidence['start'])}–{_clock(evidence['end'])}{resolution}{speaker}): {item['text']}"
        )
    lines.append("")

    lines.extend(["## Переходы и возвраты", ""])
    if not canvas.transitions:
        lines.extend(["Явных переходов не обнаружено.", ""])
    for transition in canvas.transitions:
        label = "Возврат" if transition["kind"] == "return" else "Переход"
        lines.append(
            f"- **{label}** `{transition['from_topic_id']}` → `{transition['to_topic_id']}`; "
            f"доказательство `{transition['segment_id']}`; уверенность {transition['confidence']:.2f}."
        )
    lines.append("")

    lines.extend(["## Независимые интерпретации агентов", ""])
    for interpretation in canvas.interpretations:
        lines.extend([
            f"### {interpretation['agent_id']} · {interpretation['lens']}",
            "",
            interpretation["summary"],
            "",
        ])
        for observation in interpretation.get("observations", []):
            refs = ", ".join(f"`{value}`" for value in observation.get("evidence_segment_ids", [])) or "—"
            lines.append(f"- {observation['statement']} Доказательства: {refs}; уверенность {observation['confidence']:.2f}.")
        lines.append("")

    lines.extend(["## Табло различий представлений", ""])
    board = canvas.awareness_board
    for limitation in board.get("limitations", []):
        lines.append(f"- Ограничение: {limitation}")
    lines.append("")
    hypotheses = board.get("hypotheses", [])
    if not hypotheses:
        lines.extend(["Явных маркеров различий представлений не найдено.", ""])
    for hypothesis in hypotheses:
        refs = ", ".join(f"`{value}`" for value in hypothesis.get("evidence_segment_ids", []))
        lines.extend([
            f"- **Гипотеза `{hypothesis['id']}`** (низкая уверенность): {hypothesis['statement']} Доказательства: {refs}.",
        ])
        for alternative in hypothesis.get("alternative_explanations", []):
            lines.append(f"  - Альтернатива: {alternative}")
        lines.append("")

    lines.extend(["## Ограничения анализа", ""])
    lines.extend(f"- {warning}" for warning in canvas.warnings)
    return "\n".join(lines).rstrip() + "\n"
