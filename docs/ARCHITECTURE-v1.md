# CLEO — System Architecture Blueprint (v2.0)

**Document:** ARCHITECTURE-v1.md
**Status:** Approved Architecture Blueprint — PRD v2.0 Evolution Baseline
**Author:** Archimedes (System Architect)
**Date:** 2026-10-16
**Consumes:** `docs/PRD-v1.md` (PRD v2.0) — EP-1 through EP-13
**Next Consumers:** BackNode (backend build & actuator fix), Frontline (studio UI & 6-angle matrix), Inspector (test & conformance), Deployer (CI/CD)

---

## 0. Decision Record — Canva Publishing Path & Evolution Roadmap (PRD §10 Q1 & EP-13)

> **⚠ DEFERRED / parked out of the active project (Pawan, 2026-10-17):** the Canva Connect integration (OAuth, token store, publish pipeline, export service, client, `routes_canva.py` and its schema tables) is removed from the active codebase and parked, reversible, under `_parked/canva/`. `backend/app/canva_engine/` keeps only `renderer.py` and `layout_adapter.py` (the local render path is unaffected). Sections referencing the Canva engine below are retained unchanged for future reactivation except where inline notes say otherwise.

**DECISION: Model (b) (Asset Upload + Design from Image) remains the rock-solid v1 production baseline. Model (a) (Brand Template Autofill) is formally architected as a swappable strategy behind `PublishStrategy` for phased Sprint 3 delivery.**

### Rationale & Tradeoff Analysis
1. **Zero External Gate for Production Baseline (Model b):** Model (b) requires standard Canva OAuth scopes (`design:content:write`, `design:content:read`, `asset:write`, `asset:read`). It operates without friction on any Canva plan (Free, Pro, Teams) with zero pre-configuration, no Canva app review delays, and no MFA mandates.
2. **Guaranteed Local Compliance Preservation:** CLEO's primary differentiator is its deterministic CV pipeline and closed-loop compliance engine. Model (b) uploads the *verified, audited raster asset* directly into Canva. The visual outcome in Canva is mathematically identical to the audited preview in the CLEO studio.
3. **Seam-Based Evolution to Model (a) Autofill (REQ-13):** For enterprise users demanding editable text and native Canva elements, Model (a) is integrated via the `PublishStrategy` interface. An `AutofillStrategy` maps CLEO state fields to Canva Brand Template dataset variables (`TEXT` and `IMAGE` attributes) and dispatches async autofill jobs (`POST /rest/v1/autofills`). This architecture isolates the complex dataset mapping without altering core API contracts or risking regression in Model (b).

---

## 1. Tech Stack (Specific, with Rationale)

| Layer | Component | Implementation / Technology | Rationale & Tradeoffs |
|---|---|---|---|
| **Backend Framework** | Application Server | **FastAPI (Python 3.11)** | High-throughput async runtime; native Pydantic v2 validation; automatic OpenAPI generation; strict contract enforcement. |
| **Orchestration** | State Machine | **LangGraph Cyclic `StateGraph`** | Native support for cyclic stateful agent execution with conditional edge routing for the compliance self-correction loop. |
| **Segmentation** | Background Removal | **`rembg` with BiRefNet (`birefnet-general`)** | SOTA bilateral reference network achieving ~0.816 mIoU; sub-pixel alpha matting for complex edges (hair, transparent glassware). Dynamic fallback to `isnet-general-use` when RAM < 4GB. |
| **Computer Vision** | Gaze & Geometry | **OpenCV (`cv2.moments`, `cv2.minAreaRect`)** | Deterministic orientation vector and center-of-mass analysis replacing naive horizontal midpoints. |
| **Color Science** | Palette & Harmonies | **OKLab Perceptual Clustering (`scikit-learn` + NumPy)** | CIELAB/OKLab color space avoids muddy Euclidean RGB interpolations; Delta-E (CIE2000) guarantees true chromatic harmony and WCAG compliance. |
| **Typographic Engine** | Text Layout & Wrapping | **Pillow `ImageFont`, `ImageDraw.textbbox`** | Bundled Google Fonts (`Plus Jakarta Sans`, `Playfair Display`, `Outfit`, `JetBrains Mono`); greedy line wrapping and dynamic 2pt step relaxation. |
| **Saliency Simulation** | Visual Eye-Tracking | **OpenCV `cv2.saliency` (Spectral Residual)** | Fast (<15ms) CPU-based saliency map computation replacing synthetic mocks with genuine visual prominence density. |
| **Compliance Auditing** | WCAG & Safe Zones | **Custom `wcag_contrast.py` & `safe_zones.py`** | Multi-point gradient sampling (top, center, bottom) and asymmetric 9:16 mobile platform UI exclusion zones. |
| **Persistence** | Relational Database | **SQLite 3 via SQLAlchemy 2.0 (sync engine)** | Local zero-ops database at `backend/data/cleo.db`; cleanly handles `brand_kits` (live, REQ-9) and the parked `canva_connections` / `publish_jobs` tables. |
| **Security** | Secrets Encryption | **`cryptography.fernet.Fernet`** | Symmetric encryption for Canva OAuth access/refresh tokens at rest; encryption key injected via `CLEO_CANVA_TOKEN_KEY`. |
| **Canva Integration** | REST Client | **`httpx.AsyncClient`** | Async HTTP/2 client for Canva Connect REST API (`https://api.canva.com/rest/v1`); robust retry, exponential backoff, and `respx` test mocking. |
| **Frontend Studio** | UI & Mixboard | **React 19 + Vite + Tailwind CSS** | Fast reactive UI with tabbed multi-format inspection, responsive safe-zone overlays, variant toggles, and live saliency heatmaps. |

