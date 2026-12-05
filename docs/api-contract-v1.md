# CLEO — REST API Contract (v1)

**Document:** api-contract-v1.md
**Status:** Committed baseline for v1 (REQ-7.1 AC1) — Updated for PRD v2.0 Architecture Baseline
**Author:** Archimedes (System Architect)
**Date:** 2026-10-16
**Source of truth:** the implemented FastAPI app (`backend/app/`) — this document defines the binding API specification for all frontend, backend, and agent communication. Where the code and `ARCHITECTURE-v1.md` agree, it establishes standard contracts; where experimental seams are specified, they are explicitly demarcated as Sprint 2/3 candidate seams.

> **Canva Connect removed from the active contract (Pawan, 2026-10-17):** the integration is parked out of the active tree under `_parked/canva/` and its endpoint specification (former Section 4) is removed from this document. It is reversible — see the pristine contract copy and the former §4 routes there.

**Base URL:** `http://localhost:8000` (Uvicorn dev). All app routes are mounted under `/api`. JSON, UTF-8, `Content-Type: application/json` unless noted.
**Machine schema:** FastAPI serves its own OpenAPI document at `/openapi.json` and `/docs`.
**Conformance tests:** `backend/tests/test_contract_conformance.py` asserts the live app matches this document (REQ-7.1 AC2). Run with `python -m pytest` from `backend/`.

---

## 1. Endpoint inventory (8 routes)

Every route the contract covers in the core conformance suite, and nothing else, is registered by `app.main`. The generation surface comprises the four core endpoints in `api/routes.py` plus the two Brand Kit Vault endpoints in `api/routes_brand.py`, plus the Agent Chat streaming surface in `api/routes_agent.py`.

| # | Method | Path | Success | Router |
|---|---|---|---|---|
| 1 | POST | `/api/ingest-product` | 200 | `api/routes.py` |
| 2 | POST | `/api/generate-ad` | 200 | `api/routes.py` |
| 3 | POST | `/api/compliance-check` | 200 | `api/routes.py` |
| 4 | POST | `/api/ingest-url` | 200 | `api/routes.py` |
| 5 | POST | `/api/brand-kit` | 200 | `api/routes_brand.py` |
| 6 | GET | `/api/brand-kit/{brand_id}` | 200 | `api/routes_brand.py` |
| 7 | POST | `/api/agent/chat` | 200 `text/event-stream` (SSE) | `api/routes_agent.py` |
| 8 | POST | `/api/agent/steer` | 200 | `api/routes_agent.py` |

The seven endpoints are unauthenticated in v1. Row 7 streams under protocol **`CLEO-SSE-Chat-Pipeline/1`** (8-event schema locked in `docs/spec-chat-pipeline-v1.md` §5); its wire vocabulary is governed by that spec, not by a JSON response body in this contract. Pre-stream failures use the standard Section 2 shapes (framework `422`; object `400 product_required`; object `404 brand_not_found`); in-stream hard failures use the `run.error` frame. The former `require_api_key` gate (a no-op unless `CLEO_API_KEY` was set) belonged to the parked Canva Connect router; REQ-7.3 hardening returns with any future authenticated surface.

