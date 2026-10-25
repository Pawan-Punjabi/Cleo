# CLEO — Decisions: EP-16–18 Feasibility (runtime question OQ-4)

- **Document ID:** `CLEO-DOC-DECISIONS-EP16-18-FEASIBILITY`
- **Author:** Archimedes (System Architect)
- **Date:** 2026-10-19
- **Requested by:** Pawan (via @Chief) — resolve the one runtime open question the new PRD epics left: **OQ-4** (PRD §8.4).
- **Status:** Assessment deliverable — **docs only**. No `backend/` code, no server, nothing committed.
- **Scope:** Answer whether the existing Chromium/CSS render pipeline can reproduce **(a)** the EP-18 `~150px` "squint" legibility heuristic (REQ-18.1) and **(b)** the EP-17 staged-scene layer (REQ-17.1). Verdict + mechanism + risk + graceful-degradation path per item.
- **Not in scope:** OQ-1 (a `price` slot), OQ-2 (staged scene stays background-only vs product re-light — a *contract* call for Chief + Pixel), OQ-3 (badge/price variant fields). OQ-2's *feasibility* half is touched in §3 but its decision belongs to Chief + Pixel.
- **Grounding:** read against the live tree — `backend/app/agents/{canvas_builder,compliance_critic,orchestrator,state}.py`, `backend/app/render/{chromium,engine,decision,template_binder}.py`, `backend/app/cv_tools/*`, `templates/product-hero/*`, and `docs/{PRD-v1,ARCHITECTURE-render-v2,DESIGN-poster-templates-v1,RESEARCH-poster-design-patterns}.md`.

---

## 0. Answer first

| Item | Verdict | Concrete mechanism | Needs a model / provider outside the pipeline? |
|---|---|---|---|
| **(a) `~150px` squint gate** (EP-18 REQ-18.1) | **Feasible now** — a very small, bounded change; all inputs already exist | Agent 4 decodes the **already-rendered PNG** it has in state (`rendered_images[ratio]` / the on-disk file), downscales to ~150px on the short side with PIL, and runs a **deterministic edge/contrast heuristic** over the dominant slot's mapped region; the result is a **quantitative sub-score** folded into the existing `compliance_report`; the failure path reuses the **existing `layout_overrides` actuator** | **No.** Deterministic, offline, no network (REQ-18.1 AC4) |
| **(b) staged scene — backdrop + CSS grounding** (EP-17 REQ-17.1 AC1–AC3) | **Feasible with bounded work** in this pipeline | A **curated scene-plate library** (Studio/Kitchen/Nature/Desk/Festive) injected as a **decorative non-slot `bg-art` layer** via the **existing R8 injection channel** (a new `--scene-image` / `scene-*` body class, exactly like `--product-image` / `ground-*`), plus CSS **contact shadow** (already present), **floor reflection**, and a **`--scene-light-angle`** that drives shadow offset + rim-light side; scene-family + light-direction chosen by a **deterministic rule table** from the `scene`/`tone` factors | **No** for the backdrop/grounding half — static plates + CSS are deterministic |
| **(b′) staged scene — product-aware seating / re-lighting** (the "hybrid" half of Proposal 2; the OQ-2 re-light case) | **Needs a model / staging provider** outside the current pipeline | Image-to-image: seat the product on a plausible surface with matched perspective, occlusion and re-light — the cutout is no longer pixel-exact | **Yes** — a generative/inpainting provider. REQ-17.1 AC2 explicitly keeps the cutout **exact**, so this half is **not required** for EP-17 |

**One-line answer to OQ-4:** *Yes for the squint gate — it is a deterministic raster heuristic over a PNG the pipeline already produces, essentially free. Yes, with bounded work, for a staged backdrop + CSS grounding — the pipeline already composes layered decorative (non-slot) art and already grounds the product in CSS; the only genuinely out-of-pipeline part is model-assisted product seating/re-lighting, which EP-17 does not require and which degrades to today's grounded cut-out.*