---

## 2. System Component Diagram

```mermaid
graph TB
    subgraph Client_Layer ["Frontend: React 19 Studio (:3000)"]
        UI["Mixboard Studio UI"]
        MATRIX["6-Angle Matrix Selector (REQ-3.2)"]
        SAFEOVER["Asymmetric Safe Zone Overlay (REQ-5.2)"]
        HEATMAP["Saliency Heatmap Viewer (REQ-11.2)"]
        CVA["Canva Connect Panel (REQ-8.1)"]
        PUB["Publish & Export Action Bar (REQ-8.2)"]
        UI --- MATRIX
        UI --- SAFEOVER
        UI --- HEATMAP
        UI --- CVA
        UI --- PUB
    end

    subgraph API_Gateway ["FastAPI Gateway (:8000)"]
        R_PROD["routes.py: Ingest, Generate, Compliance"]
        R_CANVA["routes_canva.py: OAuth, Status, Publish, Export (parked)"]
        R_BRAND["routes_brand.py: Brand Kit Vault — POST/GET /api/brand-kit (REQ-9, LOCKED)"]
        R_URL["routes.py: 1-Click URL Ingestion (REQ-10)"]
    end

    subgraph Preprocessing_CV ["CV Preprocessing Subsystem"]
        BIREF["BiRefNet Alpha Matting (REQ-1.2)"]
        GAZE["Contour Moment Inertia Gaze (REQ-1.3)"]
        OKLAB["OKLab Perceptual Harmonies (REQ-1.4)"]
        URL_SCRAPE["E-Commerce Metadata Scraper (REQ-10.1)"]
    end

    subgraph LangGraph_Core ["Cyclic Multi-Agent LangGraph State Machine"]
        ORCH["Agent Orchestrator: AdEngineState"]
        MI["Market Intelligence Agent: AIDA / PAS (REQ-2.1)"]
        AD["Art Director Agent: 6-Angle Matrix (REQ-3.2)"]
        CB["Canvas Builder Agent (REQ-4.1)"]
        TYPO["Typographic Engine & Archetypes (REQ-4.2 / 4.3)"]
        CC["Compliance Critic Agent (REQ-5.1 / 5.2)"]
        ACTUATOR["Closed-Loop Actuator: layout_overrides (REQ-5.3)"]

        ORCH --> MI --> AD --> CB
        CB --> TYPO
        TYPO --> CC
        CC -- "Score < 0.85 & Iter < 3" --> ACTUATOR
        ACTUATOR -- "Inject layout_overrides" --> CB
    end

    subgraph Canva_Engine ["Canva Connect Engine"]
        OAUTH["PKCE OAuth Manager (REQ-8.1)"]
        CLIENT["Canva Connect REST Client"]
        PUB_PIPE["Publish Pipeline"]
        STRAT_B["Model b: ImagePublishStrategy (REQ-8.2)"]
        STRAT_A["Model a: AutofillStrategy (REQ-13.1)"]
        FOLDERS["Folders & Comments Manager (REQ-12.1 / 12.2)"]
        TOKENS["Token Store: Fernet Encrypted"]
    end

    subgraph Storage_Layer ["Storage & Persistence"]
        DB[("SQLite: cleo.db")]
        FS[("Filesystem: static/uploads & static/renders")]
    end

    Client_Layer -->|HTTP REST & Static Proxy| API_Gateway
    R_PROD --> Preprocessing_CV
    R_URL --> URL_SCRAPE --> Preprocessing_CV
    Preprocessing_CV --> ORCH
    R_PROD --> LangGraph_Core
    CC -- "Approved (Score >= 0.85)" --> FS
    R_CANVA --> Canva_Engine
    PUB_PIPE --> STRAT_B & STRAT_A
    STRAT_B --> CLIENT
    STRAT_A --> CLIENT
    CLIENT --> FOLDERS
    Canva_Engine --> TOKENS --> DB
    Canva_Engine --> FS
```

---

## 3. Service Boundaries & Module Ownership

