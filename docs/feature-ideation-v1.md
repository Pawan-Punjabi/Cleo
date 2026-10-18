# CLEO — Feature Ideation & Product Discovery Document (v1)

**Document ID:** `CLEO-DOC-IDEA-001`  
**Author:** Idea Bot (Ideation & Discovery Partner)  
**Status:** Pending User Acceptance (Review by Pawan -> Handoff to ProductMan)  
**Project:** CLEO (Autonomous Multi-Modal AI Advertisement Studio)  
**Target Repository:** `C:\Users\Pawan\Desktop\Cleo`  
**Date:** October 16, 2026  

---

## 1. Executive Summary & Product Opportunity

CLEO is designed as an autonomous multi-modal advertisement poster studio that transforms raw product photos into polished, high-converting ad creatives across multiple aspect ratios (`1:1`, `9:16`, `16:9`, `A4`). 

The current v1 baseline establishes an impressive architectural foundation: a cyclic 4-agent LangGraph workflow (`market_intel` -> `art_director` -> `canvas_builder` -> `compliance_critic`), deterministic CV preprocessing (`rembg`, K-Means, WCAG luminance math, safe zone checks, and saliency simulation), local Pillow rendering, and a real Canva Connect REST integration using Model (b) asset-upload.

However, moving from a functional prototype to a high-converting, differentiated studio requires:
1. **Refining existing built-in functions** where heuristics are overly simplistic or disconnected (e.g. naive horizontal gaze tracking, unstyled bitmap text rendering, open-loop self-correction logs).
2. **Proactively challenging product assumptions** that limit user value (e.g. flat non-editable Canva designs, manual data entry, 2 rigid copy variants).
3. **Introducing high-impact new functions** evaluated across Product (market fit & value creation), Design (usability & aesthetic excellence), and Engineering (feasibility & platform capability).

---

## 2. Challenging Core Product Assumptions

As standing instructions dictate, prior to locking features or UI, we rigorously challenge the implicit assumptions in the CLEO baseline:

| # | Current Baseline Assumption | Critical Challenge & Counter-Perspective | Product Implication |
|---|---|---|---|
| **A-1** | **"Users want flat PNG creatives published into Canva."** | If an ad is uploaded as a flat non-editable image, Canva is reduced to a glorified cloud viewer. Canva's core value proposition is **interactive in-editor customization** (tweaking text, fonts, branding). | v1 Model (b) must be treated as a stepping stone. We must prioritize Model (a) (Brand Template + Autofill) or provide in-app interactive layout tweaking so users get true editable control. |
| **A-2** | **"Two A/B copy variants (Feature vs Urgency) are enough."** | Modern performance marketers (D2C brands, media buyers) test 6–10 creatives per ad set across distinct psychological hooks (Social Proof, Problem/Agitate, Aesthetic/Aspiration, Comparison, Founder Story). Two static angles leave massive ad spend optimization on the table. | Upgrade Art Director to a dynamic **Ad Psychology Matrix** generating multiple distinct marketing frameworks with selectable personas. |
| **A-3** | **"Hardcoded heuristics (20% text rule, horizontal mid_x gaze) equal compliance."** | Meta deprecated the strict 20% text penalty rule in 2020; high-text UGC and infographics frequently outperform. Naive gaze heuristic (`mid_x > width/2`) fails on centered products, asymmetrical objects, or non-human subjects. | Modernize the Critic to evaluate **visual clarity, focal tension, and platform-specific UI blocking** rather than outdated arbitrary rules. Use contour PCA or feature detection for subject orientation. |
| **A-4** | **"Pillow default canvas drawing yields production-grade ads."** | Raw Pillow `draw.text()` with system fonts and flat gradient fills produces amateur-looking graphics reminiscent of 2005 web banners. High-converting ads require modern typography (Google Fonts, kerning, line-height, text badges, drop-shadows, textured backdrops). | Upgrade the rendering engine to support rich typography, modern font pairings, layered drop shadows, and styled background treatments (mesh gradients, noise textures, 3D pedestals). |
| **A-5** | **"Sellers are happy manually typing product titles, USPs, and offers."** | Solo sellers and agencies have active Shopify, Amazon, or Etsy listings with high-res photos, star ratings, verified reviews, and feature bullets already formatted. Manual re-entry causes friction. | Introduce **1-Click URL-to-Ad Ingestion** that scrapes e-commerce product pages automatically. |