---

## 1. Basis — what I verified in the code (and what I am inferring)

| # | Fact used in this verdict | Where | Verified / inferred |
|---|---|---|---|
| B1 | The composed PNG is produced **before** the compliance critic runs, and is in state as base64 + on disk with a URL | `canvas_builder.py:133,136–137`; graph edge `canvas_builder → compliance_critic` in `orchestrator.py:46` | **Verified** |
| B2 | Agent 4 today audits **geometry + colour**, not pixels: it reads `canvas_layouts` (WCAG-on-gradient, density, safe zones, saliency) | `compliance_critic.py:32–97` | **Verified** |
| B3 | The Chromium engine returns the screenshot as a **PIL `Image`** (`Image.open(io.BytesIO(png))`) | `chromium.py:413–419` | **Verified** |
| B4 | Pillow is a pinned dependency; NumPy is pinned | `backend/requirements.txt:4–5` | **Verified** |
| B5 | `opencv` (4.13), `scipy` (1.17), `skimage` (0.26) are **importable in the current env but not pinned** in `requirements.txt` (they arrive transitively via `rembg`) | `contour_gaze.py:38`, `segmentation.py:77` import `cv2` lazily; `pip show` | **Verified** (do not rely on them) |
| B6 | The `~150px` downscale + edge/contrast heuristic is **not implemented anywhere** today | no `squint`/`legib`/downscale path in `app/` | **Verified** |
| B7 | The compliance actuator can only move the **headline** geometry (`headline_font_scale` = `transform:scale`, `headline_y_offset_px`, `clamp_right_rail`, `enforce_text_color_hex`); there is **no product-scale override** | `chromium.py:164–189`; `compliance_critic.py:114–154`; `state.py:6–11` | **Verified** |
| B8 | `compliance_report` is asserted by the conformance gate only as a **subset** of keys (`assert key in report`), so an added nested key is contract-safe | `test_contract_conformance.py:382–387` | **Verified** |
| B9 | `GENERATE_KEYS` (top-level) is pinned; the standalone `/api/compliance-check` response is pinned **exactly** (`set(body) == COMPLIANCE_KEYS`) and is a **separate endpoint** from generate-ad | `test_contract_conformance.py:38–43, 54–57, 207`; `routes.py:434` | **Verified** |
| B10 | The engine already injects arbitrary custom properties + body classes from a plan (`--bg-1/2/3`, `--text`, `--accent`, `--product-image`, `--logo-image`, `ground-*`, `density-*`, …) — the R8 channel | `chromium.py:275–287`; `decision.body_hooks` (`decision.py:476–498`) | **Verified** |
| B11 | Templates already compose **decorative, non-slot layers** (`hero-beam`, `bg-vignette`, `scrim-*`) that never enter `canvas_layouts` and are never audited | `product-hero/template.html:14–17`; `product-hero/style.css:26–33`; DESIGN §3.3 z-model; ARCH §3.3 | **Verified** |
| B12 | The product is grounded in **CSS** today: contact shadow (`product-ground`), ambient pool (`product-pool`), colour grade (`product-grade`), rim light (`filter: drop-shadow(0 -…)`) | `product-hero/style.css:39–49` | **Verified** |
| B13 | There is **no floor-reflection layer** in any template today | `product-hero/style.css` product stack (B12) | **Verified** (reflection is additive work) |
| B14 | A reflection via a flipped clone + gradient mask, and a `bg-art` layer, are ordinary CSS additions that do not touch `[data-slot]` geometry, so the **containment invariant is unaffected** | ARCH §5.1 (containment applies to `[data-slot]` only); R-2 ruling | **Verified by rule**, mechanism inferred |
| B15 | The `scene` factor is **not collected today**; `ratios` is collected but ignored; `discount_tag` is the only badge binding | PRD §8.4; `poster-input-spec.md` (team memory) | **Verified against docs** |
| B16 | The squint metric would be a **raster proxy**, not OCR — "same pixels → same verdict" is guaranteed, but a pass is a heuristic, not a proof of legibility | consequence of a downscale + edge/contrast method | **Inferred** |
| B17 | A curated plate photographed with a product-compatible ground line grounds believably; a plate whose perspective does not match the product still reads somewhat pasted | design judgement (Prodigi/Vorla/GoStudio caveat, RESEARCH §5) | **Inferred** |

