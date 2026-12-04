"""Render communication-canvas/discussion@1 JSON as a self-contained HTML file."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

SCHEMA = "communication-canvas/discussion@1"


def _object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError(f"{name} must be a JSON object")
    return value


def _array(canvas: dict[str, Any], name: str) -> list[Any]:
    value = canvas.get(name, [])
    if not isinstance(value, list):
        raise TypeError(f"{name} must be an array")
    return value


def validate_canvas(payload: Any) -> dict[str, Any]:
    canvas = _object(payload, "Canvas")
    if canvas.get("schema") != SCHEMA:
        raise ValueError(f"Expected schema {SCHEMA!r}, got {canvas.get('schema')!r}")
    if not str(canvas.get("transcript_id", "")).strip():
        raise ValueError("transcript_id must not be empty")

    segments = _array(canvas, "segments")
    topics = _array(canvas, "topics")
    items = _array(canvas, "items")
    transitions = _array(canvas, "transitions")
    segment_ids: set[str] = set()
    topic_ids: set[str] = set()

    for index, value in enumerate(segments):
        segment = _object(value, f"segments[{index}]")
        segment_id = str(segment.get("id", ""))
        if not segment_id or segment_id in segment_ids:
            raise ValueError(f"Invalid or duplicate segment id: {segment_id!r}")
        if not str(segment.get("text", "")).strip():
            raise ValueError(f"Segment {segment_id} has no text")
        segment_ids.add(segment_id)
    for index, value in enumerate(topics):
        topic = _object(value, f"topics[{index}]")
        topic_id = str(topic.get("id", ""))
        if not topic_id or topic_id in topic_ids:
            raise ValueError(f"Invalid or duplicate topic id: {topic_id!r}")
        topic_ids.add(topic_id)
        unknown = set(topic.get("segment_ids", [])) - segment_ids
        if unknown:
            raise ValueError(f"Topic {topic_id} references unknown segments: {sorted(unknown)}")
    for index, value in enumerate(items):
        item = _object(value, f"items[{index}]")
        evidence = item.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            raise ValueError(f"Item {item.get('id', index)!r} must contain evidence")
        for entry in evidence:
            reference = _object(entry, "evidence")
            if reference.get("segment_id") not in segment_ids:
                raise ValueError("Item evidence references an unknown segment")
        if item.get("topic_id") is not None and item.get("topic_id") not in topic_ids:
            raise ValueError("Item references an unknown topic")
    for index, value in enumerate(transitions):
        transition = _object(value, f"transitions[{index}]")
        if transition.get("segment_id") not in segment_ids:
            raise ValueError("Transition references an unknown segment")
        if transition.get("from_topic_id") not in topic_ids:
            raise ValueError("Transition references an unknown source topic")
        if transition.get("to_topic_id") not in topic_ids:
            raise ValueError("Transition references an unknown target topic")
    return canvas


def render(canvas: dict[str, Any], *, title: str | None = None) -> str:
    template_path = Path(__file__).resolve().parent.parent / "assets" / "canvas-template.html"
    template = template_path.read_text(encoding="utf-8")
    document_title = title or "Полотно обсуждения"
    serialized = json.dumps(canvas, ensure_ascii=False, separators=(",", ":"))
    # JSON is data, not executable code. Prevent an early closing tag in source text.
    serialized = serialized.replace("</", "<\\/")
    return template.replace("__CANVAS_TITLE__", html.escape(document_title)).replace(
        "__CANVAS_DATA__", serialized
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create an interactive, offline HTML discussion canvas"
    )
    parser.add_argument("input", type=Path, help="Path to discussion@1 JSON")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Output HTML path")
    parser.add_argument("--title", help="Browser window title")
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    canvas = validate_canvas(payload)
    result = render(canvas, title=args.title)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(result, encoding="utf-8")
    print(f"Saved interactive canvas: {args.output.resolve()}")


if __name__ == "__main__":
    main()
