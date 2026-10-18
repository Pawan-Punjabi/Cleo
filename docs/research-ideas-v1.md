# CLEO — Research & Feature Ideas Report (v1)

**Role:** Researcher (Research Guy)  
**Date:** 2026-10-16  
**Subject:** Sourced Benchmark Analysis, Existing Built-In Function Refinements, and Strategic New Capabilities for Project CLEO  
**Target Codebase:** `C:\Users\Pawan\Desktop\Cleo` (`backend`, `frontend`, `docs`)  
**Status:** Complete Brief for Pawan & ProductMan Review  

---

## 1. Executive Summary (The Answer First)

Project CLEO possesses a solid, highly differentiated core architecture: a cyclic LangGraph multi-agent pipeline combining deterministic local computer vision, LLM-driven market/art direction, responsive rendering, and automated compliance auditing, delivering directly into a connected Canva account.

However, an in-depth audit of the live implementation against 2024–2026 industry benchmarks (AdCreative.ai, Meta Advantage+ Creative, Adobe Firefly Services, Canva Connect REST API) reveals **one critical architectural bug** and **three major tiers of opportunity**:

1. **Critical Defect — Broken Self-Correction Actuation:** In `backend/app/agents/compliance_critic.py`, when density or safe-zone audits fail, the critic logs descriptive remediation messages (e.g. *"Auto-fixed text density: Compacted headline box size by 15%"* and *"Shifted top headline Y-offset by +20px"*), but **it never actually updates layout dimensions, font sizes, or coordinates in `variant_spec`**. As a result, subsequent LangGraph iterations (2 and 3) re-render the exact same layout coordinates, failing or exhausting without genuine self-healing.
2. **Built-In Function Refinements (Zero Cloud Cost Upgrades):**
   - **CV Segmentation (`segmentation.py`):** Drop-in upgrade from legacy `u2net` (2020, ~0.707 mIoU) to `birefnet-general` or `isnet-general-use` via `rembg.new_session()`, providing +15.4% mIoU, sub-pixel edge matting, and preservation of fine hair and transparent glass.
   - **Gaze / Orientation Estimation (`segmentation.py`):** Replace the naive horizontal midpoint heuristic (`mid_x > width/2`) with contour moment inertia / principal axes analysis, or 1-shot visual grounding via Gemini Vision.
   - **Color Harmony (`color_palette.py`):** Upgrade RGB Euclidean K-Means clustering to CIELAB/OKLab Delta-E clustering to eliminate muddy gradient transitions and ensure true perceptual color balance.
   - **WCAG Audit (`wcag_contrast.py`):** Audit multi-point gradient sampling under the text bounding box rather than evaluating only the top gradient stop `bg_gradient[0]`.
   - **Safe Zones (`collision_math.py`):** Add asymmetric platform margins (accounting for the TikTok/Reels right-rail icon column and bottom caption blocks).
   - **Visual Saliency (`saliency_sim.py`):** Replace the synthetic 10x10 mock grid with real image saliency using `cv2.saliency` (Spectral Residual / Fine Grained, <10ms CPU).
3. **High-Value New Capabilities (Strategic Roadmap):**
   - **Brand Kit Ingestion & Logo Placement:** Ingestion of brand logo PNGs with intelligent non-colliding watermarking and brand palette locking.
   - **Multi-Template Layout Archetypes:** Expand beyond a single rigid layout to 4 proven design archetypes (Hero Product, Minimalist Editorial, Retail Promo Badge, Split Card).
   - **Canva Campaign Organization & Compliance Annotations:** Leverage Canva Connect **Folders API** (`/rest/v1/folders`) to house campaigns cleanly, and **Comments API** (`/rest/v1/comments`) to pin compliance audit notes directly to the published Canva design.
   - **Interactive UI Heatmap Overlay:** Render the visual saliency density map directly on top of the poster preview in the frontend.

---

## 2. Deep Audit of Existing CLEO Built-in Functions & Required Refinements

### 2.1 Computer Vision Layer (`backend/app/cv_tools/`)