| Service / Directory | Module | Responsibilities | Allowed Imports | Forbidden Imports |
|---|---|---|---|---|
| `app/api/` | `routes.py` (ingest-product, generate-ad, compliance-check, ingest-url), `routes_brand.py` (brand-kit POST/GET, new), `routes_canva.py` (parked) | HTTP endpoint definitions, request validation, response serialization, status codes. | Pydantic models, agents, canva_engine services, DB sessions. | Direct CV tool logic, LangGraph internals, raw SQL queries. |
| `app/cv_tools/` | `segmentation.py` | BiRefNet / IS-Net session management, sub-pixel alpha matting, fallback thresholding. | `rembg`, `PIL`, `numpy`, `cv2`. | FastAPI, LangGraph, agent state. |
| `app/cv_tools/` | `contour_gaze.py` | Contour moments (`cv2.moments`), inertia tensors, orientation vectors, gaze classification (`left`, `right`, `center`). | `cv2`, `numpy`, `PIL`. | FastAPI, database. |
| `app/cv_tools/` | `color_palette.py` | OKLab perceptual clustering, Delta-E 2000 calculations, harmonic palette extraction (Split-Comp, Triadic, Analogous). | `scikit-learn`, `numpy`, `colormath`. | FastAPI, agent state. |
| `app/cv_tools/` | `wcag_contrast.py` | Multi-point gradient luminance sampling, WCAG 2.1 AA/AAA auditing, suggested foreground calculation. | `colorsys`, `math`. | External network APIs. |
| `app/cv_tools/` | `safe_zones.py` | 9:16 asymmetric safe zone geometry (TikTok/Reels UI rails) and collision intersection testing. | Standard library. | External network APIs. |
| `app/cv_tools/` | `saliency_sim.py` | OpenCV Spectral Residual saliency computation, 10x10 density matrix, visual focal weights. | `cv2`, `numpy`. | External network APIs. |
| `app/cv_tools/` | `typography_engine.py` | Bundled Google Font resolution, greedy word-wrapping, dynamic font relaxation, visual archetype tokens. | `PIL.ImageFont`, `PIL.ImageDraw`. | FastAPI, LangGraph. |
| `app/agents/` | `market_intelligence.py` | Audience extraction, USP synthesis, direct-response framework formatting (AIDA/PAS). | Google Gemini SDK, local rule templates. | Canva engine, database. |
| `app/agents/` | `art_director.py` | Synthesis of the 6-Angle Campaign Psychology Matrix (`variants: dict[str, VariantSpec]`). | Standard library, Gemini SDK. | Canva engine, database. |
| `app/agents/` | `layout_adapter.py` | Responsive coordinate mapping across `1:1`, `9:16`, `16:9`, `A4`; application of `layout_overrides` and Archetypes. | `cv_tools.typography_engine`. | Network APIs. |
| `app/agents/` | `canvas_builder.py` | Renders multi-ratio canvases via Pillow and saves outputs to `static/renders/{run_id}/`. | `layout_adapter`, `PIL`. | Network APIs. |
| `app/agents/` | `compliance_critic.py` | Multi-point WCAG, safe zone, and density auditing; closed-loop mutation of `layout_overrides`. | `cv_tools.*`. | Network APIs. |
| `app/canva_engine/` | `canva_client.py` | High-level async wrapper for Canva Connect REST API (assets, designs, exports, folders, comments). | `httpx`, Pydantic models. | FastAPI routes. |
| `app/canva_engine/` | `publish_pipeline.py` | `PublishStrategy` ABC, `ImagePublishStrategy` (Model b), `AutofillStrategy` (Model a), background runner. | `canva_client`, `token_store`. | FastAPI request objects. |

---

## 4. Closed-Loop Actuator Architecture & Data Flow

### 4.1 Generation Cycle & The 6-Angle Psychology Matrix
The generation flow executes as a LangGraph state machine maintaining `AdEngineState`:

```mermaid
flowchart TD
    A["POST /api/ingest-product or POST /api/ingest-url"] --> B["CV Preprocessing<br/>BiRefNet Sub-Pixel Matting (REQ-1.2)<br/>Contour Inertia Gaze (REQ-1.3)<br/>OKLab Color Harmonies (REQ-1.4)"]
    B --> C["POST /api/generate-ad<br/>AdGenerationRequest"]
    C --> D["Agent 1: Market Intelligence<br/>AIDA & PAS Synthesis (REQ-2.1 / 2.2)"]
    D --> E["Agent 2: Art Director<br/>Synthesizes 6-Angle Psychology Matrix (REQ-3.2)<br/>(variants: dict[str, VariantSpec])"]
    E --> F["Agent 3: Canvas Builder & Layout Adapter<br/>Applies Archetype Tokens (REQ-4.3)<br/>Applies layout_overrides if present (REQ-5.3)<br/>Renders 1:1, 9:16, 16:9, A4 PNGs to disk"]
    F --> G["Agent 4: Compliance Critic<br/>Multi-Point WCAG AA (REQ-5.1)<br/>Asymmetric 9:16 Safe Zones (REQ-5.2)<br/>Text Density & OpenCV Saliency (REQ-11.1)"]
    G --> H{"overall_score >= 0.85<br/>OR iteration >= 3?"}
    H -->|"No (Fails Compliance)"| I["Actuator Feedback Loop (REQ-5.3)<br/>Calculate parameter deltas<br/>Mutate variant_spec['layout_overrides']<br/>Increment iteration_count"] --> F
    H -->|"Yes (Approved or Terminated)"| J["Output Generation Complete<br/>is_approved: True/False<br/>Persisted PNGs in static/renders/{run_id}/<br/>GenerateResponse returned to Studio"]
```

### 4.2 Detailed Specification of Closed-Loop Actuator (REQ-5.3 P0 Defect Resolution)

#### The Problem Solved
In the legacy baseline, the Compliance Critic audited layouts and logged failures to `self_correction_logs`, but never mutated the layout geometry or typography parameters. Consequently, iterations 2 and 3 executed the identical layout and produced identical failures (an open-loop defect).

