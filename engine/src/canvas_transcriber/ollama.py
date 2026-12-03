"""Optional semantic enrichment through a strictly local Ollama endpoint."""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .discussion import DiscussionCanvas, evidence_for_ids


class OllamaError(RuntimeError):
    """Local model is unavailable or returned unusable structured output."""


def _configuration(model: str | None) -> tuple[str, str, float]:
    base_url = os.environ.get("CANVAS_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise OllamaError("CANVAS_OLLAMA_URL must point to localhost; remote analysis is disabled")
    selected_model = model or os.environ.get("CANVAS_OLLAMA_MODEL", "qwen3:8b")
    try:
        timeout = float(os.environ.get("CANVAS_OLLAMA_TIMEOUT", "180"))
    except ValueError as exc:
        raise OllamaError("CANVAS_OLLAMA_TIMEOUT must be numeric") from exc
    return base_url, selected_model, max(1.0, timeout)


def _extract_json(content: str) -> dict[str, Any]:
    stripped = content.strip()
    stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.IGNORECASE)
    start, end = stripped.find("{"), stripped.rfind("}")
    if start < 0 or end < start:
        raise OllamaError("Ollama response does not contain a JSON object")
    try:
        value = json.loads(stripped[start : end + 1])
    except json.JSONDecodeError as exc:
        raise OllamaError(f"Ollama returned malformed JSON: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise OllamaError("Ollama semantic response must be a JSON object")
    return value


def _request_analysis(canvas: DiscussionCanvas, model: str | None) -> tuple[dict[str, Any], str]:
    base_url, selected_model, timeout = _configuration(model)
    system_prompt = """Ты строишь доказательное полотно русскоязычного обсуждения.
Верни только JSON. Не добавляй фактов, которых нет в сегментах. Ссылайся только на существующие segment_id.
Не придумывай говорящих, мотивы, эмоции или скрытые мысли. Различия представлений — только осторожные
гипотезы с явными текстовыми доказательствами и альтернативными объяснениями. Сохрани переданные topic_id.
"""
    requested_schema = {
        "summary": "краткая сводка",
        "topics": [{
            "topic_id": "topic-001",
            "title": "короткое название",
            "summary": "сводка ветки",
            "status": "open|resolved|unresolved",
        }],
        "items": [{
            "kind": "decision|question|action",
            "text": "формулировка",
            "status": "confirmed|open|answered",
            "topic_id": "topic-001",
            "segment_ids": ["segment-0001"],
            "confidence": 0.0,
        }],
        "interpretations": [{
            "agent_id": "facilitator|continuity|skeptic",
            "lens": "область анализа",
            "summary": "отдельная интерпретация",
            "observations": [{
                "statement": "вывод",
                "evidence_segment_ids": ["segment-0001"],
                "confidence": 0.0,
            }],
        }],
        "awareness_hypotheses": [{
            "statement": "осторожная гипотеза о различии представлений",
            "evidence_segment_ids": ["segment-0001"],
            "alternative_explanations": ["другое объяснение"],
        }],
    }
    user_payload = {
        "segments": canvas.segments,
        "baseline_topics": [
            {"topic_id": topic["id"], "title": topic["title"], "segment_ids": topic["segment_ids"]}
            for topic in canvas.topics
        ],
        "required_output": requested_schema,
    }
    body = json.dumps({
        "model": selected_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
    }, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{base_url}/api/chat",
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise OllamaError(f"Ollama HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise OllamaError(f"Ollama connection failed: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise OllamaError("Ollama returned a non-JSON transport response") from exc
    content = payload.get("message", {}).get("content")
    if not isinstance(content, str):
        raise OllamaError("Ollama response has no message.content")
    return _extract_json(content), selected_model


def _confidence(value: Any, default: float = 0.5) -> float:
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return default


def _valid_segment_ids(canvas: DiscussionCanvas, value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    known = {segment["id"] for segment in canvas.segments}
    return list(dict.fromkeys(item for item in value if isinstance(item, str) and item in known))


def _merge_topics(canvas: DiscussionCanvas, raw_topics: Any) -> None:
    if not isinstance(raw_topics, list):
        return
    by_id = {topic["id"]: topic for topic in canvas.topics}
    for raw in raw_topics:
        if not isinstance(raw, dict) or raw.get("topic_id") not in by_id:
            continue
        topic = by_id[raw["topic_id"]]
        if isinstance(raw.get("title"), str) and raw["title"].strip():
            topic["title"] = raw["title"].strip()[:180]
        if isinstance(raw.get("summary"), str) and raw["summary"].strip():
            topic["summary"] = raw["summary"].strip()[:1500]
        if raw.get("status") in {"open", "resolved", "unresolved"}:
            topic["status"] = raw["status"]


def _merge_items(canvas: DiscussionCanvas, raw_items: Any) -> None:
    if not isinstance(raw_items, list):
        return
    topic_ids = {topic["id"] for topic in canvas.topics}
    items = []
    for raw in raw_items:
        if not isinstance(raw, dict) or raw.get("kind") not in {"decision", "question", "action"}:
            continue
        text = raw.get("text")
        segment_ids = _valid_segment_ids(canvas, raw.get("segment_ids"))
        if not isinstance(text, str) or not text.strip() or not segment_ids:
            continue
        kind = raw["kind"]
        default_status = "confirmed" if kind == "decision" else "open"
        status = raw.get("status") if raw.get("status") in {"confirmed", "open", "answered"} else default_status
        topic_id = raw.get("topic_id") if raw.get("topic_id") in topic_ids else None
        if topic_id is None:
            topic_id = next(
                (topic["id"] for topic in canvas.topics if segment_ids[0] in topic["segment_ids"]),
                None,
            )
        items.append({
            "id": f"{kind}-{len(items) + 1:04}",
            "kind": kind,
            "text": text.strip()[:2000],
            "status": status,
            "topic_id": topic_id,
            "confidence": _confidence(raw.get("confidence")),
            "evidence": evidence_for_ids(canvas, segment_ids),
        })
    canvas.items = items


def _merge_interpretations(canvas: DiscussionCanvas, raw_interpretations: Any) -> None:
    if not isinstance(raw_interpretations, list):
        return
    baseline = {item["agent_id"]: item for item in canvas.interpretations}
    for raw in raw_interpretations:
        if not isinstance(raw, dict):
            continue
        agent_id = raw.get("agent_id")
        if agent_id not in baseline or not isinstance(raw.get("observations"), list):
            continue
        observations = []
        for observation in raw["observations"]:
            if not isinstance(observation, dict) or not isinstance(observation.get("statement"), str):
                continue
            segment_ids = _valid_segment_ids(canvas, observation.get("evidence_segment_ids"))
            if not observation["statement"].strip() or not segment_ids:
                continue
            observations.append({
                "statement": observation["statement"].strip()[:1500],
                "evidence_segment_ids": segment_ids,
                "confidence": _confidence(observation.get("confidence")),
            })
        if not observations:
            continue
        baseline[agent_id]["observations"] = observations
        if isinstance(raw.get("summary"), str) and raw["summary"].strip():
            baseline[agent_id]["summary"] = raw["summary"].strip()[:1500]
        if isinstance(raw.get("lens"), str) and raw["lens"].strip():
            baseline[agent_id]["lens"] = raw["lens"].strip()[:120]


def _merge_awareness(canvas: DiscussionCanvas, raw_hypotheses: Any) -> None:
    if not isinstance(raw_hypotheses, list):
        return
    hypotheses = []
    for raw in raw_hypotheses:
        if not isinstance(raw, dict) or not isinstance(raw.get("statement"), str):
            continue
        segment_ids = _valid_segment_ids(canvas, raw.get("evidence_segment_ids"))
        if not raw["statement"].strip() or not segment_ids:
            continue
        alternatives = [
            value.strip()[:500]
            for value in raw.get("alternative_explanations", [])
            if isinstance(value, str) and value.strip()
        ] if isinstance(raw.get("alternative_explanations"), list) else []
        hypotheses.append({
            "id": f"representation-gap-{len(hypotheses) + 1:03}",
            "kind": "possible_interpretation_difference",
            "statement": raw["statement"].strip()[:1500],
            "evidence_segment_ids": segment_ids,
            "confidence": "low",
            "alternative_explanations": alternatives or ["Возможна неоднозначность формулировки, а не различие позиций."],
        })
    canvas.awareness_board["hypotheses"] = hypotheses


def enrich_with_ollama(canvas: DiscussionCanvas, model: str | None = None) -> None:
    """Replace only validated fields; all generated claims must cite known segments."""
    payload, selected_model = _request_analysis(canvas, model)
    if isinstance(payload.get("summary"), str) and payload["summary"].strip():
        canvas.summary = payload["summary"].strip()[:3000]
    _merge_topics(canvas, payload.get("topics"))
    _merge_items(canvas, payload.get("items"))
    _merge_interpretations(canvas, payload.get("interpretations"))
    _merge_awareness(canvas, payload.get("awareness_hypotheses"))
    canvas.analyzer.update({"backend": "ollama", "model": selected_model})
    canvas.warnings.append("Формулировки локальной LLM проверены на допустимые ссылки, но требуют сверки с расшифровкой.")
    canvas.validate()
