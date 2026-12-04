# Communication Canvas — agent guide

## Product direction

A local-first Russian speech tool: native macOS app, GigaAM transcription, evidence-linked discussion canvas. Keep the original transcript immutable and separate source evidence from interpretation. Do not invent decisions, responsibilities, participants, emotions, or hidden thoughts.

Current release line: **0.3.0**. Android, live-stream diarization, external agent APIs, model training, and local HTML integration are not implemented.

## Repository map

- `engine/src/canvas_transcriber/models.py`: `communication-canvas/transcript@1`, words/segments/speakers/warnings, JSON round trip, TXT/SRT.
- `engine/src/canvas_transcriber/gigaam_engine.py`: GigaAM v4 long-form and streaming ASR, language hint, audio-level metrics.
- `engine/src/canvas_transcriber/diarization.py`: sherpa-onnx offline file diarization and word/turn alignment.
- `engine/src/canvas_transcriber/discussion.py`: `communication-canvas/discussion@1`, rule analysis, evidence validation, Markdown.
- `engine/src/canvas_transcriber/ollama.py`: optional localhost-only semantic enrichment.
- `engine/src/canvas_transcriber/service.py`: NDJSON protocol over stdin/stdout.
- `macos/Sources/CommunicationCanvas`: SwiftUI app, audio capture, transcript library, exports.
- `skills/communication-canvas-html`: standalone agent/CLI renderer for offline interactive HTML.
- `docs/STATUS.md`: current release, verification evidence, and unresolved limitations. Update it with substantive changes.

## Protocol and schema invariants

Transport is newline-delimited JSON between Swift and `python -m canvas_transcriber.service`. Audio packets are base64-encoded little-endian mono float32 PCM at 16 kHz.

- Send `audio_progress` for every accepted audio packet, even when ASR returns no text.
- Preserve `session`, `partial`, `warning`, `progress`, `error`, and stream lifecycle event shapes.
- `build_canvas` accepts a complete `session`; the native app sends the selected document so history cannot accidentally analyze a different cached session.
- Transcript schema remains `transcript@1`: optional `speakers`, `warnings`, `speaker_id` are backward-compatible. Do not break loading of old JSON.
- Canvas segment IDs remain stable (`segment-0001`, …). Evidence and transitions must reference existing segments/topics. Call `canvas.validate()`.
- Keep source paths local metadata; never copy source audio into transcript history.

## Privacy and security

- ASR and diarization are local. Model downloads are explicit setup/runtime cache operations.
- Ollama is restricted to loopback; do not weaken remote-endpoint validation.
- Use certifi CA configuration; never disable TLS verification as a fix.
- HTML user content goes into `textContent`, not HTML. Escape `</` as `<\/` inside embedded JSON.
- Do not request or accept PATs/tokens in chat. Do not bypass GitHub OAuth scopes or other access controls.

## Diarization notes

The app currently diarizes files only. It uses sherpa-onnx, pyannote segmentation 3.0, and 3D-Speaker ERes2Net on CPU. Models cache under `~/.cache/communication-canvas/diarization` (override: `CANVAS_DIARIZATION_CACHE`).

The release URL contains the upstream spelling `speaker-recongition-models`; do not “correct” that path. FFmpeg is required to decode input to 16 kHz mono float32. Diarization failure must preserve the completed ASR result and append a warning.

Automatic speaker labels are estimates, not identities. User-assigned names must survive JSON round trips and reach TXT, SRT, canvas segments, and evidence.

## Required verification

From `engine/` with test dependencies available:

```bash
PYTHONPATH=src python3 -m pytest -q
python3 -m compileall -q src tests ../skills/communication-canvas-html/scripts
ruff check src tests ../skills/communication-canvas-html/scripts
```

For macOS changes, run GitHub Actions on `macos-15` or a real Mac:

```bash
bash macos/Scripts/package.sh
```

For HTML changes, generate a real `discussion@1` example and check desktop/mobile layout, evidence interactions, filters, agents/awareness tabs, reduced motion, console errors, and closing-script injection. A successful fake ASR/ONNX test is not evidence of recognition quality on real speech.

## Commit and handoff discipline

- Keep `main` buildable; use focused commits and never delete remote-only workflow files when publishing selected paths.
- Do not commit `.ruff_cache`, `__pycache__`, model files, generated app bundles, or test recordings.
- Record meaningful behavior changes, tests, commit IDs, CI outcomes, and remaining real-device checks in `docs/STATUS.md`.
- Preserve honest uncertainty: microphone quality and real-meeting diarization require user-device evidence even when unit tests and CI are green.
