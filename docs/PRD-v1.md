# CLEO — Product Requirements Document (PRD v2.0)

**Product:** CLEO — Autonomous Multi-Modal Advertisement Poster Studio  
**Document ID:** `CLEO-DOC-PRD-002`  
**Version:** 2.0 (Greenlit Release: Refinements, Discovery Epics & Multi-Sprint Roadmap)  
**Status:** Approved by Pawan → Released to Architecture & Engineering  
**Owner:** Vision (Lead Product Manager)  
**Date:** 2026-10-16  
**Baseline Stack:** Cyclic LangGraph Multi-Agent Orchestration + FastAPI (Python 3.11) Backend + React 19 / Vite Frontend + Canva Connect REST API  
**Target Repository:** `C:\Users\Pawan\Desktop\Cleo`  

> **Executive Change Summary (v1.1 → v2.0):**  
> Following Pawan's greenlight on ideation (`docs/feature-ideation-v1.md`) and benchmark research findings (`docs/research-ideas-v1.md`), PRD v2.0 formally upgrades the CLEO product requirements baseline:
> 1. **Core CV Algorithm Refinements:** Upgrades background matting to **BiRefNet / IS-Net** (sub-pixel alpha feathering for hair/glassware, ~0.816 mIoU), introduces **Contour Moment Inertia Gaze Estimation** (replacing naive midpoint heuristics), migrates color extraction to **OKLab / Delta-E Perceptual Color Harmonies**, and institutes **Multi-Point Gradient WCAG AA Contrast Auditing**.
> 2. **P0 Self-Correction Actuator Defect Fix:** Resolves the critical open-loop bug in `compliance_critic.py` by specifying an explicit `layout_overrides` schema in `variant_spec`, closing the feedback loop into `layout_adapter.py` and `canvas_builder.py`.
> 3. **Typography & Archetypes:** Bundles commercial-grade Google Fonts (`Plus Jakarta Sans`, `Playfair Display`, `Outfit`, `JetBrains Mono`), introduces automated word-wrapping and dynamic font relaxation, and establishes 4 curated **Visual Design Archetypes** (Clean D2C Modern, Luxury Editorial, High-Impact Retail, Neo-Brutalist).
> 4. **Dynamic Ad Psychology Matrix:** Expands copy generation from binary A/B variants into a **6-Angle Marketing Matrix** (Social Proof, Problem/Agitate, Feature Highlight, Direct Urgency, Lifestyle/Identity, Value Comparison) rooted in AIDA and PAS frameworks.
> 5. **New Strategic Capabilities:** Adds **Brand Kit Vault & Logo Watermarking**, **1-Click URL-to-Ad Ingestion** (Shopify, Amazon, Etsy, WooCommerce), **Real OpenCV Visual Saliency & Heatmap Overlays**, and Canva Connect **Folders & Comments API integration**.
> 6. **Canva Evolution Roadmap:** Solidifies **Model (b) Asset-Upload** as the rock-solid v1 production baseline, and establishes the phased implementation of **Model (a) Brand Template Autofill** behind the existing `PublishStrategy` interface for editable Canva native designs.

---

## ⚠️ AS-BUILT ADDENDUM (2026-10-24) — read before this document's v2.0 scope

The working product has evolved beyond the v2.0 scope above. Where this PRD and the code differ,
**the code and `README.md` are truth**; the deltas:

1. **Prompt-based operation is the core flow.** User inputs (photo + brief fields) plus the
   deterministic CV outputs are assembled into a base prompt; each of the four agents refines the
   slice of that prompt owned by its role (intel → audience/USP/tone/value props; art director →
   copy, angles, archetypes, badges; canvas builder → execution/layout; critic → audit + fix).
2. **Canva Connect publishing is PARKED.** The v1 integration and its contract live in
   `_parked/canva/`. §5/§Canva roadmap items are frozen, not active. Renders are served by the
   application itself (`/static/renders/{run_id}/iter{N}/…`).
3. **Rendering moved to CLEO-owned engines:** Pillow compositor (default, byte-identical to the
   original renderer) and opt-in headless-Chromium HTML rendering bound to the six frozen poster
   templates under `templates/` with the decision layer (`ARCHITECTURE-render-v2.md` is the real
   reference for this subsystem).
4. **AI image generation runs through Google Flow** (browser-automation based), optional and
   degrading to `_scene-plates` backgrounds — not through any paid API.
5. **A standalone-agent surface exists** (`backend/app/agents/standalone/`): the four agents also
   ship as self-contained, individually runnable modules (own card/prompt/CLI), defaulting to
   `gemini-3.5-flash-lite` (highest free-tier allocation) with no LangSmith / no-external-platform
   dependencies and deterministic fallbacks everywhere (D-10).

---

## 1. Executive Summary & Product Vision

CLEO is an autonomous multi-modal advertisement poster studio designed to eliminate the two primary barriers for solo sellers, e-commerce brands, and performance marketing agencies: the prohibitive cost/turnaround time of professional graphic designers and the guesswork of unverified ad layouts.

CLEO ingests a raw product photo or e-commerce listing URL, deterministically isolates the subject with sub-pixel alpha matting, extracts perceptual color harmonies in OKLab color space, and executes a 4-agent LangGraph workflow. The pipeline synthesizes research-backed copy across 6 psychological frameworks, dynamically arranges responsive layouts across four core aspect ratios (`1:1`, `9:16`, `16:9`, `A4`) using professional typography tokens, and subjects every draft to rigorous compliance audits (multi-point WCAG contrast, asymmetric platform safe zones, glyph text density, and visual saliency). If an asset fails compliance, a self-correction actuator recalculates layout coordinates and mutates parameters in a closed feedback loop.

Upon approval, the creative is automatically provisioned into the user's connected Canva account via the Canva Connect REST API—organized neatly in dedicated campaign folders and annotated with verifiable compliance audit summaries.

---

## 2. Key Stakeholders & Governance

| Name | Role | Responsibilities |
|---|---|---|
| **Pawan** | Product Owner & Sponsor | Final scope authorization, Canva plan strategy, release sign-off. |
| **Vision (ProductMan)** | Lead Product Manager | PRD ownership, user stories, acceptance criteria, Agile prioritization. |
| **Archimedes** | System Architect | Architectural blueprints (`ARCHITECTURE-v1.md`), API contract governance (`api-contract-v1.md`), technical feasibility. |
| **BackNode** | Lead Backend Engineer | FastAPI services, LangGraph state machine, CV tools, Canva Connect client implementation. |
| **Frontline** | Lead Frontend Engineer | React 19 UI, Mixboard studio, responsive matrix viewer, safe-zone overlays, heatmap visualizations. |
| **Pixel** | Lead UI/UX Designer | Design token specifications, Google font pairings, typography hierarchy, studio ergonomics. |
| **Inspector** | Lead QA Engineer | Test automation, contract conformance gate, adversarial edge-case verification. |

---

## 3. Background, Industry Benchmarks & Problem Statement

### 3.1 The Industry Dilemma
Solo sellers and digital marketing agencies produce dozens of ad creatives weekly across multiple aspect ratios. Existing workflows force a compromise between:
1. **Manual Design (Canva / Photoshop):** High human effort, repetitive manual resizing, frequent contrast errors, and accidental placement in mobile UI blind spots.
2. **Template Automation (Dynamic Creative Tools):** Stiff, robotic layouts that paste unformatted text over stock templates without subject awareness, resulting in overlapping text, awkward crops, and visually clashing color combinations.