#### The `layout_overrides` Schema in `VariantSpec`
To close the loop, `variant_spec` is extended with a formal, strictly typed `layout_overrides` dictionary:

```json
{
  "layout_overrides": {
    "headline_font_scale": 0.85,
    "headline_y_offset_px": 25,
    "clamp_right_rail": true,
    "enforce_text_color_hex": "#FFFFFF"
  }
}
```

| Field Name | Type | Unit / Range | Trigger Condition | Actuator Mutation Logic |
|---|---|---|---|---|
| `headline_font_scale` | `float` | `0.50` to `1.00` | Text density > 20% canvas area | Multiplied by `0.85` on each iteration to reduce visual footprint and re-trigger greedy word-wrapping. |
| `headline_y_offset_px` | `int` | `px` (`-200` to `+200`) | Safe-zone collision in top 15% header rail | Shifts headline element downward by calculated penetration depth (e.g. `+25px` or `+50px`) away from mobile profile UI. |
| `clamp_right_rail` | `bool` | `true` / `false` | Safe-zone collision in 9:16 right-rail (Y=40% to 80%) | Clamps maximum element X coordinate to `width * 0.82`, preventing overlap with mobile like/comment/share buttons. |
| `enforce_text_color_hex` | `str` | Hex color code | Multi-point WCAG contrast < 4.5:1 (or < 3.0:1 for large text) | Replaces `text_color` with auditor's mathematically verified high-contrast foreground color (`#FFFFFF` or `#111827`). |

#### Execution Cycle in `layout_adapter.py` and `canvas_builder.py`
On iterations 2 and 3:
1. `canvas_builder.py` inspects `variant_spec.get("layout_overrides")`.
2. `layout_adapter.py` incorporates overrides into its layout calculations:
   - **Font Scaling:** `effective_headline_size = int(base_size * overrides.get("headline_font_scale", 1.0))`. `typography_engine.py` re-wraps the text using this adjusted font size.
   - **Vertical Translation:** `effective_headline_y = base_y + overrides.get("headline_y_offset_px", 0)`. Subtext and subsequent elements adjust their anchor points dynamically to maintain vertical rhythm.
   - **Horizontal Rail Clamping:** If `overrides.get("clamp_right_rail")` is `True`, all text and badge elements in `9:16` format have their maximum width clamped to `int(canvas_width * 0.82) - element_x`.
   - **Color Enforcement:** If `enforce_text_color_hex` is present, it directly overrides `spec.text_color` for all Pillow text rendering passes.
3. Pillow renders fresh PNGs, overwriting `static/renders/{run_id}/{ratio}.png`.
4. `compliance_critic.py` re-evaluates the revised canvas. If `overall_score >= 0.85`, it sets `is_approved = True` and terminates the cycle.
5. All parameter modifications, pre-correction scores, and post-correction scores are logged into `self_correction_logs`.

---

## 5. Persistence Model (SQLite Schema)

The SQLite database (`backend/data/cleo.db`) manages token encryption, publish jobs, and brand assets:

```mermaid
erDiagram
    canva_connections {
        string id PK "UUID"
        string canva_user_id UK "Canva Connect user ID"
        string access_token_enc "Fernet ciphertext"
        string refresh_token_enc "Fernet ciphertext"
        datetime expires_at "UTC timestamp"
        string scopes "Space-separated scopes"
        datetime created_at
        datetime updated_at
    }

    publish_jobs {
        string id PK "job_ + 12 hex chars"
        string run_id "Foreign key to generation run"
        string status "running | completed | partial | failed"
        string formats_json "JSON array of formats"
        string variant "Active psychological angle"
        string results_json "JSON array of PublishResult objects"
        string error_json "JSON error object or null"
        datetime created_at
        datetime updated_at
    }

    brand_kits {
        string id PK "brand_ + 12 hex chars (REQ-9)"
        string brand_name "Brand display name"
        string logo_path "Local static path to transparent logo"
        string primary_hex "Brand primary hex color"
        string secondary_hex "Brand secondary hex color"
        string font_family_preference "Preferred font family token"
        string default_disclaimer "Mandatory legal disclaimer"
        datetime created_at
        datetime updated_at
    }
```

---

## 6. Detailed Specifications for Sprint 1 Upgrades

### 6.1 BiRefNet Sub-Pixel Matting (REQ-1.2)
- **Engine:** `rembg.new_session("birefnet-general")`.
- **Memory & Latency Optimization:** BiRefNet ONNX weights (~240MB) are loaded into a persistent singleton session. If host physical memory is constrained (<4GB), the session initializer falls back gracefully to `isnet-general-use`.
- **Fallback Protocol:** If neural inference times out (>12s) or throws an ONNX runtime exception, the engine triggers an adaptive Otsu edge-preserving thresholding pass without terminating the user's ingest request.
- **Output:** Lossless 8-bit RGBA PNG saved to `backend/static/uploads/clean_{uuid}.png`.

