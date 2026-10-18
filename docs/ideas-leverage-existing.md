# CLEO — Leveraging What We Already Built (Ideas v1)

**Document ID:** `CLEO-DOC-IDEA-004-LEVERAGE`
**Author:** Idea Bot (Ideation & Discovery Partner) — product/design/engineering lens
**Status:** Idea inventory for prioritization (spec/idea only — **no code changed**, nothing committed)
**Date:** 2026-10-18
**Project:** CLEO (`C:\Users\Pawan\Desktop\Cleo`) — root read: `docs\PRD-v1.md`, `docs\ARCHITECTURE-v1.md`, `docs\spec-chat-pipeline-v1.md`, and the live code under `backend\app\`.
**Pawan's ask (verbatim):** *"find new ideas on the things we are implemented, how to work with that"* — plus, from the same message, *"as most of the things are not working in frontend side as I am putting the input"* and *"what should all be the input of the user that should be taken before creating a product poster."*

> **Method.** Every idea below **reuses a named existing file, route, or state key** — this is not greenfield. Effort is a rough build estimate (S ≤ ~1 day, M ≈ 2–4 days, L ≈ 1 week+). The preliminary §2 friction map is read from code and **must be confirmed at runtime** before anyone treats it as a defect list.

---

## 1. What is already built (the inventory these ideas spend)

Verified against the tree on 2026-10-18:

| Capability | Where it lives |
|---|---|
| 4-agent cyclic pipeline (MI → AD → CB → Critic → rebuild loop) | `backend/app/agents/orchestrator.py` (`build_ad_engine_graph`, node ids `market_intel`, `art_director`, `canvas_builder`, `compliance_critic`; router `should_continue_loop`) |
| Shared run state (incl. **6-angle `variants`**, `active_variant`, multi-image `clean_image_paths`, `brand_kit`, `rendered_image_urls`) | `backend/app/agents/state.py` (`AdEngineState`) |
| Gemini streaming + honest live/fallback mode | `backend/app/llm/gemini.py` (`is_live`, `stream_completion`, `get_model_id`) |
| Locked SSE streaming chat (`CLEO-SSE-Chat-Pipeline/1`) | `backend/app/api/routes_agent.py` (`POST /api/agent/chat`), `backend/app/agent_runtime/emitter.py`, `backend/app/agent_runtime/nodes.py` |
| Chat column UI (context bar, step timeline, render card, composer, stop/retry) | `frontend/src/components/chat/AgentChatColumn.tsx` (+ `StepTimeline.tsx`, `RenderCard.tsx`, `ContextBar.tsx`, `Composer.tsx`, `chatTypes.ts`, `chatStream.ts`) |
| Classic single-shot generate + manifest writer | `backend/app/api/routes.py` (`POST /api/generate-ad`, `_write_run_manifest`, `POST /api/ingest-product`, `POST /api/ingest-url`, `POST /api/compliance-check`) |
| Brand Kit Vault (create/get, palette override, logo, disclaimer, font) | `backend/app/api/routes_brand.py` (`POST/GET /api/brand-kit`), `backend/app/db/orm.py` (`BrandKit`) |
| URL→Ad scraper (OpenGraph/JSON-LD, price/rating/discount, best image) | `backend/app/ingest_url.py` (`extract_product_metadata`, `download_product_image`) |
| CV tools: OKLab palette, contour gaze, WCAG multi-point, safe zones, saliency, typography | `backend/app/cv_tools/{color_palette,contour_gaze,wcag_contrast,collision_math,saliency_sim,typography_engine}.py` |
| Renderer + responsive layout + actuator | `backend/app/canva_engine/{renderer,layout_adapter}.py` (`_apply_layout_overrides`) |
| Frozen artifacts per run (4 PNGs + `manifest.json`) | `backend/static/renders/{run_id}/` |

**Consequence:** the pipeline is rich; the *front-end and the "second run"* are the thin parts. Almost every idea below turns a one-shot chat into something **repeatable, rememberable, or batchable** — exactly the leverage Pawan asked for.

---

## 2. Friction map — why "putting the input" may not work (read from code, confirm at runtime)

These are grounded in the code paths Pawan's message describes; they are the highest-leverage fixes because they unblock every idea below.

| # | Symptom | Likely cause (file:line) |
|---|---|---|
| F-1 | **URL import can't start a chat run** | `AgentChatColumn.hasUsableImage()` accepts `clean_image_url`, `clean_image_urls`, `raw_image_paths`, `raw_image_path` (`AgentChatColumn.tsx:52–61`), but `POST /api/ingest-url` returns **`raw_image_urls` + `clean_image_paths`** (paths), not any of those keys (`routes.py:390–402`). So after a URL import the guard reads false → "Add a product photo or URL first." **The URL path and the chat guard disagree on key names.** |
| F-2 | **Download after a chat run** | `App.handleDownload` reads `adData.rendered_images[...]` (`App.tsx:101–107`). The chat path **deliberately strips base64** — `run.completed.final = GenerateResponse minus rendered_images` (`routes_agent.py:95–110`, spec §5.7). So the classic download button has nothing to download after a chat turn (works only after `POST /api/generate-ad`). |
| F-3 | **Variant toggle "hidden"** | The 6-angle matrix and A/B state exist (`art_director.py` → `state["variants"]`, `active_variant`), but the studio only exposes the A/B value it was last handed. There is no visible control to switch it, so users think the feature is missing (it is idea **#1** below). |
| F-4 | **"Generate" vs "chat" are two different engines** | `App.handleGenerateAd` calls the **non-streaming** `POST /api/generate-ad` (`App.tsx:40–78`) while the chat column calls `POST /api/agent/chat`. They produce the same creative but populate state differently (F-2), so the two buttons feel inconsistent. |

**Recommendation (P0, before new ideas):** align the key contract and the two engines. Concretely: have `ingest-url` also return `clean_image_urls`/`raw_image_paths` aliases (or widen `hasUsableImage`), and route the header "Generate" through the streaming chat engine (or set `rendered_images` from fetched URLs on the client). This is a Frontline/BackNode change, not something this doc performs.

---

## 3. What inputs a poster run should collect (Pawan's second question)

The pipeline already **requires** and **accepts** specific fields; the product question is which of them the user should be *asked* for before pressing go. Split into three tiers:

### 3.1 Already supported today (map to real fields)

| Input | Request field | Source / who fills it |
|---|---|---|
| Product photos (≥1, up to 5) | `raw_image_paths`, `clean_image_paths` | `POST /api/ingest-product` (upload) or `POST /api/ingest-url` |
| Product name (required) | `product_name` | user; or scraped title |
| Palette | `palette_data` | ingest; or brand kit override |
| Subject box / gaze | `product_bbox` | ingest (CV) |
| Campaign brief (free text) | `message` → folded into `offer_objective`/`product_description` (`routes_agent.py:_fold_brief`) | composer |
| Offer / objective | `offer_objective` | user or brief |
| Description | `product_description` | user or scraped |
| Variant | `active_variant` (`"A"`/`"B"`) | user (currently hidden — F-3) |
| Brand lock | `brand_id` | `brandId` from Brand Kit Vault |
| Output ratios | `ratios` (defaults to all four) | composer/header |
| Session | `session_id` | client-generated |

### 3.2 Worth adding as explicit inputs (small, high value — see ideas)
- **Audience seed** (e.g. "new moms", "gamers") → folds into `offer_objective`/`message`; biases `market_intelligence`.
- **Offer / discount** (price, % off) → already scraped by `ingest_url.py` (`price_text`, `discount_pct`), currently **not surfaced as editable inputs** before a run.
- **Tone / angle preference** (which of the 6 angles to lead with) → maps to `active_variant`/`variants` (idea #1).
- **Single-ratio focus** → pass a one-item `ratios` list for faster loops (idea #3).
- **Brand theme preset** → `brand_id` + archetype (idea #8).

### 3.3 Missing entirely (candidates, larger)
- Design archetype selector (REQ-4.3 — `layout_adapter` has fonts/tokens but no archetype switch yet).
- Language / locale, legal-jurisdiction disclaimer, target platform priority (Meta vs TikTok vs print).
- Maximum text-density budget / "keep it minimal" preference.

**Minimum viable input set for a run:** one product image + a product name (+ the brief line). Everything else has a safe default. The product should never force the full list — it should **prefill from ingest and brand kit, then let the user override**.

---

## 4. The ideas (prioritized by value ÷ effort)

Ranked best-first. "Reuses" names the exact existing artifact.

| # | Idea | One-line pitch | Reuses (file / route / state) | Effort | Why it matters |
|---|---|---|---|---|---|
| **1** | **A/B & 6-angle variant revival** | Make the already-generated 6 ad angles switchable: re-render the active ratio for a chosen angle without re-running MI/AD. | `state["variants"]` (6 angles) + `active_variant` (`state.py`, `art_director.py`); re-render via `canvas_builder.py` / `adapt_layout_for_aspect_ratio`; existing A/B value in `App.tsx`/`ContextBar.tsx` | **S** | Fully built backend, hidden UI (F-3). Instant "more creatives" from one run — biggest value/effort win, REQ-3.2 already paid for. |
| **2** | **Offer / brief presets library** | Replace the blank composer with clickable brief templates ("Flash sale %", "New launch", "Review push", "Feature spotlight") that pre-fill the message. | `_fold_brief` (`routes_agent.py:80–92`) + `Composer.tsx` starter chips | **S** | Zero-backend. Turns a frozen input into a guided one; improves copy quality by steering `offer_objective`. |
| **3** | **Single-ratio fast loop** | "Just give me the 9:16" — pass a one-item `ratios` list so a run renders/quicker and the studio focuses. | `req.ratios` on `POST /api/agent/chat` (already parsed, `routes_agent.py:147`) + `canvas_builder.py` loop | **S** | The plumbing exists; only UI + honoring the list in the builder loop is needed. Big latency win for iteration-heavy users. |
| **4** | **Audience-seed re-run** | A re-run button + audience chip ("gamers", "new parents", "gift buyers") that seeds the brief and reruns the pipeline for a new persona. | `message`/`offer_objective` + `market_intelligence.py` (uses them directly) + `AgentChatColumn.handleSend` | **S** | Repeatable turns from the same asset — the core "campaign batches / audience seeds" ask, with no new agent. |
| **5** | **Critic-driven "Auto-Fix" action** | When `run.completed.is_approved:false`, offer one button that re-runs only the builder→critic loop with the actuator overrides already computed. | `compliance_critic.py` actuator + `layout_overrides`; graph rebuild edge (`orchestrator.py:8–15`); `_apply_layout_overrides` (`layout_adapter.py`) | **M** | Makes REQ-5.3 self-healing a *user* affordance; converts a "not approved" dead-end into one click. |
| **6** | **Campaign Batch Runner** | Queue N product URLs (or a CSV), run the pipeline per row, and land a comparison gallery. | `POST /api/ingest-url` + `POST /api/agent/chat` + `_write_run_manifest`; `ingest_url.download_product_image` | **M** | Turns the single-turn chat into the agency workflow the PRD targets (Segment B). Highest strategic ceiling. |
| **7** | **Run history + asset-reuse library** | List past runs (from their on-disk manifests) and reuse a prior product cutout/palette as the seed for a brand-new brief. | `_write_run_manifest` → `static/renders/{run_id}/manifest.json` (`routes.py:257–289`); clean PNGs in `static/uploads/` | **M** | The manifests already exist but are unread — free inventory. Enables "asset reuse" without re-uploading. |
| **8** | **Brand-locked theme presets** | Save a brand kit as a named "theme" and apply it in one toggle so every run is on-brand (colors, logo, font, disclaimer). | `routes_brand.py` + `BrandKit` ORM + `apply_brand_palette` + `layout_adapter` banner/disclaimer + `brand_id` on the request | **M** | REQ-9 is fully built end-to-end; this is mostly a selector + one persisted preset list. Brand-locked themes = the agency trust feature. |
| **9** | **Compliance audit artifact (client-ready proof)** | Export the critic's verdict as a shareable PNG/PDF audit card (score, WCAG, safe zones, density, saliency). | `compliance_report` in `run.completed.final` + `_write_run_manifest` + `cv_tools/wcag_contrast.py` output | **S–M** | The data already rides the wire; agencies need proof to sign off (PRD Segment B / parked Canva-Comments idea, done locally first). |
| **10** | **Multi-image carousel variants** | Use the multi-image state to render a carousel (one hero per product photo) instead of only the first. | `state["raw_image_paths"]`/`clean_image_paths` (already populated) + `canvas_builder.py` render loop + `color_palette.py` | **M** | The state already holds N images (`ingest-product` accepts up to 5); the builder just ignores all but the first. High media value, modest change. |
| **11** | **Saliency "attention check" card in chat** | Show a per-run heatmap/attention verdict as a chat step — "where the eye lands first". | `compliance_critic.compliance_report.saliency_eye_tracking` + `cv_tools/saliency_sim.py`; `StepTimeline.tsx` | **M** | REQ-11 data already computed each run; only visualization is missing. Differentiates quality claims. |
| **12** | **Gaze/orientation override input** | Let the user flip the product facing ("text left/right") before a run, seeding `gaze_direction`. | `product_bbox.gaze_direction` (`state.py`) consumed by `layout_adapter`; `cv_tools/contour_gaze.py` | **M** | Closes REQ-1.3's "let the art director place text opposite the subject" loop as a user control rather than a heuristic-only guess. |

### Quick priority cuts
- **Ship first (all S):** #1 variant revival, #2 brief presets, #3 single-ratio, #4 audience seed — four wins on almost no new backend.
- **Next (unlocks repeatability):** #5 auto-fix, #6 batch runner, #7 run history.
- **Then (trust/scale):** #8 brand themes, #9 audit export, #10 carousel, #11 saliency, #12 gaze override.

---

## 5. Tri-perspective check on the top 3

| Idea | Product (value) | Design (usability) | Engineering (feasibility) |
|---|---|---|---|
| **1. Variant revival** | 6 creatives from one run → immediate ad-testing matrix | A simple angle picker in `ContextBar`/`RenderCard`; no new flow | Backend already returns `variants`; re-render path exists in `canvas_builder` — lowest risk |
| **3. Single-ratio fast loop** | Faster iterations for story/reel-first sellers | A ratio focus toggle in the composer | `req.ratios` is parsed but not honored by the builder loop; small, contained change |
| **6. Batch runner** | The agency batch workflow is the PRD's differentiated segment | Needs a queue view + progress (reuses the step timeline) | Reuses chat route + manifest writer; main cost is orchestration + a batch UI |

---

## 6. Recommended next step
Have **Frontline + BackNode** resolve §2 (F-1/F-2 key-contract and dual-engine mismatch) and ship the four S-sized ideas (#1–#4) as one "repeatable runs" increment; then ProductMan can slot #6/#7/#8 into a sprint against the PRD. This doc changes **no** code and commits nothing.

---

*End of ideas-leverage-existing.md. Every idea cites an existing file/route/state key; effort and value are ranked in §4. Preliminary §2 items are code-read and require runtime confirmation.*