### 3.2 SOTA Competitive Landscape (2024–2026)
| Capability / Benchmark | CLEO (Baseline v1.0) | Industry SOTA (AdCreative.ai / Meta Advantage+ / Firefly) | CLEO Target (PRD v2.0) |
|---|---|---|---|
| **Background Isolation** | `rembg` (U2-Net, 2020) (~0.707 mIoU) | BiRefNet / RMBG-2.0 (~0.816–0.85 mIoU, sub-pixel matting) | BiRefNet / IS-Net (`rembg` session) |
| **Subject Orientation** | Naive horizontal midpoint (`mid_x > w/2`) | Contour moment analysis / Visual grounding | Contour Moment Inertia (`cv2.moments`) |
| **Color Harmonies** | Euclidean RGB K-Means | CIELAB / OKLab Delta-E perceptual clustering | OKLab clustering + Harmonic gradients |
| **Design Compliance** | WCAG 2.1 (top stop only) + static margins | Dynamic platform safe zones (TikTok/Reels rails) + APCA | Multi-point gradient WCAG + Asymmetric rails |
| **Self-Correction** | Open-loop logging (actuator bug) | Closed-loop parameter mutation & relaxation | Closed-loop `layout_overrides` state mutation |
| **Typography** | Default system bitmap text | Bundled typography tokens + dynamic line wrapping | Google Fonts + Dynamic Word Wrapping & Scaling |
| **Creative Diversity** | Binary A/B (Feature vs Urgency) | Multi-angle Dynamic Creative Optimization (DCO) | 6-Angle Campaign Psychology Matrix |
| **Canva Handoff** | Flat PNG in root drive (Model b) | Deep cloud workspace sync (Folders, Comments, Templates) | Model (b) + Folders + Comments + Model (a) Autofill |

---

## 4. Objectives & SMART Key Results

**Core Objective:** Empower any seller or marketer to convert a raw product photo or URL into a set of 4 verified, platform-safe, on-brand ad creatives and publish them directly into Canva within 30 seconds.

### Key Results (SMART)
- **KR1 (Visual Quality & Diversity):** 100% of approved creatives utilize bundled Google Fonts with dynamic word wrapping, zero text-on-product collisions, and zero text truncation across all 4 ratios (`1:1`, `9:16`, `16:9`, `A4`).
- **KR2 (Closed-Loop Self-Healing):** The self-correction loop resolves at least 85% of initial compliance failures (contrast, text-density, safe-zone) automatically within <=3 iterations, achieving a final compliance score >=0.85.
- **KR3 (Frictionless Onboarding):** A user can ingest a live Shopify, Amazon, or Etsy URL and produce four approved creatives in <25 seconds without manually uploading files or re-typing product specs.
- **KR4 (Canva Ecosystem Maturity):** 100% of published campaigns land in an organized Canva folder (`CLEO Ad Studio / {Product Name}`) with an automated compliance audit comment attached via Canva Connect APIs.
- **KR5 (Quality & Stability Gate):** 100% test pass rate across unit, integration, and contract conformance suites (`test_contract_conformance.py`), maintaining zero drift against `docs/api-contract-v1.md`.

---

## 5. Market Segments & User Personas

### Segment A: Solo Direct-to-Consumer (D2C) Seller & Creator
- **Profile:** Small online boutique owner or Amazon/Shopify seller managing advertising single-handedly.
- **Pain Point:** Cannot afford a dedicated agency; using Canva templates manually takes hours and leads to misaligned text, bad contrast, and cropped platform overlays on mobile.
- **Job to Be Done:** *"When I launch a new product, I want to paste my product link or drop a phone snapshot and immediately get 4 platform-ready, perfectly-sized ads inside my Canva account, so I can launch campaigns without looking amateurish."*

### Segment B: Freelance Performance Marketer & Growth Agency
- **Profile:** Media buyer or creative strategist managing ad spend across multiple clients on Meta, TikTok, and Google.
- **Pain Point:** Creative fatigue requires testing 10+ new visual angles weekly. Clients demand Brand Kit compliance (exact fonts, brand colors, watermarked logos) and proof of quality before signing off.
- **Job to Be Done:** *"When I produce creative batches for client campaigns, I want to generate diverse psychological angles that strictly respect client brand kits, pass compliance audits, and land in organized client Canva folders with verifiable audit comments."*

---

## 6. Value Propositions (6-Part JTBD Framework)

### 6.1 Solo D2C Seller
- **Who:** A solo merchant selling apparel, beauty, or gadgets online.
- **Why:** Needs high-converting ad creatives across multiple platforms but lacks graphic design skills and design budget.
- **What Before:** Manually cropping photos in mobile apps, pasting text over templates, frequently suffering ad rejection or poor conversion due to illegible text or obscured CTAs.
- **How:** CLEO isolates the product, applies professional typography tokens, ensures platform safe zones, and generates 4 ready-to-run sizes published directly to Canva.
- **What After:** Ships studio-quality ad campaigns in seconds with verifiable legibility and mobile safety.
- **Positioning Statement:** *For solo merchants without a design team, CLEO is the autonomous ad studio that turns raw photos into verified, platform-ready ads inside Canva with zero design guesswork.*

### 6.2 Freelance Performance Marketer & Agency
- **Who:** Digital marketer managing multiple client ad accounts.
- **Why:** Needs rapid creative volume to combat ad fatigue while maintaining strict client brand governance.
- **What Before:** Manually briefing freelance designers or spending hours tweaking layouts per client brand kit.
- **How:** CLEO ingests client brand kits, generates 6 distinct psychological hooks simultaneously, computes OpenCV visual saliency, and delivers organized Canva project folders with pinned audit comments.
- **What After:** Scales weekly creative output 10x while presenting clients with auditable compliance reports and organized Canva workspaces.
- **Positioning Statement:** *For performance marketing agencies, CLEO is the high-velocity creative production pipeline that turns product URLs into Brand-Kit-compliant, multi-angle ad matrices with auditable quality assurance.*

---

## 7. System Architecture & Cyclic Workflow Integration

CLEO operates as a cyclic LangGraph state machine governed by `AdEngineState`. The state machine guarantees deterministic preprocessing, creative generation, automated compliance auditing, and self-correction.

```mermaid
graph TD
    subgraph Ingestion_CV [EP-1 & EP-10: Ingestion & CV Preprocessing]
        URL[1-Click URL Ingestion REQ-10.1] --> SEG[BiRefNet / IS-Net Matting REQ-1.2]
        UPLOAD[Direct Photo Upload REQ-1.1] --> SEG
        BRAND[Brand Kit Vault REQ-9.1] --> COLOR
        SEG --> GAZE[Contour Moment Inertia Gaze REQ-1.3]
        SEG --> COLOR[OKLab Perceptual Harmonies REQ-1.4]
    end

    subgraph LangGraph_Loop [Cyclic Multi-Agent Orchestration]
        INTEL[Agent 1: Market Intelligence & Frameworks REQ-2.1 / 2.2] --> ART[Agent 2: Art Director & 6-Angle Matrix REQ-3.1 / 3.2]
        ART --> CANVAS[Agent 3: Canvas Builder & Archetypes REQ-4.1 / 4.3]
        CANVAS --> CRITIC[Agent 4: Compliance Critic REQ-5.1 / 5.2]
        CRITIC -- "Score < 0.85 & Iter < 3: Mutate layout_overrides (REQ-5.3)" --> CANVAS
    end

    subgraph Delivery [EP-6, EP-8, EP-12, EP-13: Review & Publish]
        CRITIC -- "Approved: Score >= 0.85 or Exhausted" --> STUDIO[Studio Matrix View & Download REQ-6.1 / 6.2]
        STUDIO --> CANVA_B[Canva Connect Model b: Asset Upload REQ-8.2]
        STUDIO --> CANVA_A[Canva Connect Model a: Autofill REQ-13.2]
        CANVA_B --> FOLDERS[Canva Folders & Comments API REQ-12.1 / 12.2]
        CANVA_A --> FOLDERS
    end

    GAZE --> INTEL
    COLOR --> ART
```

### 7.1 The Self-Correction Actuator Architecture (Fixing the P0 Defect)
In the baseline implementation, the compliance critic identified layout failures (excess text density, safe-zone collision) but only appended textual messages to `self_correction_logs`. It never updated the layout geometry, resulting in an open-loop failure.

**PRD v2.0 Mandate (REQ-5.3):**
1. `variant_spec` is extended to include a formal `layout_overrides` dictionary:
   ```json
   {
     "headline_font_scale": 0.85,
     "headline_y_offset_px": 25,
     "clamp_right_rail": true,
     "enforce_text_color_hex": "#FFFFFF"
   }
   ```