---

## 2. Item (a) — Thumbnail "Squint Gate" (EP-18 REQ-18.1)

### 2.1 Verdict

**Feasible now.** The pipeline already produces exactly the artefact the gate needs (B1, B3) and Pillow/NumPy are pinned (B4). The change is **one audit predicate + one raster helper + wiring into the existing report/actuator** — no new dependency, no model, no contract change.

> **Correction to the PRD's wording.** EP-18 REQ-18.1 AC1 says the heuristic runs on *"the live pixels the DOM readback already produces."* The DOM readback (ARCH §5.1, `chromium.py:78–91,440–486`) produces **geometry**, not pixels (B2). The actual pixels are the **composed PNG** that Agent 3 already saved and put in state (B1). The gate should therefore read `rendered_images[ratio]` (or the on-disk file) — not the readback. Same outcome, different source; worth tightening in the PRD so the Developer implements the right one.

### 2.2 Mechanism

```mermaid
flowchart LR
    A["canvas_builder iter N\nrenders PNGs -> rendered_images[ratio]"] --> B["compliance_critic\n(existing audits on canvas_layouts)"]
    B --> C["NEW: decode rendered_images['1:1'] (or '9:16')"]
    C --> D["PIL downscale to ~150px short side"]
    D --> E["edge/contrast heuristic over the\ndominant slot's mapped region\n(bbox from canvas_layouts readback)"]
    E --> F{"legible?"}
    F -->|yes| G["squint sub-score in compliance_report"]
    F -->|no| H["layout_overrides (existing actuator)\n+ squint sub-score"]
    H --> I["rebuild iter N+1 -> re-audit real pixels"]
    G --> J{"approved or iter>=3"}
    I --> J
```

Steps, concretely:

1. **Source of pixels:** decode `state["rendered_images"][ratio]` (base64) — already present when the critic runs (B1) — or read the file at `rendered_image_urls[ratio]`.
2. **Downscale:** PIL `Image.resize(..., LANCZOS)` to **~150px on the shorter side** (REQ-18.1 AC1). Deterministic, no model.
3. **Dominant element:** pick the target region from `canvas_layouts[ratio]` readback — the `headline` box, or the `product` box for `product-hero` (REQ-18.1 AC1). Map the box from canvas pixels → the 150px thumbnail scale.
4. **Edge/contrast heuristic (on live pixels):** on the cropped thumbnail region, compute a deterministic pair — e.g. **(i)** edge energy (PIL `ImageFilter.FIND_EDGES` or a NumPy gradient) and **(ii)** local luminance spread (e.g. p95−p5 of the grayscale region) — and combine into a **quantitative sub-score**. Toolkit: **PIL + NumPy only** (B4); do **not** depend on `cv2`/`scipy`/`skimage` (B5).
5. **Fold into the report:** add one nested key (e.g. `squint_audit`) to `compliance_report` alongside contrast/density/safe-zone (REQ-18.1 AC2). Safe: `compliance_report` is subset-asserted (B8), and the standalone `/api/compliance-check` exact-key gate is untouched (B9).
6. **Actuate (bounded):** on failure, reuse the **existing** `layout_overrides` channel to raise `--type-scale` / contrast (REQ-18.1 AC3), then let the existing `should_continue_loop` re-render and **re-audit the repaired pixels**. The ≤3-iteration convergent loop is unchanged (`orchestrator.py:8–15`).

### 2.3 Risks