### 6.2 Contour Moment Inertia Gaze Estimation (REQ-1.3)
- **Algorithm:** Replaces naive midpoint splitting (`mid_x > width/2`).
- **Mathematical Formulation:**
  - Computes spatial moments $m_{00}, m_{10}, m_{01}$ and central moments $\mu_{20}, \mu_{02}, \mu_{11}$ on the alpha mask:
    $$ar{x} = rac{m_{10}}{m_{00}}, \quad ar{y} = rac{m_{01}}{m_{00}}$$
  - Computes principal inertia axis orientation angle:
    $$	heta = rac{1}{2} \operatorname{atan2}(2\mu_{11}, \mu_{20} - \mu_{02})$$
  - Computes horizontal mass skewness:
    $$	ext{Skew}_x = rac{\mu_{30}}{\mu_{20}^{1.5}}$$
- **Classification:** Skew and principal angle map deterministically to `gaze_direction`: `"left"`, `"right"`, or `"center"`. Used by `layout_adapter.py` to position text opposite product orientation.

### 6.3 OKLab Perceptual Color Harmonies (REQ-1.4)
- **Color Space Conversion:** sRGB to Linear sRGB to OKLab ($L, a, b$):
  - $L$ = perceptual lightness, $a$ = green-red opponent axis, $b$ = blue-yellow opponent axis.
- **Clustering:** K-Means clustering ($k=5$) performed directly in OKLab space, preventing muddy gray/brown artifacts common in Euclidean RGB clustering.
- **Harmonies:** Generates Split-Complementary, Triadic, and Analogous harmonies using Delta-E (CIE2000) perceptual distances.
- **Output Tokens:** `dominant_hex`, `accent_hex`, `complementary_hex`, `background_gradient` (`[start_hex, end_hex]`), and `recommended_text_color` (>= 4.5:1 contrast against gradient midpoint).

### 6.4 Multi-Point Gradient WCAG AA Contrast Auditing (REQ-5.1)
- **Sampling:** Text bounding boxes positioned over gradients are sampled at three vertical coordinates: top ($Y_0$), center ($Y_{	ext{mid}}$), and bottom ($Y_1$).
- **Luminance Calculation:**
  $$L = 0.2126 R + 0.7152 G + 0.0722 B, \quad 	ext{where } C \le 0.04045 \implies rac{C}{12.92} 	ext{ else } \left(rac{C+0.055}{1.055}ight)^{2.4}$$
  $$	ext{Contrast Ratio} = rac{L_1 + 0.05}{L_2 + 0.05}$$
- **Thresholds:** Minimum $4.5:1$ across all three sample points for normal text (<18pt); minimum $3.0:1$ for large text (>= 18pt or bold >= 14pt).
- **Suggested Color:** If any sample fails, the auditor computes the higher-contrast binary alternative (`#FFFFFF` or `#111827`) achieving >= 4.5:1.

### 6.5 Asymmetric Platform UI Safe Zones (REQ-5.2)
- **Geometry for `9:16` Vertical Video (TikTok / Instagram Reels):**
  - **Top Exclusion Zone:** 15% ($Y < 0.15 	imes H$) for account handles, sound tags, and search icons.
  - **Bottom Exclusion Zone:** 20% ($Y > 0.80 	imes H$) for captions, music discs, and platform CTAs.
  - **Right-Rail Exclusion Zone:** 18% ($X > 0.82 	imes W$) between $Y = 0.40 	imes H$ and $Y = 0.80 	imes H$ for like, comment, share, and bookmark buttons.
  - **Left Buffer:** 8% ($X < 0.08 	imes W$).
- **Audit Logic:** Any element intersecting these exclusion zones generates a specific safe-zone violation with translation deltas passed to the self-correction actuator.

---

## 7. Typographic Engine, Archetypes & 6-Angle Psychology Matrix

### 7.1 Typographic Engine (REQ-4.2)
- **Bundled Fonts:** Google Fonts distributed in `backend/static/fonts/`:
  - `Plus Jakarta Sans` (Regular, SemiBold, Bold) — Clean modern sans-serif.
  - `Playfair Display` (Regular, Bold, Italic) — High-contrast editorial serif.
  - `Outfit` (Medium, Bold, ExtraBold) — Geometric display sans-serif.
  - `JetBrains Mono` (Regular, Bold) — Technical neo-brutalist monospace.
- **Automated Greedy Word-Wrapping:** Recursively partitions copy into lines fitting within element width using `ImageDraw.textbbox()`.
- **Dynamic Font Relaxation:** If total wrapped text height exceeds element bounding box height, the engine iteratively decrements font size by 2pt steps until the block fits safely without truncation.

### 7.2 Visual Design Archetypes (REQ-4.3)

| Archetype Token | Headline Font | Accent / CTA Style | Composition & Layout | Target Industry |
|---|---|---|---|---|
| **Clean D2C Modern** | `Plus Jakarta Sans` Bold | Minimalist pill badge, subtle outline | Spacious composition, F-pattern flow, soft rounded corners. | Cosmetics, Wellness, Consumer Electronics |
| **Luxury Editorial** | `Playfair Display` Bold | Muted gold accents, generous kerning | Generous letter spacing, centered hierarchy, thin border accents. | High-End Jewelry, Fashion, Premium Fragrance |
| **High-Impact Retail** | `Outfit` ExtraBold | Bold discount burst badge, solid fill CTA | Tight padding, high-contrast urgency tags, Z-pattern flow. | Clearance Sales, Grocery, Seasonal Promos |
| **Neo-Brutalist** | `JetBrains Mono` Bold | Heavy dark stroke borders, offset shadow | Monospaced tags, sharp 90-degree corners, vibrant electric accents. | Gen-Z Apparel, Tech Gadgets, Streetwear |

