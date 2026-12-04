# Implementation status

Last updated: 2026-12-05.

This file is the handoff for reviewing and modifying agents. Distinguish automated checks from real-device validation. Do not remove unresolved limitations when a feature appears code-complete.

## Released baseline

- Version 0.2.1, remote commit `f3fe1cb45754e606760a9659191e8dffaaecf275`, previously passed engine and macOS CI.
- GigaAM file and streaming ASR, system audio, transcript exports, evidence-linked discussion canvas, rules/Ollama analysis, visible busy progress, and certifi CA configuration were already present.
- GitHub Actions uses Ubuntu for Python tests and `macos-15` for the Swift release build/app packaging. Swift diagnostics become annotations because full logs may not be available to the connected GitHub identity.

## Version 0.3.0 changes

### Microphone diagnostics

- Set the streaming language hint explicitly to `ru` (`CANVAS_LANGUAGE` overrides it).
- Emit `audio_progress` for every audio packet, including silence and empty ASR output.
- Report received seconds, latest peak, and RMS dB to the native UI.
- Show actual received duration, an input-level bar, and a macOS input-device hint when the signal remains almost absent.
- Service tests cover event ordering and silence; an engine test with a fake stream covers the Russian hint and level calculations.

**Not yet established:** these changes do not prove that the user's original `Ahh` result is fixed. A real Mac test is still required. If the input meter is healthy but text is wrong, preserve the resulting JSON and investigate GigaAM streaming rather than blaming microphone permissions without evidence.

### History and speaker names

- Completed transcript JSON is stored under `~/Library/Application Support/CommunicationCanvas/Transcripts`.
- Original audio is not copied.
- The sidebar lists saved sessions and reopens them without ASR.
- Manual speaker names are saved into the JSON and used in transcript, TXT, SRT, and canvas output.
- The app sends the selected session with `build_canvas`, preventing accidental analysis of a stale backend-cached transcript.
- JSON encoding/decoding uses snake_case conversion in both library and export paths.

### File diarization

- Optional `diarize=true` on `transcribe_file`; the UI exposes “Разделять голоса” for files.
- sherpa-onnx uses pyannote segmentation 3.0 and 3D-Speaker ERes2Net embeddings on local CPU.
- Models download on first use to `~/.cache/communication-canvas/diarization`.
- Speaker turns are assigned to words by midpoint/overlap; captions split when the speaker changes. Wordless segments receive a dominant speaker.
- Empty turns preserve source segments and add a warning. Any diarization exception preserves the completed ASR session.
- The service emits model status and callback-derived progress events.
- `discussion@1` now includes speaker metadata on segments/evidence and a top-level speaker directory.

### Interactive HTML skill

- Source: `skills/communication-canvas-html`.
- Dependency-free `render_canvas.py` validates `discussion@1` and injects JSON into a self-contained template.
- UI: pan/zoom map, clickable transition/return markers, chronological segments, search, kind/speaker filters, evidence drawer, agents, awareness hypotheses, warnings, JSON download, print, responsive layout, reduced motion.
- The skill is intentionally not integrated into the local macOS UI yet.

## Validation evidence

Automated on 2026-12-05:

- Python: **19 tests passed**.
- Real ONNX smoke test: downloaded the actual segmentation/embedding models and processed an 8.15-second WAV containing two locally synthesized voices. Inference returned two non-overlapping speech ranges with distinct speaker IDs and reached the real completion callback. This validates model compatibility and execution, not recognition/diarization quality on real speech.
- HTML: generated a real `discussion@1` example; exercised evidence, search, kind/speaker filters, reset, agents, awareness, transition markers, zoom/fit, mobile 390 px layout, reduced motion, and closing-script injection safety. Final browser console: zero errors.
- Python `compileall` completed; Ruff reported `All checks passed` for the engine and renderer.

## Publication and CI

- Corrective implementation commits: `f0f36240a10c70cf233733683394e561c7ec88ce` (engine), `0ff4fd753798a27f368e0377dad3e13ef46a5eba` (diarization), and `d73d68c4a45384c4160d993853011cfd8198c947` (native UI).
- Documentation, discussion alignment, and the browser-verified template were published in `7d145ee3ede1590297e4258ac8b65e32448badc6`, `56134f1b05f00cebec869aee6c2426475d0bef18`, and `0a5471100fac6488d5ee412b74e017341da72a7a` respectively.
- Release source head: `0a5471100fac6488d5ee412b74e017341da72a7a`. All 37 shared files matched the tested local tree by Git blob hash; `.github/workflows/verify.yml` was the only intentional remote-only file.
- The downloaded release archive passed all 19 Python tests, Ruff, and `compileall` independently of the local working tree.
- GitHub Actions run `47415995315` at `d73d68c4a45384c4160d993853011cfd8198c947`: engine and macOS succeeded.
- GitHub Actions run `47417359043` at `7d145ee3ede1590297e4258ac8b65e32448badc6`: engine and macOS succeeded.
- GitHub Actions run `47418073960` at `56134f1b05f00cebec869aee6c2426475d0bef18`: engine and macOS succeeded.
- GitHub Actions run `47418616595` at release source head `0a5471100fac6488d5ee412b74e017341da72a7a`: engine and macOS succeeded, including application packaging and ad-hoc signature verification.
- Earlier failed or queued intermediate runs are superseded by these corrective commits. Real-device microphone and real-meeting diarization validation remain pending as documented below.

## Known limitations

- No diarization for live microphone or system-audio streams.
- No proof yet of microphone quality on the user's Mac after the diagnostics changes.
- File ASR itself has an indeterminate busy indicator; only diarization has real percentage progress.
- Speaker count is automatic in the app; there is no UI for an expected speaker count.
- No external agent API, model benchmark/training pipeline, Android app, or embedded Python runtime.
- HTML is an agent-side renderer/CLI, not a local app button.
- Rules and LLM analysis can be wrong; evidence is required for verification.
- Transcript history is local to one macOS user account and is not cloud-synchronized.

## Next useful work

1. Run the updated app on the user's Mac: test 3–5 minutes of real Russian microphone speech, confirm the timer and input level, and inspect the saved JSON/text.
2. Test a real two-person recording; review turn boundaries and whether automatic clustering chooses a sensible speaker count.
3. Add an expected-speaker-count control only if real tests show that automatic clustering is insufficient.
4. Add native UI tests or extracted Swift model tests for history round trips and speaker renaming.
5. Add cancellable file/diarization jobs and more granular ASR progress only where the backend can supply real measurements.
6. Evaluate HTML integration after the standalone skill remains stable; do not conflate that future work with the current renderer.