| # | Risk | Mitigation |
|---|---|---|
| S1 | **Threshold calibration** across 6 archetypes and two dominant-element kinds (headline vs product) — a loose threshold causes false fails that thrash the ≤3 loop | Calibrate against a fixture set (Inspector); make the sub-score **advisory** by default and only trigger the actuator when the region is clearly below threshold; the loop already caps at 3 |
| S2 | **Actuator coverage gap for product-dominant posters** — the existing overrides move only the *headline*; there is no product-scale override (B7), so a `product-hero` squint failure has no product-safe geometric delta | Reuse `--type-scale`/contrast for the copy-dominant case; for the product-dominant case, either **report-only** (no safe delta) or add **one new `layout_overrides` key** — a `layout_overrides` key is **not** a manifest/`slot.type` change (bounded work) |
| S3 | The metric is a **raster proxy** (B16), not OCR — a "pass" is a heuristic, not a guarantee; a bad threshold gives false confidence | State the metric honestly in the report (a sub-score, not a certificate); keep it deterministic and auditable (identical pixels → identical verdict) |
| S4 | Missing/undecodable PNG (e.g. a PIL-fallback render or a failed save) | Skip the predicate with a `log.line` warn; **never fail `generate-ad`** (mirrors the Chromium→PIL fallback posture, ARCH §6.5) |
| S5 | Dependency creep | PIL + NumPy only (B4); keep `cv2`/`scipy`/`skimage` out of the gate (B5) |

### 2.4 Graceful degradation

If the rendered PNG is absent or undecodable, **skip** the squint predicate (warn) and leave the existing compliance verdict intact. The gate only ever *adds* a violation; it never blocks a run.

### 2.5 Bounded work (name it)

1. A small raster helper in `app/cv_tools/` (decode → downscale → region edge/contrast → sub-score), PIL + NumPy only.
2. Wire it into `compliance_critic.py` after the existing audits; add one nested `compliance_report` key.
3. Reuse the existing `layout_overrides` actuator for the copy-dominant repair; decide report-only vs a new override for the product-dominant case (S2).
4. **Inspector:** a fixture-based threshold-calibration + determinism test (two runs of the same PNG → identical verdict).

**Effort:** small. **Contract impact:** none at the frozen surface (§4). **New dependency:** none.

---

## 3. Item (b) — Staged-Scene Layer (EP-17 REQ-17.1)

### 3.1 Verdict (split — this is the crux of OQ-4)

- **(b) backdrop + CSS grounding — feasible with bounded work.** REQ-17.1 AC2 requires: keep the cutout **exact**, and change only the world — *surface + props + matched one-direction light + contact shadow + floor reflection*. Every one of these is expressible in the **existing CSS render layer** with a **curated plate library**:
  - *surface + props* = a static **scene plate** per family, injected as a **decorative non-slot `bg-art` layer** behind the product via the **existing R8 channel** (B10, B11);
  - *contact shadow + ambient pool* = **already implemented** (`product-ground`, `product-pool`, B12);
  - *floor reflection* = an additive CSS layer (a flipped clone with a gradient mask, B13/B14);
  - *matched one-direction light* = a `--scene-light-angle` knob driving the shadow offset direction, the rim-light side, and the product grade gradient angle (all CSS).
  - Determinism: plates are static assets; family + light-direction are a **rule table** from the `scene`/`tone` factors, mirroring the existing `design-decision` layer (B10, `decision.py`). REQ-17.1 AC3 ("same factors → same staging") holds.
- **(b′) product-aware seating / re-lighting — needs a model/provider outside the pipeline.** Making the product *itself* sit in the scene with matched perspective, occlusion and light (the P-I2 / OQ-2 image-to-image case) is **not** a CSS operation — it changes product pixels. The current pipeline has **no** such provider. **REQ-17.1 AC2 explicitly keeps the cutout exact, so this half is out of EP-17 scope** and is exactly what the "needs a model" caveat in the PRD (line 557) refers to.

### 3.2 Mechanism — the feasible backdrop half

