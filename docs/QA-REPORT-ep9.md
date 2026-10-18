# QA Report — EP-9: Brand Kit Vault (Backend Scope)

- **Author:** Inspector (Lead QA Engineer)
- **Date:** 2026-10-17
- **Scope:** REQ-9.1 (AC1–AC3) — brand-kit persistence/validation; REQ-9.2 (AC1–AC3) — logo placement and contrast treatment. Renderer and layout adapter reviewed read-only (not modified).
- **Artifacts reviewed:** `backend/app/api/routes_brand.py` (POST/GET `/api/brand-kit`), `backend/app/api/routes.py` (`generate-ad` `brand_id` wiring, `_load_brand_kit_or_404`), `backend/app/canva_engine/layout_adapter.py` (`_stamp_brand_kit`, `_place_logo`), `backend/app/canva_engine/renderer.py` (`_draw_logo`), `backend/app/cv_tools/color_palette.py` (`apply_brand_palette`), `backend/app/cv_tools/wcag_contrast.py`, `docs/api-contract-v1.md` §3.4, `docs/ARCHITECTURE-v1.md` §8.1, `docs/PRD-v1.md` EP-9.
- **Verdict:** **NOT READY.** 1 verified defect (medium) + 1 verified low defect. Both earlier blocking defects are fixed and verified. REQ-9.2 AC3's "≥ 3.0:1" guarantee is measured (see below) and **not** met for very low-opacity logos. No commit made.

---

## Failures First

### DEFECT-EP9-01 — Rendered logo contrast falls below 3.0:1 for low-opacity logos (MEDIUM)
**Tag:** verified (per-pixel render measurement)
**Files:** `backend/app/canva_engine/renderer.py:103-113` (recolor branch preserves `arr[:,:,3]`)

**Action taken:** Rendered a poster (400×300, `background_gradient = ["#0f172a", "#1e293b"]`) with a single `logo` element (160×80) whose source PNG is a solid colour at varying opacity α, then measured the final composited logo pixels against the same region rendered without the logo (`render_poster_image(..., logo_path=None)`).
**Expected (REQ-9.2 AC3 / renderer docstring `renderer.py:58`):** when contrast < 3.0:1 the logo is blurred or monochrome-inverted so the result is ≥ 3.0:1 (docstring: "guaranteed ≥ 3.0").
**Actual:** The invert is applied, but the silhouette keeps the source alpha (`silhouette[:, :, 3] = arr[:, :, 3]`, `:109`), so the recoloured colour is alpha-blended with the background at render time and the final contrast drops below 3.0 for low α.

**Proof (probe output, `probe_ep9_render2.py`):**
```
=== opaque logos (alpha=255) ===
[low_dark_35    ] min=16.11  p5=16.13  mean=16.49  <3.0_count=0
[high_cyan      ] min= 7.52  p5= 7.53  mean= 7.70  <3.0_count=0
=== semi-transparent logos (alpha<255) ===
[semi_low_a200  ] min=10.33  <3.0_count=0
[semi_low_a160  ] min= 7.09  <3.0_count=0
[semi_low_a120  ] min= 4.59  <3.0_count=0
[semi_low_a90   ] min= 3.19  <3.0_count=0
[semi_low_a60   ] min= 2.13  <3.0_count=12800   <-- below requirement
[semi_white_a120] min= 4.59  <3.0_count=0
```
At α ≈ 0.235 (a=60) **every** logo pixel measures 2.13:1 — below the 3.0:1 floor. The break crosses around α ≈ 0.28.
**Root cause:** the recolor branch writes the foreground hex but retains the original alpha (`renderer.py:105-110`); `suggested_foreground(bg_hex)` guarantees ≥ 3.0 only for the *solid* colour vs `bg_hex`, not for the alpha-blended composite that is actually drawn (`:112-113`).
**Suggested fix:** For a silhouette that fails the rendered check, force the alpha used for the drawn shape to a value that keeps the blend ≥ 3.0 (e.g. composite at full opacity for the recoloured silhouette, or raise alpha until the blended contrast passes). A low-opacity brand mark is unusual but permitted by the validator (`_read_and_validate_logo` preserves alpha), so this is reachable.

---

### DEFECT-EP9-02 — The contrast "re-measure" is a no-op; blur+scrim never prevents recolor (LOW)
**Tag:** verified (code read + render probe)
**Files:** `backend/app/canva_engine/renderer.py:57` (docstring), `:85-88`, `:95-103`

**Action taken:** Traced the low-contrast path for a solid dark logo over a dark background.
**Expected (docstring `:57`, ARCH §8.1 narrative):** blur the region → apply a scrim → "re-measure the actual region" → recolor only if it is *still* < 3.0.
**Actual:** The second check at `:103` reuses the **same** `logo_hex` and `bg_hex` values computed at `:85-88`, *before* the blur+scrim paste at `:99-101`. The scrim changes the poster's real background but `bg_hex` is never recomputed, so the check at `:103` is identical to the check at `:90`. Since `:90` returned `False` (else the function would have returned early), the `:103` condition is **always True** — the blur+scrim (`:97-101`) can never succeed in avoiding the recolor, and is therefore dead visual work.
**Proof:** post-`_draw_logo` region has exactly one logo colour, the uniform `suggested_foreground` value, for every low-contrast input (`probe_ep9_render.py` §"stale re-measure proof": `post-_draw_logo region unique colors: 1`).
**Also cosmetic:** `bg_hex` is assigned twice (`:85` and `:87`); the first is dead.
**Impact:** functionally benign for opaque logos (recolor still yields ≥ 3.0, see table above), but the documented behaviour is false and the blur/scrim step is misleading. Fix together with DEFECT-EP9-01 by recomputing the region mean after the scrim.