#### 1. Segmentation & Matting (`segmentation.py`)
- **Current Implementation:** Calls `rembg.remove(raw_img)` with default `u2net` (2020 architecture, ~170MB). Fallback is a primitive threshold (`r > 240 & g > 240 & b > 240`).
- **Limitation:** `u2net` produces binary hard masks with blurred boundaries on fine hair, textiles, and transparent materials (perfumes, bottles). Benchmark mIoU on DUTS-TE is ~0.707. The fallback fails on any background that is not near-pure white studio paper.
- **Refinement:**
  1. Leverage `rembg.new_session("birefnet-general")` or `rembg.new_session("isnet-general-use")`. BiRefNet achieves ~0.816 mIoU (+15.4% improvement) with bilateral reference reconstruction for sub-pixel 8-bit soft alpha matting.
  2. Implement an adaptive GrabCut or Otsu edge-aware fallback for keying non-studio photos when offline.

#### 2. Gaze Direction & Subject Orientation (`segmentation.py`)
- **Current Implementation:**
  ```python
  mid_x = (min_x + max_x) / 2
  gaze_direction = "left" if mid_x > (width / 2) else "right"
  ```
- **Limitation:** This does not measure gaze or orientation; it merely checks which half of the raw photo the product is centered on. If a product faces left but sits on the left side of the photo, CLEO incorrectly marks it as pointing `"right"`.
- **Refinement:**
  1. For physical products, compute the **Principal Axis of Inertia** and contour moments via OpenCV (`cv2.moments`, `cv2.minAreaRect`) to determine directional orientation.
  2. For human models / apparel, run lightweight face/pose landmarking (MediaPipe FaceMesh or YOLO-Pose) to detect real eye-gaze and head pose vectors.
  3. When an LLM key is configured, pass the cropped product to Gemini Vision for a 1-shot visual grounding tag (`facing: left|right|center`).

#### 3. Color Extraction & Gradient Synthesis (`color_palette.py`)
- **Current Implementation:** K-Means clustering (5 clusters) performed in RGB Euclidean space. Background gradient generated via linear multiplier: `grad_start = dominant * 0.4`, `grad_end = dominant * 0.9 + 20`.
- **Limitation:** RGB color space is perceptually non-uniform. Two colors with identical Euclidean distance in RGB can appear drastically different to human eyes. Naive scalar multiplication creates murky, desaturated midtones.
- **Refinement:**
  1. Convert sampled pixels to **CIELAB (L*a*b*)** or **OKLab** before clustering. Measure color distances using CIE Delta E (2000).
  2. Synthesize background gradients using perceptual color harmony formulas (e.g., analogous 30-degree hue shift or triadic accent) in HSL/OKLCH color space.

#### 4. WCAG Contrast Compliance (`wcag_contrast.py`)
- **Current Implementation:** Computes relative luminance and evaluates against `bg_gradient[0]` (the top color of the gradient).
- **Limitation:** In vertical linear gradients (especially dark-to-light), the text box may span from Y=0.18 to Y=0.40. The top of the headline might have a 6:1 contrast ratio against `bg_gradient[0]`, but the bottom text might drop below 2.8:1 against the lighter midtone gradient.
- **Refinement:** Multi-point gradient sampling: calculate the background color directly under the headline's top, middle, and bottom boundaries, asserting that the minimum contrast across all sampled points satisfies WCAG 2.1 AA (4.5:1).

#### 5. Platform Safe Zones & Text Density (`collision_math.py`)
- **Current Implementation:** Symmetric margins on sides (0.08), top (0.14), bottom (0.18) for 9:16. Text density computes sum of text element bounding box areas (`w * h`).
- **Limitation:**
  - Modern vertical video platforms (TikTok, Instagram Reels, YouTube Shorts) have **asymmetric right rails**: profile icons, like, comment, and share buttons occupy the right 15% - 20% of the screen between Y=0.40 and Y=0.80. CLEO currently permits text or CTA elements in this zone.
  - Text density based on bounding boxes penalizes large headlines with significant internal whitespace.
- **Refinement:**
  1. Introduce platform-specific safe zone masks (TikTok / Reels / Shorts presets) with right-hand action column exclusion boxes.
  2. Implement glyph-level pixel coverage estimation for text density.