2. When `run_compliance_critic_agent` detects a violation:
   - Density failure (>20%): Sets `headline_font_scale = current * 0.85`.
   - Safe-zone failure: Injects calculated `headline_y_offset_px` or `clamp_right_rail = true`.
   - Contrast failure (<4.5:1): Overwrites `enforce_text_color_hex` with auditor's suggested high-contrast hex.
3. `canvas_builder.py` and `layout_adapter.py` inspect `layout_overrides` and apply geometric offsets and scaling before executing the Pillow render pass.

---

## 8. Prioritized Epics & User Stories

Requirements are classified by strict priority tiers:
- **P0 (Critical / Baseline):** Immediate sprint blockers, core stability, bug fixes, and non-negotiable v1 deliverables.
- **P1 (High Value / Sprint 1-2):** Algorithmic refinements, creative variety, typographic elevation, and frictionless onboarding.
- **P2 (Strategic / Sprint 2-3):** Advanced Canva ecosystem (Folders, Comments, Model a Autofill), brand kit governance, and predictive heatmaps.
- **P3 (Future Horizon / Deferred):** Multi-language transcreation, direct ad network syndication, video/animated creatives.

---

### EP-1: Ingestion & Next-Gen Computer Vision Preprocessing

#### REQ-1.1: Multi-Image Product Ingestion [P0]
*As a user, I want to upload one or more high-resolution product photos so that CLEO has raw visual assets to process.*
- **AC1:** `POST /api/ingest-product` accepts multi-part form data with up to 5 image files (`.png`, `.jpg`, `.jpeg`, `.webp`, up to 15MB each) and a required `product_name`.
- **AC2:** If zero images are uploaded, the endpoint immediately returns HTTP 400 with an actionable JSON error message (`"At least one product image is required."`).
- **AC3:** The response returns parallel lists: `raw_image_paths`, `clean_image_paths`, `all_bboxes`, and a single unified `palette_data` block derived from the primary image.
- **AC4:** Legacy single-image response keys (`raw_image_url`, `clean_image_url`, `clean_image_path`) are populated for backward compatibility with existing frontends.

#### REQ-1.2: Next-Gen Sub-Pixel Alpha Matting (BiRefNet / IS-Net) [P1]
*As a marketer, I want transparent product cutouts with clean, soft edges so that hair, glassware, and fine details look natural against ad backgrounds.*
- **AC1:** The segmentation engine initializes `rembg.new_session("birefnet-general")` (or falls back dynamically to `isnet-general-use` if host RAM is constrained <4GB).
- **AC2:** Generates an 8-bit alpha channel with edge anti-aliasing; benchmark mean Intersection over Union (mIoU) on standard product test sets must exceed 0.80 (compared to legacy U2-Net 0.707).
- **AC3:** If the primary neural model fails or times out (>12s), the system automatically falls back to an adaptive edge-preserving thresholding pass without crashing the ingestion run.
- **AC4:** Clean segmented PNGs are saved to `backend/static/uploads/` with a UUID-based filename.

#### REQ-1.3: Contour Moment Inertia & Gaze Orientation [P1]
*As an art director, I want the system to understand the true physical orientation of my product so that headline text is placed opposite the product's focal direction.*
- **AC1:** Replaces the naive horizontal coordinate check (`mid_x > width/2`) with contour moment inertia analysis using `cv2.moments` and `cv2.minAreaRect` on the segmented alpha mask.
- **AC2:** Computes the primary orientation vector; classifies `gaze_direction` into `"left"`, `"right"`, or `"center"` based on directional mass distribution and principal axis angle.
- **AC3:** If an LLM key is configured, a 1-shot vision prompt validates orientation for ambiguous asymmetric products (e.g. running shoes, spray bottles).
- **AC4:** The resolved `gaze_direction` is passed into `AdEngineState` and used by `layout_adapter.py` to balance visual weight.

#### REQ-1.4: Perceptual Color Extraction & OKLab Color Harmonies [P1]
*As a designer, I want brand palettes extracted in a perceptually balanced color space so that generated background gradients never appear muddy, desaturated, or jarring.*
- **AC1:** K-Means clustering is performed in CIELAB or OKLab perceptual color space rather than raw Euclidean RGB space.
- **AC2:** Generates 5 distinct color tokens: `dominant_hex`, `accent_hex`, `complementary_hex`, `background_start_hex`, and `background_end_hex`.
- **AC3:** Color harmonies (Split-Complementary, Triadic, or Analogous) are calculated using delta-E (CIE2000) distances, guaranteeing a minimum chromatic contrast between product and backdrop.
- **AC4:** Outputs a recommended default text color (`#FFFFFF` or `#111827`) achieving a mathematical minimum contrast of 4.5:1 against the computed gradient midpoint.

---

### EP-2: Market Intelligence & Psychological Angles

#### REQ-2.1: Structured Market Intelligence Synthesis [P0]
*As a marketer, I want CLEO to infer audience demographics, USP, and brand positioning from the product name and description.*
- **AC1:** Ingests `product_name`, optional `product_description`, and `palette_data`; invokes Google Gemini (or deterministic offline rule-engine when no key is present).
- **AC2:** Returns a strictly validated Pydantic model containing: `target_audience`, `core_usp`, `moodboard_keywords` (min 3), `tone_of_voice`, and `key_value_props` (exactly 3).
- **AC3:** Deterministic fallback fills all fields with sensible category-based defaults when offline (zero empty strings, zero crashes).

#### REQ-2.2: Marketing Framework Prompts (AIDA / PAS / BAB) [P1]
*As a growth marketer, I want copywriting structured according to verified direct-response advertising methodologies.*
- **AC1:** Market Intelligence engine formats marketing insights into structured direct-response frameworks: Attention-Interest-Desire-Action (AIDA) and Problem-Agitate-Solution (PAS).
- **AC2:** Outputs distinct headline hooks focused on (1) customer pain point, (2) aspirational transformation, and (3) social validation.

---

### EP-3: Art Direction & Dynamic Ad Psychology Matrix

#### REQ-3.1: Binary Variant Generation Baseline (Feature vs Urgency) [P0]
*As a seller, I want two distinct creative copy treatments so that I can compare functional and promotional angles.*
- **AC1:** Generates `variant_a_spec` (Feature-focused) and `variant_b_spec` (Urgency/Offer-focused).
- **AC2:** Each spec contains: `headline`, `subtext`, `discount_tag`, `cta_text`, `bg_gradient`, `text_color`, `accent_color`, and `visual_hierarchy` (`"F-pattern"` vs `"Z-pattern"`).
- **AC3:** Bounded copy lengths: `headline` <= 50 chars, `subtext` <= 90 chars, `discount_tag` <= 25 chars, `cta_text` <= 20 chars.

#### REQ-3.2: 6-Angle Campaign Psychology Matrix [P1]
*As a performance advertiser, I want 6 research-backed psychological ad angles generated simultaneously so that I can deploy full testing matrices on paid channels.*
- **AC1:** Art Director agent generates a dictionary of 6 distinct variants:
  1. `social_proof`: Review/rating hook + 5-star customer endorsement.
  2. `problem_agitation`: Direct agitation of the customer's friction point.
  3. `feature_breakdown`: Technical specifications and quality craftsmanship.
  4. `direct_urgency`: Limited-time flash discount, scarcity badge, active CTA.
  5. `lifestyle_identity`: Status elevation, aesthetic belonging, emotive tagline.
  6. `value_comparison`: "Why settle for X when you can experience Y?"
- **AC2:** In offline mode (no LLM key), rule-based templates populate all 6 angles deterministically from product tokens.
- **AC3:** State schema stores `variants: dict[str, VariantSpec]` allowing the frontend to switch between any of the 6 angles seamlessly.

---

### EP-4: Responsive Canvas Rendering, Typography & Archetypes

#### REQ-4.1: Four Target Aspect Ratios (Non-Stretch Responsive Layout) [P0]
*As a creator, I want my creative rendered across standard social and print dimensions without stretching or cropping essential content.*
- **AC1:** Renders preview images for exactly four formats:
  - `1:1` Square Feed (1080 x 1080 px)
  - `9:16` Vertical Story / Reels / TikTok (1080 x 1920 px)
  - `16:9` Landscape Banner / Display (1920 x 1080 px)
  - `A4` High-Res Print Poster (1240 x 1754 px at 150 DPI)