> **Seam promotions:** the 1-Click URL Ingestion seam (`POST /api/ingest-url`) was promoted when REQ-10.1/REQ-10.2 were activated (Pawan, 2026-10-17). The Brand Kit Vault seam (REQ-9) is promoted here as well — `POST /api/brand-kit` plus the companion read route `GET /api/brand-kit/{brand_id}` are now live contract rows in the conformance gate (Archimedes, 2026-10-17; see [Section 3.4](#34-brand-kit-vault-endpoints-req-9) and drift entry **D8**). The former Canva Folders/Comments/Autofill seams are parked with the Canva integration.

> **Atomic landing (D9):** row 7, `backend/app/api/routes_agent.py`, its `main.py` inclusion, and the conformance-test edit recorded in **D9** must land as one change. Until they do, `test_contract_conformance.py` fails (documented 7 vs live 6) — that red is expected, not a defect. (The earlier D8 atomic window for rows 5–6 has landed; the suite was green at 6 before this entry.)

---

## 2. Shared conventions

- **Publish formats** (`PUBLISH_FORMATS`, stable order): `"1:1"`, `"9:16"`, `"16:9"`, `"A4"`.
- **Render file stem**: `ratio.replace(":", "-")` -> `1-1`, `9-16`, `16-9`; `A4` is unchanged.
- **Render URL**: `/static/renders/{run_id}/iter{N}/{stem}.png`, where `N` is the iteration the PNG was rendered in (`iteration_count` at node entry; e.g. `/static/renders/run_dbfd8d2d/iter1/1-1.png`). Renders are **iteration-scoped (D-7)** so a rebuild never overwrites an earlier pass; only new runs use the `iter{N}/` segment. Bytes served by the `/static` mount.
- **Run id**: `"run_" + 8 hex chars` (set in `generate-ad`, echoed by `canvas_builder`).
- **Validation errors**: FastAPI/Pydantic `422` bodies use the framework shape `{"detail": [ {loc, msg, type, ...} ]}`.
- **Endpoint errors**: `4xx/5xx` raised by a route use `{"detail": { "code": str, "message": str }}` (the Section 4 taxonomy). The two shapes are distinguishable by `detail` being an object vs an array. The Brand Kit routes (Section 3.4) always use the object shape; the legacy plain-string `400` on ingest-product (no image supplied) is pinned by conformance and grandfathered as-is.

---

## 3. Endpoint specifications

### 3.1 `POST /api/ingest-product` -> `200` | `400`

`multipart/form-data`:

| Field | Type | Required | Notes |
|---|---|---|---|
| `files` | file[] | one of `files`/`file` | repeatable; order preserved |
| `file` | file | one of `files`/`file` | legacy single-file alias |
| `product_name` | string | **yes** | |
| `offer_objective` | string | no | default `""` |
| `product_description` | string | no | default `""` |

`400` when no image is supplied:

```json
{ "detail": "At least one product image is required." }
```

`200` — `status` is always `"success"`; legacy single-image fields mirror the `[0]` element of list fields:

```json
{
  "status": "success",
  "product_name": "Aurora Wireless Headphones",
  "offer_objective": "Summer Launch",
  "product_description": "Noise-cancelling over-ear headphones with 40h battery.",
  "raw_image_urls": ["/static/uploads/raw_ab12cd34_0.png"],
  "raw_image_paths": ["C:/.../static/uploads/raw_ab12cd34_0.png"],
  "clean_image_urls": ["/static/uploads/clean_ab12cd34_0.png"],
  "clean_image_paths": ["C:/.../static/uploads/clean_ab12cd34_0.png"],
  "raw_image_url": "/static/uploads/raw_ab12cd34_0.png",
  "raw_image_path": "C:/.../static/uploads/raw_ab12cd34_0.png",
  "clean_image_url": "/static/uploads/clean_ab12cd34_0.png",
  "clean_image_path": "C:/.../static/uploads/clean_ab12cd34_0.png",
  "palette_data": {
    "dominant_hex": "#1e293b",
    "accent_hex": "#38bdf8",
    "complementary_hex": "#e1755a",
    "palette": ["#1e293b", "#334155", "#475569", "#38bdf8", "#f8fafc"],
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "luminance": 0.148
  },
  "product_bbox": {
    "x": 210, "y": 180, "w": 640, "h": 700,
    "relative_x": 0.21, "relative_y": 0.18, "relative_w": 0.64, "relative_h": 0.70,
    "gaze_direction": "left",
    "canvas_size": { "width": 1000, "height": 1000 }
  },
  "all_bboxes": [
    {
      "x": 210, "y": 180, "w": 640, "h": 700,
      "relative_x": 0.21, "relative_y": 0.18, "relative_w": 0.64, "relative_h": 0.70,
      "gaze_direction": "left",
      "canvas_size": { "width": 1000, "height": 1000 }
    }
  ]
}
```

#### Preprocessing Algorithms (Sprint 1 CV Upgrades)
- **Sub-Pixel Alpha Matting (REQ-1.2):** `clean_image_paths` are generated using BiRefNet (`birefnet-general`) with dynamic fallback to `isnet-general-use`. Alpha channel includes anti-aliased edge feathering.
- **Contour Moment Inertia Gaze (REQ-1.3):** `gaze_direction` in `product_bbox` is computed via `cv2.moments` and principal inertia tensor orientation, mapping deterministically to `"left"`, `"right"`, or `"center"`.
- **OKLab Perceptual Harmonies (REQ-1.4):** `palette_data` extracts 5 harmonious tokens in OKLab color space via Delta-E (CIE2000) distances. `recommended_text_color` guarantees >= 4.5:1 WCAG contrast against gradient midpoint.

### 3.2 `POST /api/generate-ad` -> `200` | `404` | `422`

Request body (**AdGenerationRequest**):

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `product_name` | string | **yes** | — | Product name |
| `palette_data` | object | **yes** | — | Extracted PaletteData |
| `product_bbox` | object | **yes** | — | BBox geometry |
| `offer_objective` | string | no | `""` | Campaign goal |
| `product_description` | string | no | `""` | Detailed description |
| `raw_image_path` | string | no | `""` | Primary raw path |
| `clean_image_path` | string | no | `""` | Primary cutout path |
| `raw_image_paths` | string[] | no | `[]` | All raw image paths |
| `clean_image_paths` | string[] | no | `[]` | All clean cutout paths |
| `active_variant` | string | no | `"A"` | Active variant key |
| `brand_id` | string | no | `""` | Brand Kit Vault id (`"brand_" + 12 hex`); when non-empty the brand kit is applied at generate time |

`422` (framework shape) when `product_name`, `palette_data` or `product_bbox` is absent.

`404` (object shape, `brand_not_found`) when `brand_id` is non-empty and no kit with that id exists. An empty `brand_id` skips branding entirely — no lookup, no error.

`200` — Top-Level Keys (**GenerateResponse**, unchanged by branding):

```json
{
  "run_id": "run_9f8e7d6c",
  "market_intelligence": {
    "target_audience": "Urban professionals & audiophiles aged 22-40",
    "core_usp": "Lossless studio acoustics with 40-hour battery life",
    "moodboard_keywords": ["Modern", "Minimalist", "Acoustic", "Premium"],
    "tone_of_voice": "Sleek, confident, and direct",
    "key_value_props": [
      "Active Noise Cancellation eliminates 98% of ambient drone",
      "Memory-foam earcups engineered for all-day comfort",
      "Fast-charging: 3 hours playback from a 10-minute charge"
    ],
    "brand_palette": {
      "primary": "#1e293b",
      "accent": "#38bdf8",
      "complementary": "#e1755a",
      "gradient": ["#0f172a", "#1e293b"]
    }
  },
  "variant_a_spec": {
    "variant_id": "Variant A (Feature-Focused)",
    "headline": "Pure Studio Sound. Zero Distractions.",
    "subtext": "Custom 40mm acoustic drivers deliver lossless audio clarity.",
    "discount_tag": "New Release",
    "cta_text": "Experience Lossless",
    "bg_gradient": ["#0f172a", "#1e293b"],
    "text_color": "#ffffff",
    "accent_color": "#38bdf8",
    "visual_hierarchy": "F-Pattern Layout with gaze flow pointing left",
    "layout_overrides": {
      "headline_font_scale": 1.0,
      "headline_y_offset_px": 0,
      "clamp_right_rail": false,
      "enforce_text_color_hex": null
    }
  },
  "variant_b_spec": {
    "variant_id": "Variant B (Urgency-Focused)",
    "headline": "Flash Sale Ends Midnight — Save 30%",
    "subtext": "Limited launch quantity remaining. Order before stock sells out.",
    "discount_tag": "30% OFF TODAY",
    "cta_text": "Claim Discount",
    "bg_gradient": ["#0f172a", "#1e293b"],
    "text_color": "#ffffff",
    "accent_color": "#38bdf8",
    "visual_hierarchy": "Z-Pattern Urgency Layout",
    "layout_overrides": {
      "headline_font_scale": 0.85,
      "headline_y_offset_px": 25,
      "clamp_right_rail": true,
      "enforce_text_color_hex": "#ffffff"
    }
  },
  "active_variant": "A",
  "canvas_layouts": {
    "1:1": {
      "aspect_ratio": "1:1",
      "width": 1080,
      "height": 1080,
      "background_gradient": ["#0f172a", "#1e293b"],
      "elements": [
        {
          "id": "headline",
          "type": "headline",
          "text": "Pure Studio Sound. Zero Distractions.",
          "x": 86, "y": 194, "w": 486, "h": 238,
          "font_size": 48,
          "color": "#ffffff"
        },
        {
          "id": "subtext",
          "type": "subtext",
          "text": "Custom 40mm acoustic drivers deliver lossless audio clarity.",
          "x": 86, "y": 450, "w": 486, "h": 120,
          "font_size": 22,
          "color": "#e2e8f0"
        },
        {
          "id": "product",
          "type": "product",
          "x": 540, "y": 216, "w": 454, "h": 594
        },
        {
          "id": "badge",
          "type": "badge",
          "text": "New Release",
          "x": 86, "y": 120, "w": 180, "h": 44,
          "bg_color": "#38bdf8",
          "color": "#0f172a"
        },
        {
          "id": "cta",
          "type": "cta",
          "text": "Experience Lossless",
          "x": 86, "y": 600, "w": 240, "h": 56,
          "bg_color": "#38bdf8",
          "color": "#0f172a"
        },
        {
          "id": "disclaimer",
          "type": "disclaimer",
          "text": "Free express shipping & 30-day money-back guarantee.",
          "x": 86, "y": 980, "w": 908, "h": 30,
          "font_size": 14,
          "color": "#94a3b8"
        }
      ]
    },
    "9:16": {
      "aspect_ratio": "9:16",
      "width": 1080, "height": 1920,
      "background_gradient": ["#0f172a", "#1e293b"],
      "elements": []
    },
    "16:9": {
      "aspect_ratio": "16:9",
      "width": 1920, "height": 1080,
      "background_gradient": ["#0f172a", "#1e293b"],
      "elements": []
    },
    "A4": {
      "aspect_ratio": "A4",
      "width": 1240, "height": 1754,
      "background_gradient": ["#0f172a", "#1e293b"],
      "elements": []
    }
  },
  "rendered_image_urls": {
    "1:1": "/static/renders/run_9f8e7d6c/iter2/1-1.png",
    "9:16": "/static/renders/run_9f8e7d6c/iter2/9-16.png",
    "16:9": "/static/renders/run_9f8e7d6c/iter2/16-9.png",
    "A4": "/static/renders/run_9f8e7d6c/iter2/A4.png"
  },
  "rendered_images": {
    "1:1": "data:image/png;base64,iVBORw0KGgo...",
    "9:16": "data:image/png;base64,iVBORw0KGgo...",
    "16:9": "data:image/png;base64,iVBORw0KGgo...",
    "A4": "data:image/png;base64,iVBORw0KGgo..."
  },
  "compliance_report": {
    "overall_score": 0.91,
    "is_approved": true,
    "wcag_21_audit": {
      "contrast_ratio": 8.42,
      "passes_wcag_aa": true,
      "passes_wcag_aaa": false,
      "min_required_aa": 4.5,
      "suggested_fg": null
    },
    "text_density_audit": {
      "text_area_px": 184320,
      "canvas_area_px": 1166400,
      "text_coverage_pct": 15.8,
      "passes_20pct_rule": true,
      "max_allowed_pct": 20.0
    },
    "safe_zone_audit": {
      "aspect_ratio": "9:16",
      "passes_safe_zones": true,
      "violations": [],
      "safe_bounds": {
        "min_x": 86,
        "max_x": 994,
        "min_y": 268,
        "max_y": 1574
      }
    },
    "saliency_eye_tracking": {
      "saliency_score": 0.87,
      "gaze_direction": "left",
      "gaze_alignment_pass": true,
      "reading_flow": "Z-Pattern (Optimal)",
      "focal_weights": {
        "product_weight": 0.48,
        "headline_weight": 0.28,
        "cta_weight": 0.16,
        "discount_badge_weight": 0.08
      },
      "heatmap_matrix": [
        [0.05, 0.08, 0.12, 0.15, 0.18, 0.15, 0.10, 0.08, 0.05, 0.02],
        [0.08, 0.22, 0.35, 0.42, 0.38, 0.25, 0.15, 0.10, 0.08, 0.04],
        [0.10, 0.30, 0.55, 0.68, 0.62, 0.38, 0.20, 0.14, 0.09, 0.05],
        [0.12, 0.38, 0.72, 0.95, 0.88, 0.52, 0.28, 0.18, 0.12, 0.06],
        [0.15, 0.45, 0.80, 0.98, 0.92, 0.58, 0.32, 0.20, 0.14, 0.07],
        [0.12, 0.36, 0.68, 0.85, 0.78, 0.48, 0.26, 0.16, 0.10, 0.05],
        [0.09, 0.25, 0.45, 0.58, 0.52, 0.34, 0.18, 0.12, 0.08, 0.04],
        [0.06, 0.15, 0.28, 0.35, 0.30, 0.20, 0.12, 0.08, 0.05, 0.03],
        [0.04, 0.08, 0.14, 0.18, 0.15, 0.10, 0.06, 0.04, 0.03, 0.02],
        [0.02, 0.04, 0.06, 0.08, 0.07, 0.05, 0.03, 0.02, 0.01, 0.01]
      ]
    },
    "iteration_count": 2
  },
  "overall_quality_score": 0.91,
  "iteration_count": 2,
  "is_approved": true,
  "self_correction_logs": [
    "Iteration 1: Score = 0.72. Actuator applied: headline_font_scale=0.85 (density fix), headline_y_offset_px=25 (header safe-zone fix). Re-evaluating canvas.",
    "Iteration 2: Score = 0.91. All compliance audits passed (AA Contrast 8.42:1, Density 15.8%, Safe Zones Clear). Creative approved."
  ],
  "image_prompt": "Award-winning commercial product advertising poster of ..."
}
```

#### Detailed Sub-Schemas & PRD v2.0 Specifications
- **`market_intelligence`**: Strictly typed schema with `target_audience` (str), `core_usp` (str), `moodboard_keywords` (str[]), `tone_of_voice` (str), `key_value_props` (str[], length exactly 3), and `brand_palette` (`primary`, `accent`, `complementary`, `gradient` [2 hex values]).
- **`variant_a_spec` / `variant_b_spec`**: Each spec contains `variant_id`, `headline`, `subtext`, `discount_tag`, `cta_text`, `bg_gradient` (2 hex values), `text_color`, `accent_color`, `visual_hierarchy`, and the closed-loop `layout_overrides` dictionary (REQ-5.3).
- **6-Angle Ad Psychology Matrix (`variants`)**: In addition to `variant_a_spec` and `variant_b_spec`, `AdEngineState` synthesizes 6 full psychological variants accessible via `variants`:
  - `social_proof`: Review/star rating hook and customer endorsement.
  - `problem_agitation`: Direct agitation of the customer pain point (PAS framework).
  - `feature_breakdown`: Technical specifications and build craftsmanship.
  - `direct_urgency`: Time-sensitive discount tag and scarcity CTA.
  - `lifestyle_identity`: Status elevation, aspirational belonging, emotive tagline.
  - `value_comparison`: Side-by-side value anchor comparing cost vs benefit.
- **`canvas_layouts[ratio]`** (**Layout**, renamed from the former `canva_designs` key when the integration was parked — Pawan, 2026-10-17): Keys for `"1:1"`, `"9:16"`, `"16:9"`, and `"A4"`. Contains `aspect_ratio`, `width`, `height`, `background_gradient`, and `elements[]`. Element types: `"headline"`, `"subtext"`, `"product"`, `"badge"`, `"cta"`, `"disclaimer"`, `"logo"` plus Phase-1 depth-staging types `"spotlight"`, `"behind_headline"`, `"podium"`. Copy elements contain `id`, `type`, `x`, `y`, `w`, `h`; staging elements carry geometry under `cx`/`cy`/`bottom_y`/`radius` instead. The `"logo"` element appears only when `brand_id` resolved to a kit with a stored logo file and a placement slot was free (REQ-9.2); it carries no `text`/`font_size`.
- **Branding observability**: `brand_id` adds **no** top-level response keys. A branded run is observable through `variant_*_spec.bg_gradient` / `accent_color` / `text_color`, `market_intelligence.brand_palette`, the `disclaimer` element's `text` (kit `default_disclaimer` when set), any `logo` element, and `canvas_layouts[*].background_gradient`.
- **`rendered_image_urls`**: Exact dictionary mapping the four aspect ratios to `/static/renders/{run_id}/iter{N}/{stem}.png`, where `N` is the render iteration (**D-7**); the `{ratio: url}` shape itself is unchanged.
- **`rendered_images`**: Dictionary mapping the four aspect ratios to base64 data URLs (`data:image/png;base64,...`).
- **`compliance_report`**: Single comprehensive audit verdict for the active variant containing `overall_score`, `is_approved`, `wcag_21_audit`, `text_density_audit`, `safe_zone_audit`, `saliency_eye_tracking`, and `iteration_count`.
  - `wcag_21_audit`: Evaluates multi-point gradient contrast. Returns `contrast_ratio`, `passes_wcag_aa`, `passes_wcag_aaa`, `min_required_aa`, `suggested_fg`.
  - `text_density_audit`: Returns `text_area_px`, `canvas_area_px`, `text_coverage_pct`, `passes_20pct_rule`, `max_allowed_pct` (20.0).
  - `safe_zone_audit`: Evaluates 9:16 asymmetric rails. Returns `aspect_ratio`, `passes_safe_zones`, `violations`, `safe_bounds` (`min_x`, `max_x`, `min_y`, `max_y`).
  - `saliency_eye_tracking`: Evaluates visual attention flow. Returns `saliency_score`, `gaze_direction`, `gaze_alignment_pass`, `reading_flow`, `focal_weights` (`product_weight`, `headline_weight`, `cta_weight`, `discount_badge_weight`), and `heatmap_matrix` (10x10 array of floats).
- **`overall_quality_score`**: Float value matching `compliance_report.overall_score`. Approval gate: `is_approved == (overall_score >= 0.85)`.
- **`iteration_count`**: Integer (1 to 3). Iteration increments only when the critic detects a failure and dispatches an actuator repair.
- **`self_correction_logs`**: String array recording each iteration's diagnostic logs, parameter mutations, and score progression.
- **`image_prompt`**: The finalized commercial photography prompt engineered by the Prompt Architect (Art Director agent). Empty string when AI image generation is disabled or no prompt was crafted.

### 3.3 `POST /api/compliance-check` -> `200` | `422`

Request (**ComplianceCheckRequest**): `foreground_hex` (str, **yes**), `background_hex` (str, **yes**), `font_size_pt` (float, default `16.0`).

```json
{
  "contrast_ratio": 14.68,
  "passes_wcag_aa": true,
  "passes_wcag_aaa": true,
  "min_required_aa": 4.5,
  "suggested_fg": null
}
```

`min_required_aa` is `3.0` for `font_size_pt >= 18.0`, else `4.5`. `suggested_fg` is a hex string when AA fails, else `null`.

### 3.4 Brand Kit Vault endpoints (REQ-9)

Both routes are registered in `api/routes_brand.py` (included by `app.main` under `/api`). No list endpoint in v1 — the client retains the `brand_id` it was issued (see **D8**). `POST` always inserts a new kit; there is no upsert and no name uniqueness.

#### `POST /api/brand-kit` -> `200` | `400` | `422`

`multipart/form-data`:

| Field | Type | Required | Notes |
|---|---|---|---|
| `brand_name` | string | **yes** | trimmed, 1–80 chars |
| `logo_file` | file | no | PNG **with alpha**, ≤ 10 MB, ≤ 4096 px longest edge; SVG rejected (`invalid_logo`) |
| `primary_hex` | string | no | 3- or 6-digit, optional `#` → normalized lowercase `#rrggbb` |
| `secondary_hex` | string | no | same normalization as `primary_hex` |
| `font_family_preference` | string | no | case-insensitive canonical: `"Plus Jakarta Sans"` \| `"Playfair Display"` \| `"Outfit"` \| `"JetBrains Mono"` |
| `default_disclaimer` | string | no | ≤ 300 chars, pinned across all four ratios |

Validation order: `brand_name` → `primary_hex` → `secondary_hex` → `font_family_preference` → `default_disclaimer` → `logo_file`. All-or-nothing: on any failure nothing is persisted and no file is written. Missing/blank `brand_name` → `422` (framework shape) when absent from the request, `400` object shape when present but empty/whitespace. `brand_id = "brand_" + uuid4().hex[:12]` (PK). The logo is stored as `backend/static/uploads/brand_{brand_id}_logo.png` (gitignored); `logo_url` is `/static/uploads/{filename}`; the absolute filesystem path is persisted internally (`logo_path`) and never returned.

`400` (object shape):

| Case | `detail.code` |
|---|---|
| blank / >80-char `brand_name` | `invalid_brand_name` |
| unparsable `primary_hex` / `secondary_hex` | `invalid_hex` |
| non-PNG, no alpha, >10 MB, or >4096 px `logo_file` | `invalid_logo` |
| unknown `font_family_preference` | `invalid_font_family` |
| `default_disclaimer` >300 chars | `disclaimer_too_long` |

`200` — Response (**BrandKitResponse**):

```json
{
  "status": "success",
  "brand_id": "brand_4a8f9c2d1e0b",
  "brand_name": "Lumina Audio",
  "logo_url": "/static/uploads/brand_4a8f9c2d1e0b_logo.png",
  "primary_hex": "#0f172a",
  "secondary_hex": "#38bdf8",
  "font_family_preference": "Plus Jakarta Sans",
  "default_disclaimer": "Free express shipping & 30-day money-back guarantee."
}
```

Optional fields are `null` when unset (`logo_url`, `primary_hex`, `secondary_hex`, `font_family_preference`, `default_disclaimer`). `status` is always `"success"`.

#### `GET /api/brand-kit/{brand_id}` -> `200` | `404`

Read-only; returns the identical **BrandKitResponse** body. Unknown id → `404` object shape:

```json
{ "detail": { "code": "brand_not_found", "message": "Brand kit brand_deadbeef0000 not found." } }
```

No writes, no logo mutation, no side effects on the generate pipeline (REQ-9.1 AC4).

#### `POST /api/ingest-url` -> `200` | `400` | `422` (REQ-10)
Request body: `{"product_url": "https://store.example.com/products/wireless-headphones"}`.

Rules (DRIFT-EP10-01/02, RISK-EP10-01, REQ-10.2 — 2026-10-17 rulings):
- **Price format:** `"{scraped numeric} {ISO-4217 code}"` when a currency is declared (e.g. `"129.00 USD"`), bare `"{numeric}"` when not. Never a currency symbol (`"$149.00"` is not conformant).
- **`product_description` is the RAW `og:description`** (fallback: page title). It is never suffixed with "Rated x/5" or "% off" — that data lives in the `rating` and `discount_pct` keys instead.
- **`discount_pct`** (number|null): the promotional discount percentage computed from sale vs regular price.
- **`rating`** (number|null): the aggregate rating value, 0–5.
- **Brand extraction is pragmatic** (Pawan, 2026-10-18): brand **name + suggested colours** only — no logo fetching, no font detection. `brand` is the scraped brand/site name (`og:site_name` / `site_name` meta, or the JSON-LD `brand.name`), an empty string when absent. `suggested_brand_colors` is chosen deterministically and cheaply, in this order: (a) the page's `<meta name="theme-color">` when it is clean hex → `source: "theme-color"`; (b) else the extracted product palette's `dominant_hex`/`accent_hex` → `source: "product-palette"`; (c) else nulls → `source: "none"`.
- **Timeout:** one 8-second END-TO-END budget covers the page fetch plus all image downloads (REQ-10.2 AC3, ProductMan ruling). The shared deadline is re-checked before every image candidate — no candidate may start work past it, so N hanging downloads cannot extend the total wall clock. Per-request timeouts are inner guards capped by the remaining budget (DEFECT-EP10-08 fix). On overrun — including a mid-download overrun — the documented 400 manual-upload timeout prompt is returned (not the generic download-failure prompt).
- **Only http/https image URLs are fetched; `file:`/`data:` candidates are discarded.**

Response (**UrlIngestResponse**):
```json
{
  "status": "success",
  "product_name": "Lumina Pro Wireless Headphones",
  "product_description": "Active Noise Cancelling over-ear headphones with 40h playtime.",
  "brand": "Lumina Audio",
  "price": "129.00 USD",
  "currency": "USD",
  "discount_pct": 13.4,
  "rating": 4.8,
  "raw_image_urls": ["/static/uploads/scraped_a1b2c3d4_0.png"],
  "clean_image_paths": ["C:/.../static/uploads/clean_scraped_a1b2c3d4_0.png"],
  "palette_data": { "...same shape..." },
  "product_bbox": { "...same shape..." },
  "suggested_brand_colors": {
    "primary_hex": "#1e3a8a",
    "secondary_hex": "#f59e0b",
    "source": "product-palette"
  }
}
```

`brand` is `""` when absent. `suggested_brand_colors` always has all three keys: `primary_hex` and `secondary_hex` are `#rrggbb` (or `null`), and `source` is one of `"theme-color" | "product-palette" | "none"`.

---


## 4. Error taxonomy (as implemented)

Active-surface rows only. The Canva-specific rows (token_expired,
insufficient_scope, plan_restricted, rate_limited, canva_job_failed,
access_denied, canva_unreachable, canva_api_error) moved with the parked
Canva Connect integration (Pawan, 2026-10-17) — the pristine Section 5
lives in `_parked/canva/api-contract-v1.md`.

| Condition | HTTP | `error.code` | Message intent |
|---|---|---|---|
| Invalid/missing app API key | 401 | `unauthorized` | "Invalid or missing API key." (only when `CLEO_API_KEY` set) |
| Blank / over-length `brand_name` on `POST /api/brand-kit` | 400 | `invalid_brand_name` | Brand name must be 1–80 characters. |
| Unparsable `primary_hex` / `secondary_hex` | 400 | `invalid_hex` | Color must be a 3- or 6-digit hex value. |
| Non-PNG / no-alpha / oversized `logo_file` | 400 | `invalid_logo` | Logo must be a PNG with alpha, ≤10 MB, ≤4096 px. |
| Unknown `font_family_preference` | 400 | `invalid_font_family` | Font must be one of the four documented families. |
| `default_disclaimer` over 300 chars | 400 | `disclaimer_too_long` | Disclaimer must be 300 characters or fewer. |
| Unknown `brand_id` on `GET /api/brand-kit/{brand_id}` or `POST /api/generate-ad` | 404 | `brand_not_found` | Brand kit not found. |

---

## 5. Contract drift, compatibility, and versioning

Recorded deliberately:

- **D1 — Artifact Form & Conformance.** `docs/api-contract-v1.md` serves as the authoritative binding REST API contract, audited directly against live routes via `backend/tests/test_contract_conformance.py`.
- **D2 — Route Inventory.** The active app exposes exactly six registered routes (ingest-product, generate-ad, compliance-check, ingest-url, brand-kit POST, brand-kit GET — the REQ-10 seam promoted 2026-10-17 and the REQ-9 Brand Kit Vault promoted 2026-10-17, see D8). *(Superseded by **D9** on 2026-10-17: the Agent Chat streaming surface is registered as route 7, bringing the inventory to seven.)* The eight former Canva Connect routes (`/api/canva/*`) are parked out of the tree under `_parked/canva/` with their router, engine modules, tests, schema tables and contract specification — reversible via restore (Pawan, 2026-10-17).
- **D3 — Closed-Loop Actuator Mutation.** `variant_spec` formally includes the `layout_overrides` dictionary, ensuring iterations 2 and 3 mutate geometry and typography dynamically (closing the REQ-5.3 P0 defect).
- **D4 — 6-Angle Campaign Psychology Matrix.** The state machine extends copy generation to 6 distinct marketing frameworks (`social_proof`, `problem_agitation`, `feature_breakdown`, `direct_urgency`, `lifestyle_identity`, `value_comparison`) while preserving `variant_a_spec` and `variant_b_spec` at the top level for backward compatibility.
- **D5 — Computer Vision Enhancements.** Preprocessing integrates BiRefNet alpha matting (REQ-1.2), contour moment inertia gaze calculation (REQ-1.3), OKLab perceptual color harmonies (REQ-1.4), multi-point WCAG AA auditing (REQ-5.1), and 9:16 asymmetric safe zones (REQ-5.2).
- **D6 — Strategic Seams Isolation.** The 1-Click URL Ingestion seam (REQ-10) and the Brand Kit Vault seam (REQ-9) are promoted to live Section 1 routes (2026-10-17). Only the OpenCV Saliency seam (REQ-11) remains outside this contract — it is a CV quality gate, not an HTTP surface, so it has no contract rows by design. The former Canva Folders/Comments (REQ-12) and Model (a) Autofill (REQ-13) seams are parked with the Canva Connect integration (Pawan, 2026-10-17) and annotated as DEFERRED in `ARCHITECTURE-v1.md` / `PRD-v1.md`.
- **D7 — RISK-EP10-01 SSRF split ruling (Archimedes, 2026-10-17).** v1 implements scheme-level filtering only (http/https; `file:`/`data:` candidates discarded, never resolved). The full private-address/link-local/metadata-endpoint IP filtering is DEFERRED — acceptable while CLEO v1 is a single-user local application, image fetches render only after decoding at >=64x64, and error messages never echo fetched URLs. This guard is mandatory before any multi-user or production deployment (ties to REQ-7.2). Tracked in `docs/QA-REPORT-ep10.md` as RISK-EP10-01.
- **D8 — Brand Kit Vault promotion (Archimedes, 2026-10-17).** The REQ-9 candidate seam is locked as two live rows — `POST /api/brand-kit` (create-only, no upsert) and `GET /api/brand-kit/{brand_id}` (read-only companion) in a new `api/routes_brand.py`. Rulings: (1) **no list endpoint in v1** — the client retains its issued `brand_id`; a list/collection route is deferred to v1.x with no contract impact; (2) `brand_id = "brand_" + uuid4().hex[:12]`, string PK, per the ARCH §5 ERD; (3) branding applies **at generate time only** — `POST /api/generate-ad` gains optional `brand_id` (empty = unbranded), gains no response keys, and returns `404 brand_not_found` for an unknown id; ingest stays brand-agnostic; (4) brand-route errors always use the §2 object shape `{"detail": {"code","message"}}` with the §4 codes above; framework 422 remains for missing `brand_name`; (5) optional fields serialize as `null` when unset. **Conformance delta (landed atomically with this document):** `test_inventory_matches_registered_routes` asserts `len(documented) == 4` → `== 6`; add a `BRAND_KIT_KEYS` set + `_assert_documented` for the eight `BrandKitResponse` keys; the element-type tuple in `test_generate_ad_full_response_matches_contract` gains `"logo"`; new tests: brand roundtrip (`POST` → `GET` → equal bodies) with `brand_id` matching `^brand_[0-9a-f]{12}$`, `invalid_hex`/`invalid_logo`/`invalid_font_family`/`disclaimer_too_long`/`invalid_brand_name` → `400` object detail, GET unknown → `404 brand_not_found`, generate-ad with unknown `brand_id` → `404`, generate-ad with a real kit asserting brand palette / pinned disclaimer text / optional `logo` element. `GENERATE_KEYS` and `INGEST_URL_KEYS` stay unchanged.
- **D9 — Agent Chat streaming surface (Archimedes, 2026-10-17).** The locked chat-pipeline spec (`docs/spec-chat-pipeline-v1.md`, protocol **`CLEO-SSE-Chat-Pipeline/1`**) lands as additive Section 1 row 7 — `POST /api/agent/chat` → `200 text/event-stream` (SSE) in a new `api/routes_agent.py`, registered in `main.py` under the existing `/api` prefix. Rulings: (1) the route is **purely additive** — no existing route is renamed, removed, or repurposed, and `POST /api/generate-ad` keeps its synchronous `GenerateResponse` (base64 `rendered_images` included); the cyclic LangGraph topology and all live contract routes stay byte-compatible; (2) the request body is the `AdGenerationRequest` field set (Section 3.2) plus `session_id` (required, `"chat_" + 8 hex`, client-generated) and `message` (required campaign brief), with optional `ratios: string[]`; (3) the 8-event wire vocabulary, the envelope (`seq`/`run_id`/`ts`), the ordering/terminality guarantees, and the per-agent `summary` shapes are **governed verbatim by `spec-chat-pipeline-v1.md` §5**, not restated as JSON bodies in this contract; (4) pre-stream failures use the standard Section 2 shapes (framework `422`; object `400 product_required`; object `404 brand_not_found` for an unknown `brand_id`); in-stream hard failures use the `run.error` frame (`code`, `message`, `agent`, `retryable`) with the fixed codes from that spec §5.8 (`agent_failed` / `llm_failed` / `stream_interrupted`); (5) events carry `rendered_image_urls` only — never base64 `rendered_images`; `run.completed.final` equals the `GenerateResponse` keys minus `rendered_images`; (6) iteration exhaustion without approval emits `run.completed{is_approved:false}` (amendment A8), not `run.error`. **Conformance delta (must land atomically with this document):** `test_inventory_matches_registered_routes` asserts `len(documented) == 6` → `== 7`. No new key-assertion constants are added — the SSE surface is a streaming protocol, not a JSON response body, so its shape is pinned by the locked spec and by BackNode's stream tests, not by `_assert_documented`. Until BackNode's route registration (`app/api/routes_agent.py` + `main.py` include) is present in the same working tree, the inventory test is red (documented 7 vs live 6) — expected, not a defect.

- **D10 — Iteration-scoped render paths (reconciles runtime spec D-7; Archimedes, 2026-10-18).** `app/agents/canvas_builder.py` now persists each pass under `static/renders/{run_id}/iter{N}/{stem}.png` (`N` = `iteration_count` at node entry), per `docs/spec-agent-runtime-v1.md` **D-7 / R-5**, so iteration 2/3 no longer overwrite iteration 1. The `rendered_image_urls` state shape and the `GenerateResponse` key set are unchanged — only the URL path gains the `iter{N}/` segment. This entry reconciles the drift: §2 (render URL), the §3.2 example URLs, and the §3.2 sub-schema wording now document the segment, and `test_contract_conformance.py`'s `RENDER_URL_RE` (`^/static/renders/run_[0-9a-f]{8}/iter\d+/[A-Za-z0-9-]+\.png$`) plus the on-disk existence check match it, so an old run's `/static/renders/{run_id}/{stem}.png` path is no longer conformant.

---

*End of api-contract-v1.md. Conformance gate: python -m pytest tests/test_contract_conformance.py. Approved by Archimedes.*