#### 6. Visual Saliency Simulation (`saliency_sim.py`)
- **Current Implementation:** Fills an abstract 10x10 numpy matrix with hardcoded weights around the product bbox.
- **Limitation:** It is a simulated placeholder that does not evaluate visual contrast, font prominence, or actual human eye fixation patterns.
- **Refinement:** Integrate OpenCV's built-in **`cv2.saliency.StaticSaliencySpectralResidual`** or **`StaticSaliencyFineGrained`** (<10ms CPU execution). Run this directly on the rendered poster PNG to generate an authentic saliency map that computes true visual fixation scores.

---

### 2.2 Agent Orchestration & Self-Correction Engine (`backend/app/agents/`)

#### 1. The Self-Correction Actuator Defect (`compliance_critic.py` -> `canvas_builder.py`)
- **The Defect:** In `run_compliance_critic_agent`, when density or safe-zone checks fail, the critic logs:
  `micro_fix_msg.append("Auto-fixed text density: Compacted headline box size by 15%...")`
  `micro_fix_msg.append("Auto-fixed safe zones: Shifted top headline Y-offset by +20px...")`
  However, **no code modifies the layout coordinates, font sizes, or offsets in `variant_spec` or `state`**. On the next LangGraph cycle, `canvas_builder` simply re-calls `adapt_layout_for_aspect_ratio(variant_spec, ...)` with the exact same inputs!
- **Refinement:**
  Introduce an explicit `layout_overrides` dictionary inside `variant_spec` (e.g., `{"headline_font_scale": 0.85, "y_offset_px": 25}`). Have `adapt_layout_for_aspect_ratio` read and apply these overrides, ensuring iterations 2 and 3 actively resolve the violations.

#### 2. Art Direction & Copywriting Frameworks (`art_director.py`)
- **Current Implementation:** Generates "Variant A (feature-focused)" and "Variant B (urgency/offer-focused)".
- **Refinement:** Support recognized, high-converting marketing copywriting frameworks:
  - **AIDA:** Attention (Headline), Interest (Subtext), Desire (Value Prop), Action (CTA).
  - **PAS:** Problem, Agitate, Solution.
  - **BAB:** Before, After, Bridge.
  Allow the user or Art Director agent to select the framework to maximize creative diversity.

#### 3. Typography & Dynamic Font Sizing (`renderer.py` / `layout_adapter.py`)
- **Current Implementation:** Hardcoded font sizes (e.g., `font_size: 48` for headline, `24` for subtext). Falls back to Pillow's pixelated `ImageFont.load_default()` if custom TTF paths are not loaded.
- **Refinement:**
  1. Bundle verified open-source fonts (e.g., Inter, Montserrat, Playfair Display) in `backend/static/fonts/`.
  2. Implement dynamic font auto-scaling: dynamically measure text dimensions using `draw.textbbox()` and scale font size down until text fits within the allotted bounding box without clipping.

---

### 2.3 Canva Integration & Export Engine (`backend/app/canva_engine/`)

#### 1. Canva Connect REST Model Evolution
- **Current v1 Decision:** Model (b) — Upload rendered PNG as an asset via `POST /rest/v1/asset-uploads`, create a design via `POST /rest/v1/designs` seeded from the asset. This generates a flat, non-editable Canva design that works on all Canva accounts with minimal OAuth scopes.
- **v1.x Evolution (Model a - Editable Designs):**
  Integrate Canva **Brand Templates + Autofill API**:
  - Requires scopes: `brandtemplate:meta:read`, `brandtemplate:content:read`, `design:content:write`, `design:content:read`, `asset:write`, `asset:read`.
  - Workflow: Retrieve template fields via `GET /rest/v1/brand-templates/{brandTemplateId}/dataset`, map CLEO's `headline`, `subtext`, `cta_text`, and product `asset_id` into `POST /rest/v1/autofills`, poll job status, and return the editable Canva design.
  - Architecture Fit: Already anticipated by Archimedes' `PublishStrategy` interface.

#### 2. Canva Workspace Organization via Folders API
- **Current Implementation:** Published designs land directly in the user's root Canva design folder.
- **Refinement:** Integrate Canva's **Folders API** (`POST /rest/v1/folders`, scope `folder:write`). Automatically create or retrieve a folder named `"CLEO Ad Studio / {Product Name}"` and move published designs and uploaded assets into that folder via `POST /rest/v1/folders/move`.

