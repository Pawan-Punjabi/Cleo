# Poster Input Spec — "Before you create a poster"

- **Document ID:** `CLEO-DOC-POSTER-INPUT-001`
- **Owner:** Vision (Lead Product Manager)
- **Date:** 2026-10-18
- **Revised:** 2026-10-20 — §1A added (strategy/intent block) from Pawan's poster-design research; §3 cross-referenced.
- **Status:** Draft for review (BackNode, Frontline, Chief)
- **Scope:** The complete, ordered set of user inputs required/optional before an agent generates a poster, mapped to the pipeline agent that consumes each and to today's field or gap.
- **Ground truth verified by reading:** `backend/app/api/routes_agent.py:61` (`AgentChatRequest`), `:80` (`_fold_brief`), `:126-188` (validation + initial state); `backend/app/agents/state.py:13` (`AdEngineState`); `backend/app/agents/market_intelligence.py`; `backend/app/agents/art_director.py`; `backend/app/agents/canvas_builder.py`; `backend/app/agents/compliance_critic.py`; `backend/app/api/routes.py:65-174` (`_load_brand_kit_or_404`, `/ingest-product`); `backend/app/api/routes_brand.py:131` (`POST /api/brand-kit`); `frontend/src/components/chat/AgentChatColumn.tsx:195-212` (request body).

> **Pipeline stages referenced below:** pre-graph (ingest + brand-kit load) → Agent 1 Market Intelligence → Agent 2 Art Director → Agent 3 Canvas Builder → Agent 4 Compliance Critic → self-correction loop → render.

---

## 1. The MVP boundary — what the user MUST provide today

An agent turn cannot start unless **all three** of these are true (enforced at `routes_agent.py:126-152`):

1. **A usable product image** — `clean_image_paths` non-empty, or falling back to `raw_image_paths`; otherwise HTTP 400 `product_required` (`:131-138`).
2. **`session_id`** — non-blank, else 422 (`:149-150`).
3. **`message`** — non-blank, else 422 (`:151-152`).

Everything else is either defaulted, inferred downstream, or a documented gap.

---

## 1A. Strategy & intent block — the designer's "why" (added 2026-10-20, from Pawan's research)

A human designer fixes the campaign's **intent** before choosing any visual. This block names those inputs explicitly. Today CLEO **infers** all of them inside Agent 1 (`market_intelligence.py:46-58`) rather than asking the user, so they are control knobs that do not yet exist — listed here as the strategy-layer counterpart to the technical fields in §2.

