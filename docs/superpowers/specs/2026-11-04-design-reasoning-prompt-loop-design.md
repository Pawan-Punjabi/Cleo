# Design-Reasoning Prompt Loop v1 (2026-11-04)

**Status:** Shipped — all phases committed, suite green at every gate (393 passed / 0 failed)
**Locked in chat:** 2026-11-04 (six user decisions, below)
**Commit chain:** `5ae41c7` spec/plan → `fd5d7b0` amendment v1.1 → `3e1a007` step-0 audit → `b88ff12` typography+linter (Phase B) → `1ce9af6` concepts+composer (Phase C) → `3e96d51` vision analyzer (Phase D) → `9b81fbd` critic+reviser (Phase E) → `cf182fc` learning store (Phase F) → Phase G docs.

## 1. Problem

Poster prompts are assembled by filling a fixed a master template — only the
nouns change, so every product rails through the same composition, lighting
and mood. Worse, the prompt double-authors typography: art_director asks
Google Flow (Nano Banana) for `"bold typography reading ₹150"` while
Canvas's HTML/PIL layer draws its own headline/badge/CTA layer on top. There
is no visual understanding of the actual product photo and no memory of what
scored well.

## 2. Locked decisions

| Decision | Choice |
|---|---|
| Composer scope | Scene-paragraph prompts for the **Google Flow full-poster path only** (sync + chat). The structured template stays as the D-10 offline floor when Flow/concepts are unavailable. |
| Vision engine | **Hybrid**: OpenCV/sklearn fact extraction always (free, deterministic); Gemini multimodal (image-in → JSON-out) adds material/angle/weakness judgment when a key is present. Both Analyzer and Critic degrade the same way. |
| Build scope | All 8 components, in the original priority order, as **separate commits** — suite green between each. |
| Concept → variant mapping | Filter ranks concepts: **A = best-fitting, B = most divergent** (never a reskin of A). Rejected concepts appear briefly in chat as "considered" notes. |
| Re-render budget | The Vision-Critic → Prompt-Reviser loop runs **only on the active variant/aspect render** (≤2 revision rounds); the other ratios re-derive from the improved prompt — no extra Flow calls. |
| Old prompt-shape test pins | **Updated to the new behavior** (precedent from the plan-first chat migration); offline-floor tests must keep passing unchanged. |
| Typography author (amended v1.1, 2026-11-04) | **Google Flow bakes ALL typography** — verified at `canvas_builder.py:231-234` (`full_ai_poster` skips code-drawn text). The PIL/HTML text layer is **DELETED** per user decision: offline/unauthenticated runs degrade to scene-only renders with no text. D-10 claims in README/tests are rewritten in Phase G. |

## 3. Prerequisite — step 0 audit (commit `62a096a` state)

A parallel session rewrote `art_director.py` (six-angle matrix, badge
binding, CTA overrides, `variants` dict, layout-override actuator removed)
leaving **13 red tests** (test_ep15/ep16/generate_ad/sprint1/contract).
Step 0 produces a written decision table: for each removed feature,
**restore** (it belongs to the Canvas text layer the loop depends on) or
**supersede** (the concept pipeline replaces it). Gate: suite green again
with the decision table committed. Nothing in phases B–G starts before this.

## 4. Component contracts (steps 1–8)

1. **Product Vision Analyzer** → `cv_tools/vision_facts.py` (+ optional
   Gemini JSON). Output `state["product_vision"]`:
   `{shape, colors[], material, angle, lighting_dir, weak_points[], cv:{brightness, contrast, edge_density}}`.
   CV facts always present; judgment fields may be empty offline.
2. **Concept Generator** → `agents/design_loop/concepts.py`. Three divergent
   concepts from Intel + Vision: `{scene, camera, lighting, color_grade,
   mood, negative_space_zone (named: "top-left", "bottom-third", ...)}`.
   Live: Gemini JSON. Offline: rule-based slot engine (deterministic, seeded).
3. **Diversity & Fit Filter** → same module. Pairwise attribute distance +
   ΔE color-clash check vs product colors + category-norm check; ranked;
   **A = best, B = most divergent**; rejects logged for the chat "considered" note.
4. **Prompt Composer** → `agents/design_loop/compose.py`. Each concept becomes
   one natural-language scene paragraph (where the product sits, surroundings,
   light direction and color, camera angle, the reserved clean zone) **plus a
   coherent text-instruction block** (headline / CTA / discount tag taken from
   the variant spec — Flow is the sole typography author, amendment v1.1) and
   the named **text-safe zone** stated in plain language ("leave the top-left
   third uncluttered for the headline"). Replaces the template on the Flow
   path only; both chat/sync routes; fresh per turn (chat fresh-prompt rule
   intact).
5. **Prompt Linter** → `agents/design_loop/lint.py`. Rule-based: banned filler
   (`ultra HD`, `8K`, `masterpiece`, `high quality`), contradiction pairs,
   duplicated clauses, length cap (~600 chars). **Validates** the text block
   against the variant spec (right words present, no contradictory text
   requests) instead of banning text — Flow bakes the typography (v1.1).
   Runs between Composer and Flow; output is the only prompt Flow sees.
6. **Render + Vision Critic** → canvas stage. On the **active aspect's**
   render: CV measures product prominence (segmentation bbox share), negative
   space share in the reserved zone, tonal balance; Gemini adds vibe/realism
   judgment when live. Score + `flags[]` (e.g. "product too small",
   "background busy", "reserved zone occupied").
7. **Prompt Reviser** → same stage. Low score → targeted rewrite of the scene
   paragraph from the flags and **one re-render; at most 2 revision rounds**;
   surviving ratios derive from the final (improved) prompt with no new Flow
   calls. Full D-10: any failure → latest good render ships.
8. **Learning store** → new SQLite table `prompt_learnings` (category_slug,
   attribute keys + values, score, run_id, ts; orm model + store module).
   Concept stage queries the top-scoring attribute combos for the category
   and biases the seeded generation toward them. Failure of this store never
   fails a run (best-effort write, like the manifest).

## 5. Compatibility invariants

- `/api/generate-ad` and `/api/agent/chat` request/response keys: additive only.
- **Typography single-author (v1.1):** Flow bakes all text. The PIL/HTML
  text-drawing layer is deleted; when Flow is unavailable the canvas stage
  renders nothing (warning + empty `rendered_image_urls`) instead of drawing
  code-generated text. Offline D-10 claims in README/tests are rewritten in
  Phase G — the studio still runs, posters simply require Flow.
- Planner-first chat: concept/considered notes ride the existing
  `agent.message` vocabulary (no new SSE event names).
- Canvas text layer remains the sole typography author: Flow prompts after
  phase B contain zero text instructions — verified by a linter test.

## 6. Non-goals (this round)

- No user-facing concept picker UI (considered notes are chat-side only).
- No cross-ratio per-render critic loops (active-aspect only, per decision).
- No retraining or embedding models; the store biases, it does not decide.