- **AC2:** Bounding boxes, margins, and typography sizes are adapted responsively per aspect ratio; image assets preserve aspect ratios without anamorphic distortion.
- **AC3:** Outputs are returned as base64 data URLs for immediate frontend rendering, and saved as lossless PNGs under `backend/static/renders/`.

#### REQ-4.2: Advanced Typographic Engine with Dynamic Font Sizing [P0]
*As a designer, I want clean typography with automated line wrapping and font scaling so that copy never clips or collides regardless of text length.*
- **AC1:** Bundles open-source Google Font families locally under `backend/static/fonts/` (`Plus Jakarta Sans`, `Playfair Display`, `Outfit`, `JetBrains Mono`).
- **AC2:** Implements automated greedy word-wrapping based on bounding box width and Pillow `draw.textbbox()` calculations.
- **AC3:** Dynamic font relaxation: if wrapped text height exceeds the element's allotted vertical bounding box, font size is iteratively scaled down in 2pt increments until it fits safely.
- **AC4:** Supports styled design tokens: letter spacing (kerning), explicit line-height multiplier, text drop-shadows, and pill badge containers.

#### REQ-4.3: Curated Visual Design Archetypes [P1]
*As an agency user, I want to choose from curated design archetypes so that the poster's aesthetic matches my brand's industry vertical.*
- **AC1:** Supports 4 selectable visual archetypes in `layout_adapter.py`:
  - **Clean D2C Modern:** Sans-serif (`Plus Jakarta Sans`), minimalist pill badges, crisp white typography, spacious composition.
  - **Luxury Editorial:** Serif headline (`Playfair Display`), muted gold accents, generous letter spacing, elegant borders.
  - **High-Impact Retail:** Bold condensed (`Outfit` Bold), dynamic discount badges, high-contrast urgency CTA.
  - **Neo-Brutalist:** Monospaced accents (`JetBrains Mono`), heavy dark borders, offset drop-shadow blocks, vibrant electric highlights.
- **AC2:** Switching the active archetype updates font assignments, container styles, and padding tokens without re-running upstream intelligence agents.

---

### EP-5: Compliance, Multi-Point Auditing & Closed-Loop Self-Correction

#### REQ-5.1: Multi-Point Gradient WCAG 2.1 AA Contrast Auditing [P0]
*As a brand manager, I want text contrast verified against the actual local background so that copy is guaranteed readable across complex gradients.*
- **AC1:** Computes relative luminance per WCAG 2.1 specifications ($L = 0.2126R + 0.7152G + 0.0722B$).
- **AC2:** Rather than evaluating only the top gradient stop (`bg_gradient[0]`), the auditor samples background colors at the top, center, and bottom bounds of the text bounding box.
- **AC3:** Normal body text (<18pt) requires a minimum 4.5:1 contrast ratio across all sample points; large text (>=18pt or bold >=14pt) requires at least 3.0:1.
- **AC4:** If contrast fails, the auditor calculates the optimal alternative text color (`#FFFFFF` or `#000000`) and logs a specific violation report.

#### REQ-5.2: Asymmetric Platform UI Safe Zones & Glyph Text Density [P1]
*As a media buyer, I want 9:16 vertical ads audited against TikTok and Instagram Reels UI elements so that buttons and captions never obscure my headline or CTA.*
- **AC1:** Enforces asymmetric safe margins for `9:16` vertical video feeds:
  - Top header margin: 15% (profile and search controls).
  - Bottom caption & audio margin: 20% (caption text and music disc).
  - Right-rail action margin: 18% between Y=40% and Y=80% (like, comment, share, bookmark icons).
  - Left margin: 8% buffer.
- **AC2:** Calculates text density using glyph-level bounding box coverage; flags any creative exceeding 20% total canvas coverage with an advisory warning.
- **AC3:** Violations produce actionable coordinate translation offsets for the self-correction loop.

#### REQ-5.3: Closed-Loop Self-Correction Actuator Defect Fix [P0]
*As a system engineer, I want the compliance critic to actively mutate layout parameters during self-correction loops so that failing drafts are genuinely repaired.*
- **AC1:** Eliminates the open-loop logging bug. When density, contrast, or safe-zone checks fail, `compliance_critic.py` injects a concrete `layout_overrides` dictionary into `variant_spec`:
  - Density failure: reduces `headline_font_scale` (e.g. `0.85`), triggers word-wrap recalculation.
  - Safe-zone failure: injects `headline_y_offset_px` or clamps X coordinates away from the right-rail margin.
  - Contrast failure: mutates `text_color` to the auditor's recommended high-contrast hex.
- **AC2:** `layout_adapter.py` reads `variant_spec["layout_overrides"]` and applies transformations prior to re-rendering.
- **AC3:** The LangGraph loop re-evaluates the repaired canvas on iteration 2 and 3; if `overall_score >= 0.85`, it sets `is_approved = True` and terminates successfully.
- **AC4:** All parameter mutations, pre-fix scores, and post-fix scores are recorded in `self_correction_logs`.

#### REQ-5.4: Standalone Contrast & Compliance Verification API [P1]
*As a developer, I want an isolated compliance verification endpoint so that frontend components and CI pipelines can test color pairs and layouts independently.*
- **AC1:** `POST /api/compliance-check` accepts `foreground_hex`, `background_hex`, optional `font_size_pt`, and optional `is_bold`.
- **AC2:** Returns HTTP 200 with JSON payload: `contrast_ratio`, `wcag_aa_pass`, `wcag_aaa_pass`, `recommended_color`, and `apca_score`.

---

### EP-6: Studio Review, Variant Switching & Format Controls

#### REQ-6.1: Interactive Matrix View & Dynamic Variant Regeneration [P0]
*As a creator, I want a unified studio dashboard where I can toggle between aspect ratios and creative angles instantly.*
- **AC1:** Studio UI displays tabbed navigation across all four aspect ratios (`1:1`, `9:16`, `16:9`, `A4`) and active copy variants.
- **AC2:** Switching the active variant updates the displayed canvas in <150ms without re-running upstream segmentation or market intelligence.
- **AC3:** Displays the compliance score badge (green >=0.85, yellow 0.70–0.84, red <0.70) with expandable breakdown for WCAG, safe zones, text density, and saliency.

#### REQ-6.2: High-Resolution Asset Export & Download [P0]
*As a marketer, I want to download production-grade PNG files directly to my local drive.*
- **AC1:** Download action downloads the full-resolution uncompressed PNG for the currently active aspect ratio.
- **AC2:** Filename follows a structured convention: `{product_name}_{variant_id}_{aspect_ratio}_{timestamp}.png`.
- **AC3:** Action is disabled with a clear loading spinner while generation is in progress.

---

### EP-7: Platform Foundations, API Contract & Quality Gates

#### REQ-7.1: Versioned OpenAPI / REST Contract Conformance [P0]
*As a software engineer, I want a strictly typed, versioned API contract so that frontend and backend services integrate seamlessly without drift.*
- **AC1:** All endpoint schemas (`/api/ingest-product`, `/api/generate-ad`, `/api/compliance-check`, `/api/canva/*`) are formally specified in `docs/api-contract-v1.md`.
- **AC2:** Automated contract conformance gate (`pytest backend/tests/test_contract_conformance.py`) asserts that live FastAPI routes, Pydantic models, and response codes match documentation with 0 errors.

#### REQ-7.2: Comprehensive Automated Test Suite & CI Gate [P0]
*As QA, I want regression and adversarial test suites covering the entire pipeline so that breaking changes are caught automatically.*
- **AC1:** Unit test coverage across all CV tools (segmentation fallback, OKLab color palette, collision math, WCAG contrast).
- **AC2:** LangGraph cyclic integration test asserting that the self-correction loop terminates within <=3 cycles and produces valid approved outputs.
- **AC3:** Mocked Canva Connect API test suite verifying OAuth PKCE handshake, asset upload, design creation, and error handling.
- **AC4:** Full test suite executes via standard single command: `pytest backend/tests/`.