---

## 3. Audit & Refinement of Built-in Functions

Below is an exhaustive technical audit of CLEO's existing code modules with concrete refinements:

### 3.1 Computer Vision Preprocessing (`cv_tools/`)
* **`segmentation.py` (Background Removal & Gaze Heuristic)**:
  * *Current State:* Uses `rembg` with a simple fallback `r,g,b > 240`. Calculates gaze as `gaze_direction = "left" if mid_x > (width / 2) else "right"`.
  * *Refinement:* 
    1. **Contour Principal Component Analysis (PCA) & Edge Gradient:** Calculate the principal inertia axis of the segmented mask and directional luminance gradients to detect true object orientation (e.g. shoe facing left, bottle label facing forward, camera angled 45°).
    2. **Alpha Matting Post-Processing:** Add edge feathering and erosion to eliminate harsh jagged halos around hair, fur, or glass.
    3. **Ground Plane & Contact Shadow Generator:** Instead of a generic offset box shadow, generate a perspective-projected elliptical contact shadow on the simulated ground plane.
* **`color_palette.py` (Color Extraction & Gradients)**:
  * *Current State:* K-Means in RGB space, picks accent color via Euclidean RGB distance, generates 2-stop vertical linear gradient.
  * *Refinement:*
    1. **Perceptual Color Space (CIELAB / OKLCH):** Compute delta-E color distance to prevent muddy or visually clashing "accent" colors.
    2. **Harmonic Palette Theory:** Generate Triadic, Split-Complementary, and Analogous harmonies rather than a single inverted complementary color.
    3. **Brand Kit Hex Overrides:** Allow injecting fixed corporate brand colors that constrain or anchor the K-Means palette.
* **`collision_math.py` & `wcag_contrast.py` (Compliance Auditing)**:
  * *Current State:* Evaluates bounding box intersections, 20% text rule, and relative luminance contrast against a single background color.
  * *Refinement:*
    1. **Multi-Stop Gradient Contrast Checking:** Check text contrast against the *actual local background region* behind the text coordinates, not just `bg_gradient[0]`.
    2. **Platform UI Safe-Zone Presets:** Expand safe zones beyond a generic 9:16 margin to match exact updated 2026 specs for Instagram Reels, TikTok, YouTube Shorts, and Facebook Feeds.

### 3.2 Cyclic Multi-Agent Workflow (`agents/`)
* **`market_intelligence.py` (Agent 1)**:
  * *Current State:* Single unconstrained LLM prompt parsing JSON via try/except with generic fallback.
  * *Refinement:*
    1. **Pydantic Structured Output:** Use strict JSON schema validation to eliminate JSON parsing failures.
    2. **Framework-Based Intelligence:** Instruct LLM to generate psychological hooks based on verified marketing methodologies: AIDA (Attention, Interest, Desire, Action), PAS (Problem, Agitate, Solution), and Social Proof.
* **`art_director.py` (Agent 2)**:
  * *Current State:* Generates fixed Variant A (Feature) and Variant B (Urgency). Limits discount tag to 20 chars.
  * *Refinement:*
    1. **Multi-Archetype Selection:** Support 4+ creative themes (Minimalist Luxury, High-Energy Direct Response, Editorial Story, Neo-Brutalism).
    2. **Dynamic Typography Pairing:** Specify font families, font weights, letter spacing, and line heights in the variant spec.
* **`canvas_builder.py` & `renderer.py` (Agent 3 & Local Renderer)**:
  * *Current State:* Renders flat PNGs via basic Pillow `draw.text` with default fonts, hardcoded pixel offsets, and basic rectangle pills.
  * *Refinement:*
    1. **Typography & Word-Wrapping Engine:** Implement multi-line text wrapping with automatic font scaling (reducing font size if text exceeds bounding box) and modern bundled Google Fonts (`Plus Jakarta Sans`, `Playfair Display`, `Outfit`, `JetBrains Mono`).
    2. **Visual Staging Components:** Add decorative design elements: discount ribbons, star rating badges, verified purchase pills, and geometric accent containers.
