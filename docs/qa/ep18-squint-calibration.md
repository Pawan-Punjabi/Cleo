# EP-18 squint gate — threshold calibration on real renders

Date: 2026-10-20 · Owner: Inspector (QA) · Status: **complete**
Scope: `backend/app/cv_tools/squint_gate.py` thresholds + tests only. No change to
the approval formula, `overall_score` weights, routes, state or canvas ratio logic.

## Findings / limitations first

1. **Downscale negatives are not separable by this proxy (verified, by design).**
   A 6%-of-original downscale→upscale is caught only 60/120 times on copy regions
   (score range 0.543–0.963 overlaps the legitimate 0.929–1.000 floor). The gate
   already downscales to 150 px; a second downscale mostly preserves block edges.
   This is the documented S3 limitation (raster proxy, not OCR), not a threshold
   error — no threshold can fail every downscale without also failing legitimate
   renders. It is reported here rather than hidden.
2. **Product-dominant regions needed their own floor (verified).** At the copy
   threshold, 24/24 legitimate `product-hero` renders would be reported illegible:
   photos have legitimately low edge energy (median 0.038 vs 0.242 for copy).
   `PRODUCT_LEGIBLE_THRESHOLD` fixes this; the product path remains report-only
   (REQ-18.1 AC6), so nothing actuates on it.
3. **The old normalisation saturated every legitimate copy region at 1.000**
   (`_EDGE_TARGET=0.10` vs measured median edge 0.242), which made a 0.50
   threshold meaningless. Targets were re-anchored just under the legitimate
   lower quartile so the score carries information.

No other failures found.

## Method

- **Real composed posters, real seam.** 144 renders = 6 templates × 4 ratios ×
  6 clean product cutouts from `backend/static/uploads/clean_*.png`.
  Rendered through `ChromiumRenderEngine.render()` with `build_layout()` +
  `TemplateResolver()` — the same HTML/Chromium path the critic uses.
  Environment: Chromium 156.0.8078.4, Python 3.11, Pillow + NumPy only.
- **Region = what the critic audits.** The dominant slot (`product` for
  `product-hero`, else `headline`) is taken from the post-readback merged layout,
  i.e. the painted geometry stored in `canvas_layouts`.
- **Negative class.** Applied per poster: Gaussian blur r=25 px at full
  resolution, 75% flat-grey overlay, erased copy region ("copy never painted"),
  and 6% downscale→upscale. Scores below use the calibrated targets and the
  same deterministic pipeline (`downscale` → `region_metrics`).
- Raw per-render measurements were **not persisted as a separate artifact** for
  this change; the aggregate distributions in this document are the record.
  (No separate JSON artifact is claimed or linked.) These measurements
  were taken before the concurrent `templates/**` and `backend/app/render/**`
  edits of 16:30–16:32, so re-rendering the matrix today is not bit-reproducible
  against this snapshot.

## Measured distributions

Sub-score using the calibrated targets (`_EDGE_TARGET=0.20`,
`_SPREAD_TARGET=0.70`, weights 0.6/0.4).

**Copy-dominant (headline), n=120**

| class | min | p5 | median | p95 | max | fails at 0.80 |
|---|---|---|---|---|---|---|
| legitimate render | 0.929 | 0.965 | 1.000 | 1.000 | 1.000 | 0/120 |
| blur r=25 | 0.276 | 0.280 | 0.352 | 0.479 | 0.628 | 120/120 |
| 75% flat-grey overlay | 0.513 | 0.532 | 0.647 | 0.737 | 0.739 | 120/120 |
| copy region erased | 0.018 | 0.026 | 0.040 | 0.087 | 0.189 | 120/120 |
| downscale 6% → upscale | 0.543 | 0.585 | 0.776 | 0.959 | 0.963 | 60/120 (limitation) |

**Product-dominant (product-hero), n=24**