#### REQ-7.3: API Gateway & Authentication Boundary [P2]
*As an operator, I want API endpoints protected so that unauthorized clients cannot abuse GPU/CPU resources.*
- **AC1:** API endpoints require a bearer API key header (`X-CLEO-API-KEY`) when deployed in multi-user/production environments.
- **AC2:** CORS headers restrict allowed origins from wildcard `*` to configured frontend domains.

---

### EP-8: Canva Connect Integration — Model (b) Asset-Upload Baseline

> **⚠ DEFERRED / parked out of the active project (Pawan, 2026-10-17):** EP-8 (REQ-8.1, REQ-8.2, REQ-8.3, REQ-8.4) and the Canva Connect publish path are removed from the active codebase and parked, reversible, under `_parked/canva/`. The requirement text below is retained unchanged for future reactivation. The active contract (`docs/api-contract-v1.md`) no longer covers these endpoints.

#### REQ-8.1: Canva OAuth 2.0 PKCE Authorization & Token Lifecycle [P0]
*As a user, I want to securely connect my Canva account using standard OAuth so that CLEO can publish designs on my behalf.*
- **AC1:** Initiates Canva OAuth 2.0 Authorization Code flow with Proof Key for Code Exchange (PKCE, SHA-256 code challenge).
- **AC2:** Requests minimal requisite scopes: `design:content:write`, `design:content:read`, `asset:write`, `asset:read`.
- **AC3:** Stores access and refresh tokens encrypted server-side; tokens are never exposed in browser URLs, local storage, or frontend responses.
- **AC4:** UI clearly displays connection status: `Connected`, `Not Connected`, `Token Expired`, or `Access Revoked`, with a 1-click disconnect action.

#### REQ-8.2: Asset Upload & Flat Design Provisioning (Model b) [P0]
*As a seller, I want my approved ad creatives exported directly into my Canva workspace so that I can access them from the Canva web or mobile app.*
- **AC1:** Backend uploads the rendered poster PNG via Canva Connect API (`POST /rest/v1/asset-uploads`), polling until the upload job status is `success`.
- **AC2:** Invokes `POST /rest/v1/designs` using the returned `asset_id` to seed a new Canva design with matching dimensions.
- **AC3:** Returns the Canva design URL (`edit_url`), view URL, and thumbnail URL to the CLEO frontend.
- **AC4:** Gracefully handles rate limits (HTTP 429), quota exhaustion, and network drops with exponential backoff and actionable user error messages.

#### REQ-8.3: Clean Product Cutout Asset Ingestion [P0]
*As a creator, I want the transparent product cutout uploaded to my Canva asset library so that I can reuse it in other Canva projects.*
- **AC1:** Automatically uploads the transparent background-removed PNG from `clean_image_path` as a named Canva asset (`"{product_name} - Cutout"`).
- **AC2:** Returns the `asset_id` in the API publish response.

#### REQ-8.4: Canva Cloud Export Engine [P1]
*As a user, I want to trigger Canva cloud export jobs to download multi-format deliverables directly from Canva.*
- **AC1:** Dispatches export jobs via `POST /rest/v1/exports` (`design:content:read`), polling for completion.
- **AC2:** Supports high-resolution PNG export for digital formats, and print-ready PDF export for `A4` format.

---

### EP-9: Brand Kit Vault & Corporate Governance

#### REQ-9.1: Multi-Brand Asset Vault [P1]
*As an agency marketer, I want to store brand assets (logos, primary/secondary colors, approved fonts, legal disclaimers) so that generated ads strictly follow client guidelines.*
- **AC1:** `POST /api/brand-kit` accepts brand configuration: `brand_name`, logo PNG file, `primary_hex`, `secondary_hex`, `font_family_preference`, and `default_disclaimer`.
- **AC2:** Injected brand colors override or constrain the K-Means color clustering stage (`color_palette.py`).
- **AC3:** Injected disclaimers are automatically pinned to the legal disclaimer box across all rendered aspect ratios.

#### REQ-9.2: Intelligent Logo Watermarking & Collision Avoidance [P1]
*As a designer, I want brand logos placed automatically without obscuring product photos or headlines.*
- **AC1:** Ingests transparent brand logo PNG; scales logo to a maximum of 12% canvas width / 6% canvas height.
- **AC2:** Evaluates canvas bounding boxes to place the logo in an unoccupied safe quadrant (top-left or top-right), enforcing a minimum 20px padding buffer from safe margins.
- **AC3:** If the background under the logo has insufficient contrast (<3.0:1), applies a subtle backdrop blur or automated monochrome invert filter.

---

### EP-10: 1-Click URL-to-Ad Ingestion Engine

#### REQ-10.1: E-Commerce Product Page Metadata Extraction [P1]
*As an e-commerce seller, I want to paste my Shopify, Amazon, Etsy, or WooCommerce product URL so that CLEO extracts photos, pricing, and features automatically.*
- **AC1:** `POST /api/ingest-url` accepts a public `product_url`.
- **AC2:** Scrapes and parses OpenGraph tags, Twitter cards, and Schema.org (`JSON-LD` Product schema) to extract:
  - High-resolution product image URLs.
  - Product title and brand name.
  - Price, currency, and promotional discount percentage.
  - Key feature bullets and customer rating score (e.g. "4.8/5 stars").
- **AC3:** Handles bot-detection and anti-scraping gracefully; times out within 8s and prompts the user to upload photos manually if scraping is blocked.

#### REQ-10.2: Automated Asset Pipeline Seeding [P1]
*As a seller, I want scraped URL data to seed the creative generation pipeline immediately without manual retyping.*
- **AC1:** Downloads the highest-resolution extracted product photo and routes it directly into `segmentation.py` (BiRefNet matting).
- **AC2:** Automatically populates `product_name`, `core_usp`, and discount badge text in `AdEngineState`.
- **AC3:** Frontend displays the extracted metadata in `MixboardSidebar.tsx` with editable fields, allowing the user to review or tweak values before clicking Generate.

---

### EP-11: Visual Saliency & Predictive Eye-Tracking

#### REQ-11.1: Real-Time OpenCV Saliency Computation [P1]
*As an art director, I want genuine visual saliency computed on the rendered ad so that I know where human viewers will look first.*
- **AC1:** Replaces the synthetic mock grid in `saliency_sim.py` with OpenCV's native `cv2.saliency.StaticSaliencySpectralResidual` (or `StaticSaliencyFineGrained`).
- **AC2:** Processes the rendered creative image in <15ms on CPU, generating a normalized continuous 2D saliency density array (0.0 to 1.0).
- **AC3:** Evaluates whether visual attention peaks over the primary product and the headline; computes a quantitative `saliency_score` (0.0 to 1.0) integrated into the compliance report.

#### REQ-11.2: Interactive Studio Heatmap Overlay [P2]
*As a user, I want to toggle a visual heatmap overlay over my poster preview so that I can see the visual attention distribution.*
- **AC1:** Backend generates an alpha-blended jet/plasma colormap PNG representing the visual saliency density map.
- **AC2:** Frontend studio includes a "Show Attention Heatmap" toggle button above the canvas viewer.
- **AC3:** Toggling overlay superimposes the semi-transparent heatmap directly over the creative with an opacity slider (0% to 100%).

---

### EP-12: Advanced Canva Ecosystem (Campaign Folders & Audit Comments)

> **⚠ DEFERRED / parked out of the active project (Pawan, 2026-10-17):** EP-12 (REQ-12.1, REQ-12.2) is parked with the Canva Connect integration under `_parked/canva/`. Requirement text retained for future reactivation.

#### REQ-12.1: Automated Campaign Organization via Canva Folders API [P2]
*As an agency marketer, I want published creatives organized in a dedicated Canva project folder so that my workspace stays tidy.*
- **AC1:** Queries or creates a folder named `"CLEO Ad Studio / {product_name}"` using Canva Connect Folders API (`POST /rest/v1/folders`, scope `folder:write`).
- **AC2:** Moves all newly published designs (`1:1`, `9:16`, `16:9`, `A4`) and uploaded asset cutouts into the dedicated campaign folder (`POST /rest/v1/folders/move`).
- **AC3:** Returns the Canva folder URL in the publish response, allowing the user to open the entire campaign folder in one click.