#### 3. Automated Compliance Pinning via Comments API
- **Current Implementation:** Compliance audit reports are only visible inside CLEO's dashboard.
- **Refinement:** Integrate Canva's **Comments API** (`POST /rest/v1/comments`, scope `comment:write`). When a design is published, CLEO automatically creates a top-level comment thread on the Canva design:
  *"CLEO Quality Audit (Score: 92/100): Passed WCAG 2.1 AA (Contrast 6.4:1), Platform Safe Zones Clear, Saliency Flow Optimal."*
  This is a compelling feature for marketing agencies delivering work directly into client Canva workspaces.

---

## 3. High-Value New Capabilities (Prioritized Roadmap)

| Feature / Capability | Category | Priority | Business & Technical Value | Implementation Complexity |
|---|---|---|---|---|
| **1. Self-Correction Actuator Fix** | Bugfix / Core | **P0 (Immediate)** | Fixes silent no-op loop; enables genuine self-healing for text density and safe zones. | Low (modify `compliance_critic.py` & `layout_adapter.py`) |
| **2. BiRefNet Segmentation Upgrade** | CV Engine | **P1 (High)** | Increases mIoU from 0.707 to 0.816; preserves transparent glassware and fine hair. Zero cloud cost. | Low (`rembg.new_session("birefnet-general")`) |
| **3. Multi-Template Layout Archetypes** | Design / Engine | **P1 (High)** | Eliminates visual monotony by providing 4 distinct layout styles (Hero, Minimal, Retail Badge, Split). | Medium (extend `layout_adapter.py` templates) |
| **4. Brand Kit Ingestion & Logo Placement** | Agency Feature | **P1 (High)** | Allows users to upload brand logo PNG, enforce custom primary/secondary hex codes, and pick font families. | Medium (frontend upload + renderer compositing) |
| **5. Real OpenCV Visual Saliency & Heatmap** | CV / UI | **P2 (Medium)** | Computes genuine image fixation using Spectral Residual; renders visual heatmap overlay in Studio UI. | Medium (integrate `cv2.saliency` + canvas overlay) |
| **6. Canva Folders & Audit Comments** | Canva Integration | **P2 (Medium)** | Auto-organizes designs into project folders and pins compliance reports onto Canva designs. | Medium (add Folders & Comments endpoints to `canva_client.py`) |
| **7. Multi-Lingual Copy Generation** | AI / Copy | **P3 (Future)** | Generates localized copy variations across languages while auto-scaling fonts to fit layout constraints. | Medium (prompt engineering in `market_intelligence`) |
| **8. Model (a) Canva Autofill Strategy** | Canva Integration | **P3 (Future)** | Produces fully editable Canva designs for Pro/Enterprise users with pre-configured Brand Templates. | High (Autofill polling pipeline + dataset schema mapping) |

---

## 4. Industry Benchmarks & SOTA Competitive Landscape

| Capability / Benchmark | CLEO (Current Baseline) | Industry SOTA (AdCreative.ai / Meta / Adobe) | CLEO Target (Post-Refinement) |
|---|---|---|---|
| **Background Isolation** | `rembg` (U2-Net, 2020) (~0.707 mIoU) | BiRefNet / RMBG-2.0 / SAM 2 (~0.816–0.85 mIoU, 8-bit soft matte) | BiRefNet (`rembg` general session) |
| **Color Extraction** | RGB Euclidean K-Means | CIELAB / OKLab Delta E perceptual clustering + Harmonization | OKLab clustering + complementary gradients |
| **Design Compliance Gate** | WCAG 2.1 (top stop only) + static safe margins | Dynamic platform safe zones (TikTok/IG rails) + APCA / WCAG 2.2 | Multi-point gradient WCAG check + asymmetric rails |
| **Layout Adaptability** | 1 rigid template per aspect ratio | Dynamic Creative Optimization (DCO) + multiple style archetypes | 4 style archetypes (Hero, Minimal, Promo, Split) |
| **Quality Scoring** | Synthetic formula (WCAG, density, safe zone, mock saliency) | Machine learning Creative Scoring AI (CTR/CVR predictive models) | Enhanced weighted score + real OpenCV saliency |
| **Handoff Ecosystem** | Flat PNG create-design in root Canva drive | Cloud ecosystem sync (Meta Ads, Google Ads, Canva, Figma) | Canva Folders, Audit Comments + v1.x Autofill |