### 7.3 6-Angle Campaign Psychology Matrix (REQ-3.2)
The Art Director synthesizes 6 research-backed advertising angles:

```json
{
  "variants": {
    "social_proof": {
      "variant_id": "Social Proof (5-Star Endorsement)",
      "headline": "Rated 4.9/5 by 12,000+ Happy Customers",
      "subtext": "See why everyone is making the switch to all-day comfort.",
      "discount_tag": "Top Rated 2026",
      "cta_text": "Read Reviews",
      "visual_hierarchy": "F-Pattern with social endorsement badge"
    },
    "problem_agitation": {
      "variant_id": "Problem / Agitation (PAS Framework)",
      "headline": "Tired of Cheap Cables Snapping Every Month?",
      "subtext": "Engineered with Kevlar braiding to withstand 50,000+ bends.",
      "discount_tag": "Never Replace Again",
      "cta_text": "Solve It Today",
      "visual_hierarchy": "Z-Pattern with high-contrast warning hook"
    },
    "feature_breakdown": {
      "variant_id": "Feature Breakdown (Craftsmanship)",
      "headline": "Aircraft-Grade Aluminum. 40hr Battery.",
      "subtext": "Precision acoustic drivers engineered for lossless studio playback.",
      "discount_tag": "Flagship Edition",
      "cta_text": "Explore Specs",
      "visual_hierarchy": "F-Pattern technical specification layout"
    },
    "direct_urgency": {
      "variant_id": "Direct Urgency (Flash Clearance)",
      "headline": "Flash Sale Ends Tonight — 40% Off",
      "subtext": "Limited warehouse stock remaining. Claim yours before it sells out.",
      "discount_tag": "Save 40% Today",
      "cta_text": "Claim Discount",
      "visual_hierarchy": "Z-Pattern high-visibility urgency banner"
    },
    "lifestyle_identity": {
      "variant_id": "Lifestyle & Identity (Status Elevation)",
      "headline": "Designed for Those Who Refuse to Blend In",
      "subtext": "Elevate your daily workspace with timeless Scandinavian aesthetics.",
      "discount_tag": "Modern Living",
      "cta_text": "Upgrade Your Space",
      "visual_hierarchy": "Minimalist centered editorial hierarchy"
    },
    "value_comparison": {
      "variant_id": "Value Comparison (Anchor Economics)",
      "headline": "Studio-Quality Audio Without the $400 Price Tag",
      "subtext": "Direct-to-consumer pricing. The same audiophile components for half the cost.",
      "discount_tag": "Direct Value",
      "cta_text": "Compare & Save",
      "visual_hierarchy": "Side-by-side anchor comparison flow"
    }
  }
}
```

*Backward-Compatibility Guarantee:* Top-level keys `variant_a_spec` (maps to `feature_breakdown`) and `variant_b_spec` (maps to `direct_urgency`) remain populated on every response.

---

## 8. Strategic Interface Seams (Sprint 2 & 3 Roadmap)

> **Locked in v1:** §8.1 Brand Kit Vault (REQ-9, contract rows 5–6) and §8.2 URL Ingestion (REQ-10, contract row 4) are live contract surfaces. §8.3 (REQ-11) is a CV quality gate with no HTTP surface. §8.4–8.5 are parked with the Canva integration.

### 8.1 Brand Kit Vault (REQ-9) — LOCKED (Archimedes, 2026-10-17)

> **Status: locked, not a candidate seam.** Routes are contract rows 5–6 in `api-contract-v1.md` §1; schema, validation, error codes and the conformance-test delta are specified in §3.4 / §4 / drift entry **D8**. This section owns the *integration* design only. The contract document, `backend/app/api/routes_brand.py`, its `main.py` inclusion, and the test edits must land as one atomic change (until then `test_inventory_matches_registered_routes` is red by design).

#### Module & Ownership

| Concern | Module | Note |
|---|---|---|
| HTTP surface | `app/api/routes_brand.py` (new router, included under `/api`) | POST + GET only; object-shape errors |
| Persistence | `app/db/orm.py` → `class BrandKit(Base)` (`__tablename__ = "brand_kits"`) | Created by `init_db()` create_all; schema = ARCH §5 ERD |
| DB access | `app/db/engine.py` → `get_session()` | Same sync pattern as the rest of v1 |
| Palette override | `app/cv_tools/color_palette.py` → `apply_brand_palette(palette, primary_hex, secondary_hex)` (new pure function) | `extract_color_palette` untouched |
| Layout / stamping | `app/canva_engine/layout_adapter.py` → `adapt_layout_for_aspect_ratio(..., brand_kit=None)` | New optional param only |
| Rendering / logo | `app/canva_engine/renderer.py` → `render_poster_image(..., logo_path=None)` | Graceful no-op if the file is missing |
| Pipeline glue | `app/api/routes.py` (generate handler) + `app/state.py` (`AdEngineState.brand_kit`) | Loaded once per request, applied pre-graph |

#### Persistence & Identity

