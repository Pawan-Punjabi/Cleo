# CLEO — REST API Contract (v1)

**Document:** api-contract-v1.md
**Status:** Committed baseline for v1 (REQ-7.1 AC1) — Updated for PRD v2.0 Architecture Baseline
**Author:** Archimedes (System Architect)
**Date:** 2026-10-16
**Source of truth:** the implemented FastAPI app (`backend/app/`) — this document defines the binding API specification for all frontend, backend, and agent communication. Where the code and `ARCHITECTURE-v1.md` agree, it establishes standard contracts; where experimental seams are specified, they are explicitly demarcated as Sprint 2/3 candidate seams.

**Base URL:** `http://localhost:8000` (Uvicorn dev). All app routes are mounted under `/api`. JSON, UTF-8, `Content-Type: application/json` unless noted.
**Machine schema:** FastAPI serves its own OpenAPI document at `/openapi.json` and `/docs`.
**Conformance tests:** `backend/tests/test_contract_conformance.py` asserts the live app matches this document (REQ-7.1 AC2). Run with `python -m pytest` from `backend/`.

---

## 1. Endpoint inventory (11 routes)

Every route the contract covers in the core conformance suite, and nothing else, is registered by `app.main`. The generation surface comprises the three core endpoints in `api/routes.py`; the Canva Connect surface comprises the eight routes implemented in `api/routes_canva.py`.

| # | Method | Path | AuthA1 | Success | Router |
|---|---|---|---|---|---|
| 1 | POST | `/api/ingest-product` | — | 200 | `api/routes.py` |
| 2 | POST | `/api/generate-ad` | — | 200 | `api/routes.py` |
| 3 | POST | `/api/compliance-check` | — | 200 | `api/routes.py` |
| 4 | GET | `/api/canva/status` | ✔ | 200 | `api/routes_canva.py` |
| 5 | GET | `/api/canva/oauth/authorize` | ✔ | 302 | `api/routes_canva.py` |
| 6 | GET | `/api/canva/oauth/callback` | ✔ | 302 | `api/routes_canva.py` |
| 7 | POST | `/api/canva/disconnect` | ✔ | 200 | `api/routes_canva.py` |
| 8 | POST | `/api/canva/publish` | ✔ | 202 | `api/routes_canva.py` |
| 9 | GET | `/api/canva/publish/{job_id}` | ✔ | 200 | `api/routes_canva.py` |
| 10 | POST | `/api/canva/export` | ✔ | 202 | `api/routes_canva.py` |
| 11 | GET | `/api/canva/export/{job_id}` | ✔ | 200 | `api/routes_canva.py` |

A1 **Auth** is the `require_api_key` dependency on the whole Canva router. It is a **no-op in v1**: it rejects only when the env var `CLEO_API_KEY` is set, and then it requires a matching `X-API-Key` header (401 otherwise). REQ-7.3 hardening is therefore configuration, not a code change. The three generation endpoints are unauthenticated in v1.