---

## 5. Primary Source Evidence & Documentation Links

1. **Canva Connect REST API Official Documentation:**
   - Connect API Overview: [canva.dev/docs/connect](https://www.canva.dev/docs/connect)
   - Autofill API Reference: [canva.dev/docs/connect/api-reference/autofills/](https://www.canva.dev/docs/connect/api-reference/autofills/)
   - Brand Templates API Reference: [canva.dev/docs/connect/api-reference/brand-templates/](https://www.canva.dev/docs/connect/api-reference/brand-templates/)
   - Folders API Reference: [canva.dev/docs/connect/api-reference/folders/](https://www.canva.dev/docs/connect/api-reference/folders/)
   - Comments API Reference: [canva.dev/docs/connect/api-reference/comments/](https://www.canva.dev/docs/connect/api-reference/comments/)
   - Exports API Reference: [canva.dev/docs/connect/api-reference/exports/](https://www.canva.dev/docs/connect/api-reference/exports/)
   - Official Canva Connect Starter Kit: [github.com/canva-sdks/canva-connect-api-starter-kit](https://github.com/canva-sdks/canva-connect-api-starter-kit)
2. **Computer Vision & Saliency Benchmarks:**
   - BiRefNet (Bilateral Reference Network for High-Resolution Dichotomous Image Segmentation): [arxiv.org/abs/2401.03407](https://arxiv.org/abs/2401.03407) / [github.com/ZhengPeng7/BiRefNet](https://github.com/ZhengPeng7/BiRefNet)
   - BRIA RMBG-2.0 (BiRefNet architecture on commercial enterprise dataset): [huggingface.co/briaai/RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0)
   - Rembg Documentation & Model Session Catalog: [pypi.org/project/rembg/](https://pypi.org/project/rembg/)
   - OpenCV Contrib Saliency Module (`StaticSaliencySpectralResidual` & `StaticSaliencyFineGrained`): Hou & Zhang (CVPR 2007) / Montabone & Soto (2010)
3. **Color, Typography & Accessibility Standards:**
   - W3C Web Content Accessibility Guidelines (WCAG) 2.2: [w3.org/TR/WCAG22/](https://www.w3.org/TR/WCAG22/)
   - Advanced Perceptual Contrast Algorithm (APCA / WCAG 3.0 draft): [w3.org/WAI/GL/task-forces/silver/wiki/Visual_Contrast_of_Text_Subgroup](https://www.w3.org/WAI/GL/task-forces/silver/wiki/Visual_Contrast_of_Text_Subgroup)
   - OKLab Color Space Specification: [bottosson.github.io/posts/oklab/](https://bottosson.github.io/posts/oklab/)

---

## 6. What Could Not Be Verified / Open Unknowns

1. **Canva Autofill Developer Approval SLA:** Canva Connect's Autofill capability requires developer portal registration and approval for `brandtemplate:*` and autofill endpoints. The exact approval latency and prerequisites for self-hosted developer integrations cannot be verified without submitting an active app registration.
2. **Local CPU Latency of BiRefNet Weights on Standard User Laptops:** While BiRefNet provides ~15% higher accuracy than U2-Net, its weights (~900MB–1.1GB ONNX) require ~10–15 seconds when evaluated purely on single-threaded laptop CPUs without ONNX Runtime DirectML/CUDA acceleration. `isnet-general-use` (~180MB) may serve as a faster compromise for lower-spec host machines.
3. **Ad Platform 20% Text Enforcement Status:** While Meta officially eliminated automated ad delivery penalties for the 20% text rule in late 2020, modern ad performance benchmarks confirm that creatives with <20% text density achieve significantly lower Cost Per Acquisition (CPA) and higher audience retention. Whether CLEO should treat >20% text as a hard blocker or a soft advisory warning remains a product decision for Pawan and ProductMan.
