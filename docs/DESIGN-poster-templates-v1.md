# CLEO — Poster Template Library & Design Language v1

- **Document ID:** `CLEO-DOC-DESIGN-POSTER-TEMPLATES-001`
- **Owner:** Pixel (Lead UI/UX Designer)
- **Date:** 2026-10-18
- **Status:** Draft for review (Archimedes, Frontline, Inspector)
- **Scope:** The visual design language for generated posters, plus 6 authored HTML/CSS template archetypes. **Docs + template files only — no backend code, nothing committed to git.**
- **Replaces:** the single hardcoded per-ratio layout in `backend/app/canva_engine/layout_adapter.py` (`adapt_layout_for_aspect_ratio`), whose flat 2-stop gradient, silhouette blur shadow and rounded-rect badges are the source of the "wireframe, not designer" output Pawan flagged on 2026-10-18.
- **Consumes:** `docs/PRD-v1.md` (REQ-3.1 variant fields, REQ-4.1 ratios, REQ-4.2 typography, REQ-4.3 archetypes, REQ-5.1/5.2 compliance), `docs/ARCHITECTURE-v1.md` §6.5/§7, `backend/app/cv_tools/typography_engine.py` (bundled fonts), `backend/app/canva_engine/layout_adapter.py` (the layout being replaced), `backend/app/canva_engine/renderer.py` (current compositing), `docs/poster-input-spec.md`.
- **Next consumers:** Archimedes (`docs/ARCHITECTURE-render-v2.md` — same manifest shape), Frontline (Chromium render + studio), BackNode (renderer contract), Inspector (compliance conformance).

> **Format lock:** the `manifest.json` shape and the `slot.type` enum below are frozen to match `docs/ARCHITECTURE-render-v2.md` (Archimedes, 2026-10-18). Do not extend the enum without a matching change there.

---

## 0. Why posters looked poor, and the fix

| Symptom in today's output | Root cause (code) | Design fix in this library |
|---|---|---|
| Looks like a wireframe | 8% margins, everything in one column, no hierarchy | A real type scale, a dominant element, deliberate asymmetry per archetype |
| Flat, muddy background | `draw_linear_gradient` = linear 2-stop top→bottom (`renderer.py:15-29`) | Multi-stop tonal grounds, vignette/spotlight, optional grain and mesh |
| Product "sticker" float | one `GaussianBlur(15)` silhouette shadow offset +10/+15 (`renderer.py:172-189`) | Grounded contact + ambient occlusion shadow, rim light, colour grade, base alignment (§5) |
| Generic badges | `rounded_rectangle(radius=12)` solid fill (`renderer.py:255`) | Archetype-specific badge systems (pill, starburst, stencil tag, mono chip) |
| Every ratio is the same skeleton | one branch per ratio (`layout_adapter.py:84-384`) | 6 genuinely different archetypes, each adapting across all 4 ratios |

The move from Pillow to **HTML/CSS in headless Chromium** is what makes this possible: real typographic control (tracking, variable weights, optical sizing), real gradients and blend modes, real shadows, and one source that reflows across ratios instead of four hardcoded coordinate sets.

---

## 1. Design foundations (tokens)