#### REQ-12.2: Automated Compliance Audit Pinning via Canva Comments API [P2]
*As a creative director, I want compliance audit results pinned as comments on the Canva design so that clients and collaborators see verification data inside Canva.*
- **AC1:** When a design is published, CLEO calls Canva Connect Comments API (`POST /rest/v1/comments`, scope `comment:write`).
- **AC2:** Posts a formatted comment thread on the new design containing:
  - Overall Compliance Score (e.g. `Score: 94/100 (Approved)`).
  - WCAG 2.1 AA Contrast Ratio (e.g. `Contrast: 5.8:1 - PASS`).
  - Safe-Zone & Text Density status (`Platform Safe Zones Clear, Density 14%`).
  - Generation timestamp and active psychological angle.

---

### EP-13: Canva Model (a) Autofill Strategy (Editable Native Designs)

> **⚠ DEFERRED / parked out of the active project (Pawan, 2026-10-17):** EP-13 (REQ-13.1, REQ-13.2) is parked with the Canva Connect integration under `_parked/canva/`. Requirement text retained for future reactivation (behind the PublishStrategy seam).

#### REQ-13.1: Canva Brand Template Registry & Dataset Mapping [P2]
*As an enterprise user, I want CLEO to populate registered Canva Brand Templates so that text and image elements remain fully editable inside Canva.*
- **AC1:** Establishes a template dataset schema in `canva_engine/` mapping CLEO state fields to Canva Brand Template field types:
  - `TEXT` fields: `headline`, `subtext`, `discount_tag`, `cta_text`, `disclaimer`.
  - `IMAGE` fields: `product_cutout`, `background_stage`.
- **AC2:** Queries template datasets via `GET /rest/v1/brand-templates/{brandTemplateId}/dataset` (scope `brandtemplate:content:read`), verifying that template tags match expected keys.
- **AC3:** Gracefully falls back to Model (b) (Asset Upload) if the template dataset is missing required fields or if the user account lacks Autofill permissions.

#### REQ-13.2: Programmatic Autofill Job Dispatch & Editable Design Creation [P2]
*As an enterprise user, I want CLEO to run asynchronous autofill jobs to generate native, layered Canva designs.*
- **AC1:** Dispatches autofill jobs via `POST /rest/v1/autofills` with the mapped dataset payload and uploaded product `asset_id`.
- **AC2:** Polls `GET /rest/v1/autofills/{jobId}` until the job status reaches `success`.
- **AC3:** Returns the editable Canva design URL (`edit_url`), opening directly into Canva with live text boxes, vector shapes, and editable layers.

---

### EP-15: Pre-Generation Campaign Brief & Structured Input Contract

> **Authority / references (do not duplicate):** the canonical required/optional input mapping lives in `docs/poster-input-spec.md`; the wire and streaming contract for `POST /api/agent/chat` lives in `docs/spec-chat-pipeline-v1.md` (protocol `CLEO-SSE-Chat-Pipeline/1`, numbered EP-14). EP-15 folds the **missing** user inputs identified there into formal requirements. Every field below is **additive and optional**, defaulting to today's inference, so the existing compatibility and contract gates (`test_contract_conformance.py`) stay green.