| # | Input | Req? | Consumed by | Today (field / gap) |
|---|---|---|---|---|
| S1 | **Target audience & persona** (demographic, lifestyle, attitude) | Optional | Agent 1 `target_audience`; says who the copy speaks to | **GAP** — Agent 1 infers (`market_intelligence.py:49`). Folded as EP-15 REQ-15.2 (audience seed). |
| S2 | **Emotional hook / mood & atmosphere** (luxurious, rugged, energetic, nostalgic, high-tech) | Optional | Agent 1 framing + Agent 2 visual strategy | **GAP** — not collected; partly implied by tone (#14) and archetype (#15) |
| S3 | **Core value proposition / "hero" feature** (the one thing to remember) | Optional | Agent 1 USP/value props → headline | **GAP** — Agent 1 infers; no explicit field |
| S4 | **Context of use / viewing distance** (social feed vs billboard vs print) | Optional | Agent 2 hierarchy + Agent 3 type scale; drives legibility | **GAP** — only `ratios` (#20) hints at channel, and that pass-through is broken |
| S5 | **Visual hierarchy / eye-path order** (product → headline → features) | Optional | Agent 2 gaze plan (`art_director.py:131`) | Partly fixed by design: existing `slot` order and gaze model own this; not a user knob |
| S6 | **Brand identity integration** (colours, guidelines, prior material) | Optional | Palette override + Agent 3 render | Covered by the brand kit (#17/#18); not per-campaign |

> **Relationship to §2:** these are the *intent* fields; §2 is the *specification* fields. S1 maps to #12 and S2 to #14 (both still GAPs); S6 is already served by the brand kit. S3, S4 and S5 are the genuinely new items this research adds — the designer's "why" before the "what".

---

## 2. Input contract table

Legend — **Today:** the exact field in `AgentChatRequest` (= the `ChatRequestBody` the frontend sends, `AgentChatColumn.tsx:195-212`) and its frontend source (`ingestData.*` unless noted); **GAP** = not collected anywhere today.

### 2.1 Product identity

| # | Input | Req? | Consumed by | Today (field / gap) |
|---|---|---|---|---|
| 1 | **`product_name`** | **Required** (schema field, no default) | Agent 1 (`market_intelligence.py:17`), Agent 2 (`art_director.py:128`), render filename | `AgentChatRequest.product_name`; FE `ingestData.product_name` (from `/ingest-product` form, required there) |
| 2 | **`product_description`** | Optional `""` | Agent 1 (`market_intelligence.py:18`) | `AgentChatRequest.product_description`; FE `ingestData.product_description` (set by ingest, or appended from `message` via `_fold_brief`) |
| 3 | **`raw_image_paths` / `raw_image_path`** | Conditional (see §1) | Pre-graph ingest (segmentation already performed); fallback source for clean | `AgentChatRequest.raw_image_paths` / `raw_image_path`; FE `ingestData.raw_image_paths` |
| 4 | **`clean_image_paths` / `clean_image_path`** | **Required** (§1; falls back clean := raw) | Agent 3 Canvas Builder (render, `canvas_builder.py:29-30`), saliency | `AgentChatRequest.clean_image_paths` / `clean_image_path`; FE `ingestData.clean_image_paths` |
| 5 | **`palette_data`** | **Required** (schema field, `dict`) | Agent 1 (`:20,61-66`), Agent 2 (`:130,160-163,174`), Agent 3 | `AgentChatRequest.palette_data`; FE `ingestData.palette_data` (CV K-Means, or brand-kit override at `routes_agent.py:141-144`) |
| 6 | **`product_bbox`** | **Required** (schema field, `dict`) | Agent 2 gaze (`art_director.py:131`), Agent 3 layout (`canvas_builder.py:28`), Agent 4 (`compliance_critic.py:23`) | `AgentChatRequest.product_bbox`; FE `ingestData.product_bbox` (CV segmentation) |

### 2.2 Campaign brief / offer / objective

| # | Input | Req? | Consumed by | Today (field / gap) |
|---|---|---|---|---|
| 7 | **`message`** (the chat turn = campaign brief) | **Required** non-blank | Folded into `offer_objective` (when none supplied) and appended to `product_description` (`_fold_brief`, `:80-92`) → Agent 1 | `AgentChatRequest.message`; FE `Composer` text |
| 8 | **`offer_objective`** | Optional `""` (but authoritative when set) | Agent 1 (`market_intelligence.py:19`); informs discount/urgency copy | `AgentChatRequest.offer_objective`; FE `ingestData.offer_objective` — **GAP in UI: never collected directly** (only set if passed to `/ingest-product`; effectively reached only via `message`) |
| 9 | **Campaign goal / objective type** (awareness · conversion · launch · clearance) | **GAP** | would steer Agent 1 + Agent 2 angle weighting | **GAP: not collected** — Agent 1 infers from free text |
| 10 | **Discount / price / promotion** (amount, %, code) | **GAP** | Agent 2 `discount_tag` (`art_director.py:143`, ≤25 chars) | **GAP: not collected** — templated per angle (`art_director.py:39-80`) |
| 11 | **Explicit CTA text** | **GAP** | Agent 2 `cta_text` (`art_director.py:144`, ≤20 chars) | **GAP: not collected** — templated per angle |
| 12 | **Audience / segment** | **GAP** | Agent 1 `target_audience` | **GAP: not collected** — Agent 1 **infers** it (`market_intelligence.py:49`) |
| 13 | **Region / locale / currency / language** | **GAP** | copy + price formatting | **GAP: not collected** |
| 14 | **Tone of voice / style** | **GAP** | Agent 1 `tone_of_voice`, Agent 2 copy | **GAP: not collected** — Agent 1 **infers** (`market_intelligence.py:52`) |
| 15 | **Design archetype** (Clean D2C · Luxury Editorial · High-Impact Retail · Neo-Brutalist — PRD REQ-4.3) | **GAP** | Agent 3 `layout_adapter` fonts/containers | **GAP: not collected** — archetype defaults; no field selects it |
| 16 | **Legal disclaimer / mandatory claims** (per-campaign) | Optional | Agent 3 disclaimer box | Only via brand kit `default_disclaimer` (see #18); per-campaign override **GAP** |

### 2.3 Brand kit (indirect inputs)

| # | Input | Req? | Consumed by | Today (field / gap) |
|---|---|---|---|---|
| 17 | **`brand_id`** | Optional `""` = unbranded | Pre-graph `_load_brand_kit_or_404` (`routes.py:65`) → palette override (`routes_agent.py:141-144`) + `state.brand_kit` → Agent 2 palette, Agent 3 logo/colors, Agent 4 | `AgentChatRequest.brand_id`; FE `brandId` prop |
| 18 | **Brand kit payload:** `brand_name`, `primary_hex`, `secondary_hex`, `font_family_preference`, `default_disclaimer`, `logo_file` | Optional (kit-level) | Palette override; Agent 3 renderer (logo watermark, fonts, disclaimer) | Created via **`POST /api/brand-kit`** (`routes_brand.py:131`), NOT in the chat request. FE passes only `brand_id`. |
| 19 | **"Logo must appear" / mandatory-element toggles** | **GAP** | Agent 3 watermarking (REQ-9.2) | **GAP: not collected** — logo is applied whenever a kit has one |

### 2.4 Output controls & session

| # | Input | Req? | Consumed by | Today (field / gap) |
|---|---|---|---|---|
| 20 | **`ratios`** (1:1 · 9:16 · 16:9 · A4) | Optional; default = all 4 | Agent 3 output formats | `AgentChatRequest.ratios` → `AdEngineState.ratios` → `canvas_builder.aspect_ratios`. **Honored:** a narrowed selection renders only the requested ratios; unknown/blank falls back to all four. |
| 21 | **`active_variant`** ("A" / "B") | Optional `"A"` | Agent 2 (`art_director.py:198-199`), Agent 3 (`canvas_builder.py:26-27`), Agent 4 (`compliance_critic.py:24-25`) | `AgentChatRequest.active_variant`; FE `activeVariant` prop |
| 22 | **`session_id`** | **Required** non-blank | Run correlation / SSE emitter | `AgentChatRequest.session_id`; FE `newSessionId()` |

### 2.5 Staged scene (EP-17)

| # | Input | Req? | Consumed by | Today (field / gap) |
|---|---|---|---|---|
| 23 | **`scene`** — family `{Studio, Kitchen, Nature, Desk, Festive}` + framing `{straight-on, flat-lay}` | Optional; default = **absent** (today's grounded cut-out) | Agent 3 design-decision layer resolves a staging plan (light angle + reflection strength) into `variant_spec.design_knobs.scene`; the Chromium engine injects `scene-<family>`, `--scene-image`, `--scene-light-angle`, `--reflection-strength` through the existing R8 channel | `AgentChatRequest.scene` (`{"family": ..., "framing": ...}`) → `AdEngineState.scene`. **UI gap: not collected yet.** Absent scene, an unknown family or a missing plate degrades to today's render and never fails the run (REQ-17.1 AC1/AC5). |

---

## 3. Gaps summary

**Collected but broken / unused**
- **`ratios` (#20)** — fixed: the selection now reaches `canvas_builder` and the render set is narrowed.
- **`scene` (#23)** — accepted by the API and wired to the render layer, but **no UI control** collects it yet.
- **`offer_objective` (#8)** — a real `AgentChatRequest` field with no UI control; reachable only by folding the chat message.

**Not collected at all (product gaps)** — ranked in §4:
- Campaign goal/objective type (#9), discount/price (#10), explicit CTA (#11), audience/segment (#12), region/locale/currency/language (#13), tone/style (#14), design archetype (#15), per-campaign disclaimer (#16), mandatory-element toggles (#19).

**Inference today** — audience, tone, USP, moodboard and value props are all **derived by Agent 1** (`market_intelligence.py:46-58`) rather than user-seeded. This is acceptable as a default but means the user has no control knob.

**Strategy layer (§1A)** — the intent fields a human designer sets first. S1/S2/S6 map onto #12/#14/#17 above; **S3 (hero feature), S4 (viewing context) and S5 (eye-path order)** are the newly named gaps this research surfaces — they steer Agent 1 framing and Agent 2 hierarchy but have no user-facing input today.

---

## 4. Prioritized "add this input next"

Ordered by ratio of user-visible quality gain to collection cost.

1. **Campaign goal / objective type** (#9) — a 4-value enum; the single highest-leverage *new* field. Drives angle weighting in Agent 2 and framing in Agent 1.
2. **Discount / price + explicit CTA** (#10, #11) — sellers always know these; today the poster invents `discount_tag`/`cta_text`, which is the most likely source of "wrong copy."
3. **Audience / segment + region/locale** (#12, #13) — seeds Agent 1 instead of inferring; also fixes currency/language in price and copy.
4. **Design archetype selector** (#15) — REQ-4.3 already supports 4 archetypes in `layout_adapter`; exposing one dropdown unlocks the feature with zero backend change.
5. **Fix `ratios` pass-through** (#20) — **done**: `ratios` is wired into `AdEngineState` and honored by `canvas_builder`.
6. **Per-campaign disclaimer + mandatory-element toggles** (#16, #19) — legal/logo assurance for the agency segment (EP-9).
7. **Tone of voice / style** (#14) — override the inferred tone; lower priority while Agent 1 inference is acceptable.
8. **Surface `offer_objective` in the composer** (#8) — small UI change; removes reliance on message folding.

---

## 5. Proposed implementation shape (for Archimedes / BackNode — advisory only)

- Add the new scalar fields (#9, #11, #12, #13, #14, #15, #16) as **optional** keys on `AgentChatRequest` and `AdEngineState`, defaulting to today's behavior, so the change is additive and the conformance gate stays green.
- Fold the campaign goal + archetype into the Agent 1 prompt and pass the archetype to `layout_adapter`; pass explicit CTA/discount through to Agent 2 as overrides that win over templates.
- Wire `ratios` into `state` and replace the hardcoded list at `canvas_builder.py:48`.
- Nothing here is a PRD edit; this document is the contract for the subsequent PRD/contracts revision.

---

**Document Authority:** saved to `C:\Users\Pawan\Desktop\Cleo\docs\poster-input-spec.md`. No other file changed.