* **`compliance_critic.py` (Agent 4 & Orchestrator Loop)**:
  * *Current State:* Evaluates score; if < 0.85 and iter < 3, logs micro-edits ("Auto-fixed text density", "Shifted top headline") but **never updates layout parameters**, resulting in open-loop failure.
  * *Refinement:*
    1. **True Closed-Loop Parameter Mutation:** When density or safe zone checks fail, mutate actual layout variables (e.g. `variant_spec['headline_scale'] = 0.85`, `layout['elements']['headline']['y'] += 30`) and feed back into `canvas_builder`.
    2. **Visual Attention Heatmap Overlay:** Generate an exportable visual heatmap PNG showing the user exactly where eye gaze flows.

### 3.3 Canva Publish Pipeline (`canva_engine/`)
* **`publish_pipeline.py` & `canva_client.py`**:
  * *Current State:* Implements Model (b) `ImagePublishStrategy` (creates designs from flat image assets).
  * *Refinement:*
    1. **Model (a) Autofill Seam:** Implement `AutofillStrategy` mapped to pre-configured Canva brand templates, allowing editable text and image replacement.
    2. **Canva Folder Management:** Create a dedicated project folder (`CLEO Studio / [Product Name]`) in the user's Canva account to keep outputs organized across all 4 aspect ratios.

---

## 4. Broad Multi-Perspective Brainstorming

Following the `brainstorm-ideas-new` ideation framework, we brainstorm 15 distinct feature ideas across three core perspectives:

### Perspective A: Product Manager (Market Fit, Value Creation, Commercial Viability)
1. **Feature PM-1: 1-Click URL-to-Ad Ingestion (Shopify, Amazon, Etsy, WooCommerce)**  
   *Value:* Eliminates manual photo uploads and copywriting. Fetches high-res product photos, price, title, key bullet points, and customer review snippets in seconds.
2. **Feature PM-2: Dynamic Ad Psychology Matrix (6-Angle Generator)**  
   *Value:* Replaces binary A/B variants with a complete campaign testing suite: (1) Social Proof/Review, (2) Problem/Solution, (3) Comparison/Vs, (4) Feature Highlight, (5) Limited Flash Offer, (6) Lifestyle/Identity.
3. **Feature PM-3: Multi-Client Brand Kit Vault**  
   *Value:* Agencies and multi-brand sellers can save distinct Brand Kits (logo PNGs, brand hex codes, approved font files, legal disclaimers). CLEO enforces brand guidelines automatically across all generations.
4. **Feature PM-4: Direct Ad Network Syndication (Meta & TikTok Ads Export)**  
   *Value:* Beyond Canva, push approved creatives directly into Meta Ads Manager and TikTok Ad accounts as draft ad creatives with pre-filled headlines and descriptions.
5. **Feature PM-5: Multi-Language Ad Transcreation & Currency Localization**  
   *Value:* Instantly translate ad copy and currency ($ -> € -> £ -> ₹) with culturally attuned slogans for global cross-border e-commerce sellers.

### Perspective B: Product Designer (User Experience, Visual Quality, Ergonomics)
1. **Feature DES-1: In-App "Smart Canvas" Interactive Micro-Editor**  
   *Value:* Gives users the power to click and drag elements directly on the preview canvas (nudge headline, scale product image, edit copy inline, re-color badges) without waiting for a re-generation loop.
2. **Feature DES-2: AI Generative Studio Environments (Contextual Staging)**  
   *Value:* Replaces plain colored gradients with photorealistic AI-generated studio podiums (marble, warm wood, minimalist brutalist concrete, soft pastel pedestals) tailored to the product category.
3. **Feature DES-3: Live Interactive Platform Safe-Zone Overlays**  
   *Value:* Toggleable realistic transparent UI masks (Instagram Reels buttons, TikTok captions/sound disc, Facebook sponsored tags) overlaid directly on the canvas preview to visually verify safe bounds.