| class | min | p5 | median | p95 | max | fails at 0.24 |
|---|---|---|---|---|---|---|
| legitimate render | 0.274 | 0.274 | 0.299 | 0.474 | 0.474 | 0/24 |
| blur r=25 | 0.216 | 0.216 | 0.222 | 0.234 | 0.234 | 24/24 |
| 75% flat-grey overlay | 0.118 | 0.118 | 0.131 | 0.191 | 0.191 | 24/24 |
| copy region erased | 0.011 | 0.011 | 0.015 | 0.026 | 0.026 | 24/24 |
| downscale 6% → upscale | 0.250 | 0.250 | 0.262 | 0.341 | 0.341 | 0/24 |

Legitimate copy floor by template: bold-editorial 1.000, minimal-premium 0.929,
neo-brutalist 1.000, sale-urgency 1.000, split-diagonal 1.000; by ratio:
1:1 1.000, 9:16 0.967, 16:9 0.981, A4 0.929. Legitimate product floor by ratio:
1:1 0.321, 9:16 0.278, 16:9 0.474, A4 0.274.

## Thresholds chosen and why

| constant | old | new | rationale |
|---|---|---|---|
| `_EDGE_TARGET` | 0.10 | **0.20** | Legit copy edge median 0.242, p25 0.220; 0.20 sits just under it. Old 0.10 saturated every copy sample at full edge credit. |
| `_SPREAD_TARGET` | 0.55 | **0.70** | Legit copy spread p5 0.782; 0.70 gives full credit to normal posters while blurred (median 0.336) and washed (0.235) regions earn partial credit only. |
| `LEGIBLE_THRESHOLD` | 0.50 | **0.80** | Legit copy min 0.929 (0/120 false fails, 0.129 margin); worst blur 0.628 and worst overlay 0.739 stay below → all copy negatives fail. |
| `ACTUATION_THRESHOLD` | 0.35 | **0.70** | 0.10 under the legible threshold: erased copy and blur actuate 120/120, washed overlay actuates 96/120 and the rest is report-only — avoids thrash against the ≤3-iteration loop (S1). |
| `PRODUCT_LEGIBLE_THRESHOLD` | — (0.50) | **0.24** | Legit product min 0.274; blurred product max 0.234. Separates both classes with no false fails. Report-only by AC6. |

Product-dominant behaviour, approval formula (`overall_score`, weights
0.35/0.25/0.20/0.20, `is_approved >= 0.85`) and missing-pixel skip are unchanged.
`run_squint_gate` now also returns `legible_threshold` for auditability.

## Tests added

`backend/tests/test_ep18_squint_gate.py`:

- `test_calibration_on_real_renders` — renders 6 templates × 4 ratios through
  the real Chromium seam, asserts 0 false fails for legitimate copy and product
  regions, and that blur/overlay/erased-copy negatives all fail. Skips cleanly
  without `CLEO_HTML_RENDER=1` or a Chromium binary.
- `test_real_render_verdict_is_deterministic` — two real renders of the same
  template/ratio must yield byte-identical pixels and an identical verdict.
  Also skips cleanly without Chromium.
- Existing synthetic determinism/unreadable/flat-vs-striped tests still pass.

## Verification

| command | result |
|---|---|
| `cd backend && python -m pytest tests/test_ep18_squint_gate.py -q` | **7 passed, 2 skipped** (Chromium-gated tests skipped as designed) |
| `cd backend && set "CLEO_HTML_RENDER=1" && python -m pytest tests/test_ep18_squint_gate.py -q` | **9 passed** (66.7 s) |
| `cd backend && python -m pytest -q` | **245 passed, 14 skipped, 1 xfailed** (DEFECT-01, pre-existing), 286 s |

## Still unverified

- One palette/copy/brand-kit combination was used for the legit matrix; other
  palettes (light-on-light, low-contrast brand pairings) are not sampled.
- The proxy cannot detect illegibility that preserves block edges (see finding 1);
  an OCR-based check would be a separate, model-bearing feature (out of B4 scope).
