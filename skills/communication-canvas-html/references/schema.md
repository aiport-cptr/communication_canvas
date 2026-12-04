# Discussion canvas input reference

Required identity:

- `schema`: exactly `communication-canvas/discussion@1`.
- `id`: canvas identifier.
- `transcript_id`: identifier of the immutable source transcript.
- `summary`: analysis summary.

Core arrays:

- `segments[]`: `id`, `index`, `start`, `end`, `text`; optional `speaker_id` and `speaker_name`. IDs such as `segment-0001` must remain stable.
- `speakers[]`: `id`, `name`. Names may be human-assigned after diarization.
- `topics[]`: `id`, `title`, `summary`, `status`, `parent_id`, `start`, `end`, `segment_ids`, `keywords`. Typical statuses are `open`, `resolved`, and `unresolved`.
- `items[]`: `id`, `kind`, `text`, `status`, `topic_id`, `confidence`, `evidence[]`. Kinds are `decision`, `question`, and `action`. Each evidence entry contains `segment_id`, `start`, `end`, `text`, and optionally speaker fields.
- `transitions[]`: `id`, `kind` (`shift` or `return`), `from_topic_id`, `to_topic_id`, `segment_id`, `confidence`.
- `interpretations[]`: independent `agent_id`, `lens`, `summary`, and `observations[]`. Observations cite `evidence_segment_ids` and may include numeric confidence.
- `awareness_board`: `scope`, `limitations[]`, and `hypotheses[]`. Hypotheses may contain alternative explanations and evidence IDs; they are not statements about hidden mental states.
- `warnings[]`: analysis and fallback limitations.

The renderer rejects missing/duplicate segment and topic IDs, empty segment text, and references to unknown segments or topics. Additional JSON fields are preserved in the downloadable source JSON and ignored by the current view.