```mermaid
flowchart LR
    F["scene + tone factors\n(deterministic rule table)"] --> DP["staging plan\n{family, light-angle, reflection strength}"]
    PL["curated scene-plate library\n(Studio/Kitchen/Nature/Desk/Festive)"] --> ART
    DP --> INJ["engine injects via R8 channel:\n--scene-image url(data:...),\nbody class scene-<family>,\n--scene-light-angle"]
    INJ --> ART["decorative non-slot bg-art layer\n(z=0, behind product)"]
    ART --> CSS["CSS grounding: contact shadow + pool\n(already) + floor reflection (new)\n+ rim light side = light-angle"]
    CUT["exact product cutout\n<--product-image>"] --> CSS
    CSS --> SHOT["Chromium screenshot (unchanged)"]
```

- **Entry point (contract-safe):** the staged plate is **background art / a decorative non-slot layer** (REQ-17.1 AC4), exactly like `hero-beam`/`bg-vignette` (B11). It **never appears in `canvas_layouts`** and is **never audited**. Copy still sits on a **scrim** so contrast never depends on the plate (DESIGN §5.4) — the templates already carry scrim layers.
- **Injection:** reuse the R8 channel — the engine writes `--scene-image: url(data:…)` and a `body.scene-<family>` class + `--scene-light-angle` the same way it writes `--product-image`/`ground-*` (B10). **No manifest key, no new `slot.type`.**
- **Template work (bounded, Pixel):** add a `.bg-art` layer to each archetype (product-hero has beam/vignette but no explicit scene art layer, B11/B13) and the reflection + light-angle CSS. Off by default: with no `scene` factor, the base design renders exactly as authored (REQ-17.1 AC1 — "no regression").
- **Selection (deterministic):** a `scene_family` + `light_angle` rule table keyed on `scene`/`tone`, resolved in the design-decision layer (`decision.py`), persisted in `variant_spec.design_knobs` like the other knobs — no new state shape beyond an additive optional field.

### 3.3 Risks

| # | Risk | Mitigation |
|---|---|---|
| T1 | **Plate↔product perspective mismatch** — a plate whose ground line/perspective differs from the product still reads somewhat pasted (B17) | Author each family plate around a fixed **ground line**; constrain product anchoring/`--product-scale` (already present) to it; keep families few and coherent |
| T2 | **Contrast safety** — if a template lacks a scrim, copy contrast could depend on plate pixels | The scrim requirement is already in the DESIGN contract (§5.4); the gate stays "copy sits on a scrim"; the scene layer is decorative-only |
| T3 | **Per-template DOM work** — most archetypes have no explicit `bg-art` node | Bounded, additive `.bg-art` layer per template; off by default; harmless if a template omits it |
| T4 | **Determinism** if plates were model-generated on the fly | Use **static, versioned plate assets**; if a model later generates plates, cache them and key the cache on the deterministic staging plan |
| T5 | **Scope bleed into the model half** | Keep the boundary explicit in the contract: `bg-art` (deterministic, in scope) vs product re-light (model, out of scope; OQ-2) |
| T6 | **`scene` input collection gap** (B15) | Add the optional `scene` factor to the input spec; the layer works offline and the *absence* of the factor is the default path (REQ-17.1 AC5) |

### 3.4 Graceful degradation

Per REQ-17.1 AC5: if the `scene` factor is absent, the plate is missing, or a model/provider (for the b′ half) is unavailable or times out, the run renders **today's grounded cut-out** — which is already the base template with zero knobs injected — and `generate-ad` never fails. The model half is the *only* part that can time out, and its absence simply collapses to (b).

### 3.5 Bounded work (name it)