---

## Previously reported defects — both verified fixed

| ID | Verdict | Evidence (file:line, fixed tree) |
|---|---|---|
| `default_disclaimer` echoed `""` instead of `null` (contract §3.4 / D8 drift) | fixed | Write: `default_disclaimer=disclaimer_raw or None` `routes_brand.py:209`. Read: `"default_disclaimer": kit.default_disclaimer or None` `routes_brand.py:127`. Probe A2: missing **and** blank optionals both return `default_disclaimer: None`. |
| Small logos were upscaled (violated ARCH §8.1 "never upscaled") | fixed | `scale = min(1.0, 0.12*canvas_w/nat_w, 0.06*canvas_h/nat_h)` `layout_adapter.py:453`. Probe D2: nat 16×16 → box `w=16,h=16`; nat 1×1 → `w=1,h=1` (both previously scaled to 64). |

---

## REQ-9.2 AC3 measurement — the "≥ 3.0:1" logo-contrast claim

**Status: MEASURED** (not report-unmeasured). Method as in DEFECT-EP9-01: render with and without the logo, per-pixel WCAG contrast over the logo box, weighted by the source alpha mask.
- Opaque low-contrast logos (mean ratio 1.05–1.59:1) → recoloured, rendered **16.11:1** minimum. Claim **holds**.
- Opaque high-contrast logos (7.5–16.5:1 mean) → left unchanged, rendered **min 7.52:1**. Claim **holds**.
- Semi-transparent logos: **min 4.59:1** at α=0.47, **min 3.19:1** at α=0.35, **min 2.13:1** at α=0.235. Claim **fails** at low α → DEFECT-EP9-01.
- The `blur → scrim → re-measure` chain stated in ARCH §8.1 is not actually evaluated (DEFECT-EP9-02); the recolor alone delivers the ≥ 3.0 result for opaque logos.

---

## Passes (verified)

- **Full suite green.** Command `python -m pytest -q` from `backend\` (two consecutive runs):
  ```
  108 passed, 1 xfailed, 6 warnings in 366.69s (0:06:06)
  ```
  The single `xfailed` is the pre-existing `DEFECT-01` (`test_ui_backend_integration.py::test_api_root_health_probe_used_by_frontend`) — unrelated to EP-9, and the only allowed xfail.
- **Flaky (flagged, root cause unverified):** an earlier full run reported `1 failed, 107 passed, 1 xfailed in 388.49s`, the failure being `test_ep10_01_oversized_first_image_skipped_not_fatal`. It passes in isolation (0.42 s) and its own file (30 passed, 4.10 s), and passed in the run above. Cause unconfirmed — the live `END_TO_END_TIMEOUT_SECONDS = 8.0` wall-clock deadline makes it timing-sensitive under full-suite load. Tracked here, not filed as an EP-9 defect.
- **Brand-kit happy path (REQ-9.1 AC1/AC2):** POST 200 with the 8 documented keys; `brand_id` matches `^brand_[0-9a-f]{12}$`; `logo_path` internal column is never serialized (only `logo_url`); `GET /brand-kit/{id}` roundtrip is byte-equal; the logo file is written and the DB row points at it.
- **Validation order + error codes (AC3):** `invalid_brand_name` (blank/over-length) → `invalid_hex` (primary/secondary) → `invalid_font_family` → `disclaimer_too_long`; a bad-hex + bad-logo request returns `invalid_hex` (order preserved). Missing `brand_name` → framework 422 list shape. All errors use the §2 `{"code","message"}` object.
- **All-or-nothing:** 4 failed requests added 0 rows and 0 files (rows 4→4, files 822→822).
- **Logo variants:** SVG → 400 `invalid_logo`; non-PNG bytes → `invalid_logo`; PNG without alpha → `invalid_logo`; PNG with an edge > 4096 → `invalid_logo`; palette-mode PNG *with* transparency → accepted (200), alpha preserved. (A malformed multipart where the file part has no bytes returns the framework's plain-string 400, not the §2 object — low, pre-existing framework behaviour, not filed.)
- **`apply_brand_palette`:** dominant == primary and accent == secondary exactly (no quantization drift); the input palette object is not mutated; no brand kit is a no-op; a 3-digit hex given directly passes through unchanged.
- **`generate-ad` brand wiring:** unknown non-empty `brand_id` → 404 `{"code":"brand_not_found","message":"Brand kit not found."}`; empty `brand_id` → 200 (unbranded); the response key set is unchanged (13 keys) with/without a brand.
- **Brand stamping (`_stamp_brand_kit`):** disclaimer pinned and the font applied to headline/subtext/disclaimer (not badge/cta) across 1:1, 9:16, 16:9 and A4.
- **Logo placement ladder (`_place_logo`):** TL/TR quadrant placement with the +20 px safe padding; the 9:16 logo is correctly **skipped** when the headline occupies the top band (per-spec behaviour, not a defect); extreme aspect ratios (20000×100, 100×20000, 30000×30000) are skipped rather than producing zero-size boxes; a 4000×10 logo on a 9:16 canvas is skipped.

---

## Recommended fix order
1. **DEFECT-EP9-01** (REQ-9.2 AC3 unmet for low-opacity logos — the one requirement-level gap).
2. **DEFECT-EP9-02** (recompute the region mean after the scrim so the documented re-measure is real; drop the duplicate `bg_hex` assignment).

No commit performed.