4. **Feature DES-4: Curated Design Archetypes & Font Palettes**  
   *Value:* One-click visual styling presets: *Scandinavian Minimalist*, *Cyberpunk / High-Tech*, *Luxury Editorial*, *Neo-Brutalist D2C*, *Punchy Retail Clearance*.
5. **Feature DES-5: Simultaneous 4-Ratio Responsive Matrix Grid View**  
   *Value:* A split-screen studio view showing 1:1, 9:16, 16:9, and A4 side-by-side with live synchronization as copy or colors are modified.

### Perspective C: Software Engineer (Technical Innovation, Scalability, Architecture)
1. **Feature ENG-1: Real Closed-Loop Layout Solver (Constraint Satisfaction)**  
   *Value:* Replace rigid heuristic bounding boxes with a Cassowary/spring-based layout solver. Guarantees 0% collision, dynamic font-size relaxation, and 100% WCAG AA compliance programmatically.
2. **Feature ENG-2: High-Fidelity Headless HTML5/CSS & SVG Canvas Renderer**  
   *Value:* Move beyond Pillow limitations. Render posters using an ultra-fast headless Chromium (Playwright/Puppeteer) or SVG-to-Skia pipeline, unlocking rich CSS typography, kerning, backdrop blurs, and vector clarity.
3. **Feature ENG-3: Canva Autofill Engine (Model a Integration)**  
   *Value:* Full implementation of `AutofillStrategy` targeting registered Canva Brand Templates with typed datasets (`TEXT`, `IMAGE`), producing genuinely editable Canva native designs.
4. **Feature ENG-4: Reactive Event-Stream Pipeline (Server-Sent Events / SSE)**  
   *Value:* Stream LangGraph agent execution events in real time to the frontend (`market_intel_done`, `contrast_repaired`, `critic_passed`), providing immediate visual feedback during multi-second runs.
5. **Feature ENG-5: True 3D Depth Estimation & Synthetic Directional Shadow Synthesis**  
   *Value:* Utilize lightweight depth estimation (MiDaS / Depth-Anything) to project realistic 3D contact shadows and ambient occlusion beneath products onto virtual surfaces.

---

## 5. Tri-Perspective Prioritization (Top 5 Ranked Concepts)

We filter and prioritize all 15 ideas using the tri-perspective matrix:
- **Core Value Delivery:** Does this solve the user's primary pain point (generating high-converting, professional ads effortlessly)?
- **Speed to Validate:** Can an initial high-impact version be implemented and tested rapidly?
- **Differentiation Potential:** Does this set CLEO apart from generic image generators?

### Summary of Top 5 Prioritized Concepts

| Rank | Concept Name | Primary Perspective | Impact (1-5) | Feasibility (1-5) | Design Value (1-5) | Speed to Validate |
|---|---|---|:---:|:---:|:---:|---|
| **#1** | **Advanced Typographic Engine & Design Archetypes** | Design + Eng | 5 | 5 | 5 | **Sprint 1 (Immediate)** |
| **#2** | **1-Click URL-to-Ad Ingestion (Shopify/Amazon)** | Product | 5 | 4 | 4 | **Sprint 1-2** |
| **#3** | **Dynamic Ad Psychology Matrix (6-Angle Generation)** | Product + Design | 5 | 5 | 4 | **Sprint 1** |
| **#4** | **Generative AI Studio Staging & Realistic Shadows** | Eng + Design | 4 | 4 | 5 | **Sprint 2** |
| **#5** | **Editable Canva Autofill Integration (Model a)** | Eng + Product | 5 | 3 | 4 | **Sprint 2-3** |

---

## 6. Deep Dives for Top 5 Prioritized Features

### Concept #1: Advanced Typographic Engine & Design Archetypes
* **The Problem:** Current Pillow rendering uses default bitmap text without word wrapping, hierarchy, or brand fonts. Posters look visually unappealing regardless of copy quality.
* **The Solution:** 
  1. Bundle 4 commercial-grade Google Font families (`Plus Jakarta Sans`, `Playfair Display`, `Outfit`, `JetBrains Mono`).
  2. Implement an automated word-wrapping and font-size relaxation algorithm (`layout_adapter.py` + `renderer.py`).
  3. Introduce 4 design archetypes that alter font pairings, badge shapes, and spacing tokens:
     * *Clean D2C Modern* (Sans-serif, clean pill badges, crisp white typography).
     * *Luxury Editorial* (High-contrast Serif headline, gold accents, generous whitespace).
     * *High-Impact Retail* (Bold Condensed typography, high-contrast urgency badges).
     * *Neo-Brutalist* (Heavy borders, monospaced details, vibrant electric accents).
