# CLEO scene-plate library (EP-17 · REQ-17.1)

Static, curated backdrop plates for the **optional staged-scene layer**. These are
committed assets — no model, no generative call at render time (feasibility doc
§3.3 **T4**). A plate is only ever painted as **background art / a decorative
non-slot layer** (REQ-17.1 AC4). It is never a `manifest.json` slot, never a
`slot.type`, and never enters `canvas_layouts`.

## Layout

```
templates/_scene-plates/<family>/<framing>.svg    authoring source (1600 × 1600)
templates/_scene-plates/<family>-<framing>.png    render-time plate (flat, 1600 × 1600)
  family  : studio | kitchen | nature | desk | festive
  framing : straight-on | flat-lay
```

The engine resolves the **flat PNG** (`<family>-<framing>.png`, then the
framing-agnostic `<family>.png`) directly under `_scene-plates/`. Each PNG is a
deterministic 1:1 Chromium render of its SVG source; regenerate it only when the
SVG changes, never per render.

All plates are 1600 × 1600 SVG (`viewBox="0 0 1600 1600"`), full-bleed, and
composed so the **centre band stays quiet** for the product cutout. Props sit at
the frame edges, away from copy slots.

## Plate catalogue — ground line & perspective

`ground line` is the `y / 1600` fraction where the product's resting surface
meets the backdrop in a straight-on plate. Flat-lay plates are top-down and have
no horizon (`—`).

| Family | Framing | File | Ground line | Perspective | Nominal key light |
|---|---|---|---|---|---|
| Studio | straight-on | `studio/straight-on.svg` | **0.625** (y=1000) | 1-point, eye level; seamless sweep seam y≈0.605–0.645 | upper-left (`--scene-light-angle` 315°) |
| Studio | flat-lay | `studio/flat-lay.svg` | — | top-down orthographic (90°) | upper-left soft (315°) |
| Kitchen | straight-on | `kitchen/straight-on.svg` | **0.625** (y=1000; counter edge y=986) | 1-point, eye level; tiled wall above counter | upper-right window (45°) |
| Kitchen | flat-lay | `kitchen/flat-lay.svg` | — | top-down orthographic (90°) | upper-right warm (45°) |
| Nature | straight-on | `nature/straight-on.svg` | **0.618** (y=988) | 1-point, eye level; hills → grass at horizon | top sun (0°) |
| Nature | flat-lay | `nature/flat-lay.svg` | — | top-down orthographic (90°) | top light (0°) |
| Desk | straight-on | `desk/straight-on.svg` | **0.663** (y=1060) | 1-point, eye level; desk edge y=1048 | upper-left lamp (340°) |
| Desk | flat-lay | `desk/flat-lay.svg` | — | top-down orthographic (90°) | upper-left warm (340°) |
| Festive | straight-on | `festive/straight-on.svg` | **0.625** (y=1000) | 1-point, eye level; floor seam y=1000 | upper-left warm glow (300°) |
| Festive | flat-lay | `festive/flat-lay.svg` | — | top-down orthographic (90°) | warm ambient (300°) |

Angles are the **calm baseline** of the deterministic rule table in
`backend/app/render/decision.py`; a tone row adds a fixed delta (e.g. `bold`
+15° and +0.15 reflection). Convention: **0° = above, 90° = right, 180° =
below, 270° = left** (clockwise from the top of the frame).

## How the templates consume a plate

Each of the six archetypes has one opt-in node:

```html
<div class="bg-art" aria-hidden="true"></div>
```

```css
.bg-art { display:none; /* … */ }                 /* off by default */
body.scene-studio  .bg-art,
body.scene-kitchen .bg-art,
body.scene-nature  .bg-art,
body.scene-desk    .bg-art,
body.scene-festive .bg-art { display:block; }     /* opt-in only */
```

The renderer (BackNode, R8 channel) supplies:

| Hook | Meaning |
|---|---|
| `--scene-image: url(data:image/png;base64,…)` | the chosen flat plate |
| `body.scene-<family>` | enables the layer for that family |
| `--scene-light-angle: <deg>` | key-light azimuth — **0° = above, 90° = right, 180° = below, 270° = left** (clockwise from top); drives the shadow offset, rim side and grade angle |
| `--scene-reflection: <0..1>` | floor-reflection opacity |

`.bg-art` layers the plate under a **palette wash** mixed from the template's own
`--bg-1/--bg-3`, so copy contrast never depends on plate pixels (REQ-17.1 AC4,
feasibility §3.3 **T2**). Copy keeps its existing colour/scrim.

## Alignment rules (feasibility §3.3 **T1**)

- `.bg-art` uses `background-size: cover; background-position: 50% 50%`.
  On non-square ratios the plate crops; the documented ground line drifts with
  the crop. The product's own `product-ground` contact shadow is authoritative,
  so a few percent of drift still reads as grounded.
- Products anchor to their per-ratio slot; the plate's ground band is authored
  soft and wide rather than a hard line, so baselines from ~0.47 to ~0.80 of the
  canvas all read plausibly (see DESIGN §10.4 per-archetype slot geometry).
- Families are few and coherent by design — do not add one-off plates.
- The floor reflection mirrors `--product-image`; it assumes a tightly trimmed
  cutout. A large transparent bottom margin in the product asset shows up as a
  gap between product and reflection.

## Determinism

- Assets are static and versioned in git. The staging choice (family, framing,
  light angle, reflection strength) is a deterministic rule table keyed on the
  `scene`/`tone` factors (BackNode, `decision.py`), persisted in
  `variant_spec.design_knobs`.
- The raster PNGs are fixed derivatives of the committed SVGs, generated once
  and committed. Nothing is generated per render (T4).
