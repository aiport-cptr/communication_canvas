---
name: communication-canvas-html
description: Render Communication Canvas discussion JSON as a polished, self-contained interactive HTML document. Use when the user provides or references a `communication-canvas/discussion@1` file and asks for an interactive canvas, visual discussion map, HTML report, presentation-ready visualization, topic graph, timeline, or evidence explorer. Supports topic branches, transitions and returns, decisions/questions/actions, independent agent interpretations, representation-gap hypotheses, speaker names, search, filters, and source evidence. Do not use for raw audio or transcript-only JSON unless a discussion canvas is built first.
---

# Communication Canvas HTML

Create one offline HTML file with no CDN, web font, server, package install, or other runtime dependency. Preserve the distinction between transcript evidence and agent interpretation.

## Workflow

1. Read the input JSON and confirm `schema` is `communication-canvas/discussion@1`. If the user has only `communication-canvas/transcript@1`, build a discussion canvas first; do not invent topics or conclusions in the renderer.
2. Run the bundled renderer from this skill directory:

```bash
python3 scripts/render_canvas.py /path/to/canvas.json \
  --output /mnt/agents/output/Полотно_обсуждения.html
```

Use a human-readable output filename in the user's language. `--title` optionally changes the browser window title.

3. Verify the generated file before delivery:
   - open it in a browser;
   - click a topic, an item, a timeline segment, and a transition;
   - check search, kind filters, speaker filter, reset, zoom, fit, and evidence close;
   - check agent and representation-gap tabs;
   - confirm the browser console has no errors and the page makes no network requests;
   - check a narrow viewport and reduced-motion mode when practical.
4. Deliver the HTML file. Also deliver the source JSON only if the user asks for it.

## Rendering contract

- Treat `segments[]` as immutable source evidence. Show exact segment text and stable IDs.
- Treat `topics[]`, `items[]`, `interpretations[]`, and `awareness_board` as analysis, not ground truth.
- Preserve `warnings[]` and analysis limitations visibly.
- Use speaker labels from `speakers[]`, `speaker_id`, and `speaker_name`; never infer unnamed participants or hidden thoughts.
- Keep all user content as text, never inject it as HTML.
- Do not replace the bundled visual system with a generic card dashboard or an external framework.

The generated document includes a pan/zoom topic map, shift/return edges, chronological segment strip, full-text search, kind and speaker filters, evidence drawer, agent views, JSON download, print support, responsive layout, and reduced-motion handling.

## Input reference

Read [references/schema.md](references/schema.md) when fields are unfamiliar or when extending the template. The renderer validates schema, stable IDs, and evidence references before writing output.

## Resources

- `scripts/render_canvas.py`: dependency-free validation and rendering CLI.
- `assets/canvas-template.html`: complete visual and interaction implementation.