* **Tri-Perspective Analysis:**
  * *Product:* Drastically increases user perceived value; makes ads look agency-grade.
  * *Design:* Establishes distinct visual rhythm, proper optical hierarchy, and legibility.
  * *Engineering:* 100% local Python/Pillow enhancement, zero external API cost, ultra-fast (<50ms).
* **Key Assumptions to Test:**
  * *Assumption:* Auto-wrapped text fits neatly within 9:16 vertical and 16:9 horizontal bounding boxes without overflowing into safe margins.

### Concept #2: 1-Click URL-to-Ad Ingestion (Shopify, Amazon, Etsy)
* **The Problem:** Users must manually save photos, upload them, write a product title, and type value propositions. This creates significant onboarding friction.
* **The Solution:**
  1. Add an input field `product_url` alongside the file upload.
  2. Backend scraper extracts: OpenGraph/JSON-LD metadata, high-resolution product images, product title, price/discount, and bullet points.
  3. Pipeline automatically feeds the primary product photo into `rembg` and populates `market_intelligence`.
* **Tri-Perspective Analysis:**
  * *Product:* Reduces time-to-first-creative from 5 minutes to 15 seconds. Unlocks virality and rapid demo appeal.
  * *Design:* Clean "Paste URL & Generate" hero state in `MixboardSidebar.tsx`.
  * *Engineering:* Implemented via `httpx` + `BeautifulSoup4` + structured metadata parsers (`extruct` / JSON-LD).
* **Key Assumptions to Test:**
  * *Assumption:* Major e-commerce sites don't aggressively bot-block basic OpenGraph and JSON-LD metadata scraping for user-supplied URLs.

### Concept #3: Dynamic Ad Psychology Matrix (6-Angle Campaign Generation)
* **The Problem:** The current system hardcodes Variant A (Feature) and Variant B (Urgency). Real advertisers require diverse hooks to overcome ad fatigue.
* **The Solution:**
  1. Expand `art_director.py` to generate a 6-angle matrix:
     * **Angle 1 (Social Proof):** User review quotation + 5-star badge ("Rated 4.9/5 by 12,000+ customers").
     * **Angle 2 (Problem/Agitation/Solution):** "Tired of X? Meet Y."
     * **Angle 3 (Feature Breakdown):** Technical specs and precision engineering callout.
     * **Angle 4 (Direct Urgency):** Flash sale, discount badge, limited stock urgency.
     * **Angle 5 (Lifestyle / Identity):** Emotional aspiration and status elevation.
     * **Angle 6 (Value / Comparison):** "Why settle for standard when you can have X?"
  2. The UI provides a segmented variant selector to preview and toggle any of the 6 concepts across all 4 aspect ratios.
* **Tri-Perspective Analysis:**
  * *Product:* Shifts CLEO from a "single poster maker" to a "comprehensive ad campaign generator".
  * *Design:* Gives marketers immediate variety to choose the exact emotional tone that fits their audience.
  * *Engineering:* Minimal LLM prompt expansion; state schema updated to hold `variants: dict[str, VariantSpec]`.
* **Key Assumptions to Test:**
  * *Assumption:* Deterministic fallback rules can produce coherent copy for all 6 angles when no LLM API key is present.

### Concept #4: Generative AI Studio Staging & Realistic Directional Lighting
* **The Problem:** Plain 2-stop linear color gradients look flat and sterile, failing to convey premium product quality.
* **The Solution:**
  1. Create a prompt-engineered background synthesis pipeline (via Gemini / Stable Diffusion / Flux / pre-rendered studio templates) generating contextual backdrops:
     * Cosmetic bottles -> Marble slab with soft water ripples and morning sunlight.
     * Running shoes -> Wet asphalt track with dynamic neon lighting.
     * Coffee beans -> Warm wooden countertop with soft burlap texture and warm bokeh.
  2. Calculate object ground contact point and render realistic directional drop shadows and contact ambient occlusion.