#### REQ-15.1: Campaign Goal & Objective Capture [P1]
*As a seller, I want to choose the campaign goal so the generated angles match what the ad is for.*
- **AC1:** `AgentChatRequest` and `AdEngineState` accept an optional `campaign_goal` field with the enumerated values `awareness`, `conversion`, `launch`, `clearance`; omitted or empty means "infer" (today's behavior).
- **AC2:** When set, Agent 1 (`market_intelligence.py`) treats it as authoritative campaign context and Agent 2 (`art_director.py`) biases the 6-angle selection toward the goal; when absent, both keep the current inference path.
- **AC3:** The resolved value is surfaced to the frontend (e.g. echoed on `run.started`) so the active brief is visible, without changing the locked event vocabulary.

#### REQ-15.2: Audience & Region Seed [P1]
*As a marketer, I want to state the audience and target region so copy and pricing are not guessed.*
- **AC1:** Optional `audience_segment` (free text) and `region` (ISO 3166-1 alpha-2) plus `locale` fields on the request and in `AdEngineState`.
- **AC2:** When present, Agent 1 uses them as authoritative for `target_audience` instead of the inferred default (`market_intelligence.py:49`); `region`/`locale` seed currency and language for price and ad copy.
- **AC3:** Absent → current inferred behavior, with no regression.

#### REQ-15.3: Tone-of-Voice Control [P1]
*As a brand manager, I want to set the tone so copy reflects my brand voice instead of a generic default.*
- **AC1:** Optional `tone_of_voice` string on the request and in `AdEngineState`.
- **AC2:** When set, it overrides Agent 1's inferred `tone_of_voice` (`market_intelligence.py:52`) and is passed to Agent 2 copy generation.
- **AC3:** Absent → current inferred behavior.

#### REQ-15.4: Explicit Offer, Price & CTA [P1]
*As a seller, I want to supply the real price, discount and call-to-action so the poster never invents them.*
- **AC1:** Optional `cta_text`, `discount_tag`, `price_text`, `discount_percent`, and `promo_code` fields on the request and in `AdEngineState`.
- **AC2:** When supplied, these values are used verbatim by Agent 2 (`art_director.py`) and win over its per-angle templates; `cta_text` and `discount_tag` still respect the REQ-3.1 AC3 length bounds (clamped, not rejected).
- **AC3:** Absent → the current per-angle templates remain the fallback.

#### REQ-15.5: Brand Kit Selection in the Generation Input Set [P1]
*As an agency marketer, I want the brand kit to be a first-class input of a generation run so every ad is on-brand.*
- **AC1:** `brand_id` is an optional input on `POST /api/agent/chat` and in the composer, resolved pre-graph by `_load_brand_kit_or_404` (`routes.py:65`).
- **AC2:** The kit's `primary_hex`/`secondary_hex` override `palette_data` (`routes_agent.py:141-144`) and its logo, font and disclaimer reach Agent 3 — exactly as specified by EP-9 (REQ-9.1 / REQ-9.2). This REQ binds that existing vault into the generation input set and does not redefine it; an unknown id returns 404 `brand_not_found`.
- **AC3:** Absent → unbranded, i.e. today's behavior.

#### REQ-15.6: Mandatory Elements & Per-Campaign Legal [P1]
*As a compliance owner, I want to require a logo and attach campaign-specific legal text so published ads meet my obligations.*
- **AC1:** Optional `require_logo` (boolean) and `disclaimer_text` (per-campaign override) on the request and in `AdEngineState`.
- **AC2:** `require_logo=true` forces the logo-watermark pass even when not otherwise implied; `disclaimer_text` overrides the brand kit's `default_disclaimer` and is pinned to the legal disclaimer box across all rendered ratios (EP-9 REQ-9.1 AC3).
- **AC3:** Absent → brand-kit defaults apply; no logo is rendered when no kit is selected.

**Deliberately NOT folded into EP-15 (with reason):**
- **Output ratio selection** — `ratios` is already accepted on the request but not honored (`canvas_builder.py:48` hardcodes the four formats). That is a **defect to fix**, not a missing user input, and is tracked by the QA / leverage-existing findings.
- **Design archetype** — already specified by REQ-4.3; only a frontend control to select it is missing.
- **Product identity, `palette_data`, `product_bbox`** — already covered by EP-1 and the EP-14 chat input contract.

---

### EP-16: Rule-Driven Badge Engine & Price Block

> **Source:** `docs/RESEARCH-poster-design-patterns.md` §4 **Proposal 1** (maps patterns P-B1, P-B2, P-B3, P-B5).
> **Owning pipeline stage:** **Agent 2 Art Director** computes the badge kind, priority and price strings; **Agent 3 Canvas Builder / render layer** draws them into the existing `badge` slot (DESIGN §4.1) plus a price treatment.
> **Deterministic vs model:** **Deterministic** — a bounded enum plus integer arithmetic. Only the badge/price *wording* may be model-assisted, and any model output is validated against the enum before use (never free text; no invented numbers).
> **New inputs:** `discount_percent` / `price_text` (already specified in EP-15 REQ-15.4; `poster-input-spec.md` #10) and `campaign_goal` (`poster-input-spec.md` #9, EP-15 REQ-15.1). Additive and optional; absent → today's per-angle `discount_tag` template (REQ-3.1).
> **Frozen-contract touchpoint:** OQ-1 **RESOLVED** (§8.4) — no dedicated `price` slot; the claim stays in the existing `badge` slot and the was/now pair is a decorative non-slot layer (`docs\DECISIONS-ep16-18-design.md` OQ-1). This epic does **not** assume any manifest or `slot.type` change.

#### REQ-16.1: Rule-Driven Badge Taxonomy & Priority Resolver [P1]
*As a seller, I want exactly one correct badge chosen from a fixed taxonomy so the poster never shows a wrong or self-contradictory badge.*
- **AC1:** Agent 2 resolves exactly one badge from the enum `{sale, new, pre-order, sold-out, bestseller, limited, custom}`.
- **AC2:** When several badges are applicable, a deterministic priority resolver picks the highest-priority one using the fixed order **Sold Out > Pre-order > Sale > New > Bestseller > Limited > Custom** (first match wins; exact ordering is a product decision owned here).
- **AC3:** Badge copy stays within the REQ-3.1 AC3 `discount_tag` bound (≤25 chars) and is **clamped, not rejected**.
- **AC4:** When the design plan sets `--badge-display: none` (e.g. the `awareness` goal, ARCH §8.2.1), the badge is dropped from `canvas_layouts` on readback (ARCH §8.5) and never audited.
- **AC5:** Offline (no LLM key) resolves the taxonomy deterministically from the inputs — zero crashes, zero empty badges.

#### REQ-16.2: Saving Calculator ("Save 30%") [P1]
*As a shopper, I want the discount stated truthfully so the ad is never misleading.*
- **AC1:** Given a was/now price pair or an explicit percentage, the saving is computed as `round_down((1 - now/was) * 100)` — it **never rounds up** and **never overstates** the real saving (Peregrine rule, P-B2).
- **AC2:** The result renders as `"Save 30%"` or `"Up to 30% off"`; a computed percentage is never emitted from an unknown/guessed original price.
- **AC3:** If the original price is absent or invalid, the calculator falls back cleanly to the existing per-angle `discount_tag` template.
- **AC4:** Currency and number formatting are seeded by `region`/`locale` when present (EP-15 REQ-15.2), else default to today's formatting.

#### REQ-16.3: Was/Now Price Pair [P2]
*As a seller, I want the struck-through original price beside the sale price so the offer reads instantly.*
- **AC1:** Renders a price pair in which the sale price is heavier and larger and the original price is struck-through and muted (P-B3).
- **AC2:** The pair occupies the existing `badge` slot region **or** a decorative non-slot layer (ARCH §3.3); a dedicated `price` treatment is explicitly **deferred to OQ-1** — no new `slot.type` is assumed.
- **AC3:** Discount colour follows the urgency semantics within the archetype's radius register (P-B5; DESIGN §1.2) and never bypasses the auditor's `--text`/`--accent` tokens.
- **AC4:** The block stays contained in its reserved region (DESIGN §4.2); long prices shrink-to-fit and never overflow or truncate.

---

### EP-17: Staged-Scene Layer (Optional Product Staging)

> **Source:** `docs/RESEARCH-poster-design-patterns.md` §4 **Proposal 2** (maps patterns P-I1, P-I2, P-I3, P-I5).
> **Owning pipeline stage:** a **new stage between pre-graph ingest and Agent 3 Canvas Builder**, or a **compose step inside the render layer**. It consumes the existing `clean_image_paths` + `palette_data` (+ the new `scene`/`tone` factors) and outputs a staged backdrop/cutout the template uses as background art.
> **Deterministic vs model:** **Hybrid** — scene-family and light-direction selection are deterministic (rule table); the actual pixel staging (seating the product on a plausible surface) **needs a model / staging provider**.
> **New inputs:** an optional `scene` factor (family + framing) and the existing `tone` factor (`poster-input-spec.md` #14). Additive and optional.
> **Frozen-contract touchpoint:** the staged image enters as **background art / decorative non-slot layer — never a new slot**; OQ-2 and OQ-4 are **RESOLVED** (§8.4) — staging stays background-art-only, the cutout stays exact, and product re-lighting is out of scope (`docs\DECISIONS-ep16-18-design.md` OQ-2; `docs\DECISIONS-ep16-18-feasibility.md` §3).

#### REQ-17.1: Optional Product-Staging Scene Families [P1]
*As a seller, I want the option to place my product in a believable scene so the poster looks shot, not pasted.*
- **AC1:** An optional `scene` factor carries a family enum `{Studio, Kitchen, Nature, Desk, Festive}` plus framing `{straight-on, flat-lay}`; when absent the pipeline renders **today's grounded cut-out** (DESIGN §5) with no regression.
- **AC2:** Staging keeps the cutout **exact** and changes only the world around it: surface + props + a **matched one-direction light** + **contact shadow** + **floor reflection** (P-I1, P-I2).
- **AC3:** The scene family and light direction are chosen by a **deterministic rule table** from the `scene`/`tone` factors; the same factors yield the same staging decision.
- **AC4:** The staged image is emitted as **background art / a decorative non-slot layer** (ARCH §3.3, §8.5) — it never appears in `canvas_layouts` and is **never audited**; copy still sits on a scrim so contrast never depends on the staged pixels (DESIGN §5.4).
- **AC5:** **Graceful degradation:** if the staging model/provider is unavailable or times out, the run falls back to today's grounded cut-out without failing `generate-ad` (NFR §10.4).

#### REQ-17.2: Scene "Collections" (Constant Light Across a Set) [P2]
*As an agency marketer, I want a set of outputs that share one lighting and background so a campaign looks cohesive.*
- **AC1:** When more than one output is derived from a single design plan, a *collection* holds lighting and background constant across the set (P-I3).
- **AC2:** Collection derivation depends on the output-set work of Research Proposal 7, which is **out of scope for EP-17** (dependency noted, not built here).

---

### EP-18: Thumbnail "Squint Gate" in the Compliance Loop

> **Source:** `docs/RESEARCH-poster-design-patterns.md` §4 **Proposal 3** (maps patterns P-C2, P-K3, P-R5).
> **Owning pipeline stage:** **Agent 4 Compliance Critic** — which already audits real pixels via DOM readback (ARCH §3.4/§5.1) — inside the existing **≤3-iteration self-correction loop** (REQ-5.3).
> **Deterministic vs model:** **Deterministic** (image heuristic + threshold).
> **Frozen-contract touchpoint:** **none** — it adds one audit predicate and (optionally) one `layout_overrides` correction; no manifest key, no `slot.type` value and no `GenerateResponse` key change.

#### REQ-18.1: Rendered Thumbnail Legibility Assertion (~150px) [P1]
*As a media buyer, I want every poster to stay legible as a feed thumbnail so the ad works at the size people actually see it.*
- **AC1:** On each iteration, Agent 4 downscales the **composed** poster to ~150px on its shorter side and evaluates, via an edge/contrast heuristic on the **composited PNG already in state** (`rendered_images[ratio]`, `canvas_builder.py:133`) — **not** "the live pixels the DOM readback produces," which is geometry, not pixels (`DECISIONS-ep16-18-feasibility.md` §2.1) — whether the **dominant element** (headline or, in `product-hero`, the product) remains legible.
- **AC2:** A failed squint check is a compliance violation carrying a quantitative sub-score, folded into the existing compliance report alongside contrast/density/safe-zone (P-C2, P-K3).
- **AC3:** On failure the actuator may raise `--type-scale`/contrast through the existing `layout_overrides` mechanism; the cyclic loop still converges within **≤3 iterations** and re-audits the repaired pixels (REQ-5.3).
- **AC4:** Deterministic: identical rendered pixels yield an identical verdict; no model call and no network access.
- **AC5:** No contract change — `canvas_layouts` element vocabulary, `GenerateResponse` keys and `rendered_image_urls` are unchanged (ARCH §2.3).
- **AC6:** **Product-dominant squint failure is REPORT-ONLY in v1.** Where the dominant element is the `product` (e.g. `product-hero`) and the squint check fails, Agent 4 records the violation + sub-score but applies **no geometric repair** — the existing actuator can only move the headline and has no product-safe delta. The existing copy-dominant repair (AC3) is reused wherever it applies. A product-scale/framing override key is a **bounded follow-up**, not v1 (`DECISIONS-ep16-18-feasibility.md` §2.3 S2).

#### REQ-18.2: Bounded Proof Claims [P2]
*As a brand owner, I want the copy layer to never overstate performance so my ads stay truthful.*
- **AC1:** Any performance "proof" claim in generated copy (conversion lifts, recall figures, staged-conversion effects) is **capped/validated** so the copy layer never asserts an unsourced number (P-R5).
- **AC2:** Absent explicitly supplied, sourced data, copy avoids numeric performance claims entirely.

---

#### EP-16–EP-18: Contract Open Questions (RESOLVED — Chief, 2026-10-19)

These are the frozen-contract touchpoints raised by the three epics above. **All four are now RESOLVED**; none adds a `manifest.json` key or a `slot.type` value. Design rulings cite `docs\DECISIONS-ep16-18-design.md` (Pixel); feasibility verdicts cite `docs\DECISIONS-ep16-18-feasibility.md` (Archimedes).

| # | Open question (RESOLVED) | Owner(s) | Ruling |
|---|---|---|---|
| **OQ-1** | Is a dedicated **`price` slot** (a new `slot.type`) wanted, or should the was/now price pair reuse the `badge` slot region / ride as a **decorative non-slot layer**? | **Chief + Pixel** | **No new `price` slot.type.** The claim stays in the existing `badge` slot bound to `discount_tag`; the was/now pair is a decorative non-slot layer. Zero frozen-surface change (`DECISIONS-ep16-18-design.md` OQ-1). |
| **OQ-2** | Does the staged scene stay **background-art-only** (decorative non-slot, no contract change), or is **model-assisted product re-lighting** in scope? | **Chief + Pixel** (contract) + **Archimedes/Frontline** (feasibility) | **Staged scene stays background-art-only** (decorative non-slot); the product cutout stays **exact**; model-assisted re-lighting is **OUT of scope** for v1/v2 (`DECISIONS-ep16-18-design.md` OQ-2; `DECISIONS-ep16-18-feasibility.md` §3). |
| **OQ-3** | Do the badge taxonomy and price fields bind only through the existing `variant_spec.discount_tag` (≤25 chars), or need new `variant_spec` fields? | **Chief + Pixel** | **Bind only through the existing `variant_spec.discount_tag`** plus injected `--price-*` content vars for the was/now pair; **no new required `variant_spec` field**; structured `badge_kind`/`price_was`/`price_now` are optional/additive per R6 (`DECISIONS-ep16-18-design.md` OQ-3). |
| **OQ-4** | Can the Chromium/CSS pipeline reproduce the ~150px squint heuristic and a staged scene? | **Archimedes + Frontline** | **Squint gate feasible now** (deterministic raster heuristic over the composed PNG); **staged backdrop feasible with bounded work**; **product re-lighting needs a model and is out of scope** (not required by REQ-17.1 AC2) (`DECISIONS-ep16-18-feasibility.md` §0/§2/§3). |

**Follow-ups (not ACs, not blockers):**
- **Inspector** — (a) apply Pixel's recommended **test-only containment check** for the decorative price layer's copy-safe box (the price numerals are visually copy and must not drift into the 9:16 right rail or the bottom band; `DECISIONS-ep16-18-design.md` OQ-1 "Recommended test-only extension"); (b) **squint-threshold calibration + determinism test** (same PNG → identical verdict; `DECISIONS-ep16-18-feasibility.md` §2.3 S1, §2.5).
- **Input spec** — the optional `scene` field (family + framing) must be added to `docs\poster-input-spec.md` for EP-17 (REQ-17.1) to be reachable (`DECISIONS-ep16-18-feasibility.md` §3.3 T6).

---

## 9. Phased Implementation Roadmap & Sprints

```
Sprint 1: Quality, Actuator Defect Fix & Typographic Archetypes (Immediate / In-Progress)
├── REQ-5.3: Closed-Loop Self-Correction Actuator Defect Fix [P0]
├── REQ-4.2: Advanced Typographic Engine & Bundled Google Fonts [P0]
├── REQ-1.2: BiRefNet / IS-Net Sub-Pixel Alpha Matting [P1]
├── REQ-1.3: Contour Moment Inertia Gaze Estimation [P1]
├── REQ-1.4: OKLab Color Harmonies & Perceptual Gradients [P1]
├── REQ-5.1: Multi-Point Gradient WCAG 2.1 AA Contrast Auditing [P0]
├── REQ-3.2: 6-Angle Campaign Psychology Matrix [P1]
└── REQ-8.1 - REQ-8.4: Canva Connect Model (b) Asset-Upload Baseline [P0]

Sprint 2: Friction Reduction & Agency Studio (Next Sprint)
├── REQ-10.1 - REQ-10.2: 1-Click URL-to-Ad Ingestion Engine [P1]
├── REQ-9.1 - REQ-9.2: Brand Kit Vault & Logo Watermarking [P1]
├── REQ-4.3: Curated Visual Design Archetypes [P1]
├── REQ-11.1 - REQ-11.2: OpenCV Visual Saliency & Heatmap Overlay [P1/P2]
└── REQ-5.2: Asymmetric Platform Safe Zones (TikTok/Reels Rails) [P1]

Sprint 3: Enterprise Ecosystem & Canva Native (Sprint 3)
├── REQ-12.1 - REQ-12.2: Canva Folders & Comments API Integration [P2]
├── REQ-13.1 - REQ-13.2: Canva Model (a) Brand Template Autofill Strategy [P2]
└── REQ-7.3: API Gateway & Authentication Boundary [P2]
```

---

## 10. Non-Functional Requirements & Technical Constraints

1. **Zero Cloud Cost CV Baseline:** The default computer vision pipeline (matting, contour moments, OKLab palette clustering, WCAG math, saliency) must run 100% locally on CPU without requiring external paid cloud APIs.
2. **Single-Threaded CPU Latency Limits:** 
   - Segmentation matting must complete in <=8 seconds on standard 4-core laptop CPUs.
   - Pillow rendering and typographic auto-wrapping must complete in <=100ms per aspect ratio.
   - Saliency analysis must complete in <=25ms.
3. **Canva Token Security:** OAuth refresh and access tokens must never be written to plaintext client storage, logged in console outputs, or transmitted in browser query parameters. Encryption at rest is mandatory.
4. **Graceful Offline Degradation:** If external LLM APIs (Google Gemini) or Canva Connect endpoints are unreachable, CLEO must never throw unhandled 500 errors; deterministic rule fallbacks must ensure the user always receives valid ad creative previews and downloadable assets.
5. **Memory Footprint:** Peak memory usage during concurrent 4-ratio rendering and BiRefNet ONNX inference must not exceed 2.5GB RAM.

---

## 11. Architectural Handoff & Bot Alignment

- **Archimedes (System Architect):** 
  - Update `docs/ARCHITECTURE-v1.md` to incorporate the `layout_overrides` schema in `variant_spec`, the BiRefNet session manager, the OKLab color converter, and the `AutofillStrategy` dataset mapper.
  - Review OpenAPI route specifications in `docs/api-contract-v1.md` to include `/api/ingest-url` and `/api/brand-kit`.
- **BackNode (Lead Backend):**
  - Execute Sprint 1 P0 items: fix the actuator bug in `compliance_critic.py`, bundle Google Fonts in `renderer.py`, and implement `rembg.new_session("birefnet-general")`.
- **Frontline (Lead Frontend):**
  - Implement the 6-angle variant picker, safe-zone overlay toggles, and saliency heatmap viewer in `MixboardViewer.tsx`.
- **Inspector (Lead QA):**
  - Maintain the contract conformance gate and develop adversarial test suites verifying that the self-correction loop mutates parameters and terminates within <=3 iterations.

**Document Authority:** Committed to `C:\Users\Pawan\Desktop\Cleo\docs\PRD-v1.md`.