All values are ratios so they scale to every canvas. Type and spacing are expressed in **`vmin`** (1% of the canvas's shorter side). This is the key trick: `1:1` (1080), `9:16` (1080) and `16:9` (1080) share a 1080 shorter side, so a `5.5vmin` headline renders at ~59px on all three; `A4` (1240 short side) renders ~68px — proportionally identical on the page. Layout *positions* are per-ratio; type *scale* is not.

### 1.1 Spacing scale (base 8 · ratio units)

| Token | vmin | On a 1080 short side | Use |
|---|---|---|---|
| `--space-2xs` | 1.0 | 10.8px | badge inner pad, hairline gaps |
| `--space-xs` | 1.6 | 17px | chip padding, tight gaps |
| `--space-sm` | 2.4 | 26px | intra-block gaps |
| `--space-md` | 3.6 | 39px | block gaps, safe margin floor |
| `--space-lg` | 5.5 | 59px | section gaps |
| `--space-xl` | 8.0 | 86px | major whitespace |
| `--space-2xl` | 12.0 | 130px | editorial breathing room |

### 1.2 Radius scale

| Token | Value | Use |
|---|---|---|
| `--radius-none` | 0 | brutalist, editorial rules |
| `--radius-sm` | 0.6vmin | editorial tags, frames |
| `--radius-md` | 1.6vmin | cards, secondary shots |
| `--radius-pill` | 999px | D2C/premium badges & CTAs |

Archetype sets the radius *register*: editorial/premium/brutalist run crisp (none→sm); D2C/product/sale run soft (md→pill). Do not mix registers inside one archetype.

### 1.3 Colour tokens (all bound to `variant_spec`)

| CSS var | Source field | Notes |
|---|---|---|
| `--bg-1`, `--bg-2`, `--bg-3` | `bg_gradient[0..1]` + derived | `--bg-3` = a 12% lightness-shifted tone for depth; templates may synthesise it from `--bg-1`/`--bg-2` if the renderer does not supply it |
| `--text` | `text_color` | primary copy; pre-audited by the Compliance Critic |
| `--accent` | `accent_color` | badges, rules, CTAs, diagonal panel |
| `--accent-ink` | derived | `#0B1020` or `#FFFFFF`, whichever is ≥4.5:1 on `--accent` (the renderer's `suggested_foreground`) |
| `--product-image` | product cutout | `url(...)` |
| `--logo-image` | brand kit `logo_path` | `url(...)`, optional |
| `--disclaimer-text` | brand kit `default_disclaimer` or per-campaign | clamped footnote |

**Contrast law (REQ-5.1).** The template must render legibly for whatever `--text` the auditor supplies — never assume white. Every archetype places copy on a controlled surface (a tonal ground, a scrim, or a solid panel) dense enough that the auditor's `#FFFFFF`/`#111827` suggestion always passes. Where copy sits over the product or a photo, the archetype provides a **scrim layer** (see §5.4) so contrast does not depend on the photo.

### 1.4 Elevation register (per archetype)

- **flat** (premium, editorial, brutalist): depth from whitespace, rules and hard offset blocks; **no** soft blur shadows.
- **soft** (product-hero, split, sale): one grounded contact shadow under the product only; nothing else floats.

Heavy blurred shadows are banned (they are the single biggest "made by a tool" tell). See §5.

---

## 2. Typography system

### 2.1 Bundled faces (the only faces available — `typography_engine.FAMILIES`)

| Key | Display name | Character | Role |
|---|---|---|---|
| `plus_jakarta_sans` | Plus Jakarta Sans | neutral modern sans, variable weight | body, UI, CTA, badges |
| `playfair_display` | Playfair Display (+ Italic) | high-contrast editorial serif | editorial/luxury display |
| `outfit` | Outfit | geometric display sans, variable | retail/hero display |
| `jetbrains_mono` | JetBrains Mono | technical monospace | taxes, tags, brutalist display |

Weights are variable (`load_font` sets the `wght` axis). Templates reference one `@font-face` per family with `font-weight: 100 900`; Chromium interpolates. If a slice ships static weights only, map: display 800, subhead 500, body 400, label 700.

### 2.2 Pairings (one per archetype; do not freelance new pairs)

| Archetype | Display | Body / UI | Accent | Why |
|---|---|---|---|---|
| `bold-editorial` | Playfair Display 700 (tight, -2%) | Plus Jakarta Sans 500 | Playfair Italic | magazine cover: serif authority over clean sans |
| `minimal-premium` | Outfit 400–500 (wide, +8% on eyebrow) | Plus Jakarta Sans 400 | Outfit | restrained geometry, luxury restraint |
| `product-hero` | Plus Jakarta Sans 800 | Plus Jakarta Sans 500 | Outfit 600 | product is the hero; type is confident but quiet |
| `split-diagonal` | Outfit 800 | Plus Jakarta Sans 500 | JetBrains Mono label | energetic display over a dynamic panel |
| `sale-urgency` | Outfit 900 (ExtraBold) | Plus Jakarta Sans 700 | JetBrains Mono digits | retail shout + price legibility |
| `neo-brutalist` | JetBrains Mono 700 (uppercase) | Plus Jakarta Sans 600 | JetBrains Mono | technical/brutalist grid vocabulary |

### 2.3 Type scale (ratio units, desktop = all ratios)

| Role | Size | Weight | Line-height | Tracking |
|---|---|---|---|---|
| Display (archetype headline) | 9.5–13 vmin | per pair | 0.92–0.98 | -2% to -3% (sans) / -1% (serif) |
| Headline (`slot: headline`) | 7.5–9.5 vmin | pair display | 1.0–1.05 | -2% |
| Subtext (`slot: subtext`) | 2.2–2.8 vmin | body 500 | 1.35 | 0 |
| Badge (`slot: badge`) | 2.0–2.6 vmin | body 700, uppercase, +6% | 1.0 | caps |
| CTA (`slot: cta`) | 2.0–2.4 vmin | body 700 | 1.0 | 0 to +2% |
| Disclaimer | 1.15–1.3 vmin | body 400 | 1.25 | 0 |
| Eyebrow / label (decorative) | 1.4–1.8 vmin | mono 500, uppercase, +12% | 1.0 | caps |

**Hierarchy rules**
1. One dominant element per poster (the headline, or in `product-hero` the product). If two things are the same size, one of them is wrong.
2. Headline sits 2.5–3.5× the subtext size. Below 2× the hierarchy reads flat.
3. Never set the disclaimer above 1.3vmin; it must be present for compliance but never win attention.
4. Copy is capped by REQ-3.1 AC3 (headline ≤50, subtext ≤90, badge ≤25, CTA ≤20). Templates must not truncate: use `overflow-wrap` + a relaxation floor (1.15vmin) and let the block grow **within its slot's reserved region** (§4.2), never over the product.
5. Display faces are used **only** for the headline/display slot and one italic accent at most. Badges/CTA stay in the body sans (except `sale-urgency` mono digits and `neo-brutalist` mono labels).

### 2.4 Optical rules
- Tracking is negative on display sizes and ~zero on body (mirror the Figma-derived reference in the repo root `DESIGN.md`).
- Line-height tightens as size grows (display ≤0.98, body ≥1.35).
- Uppercase labels always carry positive tracking and are never body copy.
- `text-wrap: balance` on headlines; `pretty` on subtext.

---

## 3. Layout system

### 3.1 Canvas & units
`body`/`.poster` fill the viewport exactly (the renderer sets the Chromium viewport to the target pixel size: 1080×1080, 1080×1920, 1920×1080, 1240×1754). All internal geometry uses vmin/vh/vw and percentage; the root carries a ratio class (`.ratio-1-1`, `.ratio-9-16`, `.ratio-16-9`, `.ratio-a4`) so each archetype can reflow per ratio. Content is clipped by `overflow:hidden` on the poster; **no scrollbars** (hide them).

### 3.2 Safe areas (REQ-5.2, ARCH §6.5)

| Ratio | Top | Bottom | Left | Right | Notes |
|---|---|---|---|---|---|
| `1:1` | 6% | 6% | 6% | 6% | square feed; keep logo inside top 6% band |
| `9:16` | **15%** | **20%** | 8% | right rail **18%** (X>82%) between Y=40–80% | asymmetric platform UI exclusion |
| `16:9` | 6% | 8% | 5% | 5% | display banner; watch lower-right "learn more" affordance |
| `A4` | 7% | 7% | 7% | 7% | print; no platform UI; keep a 3mm-equivalent outer quiet margin, allow a full-bleed art element behind |

Compliance zones (where **text, badge, CTA, disclaimer, logo** must never enter): the top/bottom/rail bands above. **Product and background art may bleed** into these bands; text may not. Every archetype keeps all copy inside the safe box for every ratio.

### 3.3 Ordering / z-layer model
`bg-art` (0) → `scrim` (1) → `product-shadow` (2) → `product` (3) → `decor` (4) → `copy` (5) → `logo` (6). Logo is placed last by the pipeline (ARCH §8.1) and lives top-left/top-right inside the safe box.

---

## 4. Slot model & manifest schema

Each archetype is a folder `templates/<slug>/` with `template.html`, `style.css`, `manifest.json`. The HTML exposes machine-readable slots via `data-slot="<id>"`; the manifest describes their coordinates and type.

```json
{
  "name": "Bold Editorial",
  "category": "editorial",
  "ratios": ["1:1", "9:16", "16:9", "A4"],
  "slots": [
    { "id": "headline", "type": "headline", "x": 0.06, "y": 0.58, "w": 0.60, "h": 0.28, "align": "left" }
  ],
  "fonts": ["playfair_display", "plus_jakarta_sans"],
  "notes": "One line on what makes this archetype distinct and any ratio caveat."
}
```

**Field contract**
- `name` — human label.
- `category` — one of `editorial | premium | product | dynamic | sale | brutalist`.
- `ratios` — the four the template supports (all four for every archetype here).
- `slots[]` — `{ id, type, x, y, w, h, align }`; **`id` is unique**, `type` ∈ `headline | subtext | product | badge | cta | disclaimer | logo`, `align` ∈ `left | center | right`.
- `fonts[]` — engine keys from `typography_engine.FAMILIES`.
- `notes` — free text.

**Coordinate convention.** `x,y,w,h` are **normalised fractions of the canvas** (0–1, top-left origin): `x + w ≤ 1`, `y + h ≤ 1`. This is ratio-independent so one manifest governs all four ratios, and the CSS does the per-ratio reflow. The box is authored at **1:1** and **is the slot's reserved region** (the budgeted area the archetype sets aside for that slot) — **not** a mirror of where the CSS paints. The painted `[data-slot]` box must be *contained within* the reserved box; see **§4.2**. If Archimedes' `ARCHITECTURE-render-v2.md` specifies absolute px in a reference frame instead, only this convention changes — the archetypes and enum stand.

### 4.1 Slot → `variant_spec` / brand-kit mapping (REQ-3.1 AC2, REQ-9)

| Slot id | `type` | Binds to | Notes |
|---|---|---|---|
| `headline` | headline | `variant_spec.headline` | display face, dominant |
| `subtext` | subtext | `variant_spec.subtext` | body face |
| `badge` | badge | `variant_spec.discount_tag` | badge treatment per archetype |
| `cta` | cta | `variant_spec.cta_text` | button / link / block per archetype |
| `product` | product | product cutout image(s) | see §5 |
| `logo` | logo | brand kit `logo_path` | top-left/right, contrast-treated |
| `disclaimer` | disclaimer | brand kit `default_disclaimer` else per-ratio default | footnote |

Colour: `text_color`→`--text`, `accent_color`→`--accent`, `bg_gradient`→`--bg-1/2`. Brand kit `font_family_preference` overrides the archetype's **body/display family mapping for headline+subtext+disclaimer only** (chips/CTA keep their archetype face, per ARCH §8.1 "chips stay legible"). If the kit font is a serif and the archetype is sans-left, the archetype keeps its *structure* and only the family swaps — document any archetype that should refuse a kit font in its `notes`.

### 4.2 Reserved-region containment contract (R-2 resolution)

**Ruling (Chief spec call, 2026-10-18).** The `slots[]` boxes are the **reserved placement region at 1:1**, *not* a mirror of the painted CSS. Painted geometry — auto-height copy, shrink-to-fit `badge`/`cta` — is *expected* to be smaller and to sit **inside** the reserved box. The earlier wording ("manifest boxes must match where the CSS places each slot") is superseded and was wrong.

**Containment predicate** (this is the authoring invariant; it replaces the old equality/mirror check):

```
painted.x               >= m.x          - tol
painted.y               >= m.y          - tol
painted.x + painted.w   <= m.x + m.w    + tol
painted.y + painted.h   <= m.y + m.h    + tol
```

`tol ≈ 0.004` on the normalised fraction (~4 px on the 1080 short side; ARCH §5.1 accepts ±1 px and warns past ~2 px). One reserved box governs all four ratios, so the predicate is evaluated **at 1:1 only** (the authored frame the manifest describes) — the flat `slots[]` shape cannot express a per-ratio mirror. `canvas_layouts` still carries the *painted* readback (ARCH §5.1/§3.4), so the compliance critic audits real pixels; the reserved boxes never reach the critic.

**Anchoring rules (the deliberate deltas — not drift):**

- **Copy slots** (`headline`, `subtext`, `disclaimer`) have a **fixed width** (painted `x`/`w` equal the reserved `x`/`w`) and **auto height**: painted `h` is normally *less* than reserved `h`, and reserved `h` is the vertical budget the block may grow into.
- **`badge` and `cta`** are **content-width** (shrink-to-fit / `width: max-content`). The **anchored edge must land on the reserved edge** — left-aligned slots on `m.x`, right-aligned on `m.x + m.w`, centred slots on the box centre `m.x + m.w/2` — and the free edge grows inward toward the canvas centre, so reserved `w` is the horizontal budget.
- **`product` and `logo`** are fixed boxes: painted equals reserved.

**Budget sizing.** A reserved box is sized so the painted box stays contained for the archetype's **supported copy** — at minimum the pipeline's authoring fixture, with headroom for a typical headline. Auto-height copy cannot be bounded by CSS alone, so a headline materially longer than the archetype's display budget (the oversized-display archetypes reserve ~2–3 display lines) will exceed the reserved `h`. That is a **composition** limit, recorded per-archetype in each `notes`: the Art Director keeps the headline inside the archetype's budget, or a future auto-fit ships. It is never resolved by truncating copy (§2.3 rule 4).

---

## 5. Product cutout compositing (kill the "sticker" look)

The single biggest quality win. The current renderer blurs a copy of the full silhouette (`GaussianBlur(15)`) and pastes it offset by (+10,+15) — that reads as a floating sticker because (a) the shadow has the product's whole outline, (b) it is offset rather than grounded, and (c) there is no colour or light integration.

**Composite stack for the `product` slot (bottom→top):**

1. **Grounded contact shadow** — an *ellipse*, not a silhouette. A `radial-gradient(closest-side, rgba(0,0,0,.55), transparent 70%)` positioned at the product's **base centre**, width ≈ 55–65% of the product width, height ≈ 8–12%, sitting on the product's ground line. Tighter and darker where the product meets the surface.
2. **Ambient occlusion / soft pool** — a second, wider, fainter ellipse (width ≈ 90–110% of product, alpha ≈ .28, blur 40–80px) beneath the contact shadow, to seat the object in the scene.
3. **Colour grade** — overlay the cutout with a low-opacity (`8–16%`) linear gradient of the darker of `--bg-1`/`--bg-2` in `mix-blend-mode: soft-light` or `overlay`, plus a small `saturate(1.05) contrast(1.03)`. This unifies the product's lighting with the backdrop so it stops reading as pasted.
4. **Rim / back light** — a thin light along the top edge (a masked `linear-gradient` or `filter: drop-shadow(0 -1px 0 rgba(255,255,255,.35))`) to separate the product from a same-value background. Keep it 1–2px; heavier looks fake.
5. **Cutout** — the RGBA product at natural aspect (`object-fit: contain`), never upscaled beyond its box.

**Banned:** full-silhouette blur shadows; double shadows in two directions; drop shadows on text blocks (use scrims instead); the product floating with no ground line.

**Rules**
- Product is always anchored to a "ground line" (a consistent y for its base). Its shadow tells you where that line is.
- Product height: `product-hero` 58–72% of canvas; `split-diagonal` 46–58%; others 34–50%.
- Keep the product out of the left 8% / right 18% (9:16) text rails; it may sit under the top/bottom platform bands.
- Multiple product images: primary is the hero; secondary shots become small bordered cards (radius `--radius-md`, thin `--accent` hairline) tucked behind/beside — never a row of equal-weight thumbnails.
- If there is no product image, render the archetype's placeholder frame (bordered box with an `<svg>` mark), never a grey rectangle with raw coordinates.

**Contrast safety:** any copy that overlaps the product sits on a **scrim** — a `linear-gradient` from the backdrop colour to transparent, or a solid panel — so the Compliance Critic's contrast pass never depends on the photo. See each archetype for its scrim.

---

## 6. Background grounds (replace the flat 2-stop gradient)

Every archetype uses one of these recipes; the renderer only needs to hand over `--bg-1`/`--bg-2`:

- **Tonal mesh:** `radial-gradient` spotlight at the product beam + `linear-gradient` base, 3+ stops (invent `--bg-3`).
- **Vignette:** a radial darkening at the corners (`rgba(0,0,0,.18)`→transparent) for premium/editorial focus.
- **Panel:** a solid or gradient block (diagonal, half, or lower third) in `--accent` or a darkened `--bg-1` — the structural device, not a tint.
- **Grain:** an optional 3–5% `noise` overlay `svg`/base64 at `opacity:.04` for print/editorial warmth. Never above 8%.

No gradient may run as a plain top→bottom 2-stop across the whole canvas.

---

## 7. The six archetypes

All six support all four ratios and are structurally distinct (not recolours).

| # | Slug | Category | Signature device | Display face | Product treatment |
|---|---|---|---|---|---|
| 1 | `bold-editorial` | editorial | oversized Playfair headline low-left, thin hairline rule + mono/serif italic eyebrow, product breaking the top-right corner, vignette ground | Playfair Display 700 | large, top-right, grounded shadow, soft-light grade |
| 2 | `minimal-premium` | premium | centred stack inside a hairline inner frame, huge whitespace, single thin accent rule, CTA as an underlined text link | Outfit 400–500 | small, centred, floating softly on a near-monochrome ground |
| 3 | `product-hero` | product | the product *is* the poster: spotlight beam + reflected ground, headline above / subtext below, badge as a side tab | Plus Jakarta Sans 800 | dominant (58–72%), contact + pool shadow, rim light |
| 4 | `split-diagonal` | dynamic | a diagonal accent panel corner-to-corner; copy on the solid side, product straddling the seam, mono label riding the diagonal | Outfit 800 | medium, straddles the diagonal, crisp shadow |
| 5 | `sale-urgency` | sale | retail shout: marquee strips top/bottom, starburst discount badge, big price/discount block, bold full-width CTA | Outfit 900 + mono digits | medium-low, framed by the price block |
| 6 | `neo-brutalist` | brutalist | 3px black borders, hard offset shadow blocks (no blur), mono uppercase labels, grid ticks, electric accent | JetBrains Mono 700 | inside a bordered frame with a hard offset shadow |

Each folder's `notes` records the ratio caveat (e.g. editorial drops the eyebrow on `16:9`).

---

## 8. Accessibility & compliance (REQ-5.1/5.2, REQ-4.2)

- All copy colour comes from the auditor (`--text`) or from `--accent-ink` computed ≥4.5:1 on `--accent`; templates never hardcode a low-contrast pair.
- Every copy slot is inside its ratio's safe box (§3.2); each manifest box is the slot's **reserved region** and the authoring invariant is that the painted box is *contained within it* (§4.2), not that the two are equal.
- Cards/badges carry a border or scrim so they remain legible when the audit forces `#111827` text.
- Text never truncates: `overflow-wrap: anywhere`, relaxation floor 1.15vmin, blocks grow into reserved space.
- Templates are static images (Chromium screenshot) so runtime a11y (focus, ARIA) does not apply to the poster itself; the **studio UI** around them inherits the repo `DESIGN.md` + `ui-ux-pro-max` rules (focus rings, 44px targets, reduced motion).

---

## 9. Decisions, assumptions & open questions

1. **Slot coordinates = normalised fractions (0–1)** — assumed, since the frozen shape has a flat `slots[]` with no per-ratio nesting and the brief says a ratio class on the root is fine. The boxes are the **reserved region at 1:1** (§4.2, R-2 ruling); painted geometry must be contained within them. *If `ARCHITECTURE-render-v2.md` fixes absolute px, this one convention changes; archetypes and enum stand.*
2. **`--bg-3` / `--accent-ink` derived by the template** when the renderer supplies only `bg_gradient` and `accent_color` — keeps the manifest shape untouched. *Renderer may later supply them explicitly.*
3. **Font weight axis** assumed variable (matches `load_font`'s `set_variation_by_axes`). If static slices ship, use the weight map in §2.1.
4. **Font URL** in `style.css` is relative (`../../backend/static/fonts/...`) so `file://` and a served base both work; a served `@font-face` route would remove the relative-path coupling.
5. **`ratios` currently ignored by the pipeline** (`poster-input-spec.md` §3, `canvas_builder.py:48` hardcodes all four) — templates support all four regardless; no dependency.
6. **Archetype is not yet a collected input** (`poster-input-spec.md` #15 GAP). This library is the thing a future selector would choose between; the Art Director picks a slug.
7. **Cutout grade/blend values** are design defaults (soft-light 8–16%, rim 1–2px) — Inspector should confirm they do not drop the Compliance Critic's contrast score on real products, same caveat as ARCH §8.1's logo blur/scrim constants.
8. **Product shadow is now CSS, not Pillow.** The old `renderer.py` `_draw_logo` contrast treatment (blur+scrim+recolour) is retained for the **logo** slot only; the product must use the grounded stack in §5, not the logo treatment.
9. **Intra-template variation shares Archimedes' ARCH §8.4 contract.** The knob *names* are his (adopted verbatim, §10); the per-archetype *fallbacks* and the consuming CSS are Pixel's. Keyword knobs (`--density`, `--cta-style`) are read in CSS with **anonymous style queries** — each template sets `body { container-type: style; }` and branches with `@container style(--density: compact) { … }`. A `density-*` / `cta-*` **body-class mirror** is emitted too, as a fallback for a renderer that writes the keyword as a class (`ground-*` was always class-based). The mirror is **proposed to Archimedes** for the §8.4 table, alongside my concrete knob names (`--spotlight/vignette/panel/stripe/grid/shadow/grade-strength`, `media-*`, `shape-*`).

---

## 10. Intra-template variation — the knobs the factors drive

Two briefs that resolve to the same archetype must **not** render identically. The archetype is the *skeleton*; the Art Director derives a **design plan** (`{template_slug, tokens, layout_knobs}`, ARCH §8) and the renderer injects it onto `<body>` as **custom properties + classes**. Nothing here touches the frozen manifest shape — every knob is renderer-injected, every knob has an archetype fallback, and **a template that ignores a knob still renders the static design**.

**Ownership / reconciliation.** Archimedes owns the factor→decision mapping and the injected-var contract (ARCH §8.2, §8.4). This section is the *concrete side* of that contract: the exact per-archetype knob set, its fallback values, and the CSS that consumes it. **Names are adopted verbatim from ARCH §8.4**; the Pixel-owned additions are additive and use the same injection channel.

### 10.1 The injected surface

**Canonical (ARCH §8.4 — adopted verbatim):**

| Surface | Values | Consumed as |
|---|---|---|
| `class="ground-*"` | `ground-mesh` `ground-vignette` `ground-panel` `ground-marquee` `ground-flat` `ground-grain` | overrides `.poster` background recipe |
| `--density` (+ `class="density-*"`) | `compact` `regular` `airy` | read via `@container style()`; decorative-furniture visibility + subtext leading (class mirror as fallback) |
| `--product-scale` | 0.6–1.2 | `transform:scale()` on the product figure (origin bottom-centre) |
| `--badge-display` | `block` `none` | badge `display` (drops the slot from readback when `none`) |
| `--cta-style` (+ `class="cta-*"`) | `pill` `block` `text` | read via `@container style()`; CTA fill / radius / padding (class mirror as fallback) |
| `--cta-weight` | number | CTA `font-weight` |
| `--type-scale` | 0.85–1.15 | multiplies headline + subtext `vmin` sizes |
| `--accent-strength` | 0–1 | opacity of the `.poster::before` soft-light accent wash (plus per-archetype decor, e.g. bold's `.decor-rule`) |

**Pixel-owned concrete knobs (extend the above; same channel):**

| Surface | Values | Consumed as |
|---|---|---|
| `--spotlight-strength` | 0–1 | opacity of the archetype's light layer (`.bg-beam` / `.hero-beam` / `.bg-wash` / `.bg-soft`) |
| `--vignette-strength` | 0–1 | opacity of `.bg-vignette` (bold-editorial, minimal-premium, product-hero, split-diagonal) |
| `--panel-strength` | 0–1 | opacity of split-diagonal's `.panel` wedge |
| `--stripe-strength` | 0–1 | opacity of sale-urgency's `.stripe-field` |
| `--grid-strength` | 0–1 | opacity of neo-brutalist's `.grid-field` |
| `--shadow-strength` | 0–1.4 | product `.product-ground` / `.product-pool` opacity |
| `--grade-strength` | 0–1 | product `.product-grade` opacity (`calc(<base> * var)` — base is per-archetype) |
| `class="media-*"` | `media-single` \| `media-duo` \| `media-multi` | shows 0 / 1 / 2 product tiles (`.product-companion`, decorative non-slot) |
| `class="shape-*"` | `shape-square` \| `shape-tall` \| `shape-wide` | product-cutout framing (padding) |
| `data-goal` / `data-tone` | keys | optional per-archetype hooks (ARCH §8.4) |

**How keyword knobs are read.** Each template declares `body { container-type: style; }` and branches with anonymous style queries: `@container style(--density: compact) { … }`, `@container style(--cta-style: pill) { … }`. This needs no class, but a `density-*` / `cta-*` **body-class mirror** is emitted as well so a renderer that prefers classes works identically (`ground-*` was always class-based). `--badge-display` needs no mirror — it is consumed directly as `display`. **Mirror proposed to Archimedes for the §8.4 table.**

### 10.2 Defaults preserve the static design

No knob is injected on a bare render and every consumer uses a fallback (`var(--x, 1)`); each fallback equals the value already hard-coded in that archetype, so the layer only ever *adds* variation. Concretely: `.slot-product{transform:scale(var(--product-scale,1))}`, `.product-grade{opacity:calc(<base> * var(--grade-strength,1))}`, `.slot-badge{display:var(--badge-display,inline-block)}`, `body.ground-* .poster{...}` (no class ⇒ authored background), etc. Keyword knobs add `body{container-type:style}`; with no injected value the style queries simply never match, so the base rules stand. The `media-*`/`shape-*` directives are opt-in too — `.product-companion{display:none}` until `media-duo`/`media-multi` is set.

### 10.3 Factor → knob intent (design side of ARCH §8.2)

| Factor | Knobs it moves most |
|---|---|
| 1 Campaign goal | `ground-*`, `--accent-strength`, `--badge-display`, `--cta-style`, `--density` |
| 2 Audience segment | `--density`, `--cta-style`/`--cta-weight`, `--product-scale`, `--type-scale` |
| 3 Tone & mood | `--spotlight-strength`, `--vignette-strength`, `ground-*`, `--grade-strength` |
| 4 Platform & ratio | `--type-scale`, `--product-scale` (plus the existing `ratio-*` reflow) |
| 5 Image count & shape | `media-*`, `shape-*`, `--product-scale`, `--shadow-strength` |
| 6 Brand kit | none — palette / fonts / disclaimer are hard constraints (ARCH §8.2.6) |

### 10.4 Per-archetype knob sets

Reading: **knob — static default → allowed variation — strongest driver.** "Resists" marks a value the archetype deliberately does not offer. Every archetype's `--cta-weight` fallback equals its static CTA weight: bold-editorial **700**, minimal-premium **500**, product-hero **700**, split-diagonal **700**, sale-urgency **800**, neo-brutalist **700**. Only the knobs a template actually consumes are listed below (a knob absent from a table is not wired in that archetype).

**bold-editorial** (editorial)
| Knob | Default → variation | Driver |
|---|---|---|
| `ground-*` | `ground-mesh` → `-vignette` `-flat` `-beam?` | tone, goal |
| `--spotlight-strength` | 1 → 0.4–1.3 | tone (loud↑) |
| `--vignette-strength` | 1 → 0.4–1.3 | audience (luxury↑) |
| `--product-scale` | 1 → 0.9–1.15 | media, shape |
| `--shadow-strength` | 1 → 0.6–1.4 | media, tone |
| `--grade-strength` | 0.5 → 0.2–0.7 | tone |
| `--density` | airy (.45) → compact/airy | audience, goal |
| `--badge-display` / `--cta-style` | outline / `text` → `block`, `block` | goal (sale) |
| `media-*`, `shape-*` | single / square → duo/multi, tall/wide | count, shape |
| resists | `ground-flat` is allowed only for awareness | — |

**minimal-premium** (premium)
| Knob | Default → variation | Driver |
|---|---|---|
| `ground-*` | `ground-vignette` → `-flat` `-mesh` | tone |
| `--spotlight-strength` | 1 → 0.5–1.1 | tone |
| `--product-scale` | 1 → 0.9–1.05 | shape |
| `--shadow-strength` | 1 → 0.5–1.1 | tone (soft) |
| `--grade-strength` | 0.35 → 0.2–0.5 | tone |
| `--density` | airy (.3) → regular/airy | audience |
| `--badge-display` / `--cta-style` | outline / `text` → `block` | goal (sale) |
| resists | `ground-panel`, `ground-marquee`, `cta-block` | — |

**product-hero** (product)
| Knob | Default → variation | Driver |
|---|---|---|
| `ground-*` | `ground-mesh` → `-vignette` `-flat` | goal, tone |
| `--spotlight-strength` | 1 → 0.6–1.3 | tone |
| `--product-scale` | 1 → 0.9–1.2 | media, shape |
| `--shadow-strength` | 1 → 0.7–1.4 | media |
| `--grade-strength` | 0.55 → 0.3–0.7 | tone |
| `--density` | regular (.5) → compact/airy | audience |
| `--badge-display` / `--cta-style` | `block` pill → `block` / `pill`/`block` | goal |
| `media-*`, `shape-*` | single / square → duo/multi, tall/wide | count, shape |

**split-diagonal** (dynamic)
| Knob | Default → variation | Driver |
|---|---|---|
| `ground-*` | `ground-panel` (wedge) → `-flat` | tone |
| `--accent-strength` | 0.9 → 0.6–1 | goal, tone |
| `--spotlight-strength` | 1 → 0.6–1.2 | tone |
| `--product-scale` | 1 → 0.85–1.1 | shape |
| `--density` | regular (.5) → compact | audience (gen-z) |
| `--badge-display` / `--cta-style` | `block` block → `block`/`pill` | goal |
| `media-*`, `shape-*` | single / tall → duo, wide | count, shape |

**sale-urgency** (sale)
| Knob | Default → variation | Driver |
|---|---|---|
| `ground-*` | `ground-marquee` → `-panel` | goal |
| `--accent-strength` | 0.9 → 0.7–1 | goal, tone |
| `--product-scale` | 1 (goal sale ⇒ .85) → 0.8–1 | goal, media |
| `--density` | compact (.8) → compact/regular | audience |
| `--badge-display` / `--cta-style` | `block` block → `none`/`block` | goal |
| `media-*`, `shape-*` | single / tall → duo, wide | count, shape |

**neo-brutalist** (brutalist)
| Knob | Default → variation | Driver |
|---|---|---|
| `ground-*` | `ground-flat` → `-grain` | tone (technical) |
| `--grid-strength` | 0.5 → 0–0.6 (grid-field ink) | tone |
| `--product-scale` | 1 → 0.9–1.1 | shape |
| `--grade-strength` | 0.35 → 0.2–0.5 | brand |
| `--density` | compact (.7) → compact/regular | audience |
| `--cta-style` | block → block/pill | goal |
| decor | `decor-*` full → minimal/none (bars, ticks, grid) | tone |

### 10.5 Determinism & compliance guardrails

- **Seed** (ARCH §8.3): continuous knobs only, bounded (`--product-scale` inside 0.6–1.2) so the DOM readback tolerance still holds.
- **Contrast law intact** — no knob touches `--text`, `--accent`, or the disclaimer; brand kit and the compliance actuator keep priority on those.
- `--badge-display:none` drops the badge from `canvas_layouts` on readback (ARCH §8.5); `media-*`/`shape-*`/`decor-*` affect **decorative non-slot layers only**.
- Safe zones (§3) are unchanged: knobs never reposition slots; `--product-scale` scales about the slot's bottom-centre.
- **No new manifest key.** If a future knob truly needs one, **flag to Chief — do not add it** (ARCH §8.1).

---

## 11. File inventory (this deliverable)

```
docs/DESIGN-poster-templates-v1.md        ← this document
templates/bold-editorial/{template.html, style.css, manifest.json}
templates/minimal-premium/{template.html, style.css, manifest.json}
templates/product-hero/{template.html, style.css, manifest.json}
templates/split-diagonal/{template.html, style.css, manifest.json}
templates/sale-urgency/{template.html, style.css, manifest.json}
templates/neo-brutalist/{template.html, style.css, manifest.json}
```

Nothing committed to git.

*End of DESIGN-poster-templates-v1.md.*
