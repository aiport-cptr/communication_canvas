# AGENTS.md

## Product direction

Communication Canvas is a local-first macOS transcription and discussion-analysis tool. GigaAM performs ASR; the discussion layer must remain evidence-linked and must not invent participants, thoughts, emotions, decisions, or consensus. Android and external agent integrations are later stages, not existing features.

Read `docs/STATUS.md` before changing behavior. Update it with every meaningful implementation or validation change, especially when a claimed fix has not been tested on real hardware.

## Architecture

```text
SwiftUI / AVAudioEngine / ScreenCaptureKit
                │ newline-delimited JSON on stdin/stdout
                ▼
canvas_transcriber.service
                │
       ┌────────┴─────────┐
       ▼                  ▼
gigaam_engine.py     discussion.py / ollama.py
       │                  │
       ▼                  ▼
transcript@1          discussion@1
       │
       └─ diarization.py for completed files
```

- `engine/src/canvas_transcriber/models.py`: stable transcript dataclasses, JSON restoration, TXT/SRT export.
- `gigaam_engine.py`: lazy GigaAM loading, file ASR, stateful streaming, audio level metrics.
- `diarization.py`: local ONNX model download, FFmpeg decode, speaker turns, word/segment assignment.
- `service.py`: per-request error containment and all app/engine events.
- `discussion.py`: immutable transcript references, topics, items, transitions, interpretations, awareness hypotheses.
- `macos/Sources/CommunicationCanvas`: native capture, backend transport, history, transcript and canvas UI.
- `skills/communication-canvas-html`: standalone agent-facing HTML renderer; not yet integrated into macOS.

## Protocol invariants

- Transport is one JSON object per line. Audio is base64 little-endian mono float32 PCM at 16 kHz.
- `audio` must emit `audio_progress` even when ASR returns no text. Otherwise the recording timer and input meter stall in silence.
- `partial` is incremental; `full_text` is accumulated text. Do not treat a delta as the entire transcript.
- `transcribe_file` emits a completed `session` even if optional diarization fails. Report the failure as `warning` and append it to `session.warnings`.
- `build_canvas` may receive a full `session`; the macOS app always sends the selected history document. Do not silently analyze a different backend-cached session.
- Every item and transition must reference known stable segment IDs. Preserve `segment-0001` ordering and evidence text.

## Data compatibility

- Keep `communication-canvas/transcript@1` backward compatible. Speaker fields and warnings are optional additions, not a schema migration.
- Keep `communication-canvas/discussion@1` separate from the transcript. Analysis must not rewrite source text.
- Preserve speaker IDs when renaming; only display names change.
- Do not turn low-confidence representation-gap hypotheses into statements about individual minds.

## Privacy and security

- Never request or accept PATs/tokens in chat and never commit credentials.
- Do not bypass GitHub OAuth scopes or permissions. If an action is unavailable, report the limitation.
- ASR and diarization run locally. Ollama is restricted to localhost; do not add remote analysis endpoints without an explicit product decision.
- History stores JSON only. Do not copy original audio into Application Support.
- Keep TLS verification enabled. Use the certifi CA bundle instead of disabling certificate checks.
- HTML rendering must escape early closing script tags and insert all user content through text APIs, not HTML injection.

## Diarization notes

- Current support is file-only and CPU-only. Microphone/system streams are not diarized.
- The official release path contains the typo `speaker-recongition-models`; do not “correct” the URL spelling.
- Default cache: `~/.cache/communication-canvas/diarization`; override with `CANVAS_DIARIZATION_CACHE` for tests.
- FFmpeg must produce mono 16 kHz float32 PCM before inference.
- `num_speakers=-1` enables automatic clustering. Empty turns preserve the original segments and add a warning.
- Progress must come from the inference callback. Never substitute a fake percentage.

## Required checks

Run from the repository root:

```bash
PYTHONPATH=engine/src python3 -m pytest -q
python3 -m ruff check engine skills/communication-canvas-html/scripts/render_canvas.py
python3 -m compileall -q engine/src skills/communication-canvas-html/scripts

cd macos && swift build
```

The normal Python suite uses fakes for GigaAM/Ollama and does not prove real ASR quality. A successful ONNX smoke test does not prove diarization accuracy on real meetings. State this distinction in `docs/STATUS.md` and user-facing claims.

For HTML changes, render a real `discussion@1` example and test topic/evidence clicks, transition markers, search, kind and speaker filters, reset, zoom/fit, agent and awareness tabs, console errors, mobile width, and reduced motion. The output must remain self-contained.

## Commits and handoff

- Keep engine, native UI, visualization, and documentation changes understandable from commit messages.
- Bump the engine version for released behavior changes.
- Let GitHub Actions compile Swift on macOS; inspect annotations and fix errors rather than weakening the build.
- Before publishing, compare the remote `main` head with the expected base and do not overwrite others' work.
- Record commit IDs and CI outcomes in `docs/STATUS.md` after release.