- `brand_id = "brand_" + uuid4().hex[:12]` — string PK, matches the ERD annotation; **not** a UUID column.
- ORM columns: `id` (PK), `brand_name`, `logo_path`, `primary_hex`, `secondary_hex`, `font_family_preference`, `default_disclaimer`, `created_at`, `updated_at` (UTC, `utcnow()`).
- `logo_path` is the **absolute filesystem path** (`backend/static/uploads/brand_{brand_id}_logo.png`, gitignored); the API returns only `logo_url = /static/uploads/{filename}`. `logo_path` never appears in a response.
- Optional columns serialize as `null` when unset. `POST` always inserts (no upsert, no name uniqueness); no list endpoint in v1 (D8).

#### Generate-Time Flow (REQ-9.1)

Branding applies **only** in `POST /api/generate-ad`, before `graph.invoke` — ingest endpoints stay brand-agnostic:

```mermaid
flowchart TD
    A["POST /api/generate-ad<br/>brand_id (optional, default '')"] --> B{"brand_id non-empty?"}
    B -- "no" --> E["state.brand_kit = None<br/>pipeline unchanged"]
    B -- "yes" --> C{"kit exists?"}
    C -- "no" --> C1["404 brand_not_found<br/>object error shape"]
    C -- "yes" --> D["apply_brand_palette(palette_data,<br/>primary_hex, secondary_hex)<br/>state.brand_kit = kit dict"]
    D --> F["graph.invoke:<br/>MI derives brand_palette from overridden palette"]
    F --> G["Art Director: variant A from palette;<br/>brand branch rewrites variant B colors"]
    G --> H["Canvas Builder / layout_adapter:<br/>disclaimer stamp + font_family + logo placement"]
    H --> I["renderer draws logo with contrast treatment"]
    I --> J["Compliance Critic (unchanged;<br/>logo is a normal audited element)"]
```

1. Route loads the kit by `brand_id` (404 if absent) and sets `AdEngineState.brand_kit` (new `Optional[dict[str, Any]]` key, default `None`).
2. When `primary_hex`/`secondary_hex` are set, `apply_brand_palette` runs on the request's `palette_data` **before** `graph.invoke`, so `market_intelligence.brand_palette`, `variant_a_spec`, gradients and text colors all derive from the branded palette in one pass.
3. `layout_adapter` receives `brand_kit` for disclaimer/font/logo placement; `renderer` receives the logo path.
4. No generate response keys are added (D8).

#### Hex Override Semantics (REQ-9.1 AC2)

Brand hex values are **overrides, not seeds** — the exact stored hex must appear in the output even when it is absent from the photo (K-Means seeding alone cannot guarantee that). Applied by `apply_brand_palette`:

| Palette token | With brand kit | Without |
|---|---|---|
| `dominant_hex` | `primary_hex` exactly | K-Means dominant |
| `accent_hex` | `secondary_hex` exactly | K-Means accent |
| `background_gradient` | `primary_hex` at OKLab L×0.55 and L×0.80 (existing transform) | photo-derived |
| `complementary_hex` | `primary_hex` hue-rotated 180° in OKLab | photo-derived |
| `luminance`, `recommended_text_color` | recomputed from the branded gradient | as extracted |
| `palette[]` | `[primary, secondary]` + photo clusters with ΔE2000 ≥ 10 against both, up to 3 — brand colors always occupy the first two slots | 5 extracted tokens |

Governing decision (governance call, flagged to @Chief): with a kit present, **Variant B also honors the brand** — its `bg_gradient` = `palette.background_gradient`, `accent_color` = `palette.accent_hex`, `text_color` = `palette.recommended_text_color`, replacing the hardcoded purple/gold defaults. Variant A already derives from `palette_data` and needs no branch.

#### Disclaimer Pinning (REQ-9.1 AC3)

- Per-ratio boxes are **unchanged**: 1:1 8%/90%/84%/4%, 9:16 10%/77%/72%/2%, 16:9 6%/85%/50%/5%, A4 8%/88%/84%/4% (A4 font 12).
- Non-empty kit `default_disclaimer` replaces the disclaimer **text** in all four ratios; when unset, per-ratio defaults apply.
- Order of operations in the layout pass: build ratio layout → apply `layout_overrides` (actuator) → stamp brand (disclaimer text + `font_family` on `headline`/`subtext`/`disclaimer` elements) → place logo **last**, so actuator-moved headlines are respected.
- `draw_block` gains a `min_size: int = 10` kwarg; the disclaimer block passes `min_size=8`. The existing clip loop remains the last-resort bound.

#### Font Application (REQ-9.1 AC4)

Kit `font_family_preference` (canonical token from `typography_engine.FAMILIES`) is stamped as `font_family` on `headline`, `subtext` and `disclaimer` elements. The renderer resolves `el.get("font_family", "plus_jakarta_sans")`; `badge` and `cta` keep `Plus Jakarta Sans` by design (chips must stay legible under any brand font). `GET` is read-only — applying a kit changes nothing until a generate call passes its `brand_id`.

#### Watermark Placement & Contrast Treatment (REQ-9.2)

Placed as a layout element `{"id","type":"logo","x","y","w","h"}` (no `text`/`font_size`) — so it flows through compliance audits like any element (safe zones yes; text density no):