> **Candidate Endpoint Seams (Sprint 2/3 Roadmap):** Interface seams for Brand Kit Vault (`POST /api/brand-kit`), 1-Click URL Ingestion (`POST /api/ingest-url`), and Canva Folders/Comments/Autofill are specified in [Section 3.4](#34-candidate-endpoint-seams-sprint-2-roadmap) and [Section 4.9](#49-candidate-canva-seams-folders-comments--model-a-autofill). They expand capability without breaking the 11-route conformance gate.

---

## 2. Shared conventions

- **Publish formats** (`PUBLISH_FORMATS`, stable order): `"1:1"`, `"9:16"`, `"16:9"`, `"A4"`.
- **Render file stem**: `ratio.replace(":", "-")` -> `1-1`, `9-16`, `16-9`; `A4` is unchanged.
- **Render URL**: `/static/renders/{run_id}/{stem}.png`; bytes served by the `/static` mount.
- **Run id**: `"run_" + 8 hex chars` (set in `generate-ad`, echoed by `canvas_builder`).
- **Job ids**: publish `"job_" + 12 hex`; export jobs use **Canva's** job id verbatim.
- **Timestamps**: `expires_at` is ISO-8601 `YYYY-MM-DDTHH:MM:SSZ` (UTC, second precision).
- **Validation errors**: FastAPI/Pydantic `422` bodies use the framework shape `{"detail": [ {loc, msg, type, ...} ]}`.
- **Endpoint errors**: `4xx/5xx` raised by a route use `{"detail": { "code": str, "message": str }}` (the Section 5 taxonomy). The two shapes are distinguishable by `detail` being an object vs an array.

---

## 3. Generation endpoints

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

### 3.2 `POST /api/generate-ad` -> `200` | `422`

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

`422` (framework shape) when `product_name`, `palette_data` or `product_bbox` is absent.

`200` — Top-Level Keys (**GenerateResponse**):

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
  "canva_designs": {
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
    "1:1": "/static/renders/run_9f8e7d6c/1-1.png",
    "9:16": "/static/renders/run_9f8e7d6c/9-16.png",
    "16:9": "/static/renders/run_9f8e7d6c/16-9.png",
    "A4": "/static/renders/run_9f8e7d6c/A4.png"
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
  ]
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
- **`canva_designs[ratio]`** (**Layout**): Keys for `"1:1"`, `"9:16"`, `"16:9"`, and `"A4"`. Contains `aspect_ratio`, `width`, `height`, `background_gradient`, and `elements[]`. Element types: `"headline"`, `"subtext"`, `"product"`, `"badge"`, `"cta"`, `"disclaimer"`. Each element contains `id`, `type`, `x`, `y`, `w`, `h`.
- **`rendered_image_urls`**: Exact dictionary mapping the four aspect ratios to `/static/renders/{run_id}/{stem}.png`.
- **`rendered_images`**: Dictionary mapping the four aspect ratios to base64 data URLs (`data:image/png;base64,...`).
- **`compliance_report`**: Single comprehensive audit verdict for the active variant containing `overall_score`, `is_approved`, `wcag_21_audit`, `text_density_audit`, `safe_zone_audit`, `saliency_eye_tracking`, and `iteration_count`.
  - `wcag_21_audit`: Evaluates multi-point gradient contrast. Returns `contrast_ratio`, `passes_wcag_aa`, `passes_wcag_aaa`, `min_required_aa`, `suggested_fg`.
  - `text_density_audit`: Returns `text_area_px`, `canvas_area_px`, `text_coverage_pct`, `passes_20pct_rule`, `max_allowed_pct` (20.0).
  - `safe_zone_audit`: Evaluates 9:16 asymmetric rails. Returns `aspect_ratio`, `passes_safe_zones`, `violations`, `safe_bounds` (`min_x`, `max_x`, `min_y`, `max_y`).
  - `saliency_eye_tracking`: Evaluates visual attention flow. Returns `saliency_score`, `gaze_direction`, `gaze_alignment_pass`, `reading_flow`, `focal_weights` (`product_weight`, `headline_weight`, `cta_weight`, `discount_badge_weight`), and `heatmap_matrix` (10x10 array of floats).
- **`overall_quality_score`**: Float value matching `compliance_report.overall_score`. Approval gate: `is_approved == (overall_score >= 0.85)`.
- **`iteration_count`**: Integer (1 to 3). Iteration increments only when the critic detects a failure and dispatches an actuator repair.
- **`self_correction_logs`**: String array recording each iteration's diagnostic logs, parameter mutations, and score progression.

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

### 3.4 Candidate Endpoint Seams (Sprint 2 Roadmap)

These endpoints define the architectural interface seams for Sprint 2 capabilities without impacting the 11-route core contract conformance suite.

#### `POST /api/brand-kit` -> `200` | `400` (REQ-9)
`multipart/form-data`:
- `brand_name` (str, required)
- `logo_file` (file, optional): PNG/SVG logo with transparent alpha channel
- `primary_hex` (str, optional): Overrides K-Means dominant color
- `secondary_hex` (str, optional): Secondary accent color
- `font_family_preference` (str, optional): `"Plus Jakarta Sans"` | `"Playfair Display"` | `"Outfit"` | `"JetBrains Mono"`
- `default_disclaimer` (str, optional): Pinned legal disclaimer text

Response (**BrandKitResponse**):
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

#### `POST /api/ingest-url` -> `200` | `400` | `422` (REQ-10)
Request body: `{"product_url": "https://store.example.com/products/wireless-headphones"}`.
Response (**UrlIngestResponse**):
```json
{
  "status": "success",
  "product_name": "Lumina Pro Wireless Headphones",
  "product_description": "Active Noise Cancelling over-ear headphones with 40h playtime.",
  "price": "$149.00",
  "currency": "USD",
  "raw_image_urls": ["/static/uploads/scraped_a1b2c3d4_0.png"],
  "clean_image_paths": ["C:/.../static/uploads/clean_scraped_a1b2c3d4_0.png"],
  "palette_data": { "...same shape..." },
  "product_bbox": { "...same shape..." }
}
```

---

## 4. Canva endpoints (`/api/canva/*`)

All Canva endpoints are gated by `require_api_key`. Every route-level error response follows `{"detail": {"code": str, "message": str}}`.

### 4.1 `GET /api/canva/status` -> `200` | `401`

```json
{
  "connected": true,
  "state": "connected",
  "canva_user_id": "XyZ...",
  "scopes": ["design:content:write", "design:content:read", "asset:write", "asset:read"],
  "expires_at": "2026-10-16T14:22:01Z"
}
```

`state` is one of `not_connected`, `connected`, `token_expired`, `access_denied`. When disconnected, `connected: false`, `canva_user_id: null`, `scopes: []`, `expires_at: null`. `401` returns `{"detail":{"code":"unauthorized","message":"Invalid or missing API key."}}` only when `CLEO_API_KEY` is configured.

### 4.2 `GET /api/canva/oauth/authorize` -> `302` | `503`

Generates PKCE `code_verifier`, S256 `code_challenge`, and CSRF `state` (server-held, TTL 10 min) and redirects (HTTP 302) to Canva's authorization URL. No token material appears in browser URLs.

`503` returned when `CANVA_CLIENT_ID` is unset:

```json
{ "detail": { "code": "canva_api_error", "message": "Canva integration is not configured (CANVA_CLIENT_ID is unset)." } }
```

### 4.3 `GET /api/canva/oauth/callback?code&state&error` -> `302`

Validates `state`, exchanges `code` and verifier with Canva's token endpoint, encrypts and stores tokens, and redirects to the frontend:

`{CLEO_FRONTEND_URL}/?canva={connected | access_denied | error}`

An `error` query param redirects to `?canva=access_denied`. Missing code or unknown state redirects to `?canva=error`. Success redirects to `?canva=connected`. Tokens are never transmitted to the browser.

### 4.4 `POST /api/canva/disconnect` -> `200`

Idempotent. Executes best-effort token revocation with Canva, then deletes the stored connection row in `cleo.db`.

```json
{ "connected": false, "state": "not_connected" }
```

### 4.5 `POST /api/canva/publish` -> `202` | `404` | `409` | `422`

Request (**PublishRequest**):

```json
{
  "run_id": "run_9f8e7d6c",
  "formats": ["1:1", "9:16", "16:9", "A4"],
  "variant": "A",
  "allow_unapproved": false,
  "strategy": "image"
}
```

- `formats` defaults to all four; `variant` is `"A"` or `"B"` (or active psychological angle token); `allow_unapproved` defaults to `false`; `strategy` defaults to `"image"`.
- `202 Accepted`:

```json
{ "job_id": "job_ab12cd34ef56", "status": "running" }
```

Errors (`{"detail": {"code": str, "message": str}}`):

| Status | `code` | Condition |
|---|---|---|
| `422` | `unsupported_format` | a requested format is not in `PUBLISH_FORMATS` |
| `422` | `unsupported_strategy` | `strategy != "image"` (e.g. `"autofill"` reserved for Model a in Sprint 3) |
| `404` | `run_not_found` | no persisted render for `run_id` in any requested format |
| `409` | `not_approved` | run not approved and `allow_unapproved` is false |

### 4.6 `GET /api/canva/publish/{job_id}` -> `200` | `404`

```json
{
  "job_id": "job_ab12cd34ef56",
  "run_id": "run_9f8e7d6c",
  "status": "completed",
  "results": [
    {
      "format": "1:1",
      "variant": "A",
      "status": "success",
      "design_id": "DsgABC",
      "design_url": "https://www.canva.com/design/DsgABC/edit",
      "thumbnail_url": "https://thumb.canva.com/DsgABC.png",
      "clean_product_asset_id": "assetXyZ",
      "error": null
    }
  ],
  "error": null
}
```

- `status` is one of `running`, `completed`, `partial`, `failed`. `partial` indicates some formats succeeded while others failed; `failed` indicates all failed.
- **PublishResult** schema: `format`, `variant`, `status` (`success` or `failed`), `design_id`, `design_url`, `thumbnail_url`, `clean_product_asset_id`, `error`.
- `clean_product_asset_id` (REQ-8.3) holds the uploaded cutout asset ID, or `null` if optional asset upload failed.
- `404` with `job_not_found` returned for an unknown job ID.

### 4.7 `POST /api/canva/export` -> `202` | `401` | `403` | `422` | `429` | `502`

Request (**ExportRequest**): `design_id` (str, **yes**), `format` (`"png"` or `"pdf"`, default `"png"`).

```json
{ "job_id": "<canva-export-job-id>", "status": "running" }
```

Upstream Canva errors map directly through Section 5:

| Status | `code` |
|---|---|
| `401` | `token_expired` |
| `403` | `insufficient_scope` |
| `422` | `plan_restricted` |
| `429` | `rate_limited` |
| `502` | `canva_unreachable` / `canva_api_error` |

### 4.8 `GET /api/canva/export/{job_id}` -> `200` | `401` | `403` | `502`

```json
{
  "job_id": "export-job-1",
  "status": "completed",
  "download_urls": ["https://export-download.canva.com/x.png"],
  "error": null
}
```

`status` is one of `running`, `completed`, `failed`. Canva's `license_required` maps to `error.code = "plan_restricted"`.

### 4.9 Candidate Canva Seams: Folders, Comments & Model (a) Autofill

These candidate seams specify the Sprint 3 enterprise extensions:

#### Folders & Comments Integration (REQ-12)
- When publishing a campaign, CLEO automatically creates or finds `"CLEO Ad Studio / {product_name}"` (`POST /rest/v1/folders`, scope `folder:write`).
- Moves all generated designs into the folder (`POST /rest/v1/folders/move`).
- Pins compliance summary as a design comment (`POST /rest/v1/comments`, scope `comment:write`):
  `"CLEO Compliance Audit: Score 91/100 (PASS) | WCAG Contrast 8.42:1 | Safe Zones Verified | Angle: Feature-Focused"`.

#### Model (a) Autofill Strategy Dispatch (REQ-13)
- Enables `strategy: "autofill"` on `POST /api/canva/publish`.
- Backend maps `variant_spec` fields to template dataset:
  `{"dataset": {"headline": {"type": "text", "text": "..."}, "product_cutout": {"type": "image", "asset_id": "..."}}}`.
- Dispatches async autofill job (`POST /rest/v1/autofills`) and returns editable design URL on completion.

---

## 5. Error taxonomy (A 4.3, as implemented)

| Canva condition | HTTP | `error.code` | Message intent |
|---|---|---|---|
| Invalid/missing app API key | 401 | `unauthorized` | "Invalid or missing API key." (only when `CLEO_API_KEY` set) |
| Token expired / invalid_grant | 401 | `token_expired` | "Your Canva session expired. Reconnect your account." |
| Missing scope | 403 | `insufficient_scope` | "CLEO's Canva access is missing a permission..." |
| Plan/feature unavailable | 422 | `plan_restricted` | "Your Canva plan doesn't support this action..." |
| Rate limit / quota | 429 | `rate_limited` | "Canva is rate-limiting CLEO. Wait a minute and retry." |
| Async job FAILED (Canva-side) | 200 (in job body) | `canva_job_failed` | "Canva couldn't create the design: {message}" |
| — on a synchronous route (export create) | 502 | `canva_job_failed` | mapped up to 502 |
| User declined authorization | 302 -> `?canva=access_denied` | `access_denied` | "Authorization was declined..." |
| Upstream/network error | 502 | `canva_unreachable` | "Couldn't reach Canva. Check connectivity and retry." |
| Other Canva error | 502 | `canva_api_error` | raw/derived message |

The publish endpoint never reports `success` unless Canva's own job status is `success`.

---

## 6. Contract drift, compatibility, and versioning

Recorded deliberately:

- **D1 — Artifact Form & Conformance.** `docs/api-contract-v1.md` serves as the authoritative binding REST API contract, audited directly against live routes via `backend/tests/test_contract_conformance.py`.
- **D2 — Canva Endpoint Count.** The Canva Connect implementation exposes exactly eight registered routes (status, authorize, callback, disconnect, publish POST, publish GET, export POST, export GET), bringing the total route count to eleven.
- **D3 — Closed-Loop Actuator Mutation.** `variant_spec` formally includes the `layout_overrides` dictionary, ensuring iterations 2 and 3 mutate geometry and typography dynamically (closing the REQ-5.3 P0 defect).
- **D4 — 6-Angle Campaign Psychology Matrix.** The state machine extends copy generation to 6 distinct marketing frameworks (`social_proof`, `problem_agitation`, `feature_breakdown`, `direct_urgency`, `lifestyle_identity`, `value_comparison`) while preserving `variant_a_spec` and `variant_b_spec` at the top level for backward compatibility.
- **D5 — Computer Vision Enhancements.** Preprocessing integrates BiRefNet alpha matting (REQ-1.2), contour moment inertia gaze calculation (REQ-1.3), OKLab perceptual color harmonies (REQ-1.4), multi-point WCAG AA auditing (REQ-5.1), and 9:16 asymmetric safe zones (REQ-5.2).
- **D6 — Strategic Seams Isolation.** Seams for Brand Kit Vault (REQ-9), 1-Click URL Ingestion (REQ-10), OpenCV Saliency (REQ-11), Canva Folders/Comments (REQ-12), and Model (a) Autofill (REQ-13) are documented in candidate subsections without disrupting the 11-route conformance test gate.

---

*End of api-contract-v1.md. Conformance gate: python -m pytest tests/test_contract_conformance.py. Approved by Archimedes.*