* **Tri-Perspective Analysis:**
  * *Product:* Transforms basic cutouts into luxury catalog imagery. Key competitive differentiator.
  * *Design:* Produces depth, environmental grounding, and visual richness.
  * *Engineering:* Can start with a high-res library of procedural studio backdrops, scaling to generative AI synthesis.
* **Key Assumptions to Test:**
  * *Assumption:* Segmented product cutout blends cleanly with generated backgrounds without obvious lighting mismatch.

### Concept #5: Editable Canva Autofill Integration (Model a)
* **The Problem:** Model (b) publishes flat non-editable PNGs. Users cannot edit typos, tweak font sizes, or reposition elements inside Canva.
* **The Solution:**
  1. Pre-register a set of official CLEO brand templates in Canva with tagged fields:
     * `TEXT` fields: `headline`, `subtext`, `discount_tag`, `cta_text`.
     * `IMAGE` fields: `product_cutout`, `background_stage`.
  2. Implement `AutofillStrategy` in `publish_pipeline.py` using Canva Connect's `POST /v1/autofills` API.
  3. When the user clicks "Edit in Canva", Canva opens the design with all text and images as native, editable Canva layers.
* **Tri-Perspective Analysis:**
  * *Product:* Delivers true Canva integration; matches user expectations for "Export to Canva".
  * *Design:* Retains CLEO's algorithmic layout while empowering the user to make final human touches in Canva.
  * *Engineering:* Architecture already prepared via `Strategy` pattern in `publish_pipeline.py`; requires Canva Pro account and template authoring.
* **Key Assumptions to Test:**
  * *Assumption:* Users have access to Canva accounts supporting Autofill / Brand Templates or can fall back to Model (b) seamlessly.

---

## 7. Phased Implementation Roadmap

### Phase 1: Quality & Autonomy Hardening (Sprint 1)
* **Goal:** Elevate visual quality and make the existing multi-agent pipeline truly self-correcting.
* **Deliverables:**
  1. Bundled Google Fonts + Word-wrapping algorithm in `renderer.py`.
  2. Dynamic typography sizing and design archetypes (Modern, Luxury, Retail, Bold).
  3. Closed-loop layout parameter mutation in `compliance_critic.py`.
  4. 6-angle Ad Psychology Matrix in `art_director.py`.

### Phase 2: Friction Reduction & Visual Depth (Sprint 2)
* **Goal:** Eliminate input friction and create studio-grade backdrops.
* **Deliverables:**
  1. 1-Click URL ingestion for Shopify/Amazon product listings.
  2. Generative studio background staging with realistic contact shadows.
  3. Real-time platform safe-zone toggles in the frontend canvas viewer.

### Phase 3: Platform Scale & Ecosystem (Sprint 3)
* **Goal:** Full editable Canva integration and ad platform distribution.
* **Deliverables:**
  1. `AutofillStrategy` (Model a) for editable native Canva designs.
  2. Brand Kit Vault (saved logos, fonts, color palettes).
  3. Direct export to Meta Ads Manager & TikTok Ad campaigns.

---

## 8. Summary of Recommendations for Pawan & Handoff to ProductMan

1. **Immediate Quick Win:** Implement **Concept #1 (Typographic Engine)** and **Concept #3 (Ad Psychology Matrix)**. These require no new infrastructure or external API credentials, run 100% locally in Python, and immediately transform the visual output from amateurish to agency-grade.
2. **High-Impact Workflow Upgrade:** Implement **Concept #2 (URL-to-Ad Ingestion)** to make CLEO instantly lovable for e-commerce store owners.
3. **Ecosystem Completion:** Mature the Canva integration into **Concept #5 (Autofill Strategy)** behind the existing `PublishStrategy` seam as soon as template authoring is finalized.

*Awaiting acceptance from Pawan to pass these recommendations to ProductMan for backlog grooming and PRD formalization.*
