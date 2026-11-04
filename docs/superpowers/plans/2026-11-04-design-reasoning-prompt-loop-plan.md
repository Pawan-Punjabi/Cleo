# Implementation Plan — Design-Reasoning Prompt Loop (from 2026-11-04 spec)

Base: `62a096a`. One commit per phase; suite green at every `GATE`.
Identity contract for every phase: `python -m pytest tests -q --no-header` gates;
`python -m py_compile` on touched files before running.
cmd.exe rules: single-token pytest filters; `git commit -F` message files.

## Phase A — Step 0 audit + restore/supersede (GATE: 0 failed)

Decision axis (amended v1.1): **copy-as-data vs copy-as-drawing.** Flow bakes
all typography, so variant specs still need headline/CTA/discount-tag *strings*
(data — restore), while every feature that only existed to *draw* them
(layout-override actuator, badge drawing, CTA clamping for the renderer) is
deleted along with the PIL/HTML text layer (supersede/delete).

1. Run the 13 failing tests; write the decision table into
   `docs/superpowers/plans/2026-11-04-step0-restore-vs-supersede.md`:
   per removed art_director feature → restore-as-data | delete-with-text-layer
   | re-pin, with the reason.
2. Implement the table.
3. Frontend/README untouched. Commit: `step0: restore-vs-supersede audit`.

## Phase B — Single-author typography + Linter (steps 5+1, smallest gain first)
1. Canvas stage: render ONLY AI posters — no backdrop → warn + empty
   `rendered_image_urls` (no code-drawn text, ever). Remove the
   text-drawing machinery per the Phase A table (templates/actuator die with
   it; `canvas_layouts` shrink to backdrop metadata).
2. `agents/design_loop/lint.py`: banned filler, contradictions, length cap,
   text-block validation vs variant spec; pure rules, no LLM.
3. Composer ground: art_director's Flow branch keeps a coherent text block +
   named text-safe zone; template floor prompts remain for prompt-content
   tests only where still meaningful.
4. Tests: linter unit table + re-pinned prompt tests (user decision);
   offline = empty renders, no crash.
   Commit: `typography: flow-only text author + prompt linter`.

## Phase C — Concept Generator + Filter (steps 2+3)
1. `agents/design_loop/concepts.py`: 3 concepts (live Gemini JSON; seeded
   offline slot-engine), diversity distance, ΔE color-clash, category norms;
   A = best / B = most divergent; rejected → `considered` notes.
2. `state["design_concepts"]` additive; chat route emits rejected concepts
   as one `agent.message` note; sync route ignores them.
3. Tests: determinism offline, no-replacement diversity, clash rejection,
   mapping rule. Commit: `concepts: generator + diversity filter`.

## Phase D — Product Vision Analyzer (step 4)
1. `cv_tools/vision_facts.py`: deterministic CV facts (brightness/contrast/
   edge density/dominant colors/shape/material guess) — no new deps beyond
   existing OpenCV/sklearn usage.
2. Optional Gemini single-call enrichment → `state["product_vision"]`.
3. Wire: ingest survives unchanged; art_director consumes vision facts in
   concept generation + composer scene grounding.
   Tests: facts are pure-function stable; offline empty judgment fields.
   Commit: `vision: product photo analyzer (hybrid cv+gemini)`.

## Phase E — Vision Critic + Prompt Reviser (steps 6+7)
1. Canvas stage: after active-aspect render, CV + optional Gemini critique →
   score + flags in `state["render_critique"]`.
2. Low score → reviser rewrites scene paragraph from flags → one re-render;
   ≤2 rounds; other ratios derive from final prompt (no extra Flow calls).
3. D-10: critique failure → ship latest good render.
   Tests: flag→rewrite mapping; round cap; offline no-op.
   Commit: `critic: render critique + prompt revision loop`.

## Phase F — Learning store (step 8)
1. ORM `PromptLearning` + `app/db/learning_store.py` (best-effort writes).
2. Concept stage biases seeded generation by category top-scores.
3. Tests: write/read roundtrip; bias is advisory (absent table ≠ failure).
   Commit: `learn: prompt learning store`.

## Phase G — Docs + demo polish
README pipeline section + spec status flip; `considered` bubble polish.
Commit: `docs: design-reasoning prompt loop shipped`.

Risks: Flow/UI automation latency in critic loop (mitigate: active-aspect
only); Windows CV paths (reuse existing segmentation utils); live-vision
quota (hybrid degrades everywhere).