1. **Pixel:** a `.bg-art` scene layer per archetype + floor-reflection CSS + `--scene-light-angle` wiring; author the **scene-plate library** (Studio/Kitchen/Nature/Desk/Festive × straight-on/flat-lay) with fixed ground lines.
2. **BackNode:** inject `--scene-image` + `scene-<family>` + `--scene-light-angle` through the existing R8 seam; add the deterministic `scene`/`tone` → `{family, light_angle}` rule table to the design-decision layer; extend `ARCHITECTURE-render-v2.md` §8.4 with the new injected-var names (Archimedes owns that table).
3. **Frontline:** review the DOM layer / scrim interaction (no API change — `rendered_*`/`canvas_layouts` shapes are identical).
4. **(b′ only, if OQ-2 ever opens it):** a staging provider behind a `StagingStrategy` interface, with the (b) backdrop as the automatic fallback — deferred, not EP-17.

**Effort:** moderate (asset + CSS authoring + one rule table). **Contract impact:** none at the frozen surface for (b); (b′) is a provider decision, not a contract key.

---

## 4. Why neither changes the frozen contract

| Frozen surface | (a) squint gate | (b) staged backdrop |
|---|---|---|
| `manifest.json` shape / `slot.type` enum | untouched — no new key/type | untouched — scene art is a **decorative non-slot layer** (REQ-17.1 AC4) |
| `canvas_layouts` element vocabulary | untouched | untouched — scene art never enters it |
| `GENERATE_KEYS` (top-level response) | untouched | untouched |
| `compliance_report` nested shape | **one added nested key** — subset-asserted, safe (B8) | untouched |
| `/api/compliance-check` (exact keys) | untouched — squint lives in generate-ad only (B9) | untouched |
| `layout_overrides` (actuator) | reuses existing keys; possibly one new key (S2) — not a manifest key | untouched |
| Render injection channel (ARCH §8.4) | untouched | **extends** the injected-var table (`--scene-image`, `scene-*`, `--scene-light-angle`) — Archimedes-owned, not the manifest |

---

## 5. Handoffs

| Owner | Action |
|---|---|
| **BackNode** | (a) Build the squint predicate + PIL/NumPy raster helper; wire into `compliance_critic`; reuse the actuator. (b) Plumb `--scene-image` / `scene-*` / `--scene-light-angle` through the R8 seam and add the deterministic staging rule table. Do **not** touch the frozen conformance suite. |
| **Pixel** | (b) Author the scene-plate library, the `.bg-art` layer + floor-reflection CSS per archetype, and the light-angle wiring — all off by default. |
| **Frontline** | Review the CSS/DOM layer of (b) — scene layer, scrim interaction, reflection (no API change). |
| **Inspector** | Calibrate the squint threshold on a fixture set; add determinism + "no contract drift" tests for both. Confirm the scene layer never enters `canvas_layouts`. |
| **Archimedes** | Fold the new injected-var names into `ARCHITECTURE-render-v2.md` §8.4; tighten the EP-18 "readback pixels" wording (§2.1) at the next PRD touch. |

---

## 6. Verified vs inferred (honesty statement)

- **Verified from the code:** the composed PNG exists before the critic runs (B1); Agent 4 audits geometry, not pixels (B2); the engine returns a PIL image (B3); PIL/NumPy are pinned while `cv2`/`scipy`/`skimage` are unpinned (B4/B5); the squint gate does not exist yet (B6); the actuator cannot move the product (B7); `compliance_report` is subset-asserted and `/api/compliance-check` is exact (B8/B9); the R8 injection channel and decorative non-slot layers exist (B10/B11); the product is already CSS-grounded with contact + pool shadow (B12); there is no floor reflection today (B13); containment applies only to `[data-slot]` (B14).
- **Inferred (not executed):** the exact edge/contrast formula and its thresholds (no fixture run here); that a flipped-clone reflection and a `bg-art` layer are "ordinary CSS" is a rule-based inference from the existing layer model, not a rendered proof; that a curated plate grounds believably only if its perspective matches (B17) is design judgement; a real-browser render of a scene plate was **not** run in this task.
- **Out of scope / open:** OQ-2's *decision* (background-only vs product re-light) is Chief + Pixel's; this document only supplies its feasibility half. The `scene` input field (B15) must be added to the input spec for (b) to be reachable.

*End of DECISIONS-ep16-18-feasibility.md.*