- **Scale:** `s = min(0.12 * W / nat_w, 0.06 * H / nat_h)` — uniform, the cap is the only bound; a smaller logo is never upscaled.
- **Safe bounds:** `check_platform_safe_zones([], ratio, W, H)` safe box + 20 px padding on all sides (top-left never enters the 9:16 header rail; right edge never enters the right rail).
- **Candidates, in order:** top-left → top-right (`x = max_x_eff − 20 − w`, where `max_x_eff = 0.82 W` only if the box intersects the 9:16 right-rail band, else the safe `max_x`).
- **Collision:** `check_aabb_intersection` against every existing element; a candidate is taken only if wholly free.
- **Ladder (REQ-9.2):** try TL → TR at full scale → TL → TR at 50% scale → **skip** (no logo element; the renderer no-ops). Logo placement runs *after* headline/disclaimer stamping so it never displaces text.
- **Contrast rule:** logo reference color = alpha-weighted mean RGB; background = mean RGB of the **composited** poster region under the box, sampled before pasting (also covers product-shadow bleed). Ratio via `wcag_contrast.calculate_contrast_ratio`:
  - ≥ 3.0 → paste as-is.
  - < 3.0 → blur the crop (radius `max(8, min(w, h) // 8)`) + scrim of the background hex at alpha 110 rounded to 10 → re-measure the actual region → if still < 3.0, recolor the alpha silhouette to `suggested_foreground(bg_hex)` (guaranteed ≥ 3.0).
- **Renderer:** `render_poster_image(..., logo_path=None)` — missing/unreadable file logs and skips; never raises.

**Unverified at lock time:** final blur/scrim constants are design defaults, not measured — Inspector should confirm the ≥3.0 outcome holds on real logos during conformance.

### 8.2 1-Click URL-to-Ad Ingestion (REQ-10) Seam
- **Endpoint:** `POST /api/ingest-url`.
- **Scraper Engine:** Extracts OpenGraph, Twitter Card, and Schema.org `Product` JSON-LD from public e-commerce links (Shopify, Amazon, Etsy, WooCommerce).
- **Auto-Pipeline Seeding:** Downloads highest-resolution product image into BiRefNet segmentation; auto-populates `product_name`, price, rating, and USP in `AdEngineState`.

### 8.3 OpenCV Visual Saliency & Interactive Heatmaps (REQ-11) Seam
- **Engine:** `cv2.saliency.StaticSaliencySpectralResidual` processes rendered PNGs in <15ms.
- **Metrics:** Computes 10x10 density matrix and focal weights (`product_weight`, `headline_weight`, `cta_weight`).
- **Heatmap Visualization:** Backend generates semi-transparent plasma colormap PNG for studio overlay toggle in `MixboardViewer.tsx`.

### 8.4 Canva Connect Folders & Comments (REQ-12) Seam
- **Folders API:** Calls `POST /rest/v1/folders` (scope `folder:write`) to create or query `"CLEO Ad Studio / {product_name}"` and moves all published creatives and asset cutouts into it.
- **Comments API:** Calls `POST /rest/v1/comments` (scope `comment:write`) to pin an audit summary thread on the new design (Overall Score, WCAG Contrast Ratio, Safe Zone Verification, Active Psychological Angle).

### 8.5 Canva Model (a) Brand Template Autofill Strategy (REQ-13) Seam
- **Strategy Class:** `AutofillStrategy(PublishStrategy)` implemented in `canva_engine/autofill_strategy.py`.
- **Dataset Mapping:**
  - `TEXT` variables: `headline`, `subtext`, `discount_tag`, `cta_text`, `disclaimer`.
  - `IMAGE` variables: `product_cutout`, `background_stage`.
- **Job Flow:** Dispatches `POST /rest/v1/autofills`, polls `GET /rest/v1/autofills/{jobId}`, and returns editable native Canva design URLs with graceful fallback to Model (b).

---

## 9. Contract Conformance & Quality Gates

The system architecture enforces zero divergence between documentation and code:
1. **Contract Conformance Suite:** `pytest backend/tests/test_contract_conformance.py` validates that all six registered routes, Pydantic models, status codes, and error taxonomies match `docs/api-contract-v1.md`. The REQ-9 rows (D8) land atomically with `routes_brand.py` and the test edits.
2. **Actuator Convergence Test:** Integration tests verify that the self-correction loop resolves compliance failures within <= 3 iterations and terminates with `is_approved = True` whenever mathematically recoverable.
3. **Mocked Canva Test Suite:** Outbound Canva traffic is 100% mocked via `respx` and `canva_fakes.py`, ensuring CI pipelines execute without live credentials or external dependencies.

---

## 10. Architectural Sunsets & Deprecations

- **Deprecated:** Legacy rembg U2-Net is superseded by BiRefNet / IS-Net.
- **Deprecated:** Naive midpoint gaze calculation (`mid_x > w/2`) is replaced by contour moment inertia.
- **Deprecated:** Euclidean RGB color clustering is replaced by OKLab perceptual clustering.
- **Sunset:** The open-loop logging bug in `compliance_critic.py` is permanently resolved by `layout_overrides` parameter mutation.

---

*End of ARCHITECTURE-v1.md (v2.0). Approved for implementation by Archimedes.*
