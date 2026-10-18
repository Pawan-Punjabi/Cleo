# CLEO — Render Architecture v2: HTML/CSS Template Renderer & Template Library

**Document ID:** `CLEO-DOC-ARCH-RENDER-V2`
**Author:** Archimedes (System Architect)
**Date:** 2026-10-18
**Status:** Blueprint for build — **docs only**. No `backend/` code, no server, nothing committed.
**Drivers (Pawan, 2026-10-18):** (1) replace the Pillow programmatic renderer with an HTML/CSS template rendered by headless Chromium; (2) add a real template library and let the Art Director select an archetype instead of a fixed skeleton; (3) the design must be shaped by **many factors** (goal, audience, tone, ratio, product, brand kit) so similar briefs do not come out identical — a design-decision layer, not a single static template reused every run (§8).
**Consumers:** BackNode (render engine + seam + tests), Pixel (template library — owner of `docs/DESIGN-poster-templates-v1.md`), Frontline (studio preview — no API change), Inspector (parity + conformance), Deployer (Chromium in image/CI — requirement only, Dockerfile deferred).
**Inputs read (verified against the tree):** `app/agents/{canvas_builder,art_director,compliance_critic,state}.py`, `app/canva_engine/{renderer,layout_adapter}.py`, `app/cv_tools/{typography_engine,collision_math}.py`, `app/api/routes.py`, `app/main.py`, `backend/tests/test_contract_conformance.py`, `backend/requirements.txt`, `templates/bold-editorial/*`, `docs/{ARCHITECTURE-v1,PRD-v1,api-contract-v1,spec-agent-runtime-v1,DESIGN-poster-templates-v1}.md`.

> **Reconciliation note.** Pixel's `docs/DESIGN-poster-templates-v1.md` (2026-10-18) and the first authored template (`templates/bold-editorial/`) already exist and were written to the **same frozen `manifest.json` shape**. That document's DOM/CSS-token contract is taken as binding here; this blueprint was reconciled to it (§0.1) rather than inventing a competing one. Where the two documents state a rule, they must not diverge.

---

## 0. Decision record (the calls I had to make myself)

| # | Decision | Rationale |
|---|---|---|
| **R1** | **Playwright (Python, sync API) over pyppeteer.** | Maintained, ships its own pinned Chromium, first-class deterministic screenshot options (`animations="disabled"`, `caret="hide"`, fixed `device_scale_factor`); the sync API is legal because the graph node runs off-loop under `asyncio.to_thread` (§6.2). pyppeteer is unmaintained, async-only, and lags Chromium. |
| **R2** | **Geometry authority = the template's CSS; `canvas_layouts` is reconciled from a DOM readback.** Each `manifest.json` box is the slot's **reserved region authored at 1:1** (the budget the archetype sets aside), **not** a painted mirror (DESIGN §4.2, R-2 ruling). | Honors the frozen manifest shape (no per-ratio nesting), lets the CSS own per-ratio reflow (`DESIGN` §3.1), and keeps the compliance audit truthful to the painted pixels. The authoring invariant is **containment**, not equality (§3.4, §5.1). |
| **R3** | **Fonts: the engine makes Pixel's relative `@font-face` (`style.css` → `../../backend/static/fonts/...`) work by loading the template under a `file://` `<base href>` with `--allow-file-access-from-files`; base64 embedding is the offline fallback.** | DESIGN §9.4 already anticipates this; no coupling to the app origin. |
| **R4** | **One Chromium browser per process (lazy singleton, locked); a fresh context+page per render; hard per-render timeout; on any Chromium failure fall back to the Pillow engine for that run.** | One 240 MB process, not one per poster; a broken browser must never fail generation. |
| **R5** | **Feature flag `CLEO_RENDER_ENGINE=pil\|html` (default `pil` until parity), plus an internal `state["render_engine"]` test override.** No new request field. | Contract-safe rollout; tests pin the engine without touching `AdGenerationRequest`. |
| **R6** | **`template_slug` (+ `archetype`) added inside `variant_a_spec` / `variant_b_spec`.** | Additive; the conformance test checks variant-spec **presence** of documented keys (subset), not an exact set, so the gate stays green. The `{variant_a_spec, variant_b_spec}` state shape is preserved. |
| **R7** | **Template library lives at repo-root `templates/<slug>/`** (as Pixel authored it), overridable via `CLEO_TEMPLATE_DIR`. | Matches Pixel's in-flight files and their §10 inventory; they are a server asset, never served under `/static`. |
| **R8** | **Adopt Pixel's DOM + CSS-token contract verbatim** (ratio class on `<body>`, `data-slot`, injected custom properties `--bg-1/2/3`, `--text`, `--accent`, `--accent-ink`, `--product-image`, `--logo-image`, `--disclaimer-text`). | Two teams building in parallel must share one contract; Pixel's is authored and frozen. |

### 0.1 Reconciliation with `docs/DESIGN-poster-templates-v1.md`

| Topic | Resolved |
|---|---|
| Template path | Repo-root `templates/<slug>/` (both docs). |
| Manifest shape + `slot.type` enum | Frozen and identical (DESIGN §4; §3.2 here). |
| `category` enum | Pixel's six: `editorial \| premium \| product \| dynamic \| sale \| brutalist` (DESIGN §4). The REQ-4.3 four UI archetypes map onto these (§8.2). |
| Slot coordinates | Normalised fractions 0–1 (DESIGN §4); the manifest box is the slot's **reserved region at 1:1** — the painted CSS must sit **inside** it (containment, DESIGN §4.2). |
| Ratio class / vars host | `<body class="ratio-…">`; vars injected on `<body>` (DESIGN §1.3, template comment). |
| Product shadow | Pixel's CSS composite stack (DESIGN §5) — the engine supplies only the cutout; the old Pillow silhouette blur is banned. |
| Geometry reconciliation | DOM readback (this doc §5.1) — the painted geometry is read back for `canvas_layouts`; the authoring invariant is **containment of painted inside reserved at 1:1** (supersedes the old "must match" equality wording; DESIGN §4.2). |
| Actuator | Engine injects a high-specificity override stylesheet keyed on `data-slot`, so templates need **no** change to honor `layout_overrides` (§5.4). |
| Factor variation | §8 is a **design-decision layer**: six factors (goal, audience, tone, ratio, product, brand) → `{template_slug, tokens, layout_knobs}`. Variation is injected via the R8 contract (body classes + custom properties), so the manifest shape is untouched. Pixel owns the per-archetype knob **defaults** (the `var(...)` fallbacks); Archimedes owns the factor→output mapping and the injected-var contract. |

---

## 1. Problem & goals

Today `canvas_builder.py:57` calls `layout_adapter.adapt_layout_for_aspect_ratio()` (one hardcoded skeleton per ratio, `layout_adapter.py:84–384`) and hands the result to `renderer.render_poster_image()` — Pillow primitives (a two-stop vertical gradient, a pasted cutout with a blurred-silhouette shadow, `rounded_rectangle` badge/CTA, `draw_block` text). Same geometry every run; only text and gradient change. That is the "wireframe, not designer" output Pawan flagged.

**Goals**
1. Swap the drawing layer for **HTML/CSS rendered by headless Chromium**, without touching the state shape or the REST contract.
2. Add a **template library** (`template.html` + `style.css` + `manifest.json`) and let the **Art Director** pick a template per variant.
3. Preserve every guarantee: 4 ratios → one PNG each into `static/renders/{run_id}/iter{N}/{stem}.png`; `canvas_layouts` / `rendered_images` / `rendered_image_urls` unchanged; per-ratio layout; platform safe zones; brand-kit stamping + logo ladder; the compliance actuator loop; the conformance gate.

**Non-goals (v2):** no new HTTP route, no `GenerateResponse` key change, no graph-topology change, no change to `compliance_critic` scoring, no client-side rendering.

---

## 2. Render contract (replaces `render_poster_image`)

### 2.1 The seam

A new package `app/render/` defines one interface and two implementations. `render_poster_image` is **not deleted** — it becomes the body of the Pillow engine.

```mermaid
classDiagram
    class RenderEngine {
        <<Protocol>>
        +render(layout: dict, template: TemplateSpec, product_images: list, logo_path: str|None, font_dir: str) -> Image.Image
    }
    class PilRenderEngine {
        +render(...)  // wraps the existing render_poster_image()
    }
    class ChromiumRenderEngine {
        +render(...)  // template.html + style.css -> headless Chromium screenshot -> PIL Image
    }
    class TemplateResolver {
        +resolve(slug: str, ratio: str) -> TemplateSpec
    }
    RenderEngine <|.. PilRenderEngine
    RenderEngine <|.. ChromiumRenderEngine
    ChromiumRenderEngine --> TemplateResolver
```

- `TemplateSpec` = the parsed `manifest.json` + its directory (for `template.html` / `style.css` / relative font paths).
- `PilRenderEngine.render(layout, ...)` ignores `template` and calls the current `renderer.render_poster_image(layout, product_img_input=…, product_images=…, logo_path=…)` unchanged — the parity baseline.
- `ChromiumRenderEngine.render(...)` composes one HTML document from `TemplateSpec` + the variant/brand state and screenshots it (§6).
- Both return a `PIL.Image.Image` so **`poster_to_base64()` and `.save(..., "PNG")` are untouched** (`canvas_builder.py:66,69`).
- `get_render_engine()` factory: env `CLEO_RENDER_ENGINE` (`pil`|`html`, default `pil`); `state.get("render_engine")` overrides for tests.

### 2.2 `canvas_builder.py` deltas (minimal, behavior-preserving)

```mermaid
flowchart TD
    A["run_canvas_builder_agent(state)"] --> B["active variant -> variant_spec"]
    B --> C["template_slug = variant_spec.get('template_slug') or default_for(ratio)"]
    C --> D["template = TemplateResolver().resolve(slug, ratio)"]
    D --> E["elements = adapt_layout_for_aspect_ratio(...) OR template_binder.build_elements(...)"]
    E --> F["engine = get_render_engine(state)"]
    F --> G["img = engine.render(elements, template, clean_image_paths, logo_path)"]
    G --> H["canvas_layouts[ratio] = layout (readback-merged on HTML path)"]
    H --> I["rendered_images[ratio] = poster_to_base64(img)"]
    I --> J["img.save(static/renders/{run_id}/iter{N}/{stem}.png)"]
```

Only the engine selection + template resolution + the (HTML-path) readback merge are new; the loop body, the iteration-scoped path (`D10`), `poster_to_base64`, and the three state assignments (`canvas_builder.py:72–74`) are unchanged.

### 2.3 Contract guarantee (unchanged by construction)

| Surface | Guarantee |
|---|---|
| `rendered_image_urls` | `{ratio: "/static/renders/{run_id}/iter{N}/{stem}.png"}` — same shape, same `RENDER_URL_RE`, files on disk (conformance `test_generate_ad_full_response_matches_contract:337–341`). |
| `rendered_images` | base64 `data:image/png;base64,…` per ratio (unchanged). |
| `canvas_layouts` | one entry per ratio; every element has `id,type,x,y,w,h`; `type ∈ {headline,subtext,product,badge,cta,disclaimer,logo}` — the exact vocabulary the conformance test already asserts (`:369–378`). |
| `GenerateResponse` top-level keys | `GENERATE_KEYS` exactly; no additions. |

**The conformance suite must remain byte-identical.** If a change to `test_contract_conformance.py` ever becomes necessary, that is a signal the design drifted.

---

## 3. Template format (frozen — do not change without telling Chief)

### 3.1 Directory layout

```
templates/
  bold-editorial/
    template.html
    style.css
    manifest.json
  minimal-premium/
  product-hero/
  split-diagonal/
  sale-urgency/
  neo-brutalist/
  <additional slugs>/
```

Slug = folder name. `manifest.json.name` is the human label.

### 3.2 `manifest.json` — exact shape (Chief-fixed, DESIGN §4)

```json
{
  "name": "Bold Editorial",
  "category": "editorial",
  "ratios": ["1:1", "9:16", "16:9", "A4"],
  "slots": [
    {"id": "headline",   "type": "headline",   "x": 0.06, "y": 0.58, "w": 0.60, "h": 0.28, "align": "left"},
    {"id": "subtext",    "type": "subtext",    "x": 0.06, "y": 0.74, "w": 0.54, "h": 0.10, "align": "left"},
    {"id": "badge",      "type": "badge",      "x": 0.62, "y": 0.055,"w": 0.32, "h": 0.07, "align": "right"},
    {"id": "cta",        "type": "cta",        "x": 0.06, "y": 0.855,"w": 0.38, "h": 0.06, "align": "left"},
    {"id": "product",    "type": "product",    "x": 0.50, "y": 0.08, "w": 0.46, "h": 0.58, "align": "center"},
    {"id": "disclaimer", "type": "disclaimer", "x": 0.06, "y": 0.94, "w": 0.88, "h": 0.03, "align": "left"},
    {"id": "logo",       "type": "logo",       "x": 0.06, "y": 0.05, "w": 0.20, "h": 0.06, "align": "left"}
  ],
  "fonts": ["playfair_display", "plus_jakarta_sans"],
  "notes": "One line on what makes this archetype distinct and any ratio caveat."
}
```

| Field | Type | Rules |
|---|---|---|
| `name` | string | Human label. |
| `category` | enum | `editorial \| premium \| product \| dynamic \| sale \| brutalist` (DESIGN §4). |
| `ratios` | string[] | Subset of `["1:1","9:16","16:9","A4"]`; a ratio not listed falls back to the per-ratio default template (§3.5). |
| `slots[].id` | string | Unique within the template; DOM hook is `data-slot="<id>"`. |
| `slots[].type` | enum | `headline \| subtext \| product \| badge \| cta \| disclaimer \| logo`. |
| `slots[].x/y/w/h` | float `0..1` | Normalised fractions, top-left origin (`x+w ≤ 1`, `y+h ≤ 1`); the slot's **reserved region at 1:1** (budget), not a painted mirror — the painted CSS is contained inside it (DESIGN §4.2). |
| `slots[].align` | enum | `left \| center \| right`. |
| `fonts` | string[] | Family keys from `typography_engine.FAMILIES`. |
| `notes` | string | Free text (ratio caveats, e.g. "drops the eyebrow on 16:9"). |

**The slot type set is exactly the seven element types** the conformance test already pins (`:370–372`), so `canvas_layouts` needs no new element kinds.

### 3.3 Runtime DOM & variable contract (Pixel's, DESIGN §1.3/§3, binding)

- Root ratio class on **`<body>`**: `ratio-1-1` | `ratio-9-16` | `ratio-16-9` | `ratio-a4` (engine sets it).
- Slots are marked `data-slot="<id>"` (also conventionally classed `slot-<id>`); the engine fills their text/`src`.
- Non-slot **decorative** layers (background art, eyebrow/rule furniture, scrims) are allowed and never appear in `canvas_layouts` or compliance audits.
- The engine injects a `<style>` block setting the custom properties on `body` (and `:root` aliases). Canonical set (DESIGN §1.3), all sourced from state:

| Var | Source |
|---|---|
| `--bg-1`, `--bg-2` | `variant_spec.bg_gradient[0..1]` |
| `--bg-3` | derived by the template from `--bg-1/2` (renderer may later supply) |
| `--text` | `variant_spec.text_color` (auditor-supplied; also carries `enforce_text_color_hex`) |
| `--accent`, `--accent-ink` | `variant_spec.accent_color`; `--accent-ink` = `suggested_foreground(--accent)` (≥4.5:1) |
| `--product-image`, `--logo-image` | product cutout `url(data:…)`; brand-kit logo `url(data:…)` (optional) |
| `--disclaimer-text` | brand-kit `default_disclaimer` else the per-ratio default |
| `--canvas-w`, `--canvas-h` | ratio pixel dims (`get_aspect_ratio_dimensions`) — convenience for CSS |

The engine additionally fills each `[data-slot]` node's content (headline text, `<img src>`, etc.). Viewport = exact ratio pixel dims so the DESIGN vmin type scale resolves correctly (§6.3).

### 3.4 Geometry authority & `canvas_layouts` truth (R2)

`canvas_layouts` is what `compliance_critic` audits (`check_platform_safe_zones`, `calculate_text_density`, `audit_text_on_gradient` — geometry/colour based, not pixel based). Because the **CSS** owns per-ratio placement, a ready dict could diverge from the painted poster and make the compliance verdict a lie. Two facts remove the risk:

1. Each manifest box is the slot's **reserved region at 1:1** (DESIGN §4.2); the authoring invariant is **containment** — every painted `[data-slot]` edge sits inside the reserved box within `tol ≈ 0.004` — and the template-authoring test (§9.1) guards it (at 1:1 only).
2. The engine performs a **DOM readback** after load and merges each `[data-slot]`'s `getBoundingClientRect()` into the element dicts written to `canvas_layouts` (§5.1). This makes the audit describe the actual pixels regardless of CSS.

### 3.5 Resolution & defaults

`TemplateResolver.resolve(slug, ratio)`:
1. `slug` given and its manifest lists `ratio` → that template.
2. `slug` exists but omits `ratio` → the **ratio default template** (never stretch; REQ-4.1 AC2).
3. Else → ratio default (`bold-editorial` for v2).
Deterministic; a missing template is a `log.line` warn, never a run failure.

---

## 4. `variant_spec` → slot binding & product compositing

### 4.1 Content binding (DESIGN §4.1)

`template_binder.build_elements(template, variant_spec, brand_kit, product_bbox)` emits one layout element dict per manifest slot (same dict shape `layout_adapter` produces today), then reuses the **existing** post-processing (`_apply_layout_overrides`, `_stamp_brand_kit`, `_place_logo`) so the actuator and brand logic stay single-sourced.

| Slot id | `type` | Binds to | Existing analog |
|---|---|---|---|
| `headline` | headline | `variant_spec.headline` | `draw_block(weight=800)` |
| `subtext` | subtext | `variant_spec.subtext` | `draw_block(weight=500)` |
| `badge` | badge | `variant_spec.discount_tag` | `rounded_rectangle` pill |
| `cta` | cta | `variant_spec.cta_text` | `rounded_rectangle` CTA |
| `disclaimer` | disclaimer | brand-kit `default_disclaimer` else per-ratio default | `_stamp_brand_kit` + `draw_block(min_size=8)` |
| `product` | product | `state["clean_image_paths"]` (primary + companions) | pasted cutout + secondary cards |
| `logo` | logo | `brand_kit["logo_path"]` | `_place_logo` ladder + contrast rule |

Element `color`/`font_size` come from `variant_spec.text_color` / `accent_color` / slot defaults exactly as today, so the conformance `canvas_layouts` assertions are unaffected.

### 4.2 Colour tokens

Brand hex overrides already applied upstream by `apply_brand_palette` (ARCH §8.1); the renderer receives final hexes. `bg_gradient` → `--bg-1/--bg-2`; `text_color` → `--text`; `accent_color` → `--accent` (+ derived `--accent-ink`). Templates must render legibly for whatever `--text` the auditor supplies — never assume white (DESIGN §1.3 contrast law).

### 4.3 Product & logo compositing in CSS (no PIL paste — DESIGN §5)

- Product: the engine supplies the RGBA cutout (`<img data-slot="product">` `src` **and** `--product-image` `url(...)`, so templates that use either work). The **grounded contact + pool shadow, colour grade and rim light are CSS** (DESIGN §5). The Pillow silhouette-blur shadow (`renderer.py:172–189`) is **banned**.
- Multiple images: primary is hero; secondaries become small bordered cards (DESIGN §5) — the engine passes all `clean_image_paths`.
- Logo: `_place_logo` computes the box (safe-zone + 20 px padding + collision ladder, `layout_adapter.py:426–505`); the engine writes it and the template renders it. The REQ-9.2 **contrast decision** stays in Python (single source with `wcag_contrast`); the **application** is CSS (scrim/`filter`) — DESIGN §9.8 keeps `_draw_logo`'s treatment for the logo slot only.
- Fonts: brand-kit `font_family_preference` overrides headline/subtext/disclaimer families only; chips/CTA keep the archetype face (ARCH §8.1, DESIGN §4.1).

---

## 5. Preserved subsystems in the HTML path

### 5.1 Per-ratio layout, readback & `canvas_layouts` truth

| Ratio | px (`get_aspect_ratio_dimensions`) | Composition source |
|---|---|---|
| `1:1` | 1080 × 1080 | `style.css` + `.ratio-1-1` |
| `9:16` | 1080 × 1920 | `.ratio-9-16` |
| `16:9` | 1920 × 1080 | `.ratio-16-9` |
| `A4` | 1240 × 1754 | `.ratio-a4` |

**DOM readback (R2):** after load and before screenshot, the engine runs `page.evaluate` to read `getBoundingClientRect()` for every `[data-slot]` and merges the measured `x/y/w/h` into the element dicts written to `canvas_layouts`. Tolerance ±1 px accepted; a painted box escaping its reserved box beyond ~2 px emits a `log.line` warn (template authoring bug) — the invariant is **containment**, not equality, so shrink-to-fit/auto-height deltas *inside* the box are expected and silent. PIL fallback keeps the `layout_adapter` geometry. Readback runs on the **composed, fonts-ready** DOM so the boxes are final.

### 5.2 Platform safe zones (REQ-5.2)

Unchanged: `compliance_critic` audits `canvas_layouts["9:16"]` text/badge/CTA/logo elements with `check_platform_safe_zones` (asymmetric 15/20/18/8% rails, `collision_math.py:42–156`). With readback geometry, a template that pushes a slot into the action rail is caught exactly as today. (Per DESIGN §3.2, product/background may bleed into these bands; copy may not.)

### 5.3 Brand-kit stamping (REQ-9.1/9.2)

Unchanged order, reused verbatim on the template-derived elements: `build → _apply_layout_overrides → _stamp_brand_kit → _place_logo` (`layout_adapter.py:386–404`). Disclaimer text, header/subtext/disclaimer family stamping, chips staying Plus-Jakarta, and the logo ladder behave identically. A brand-stamped family is always `@font-face`-embedded even if `manifest.fonts` omits it.

### 5.4 Compliance actuator (`layout_overrides`, REQ-5.3)

`compliance_critic.py` is **not touched**. The engine honors the four overrides by injecting a **high-specificity override stylesheet keyed on `data-slot`** (so templates need no changes), then the readback reflects the result into `canvas_layouts`:

| Override | CSS effect injected by the engine | Element mutation (unchanged) |
|---|---|---|
| `headline_font_scale` | `[data-slot="headline"]{ transform: scale(var(--hl-scale,1)) }` | `el["font_size"] *= scale` |
| `headline_y_offset_px` | `[data-slot="headline"]{ transform: … translateY(calc(var(--hl-dy,0) * 1px)) }` | `el["y"] += dy` |
| `clamp_right_rail` | `html .ratio-9-16 [data-slot="headline"],[…badge/cta/disclaimer]{ max-width: var(--rail-clamp) }` | `el["w"]` clamped |
| `enforce_text_color_hex` | sets `--text` to the enforced hex | `el["color"] = hex` |

Transforms compose with the template's own positioning, so the actuator never fights the layout. Because the loop mutates the element dicts (as today) and the engine reflects them, iteration 2/3 render different pixels and the critic re-audits real geometry; the ≤3-iteration convergence test is preserved.

---

## 6. Chromium dependency & runtime

### 6.1 Engine choice (R1)

**Playwright (Python).** `backend/requirements.txt` gains a pinned `playwright==<resolved-at-build>`; Chromium is provisioned by `playwright install --with-deps chromium`, not vendored in the wheel.

### 6.2 Sync API inside the off-loop node

The graph nodes are sync (`canvas_builder.py:18`) and — once D-3 lands — run inside `asyncio.to_thread` (runtime spec §4.3). Playwright's **sync** API then runs in a worker thread with no running loop, which is legal and simpler than an async client. If a run ever executes the node on the loop thread (pre-D-3), the engine guards by running its browser work in a private thread. **Contract:** module-level `sync_playwright()` singleton + browser, created lazily under a `threading.Lock`.

### 6.3 Determinism

- Viewport = **exact ratio pixel dims**; `device_scale_factor = 1` (so DESIGN's vmin type scale resolves as authored on all ratios).
- Launch flags: `--headless=new`, `--no-sandbox`, `--disable-dev-shm-usage`, `--disable-gpu`, `--hide-scrollbars`, `--force-color-profile=srgb`, `--font-render-hinting=none`, `--disable-lcd-text`, `--allow-file-access-from-files` (§6.4).
- Inject `*,*::before,*::after { animation:none !important; transition:none !important; caret-color:transparent !important; }`.
- Await `document.fonts.ready` and all `img.decode()` before the shot.
- `page.screenshot(type="png", animations="disabled", caret="hide", full_page=False, omit_background=False)`.
- Load via `page.set_content(html, wait_until="load")` with a `<base href="file:///<template_dir>/">`; external network blocked (`page.route("**", …abort)` except `file:`/`data:`) — offline, no-navigation, deterministic.
- `CLEO_RENDER_DEBUG=1` dumps the composed HTML to `static/renders/{run_id}/iter{N}/debug_{ratio}.html`.

### 6.4 Fonts (R3)

Pixel's `style.css` references families at relative `../../backend/static/fonts/*.ttf` (DESIGN §9.4). The engine makes that work by setting `<base href="file:///<abs templates/<slug>/>">` and launching with `--allow-file-access-from-files`; `FONT_DIR` (`typography_engine.py:19`) is the source of truth. `CLEO_RENDER_FONT_MODE=embed` switches to base64 `@font-face` injection (offline fallback / environments without file access); `static` serves from `/static/fonts`.

### 6.5 Failure handling (R4)

Per-render timeout (default 8 s, `CLEO_RENDER_TIMEOUT`). Any exception (launch, timeout, screenshot, decode) → `log.line{level:"warn"}` and **fall back to `PilRenderEngine` for that ratio**; continue. A Chromium outage degrades quality, never fails `generate-ad`.

### 6.6 Concurrency

One browser per process; a fresh `context`+`page` per render (isolation), closed in `finally`. v1 is single-user local (same posture as runtime R-8); no page pool.

---

## 7. Docker / CI requirements (state only — Dockerfile deferred to Deployer)

1. Runtime image needs Chromium **and** its shared libs (`libnss3`, `libatk1.0`, `libatk-bridge2.0`, `libcups2`, `libxkbcommon0`, `libpango`, `libgbm`, `libasound2`). Install via `playwright install --with-deps chromium` at build; pin `PLAYWRIGHT_BROWSERS_PATH`.
2. Image grows ~350–450 MB — called out so Deployer sizes the layer.
3. CI must cache the Playwright browser download (e.g. `~/.cache/ms-playwright`).
4. **Tests must not require Chromium.** Unit tests use `PilRenderEngine`/a `FakeRenderEngine`; the real-browser test is marked (`@pytest.mark.html_render`) and skipped unless `CLEO_HTML_RENDER=1`, so the default `python -m pytest` gate stays browser-free.
5. No new network egress at runtime (render is fully offline).

---

## 8. Design-decision layer — factors → concrete design output

**Supersedes the old "pick one of six slugs" logic.** The Art Director no longer only chooses a template; it derives a **design plan** — `{template_slug, tokens, layout_knobs}` — from six factors so that two similar briefs do **not** render identically. The template is the *skeleton*; the design plan decides how that skeleton is dressed. This replaces a static reuse with factor-shaped variation (Pawan, 2026-10-18).

```mermaid
flowchart LR
    F["6 factor vector\n(goal, audience, tone, ratio, product, brand)"] --> R{"Deterministic\nrule table"}
    F --> L{"Optional one-shot\nLLM (advisory)"}
    R --> DP["design_plan\n{template_slug, tokens, layout_knobs}"]
    L -->|validated vs registry + knob enums| DP
    REG["template registry (manifest.category, slug)"] --> R
    DP --> INJ["renderer injects CSS vars + body classes\n(R8 contract extension, §8.4)"]
    INJ --> RB["DOM readback → canvas_layouts (§5.1)"]
```

### 8.1 Where the plan lives (R6)

`variant_a_spec` and `variant_b_spec` each gain `template_slug`, `archetype`, and `design_knobs` (additive; a dict of the injected knob values in §8.4). `variant_a_spec` biases to feature/spec intent, `variant_b_spec` to urgency/promo; the 6-angle `variants` map gains the same optional fields. The `{variant_a_spec, variant_b_spec}` shape is otherwise untouched; canvas_builder reads `variant_spec.get("template_slug")` and passes `design_knobs` to the engine. The **frozen manifest shape is unchanged** — everything below is expressed through renderer-injected CSS custom properties and body classes (§8.4), never new manifest keys.

### 8.2 The six factors → concrete design output

Knob vocabulary used below (all renderer-injected, every value optional with an archetype default, §8.4): `--product-scale`, `--badge-display` (`block|none`), `--cta-weight` + `--cta-style` (`pill|block|text`), `--density` (`compact|regular|airy`), ground via body class `ground-<mesh|vignette|panel|marquee|flat|grain>`, `--type-scale`, `--accent-strength`, `--headline-scale`.

#### 8.2.1 Campaign goal (`sale | launch | awareness`)
Source: `offer_objective` / message (#9 today — a GAP; enum proposed in `poster-input-spec.md` §4.1). This is the **strongest** soft signal.

| goal | template selection | tokens + typography | layout knobs |
|---|---|---|---|
| **sale** | prefer `sale-urgency` (sale); else `split-diagonal` (dynamic) | saturated brand `--accent`, `--accent-strength: .9`; display weight 900; price/digits in the archetype mono face | `--badge-display: block` (starburst), `--cta-style: block`, `--cta-weight: 900`, `--density: compact`, `--product-scale: .85`, `ground-panel` + marquee, `--type-scale: 1.05` |
| **launch** | prefer `product-hero` (product); else `bold-editorial` (editorial) | spotlight ground (`--bg-3`), `--accent-strength: .5`; display 700 | `--badge-display: none` (a small "NEW" eyebrow instead), `--cta-style: pill`, `--cta-weight: 700`, `--density: regular`, `--product-scale: 1.15`, `ground-mesh`, `--type-scale: 1.0` |
| **awareness** | prefer `minimal-premium` (premium); else `bold-editorial` | muted, `--accent-strength: .2`; display 400–500; longer subtext | `--badge-display: none`, `--cta-style: text`, `--cta-weight: 500`, `--density: airy`, `--product-scale: .9`, `ground-vignette`, `--type-scale: .95` |

#### 8.2.2 Audience segment
Source: `target_audience` (inferred by Agent 1 today, #12 GAP).

| segment | selection bias | tokens + typography | layout knobs |
|---|---|---|---|
| luxury / premium | +`premium`, +`editorial` | `--accent-strength: .2`, generous whitespace; display lighter 400–500 | `--density: airy`, `--product-scale: .9`, `--cta-style: text\|pill`, `--cta-weight: 500` |
| value / deal | +`sale` | `--accent-strength: .9`, high contrast | `--density: compact`, `--cta-style: block`, `--cta-weight: 900`, `--badge-display: block` |
| gen-z / young / street | +`dynamic`, +`brutalist` | electric `--accent`, mono labels | `--density: compact`, `ground-panel`, `--product-scale: .9`, `--cta-style: block` |
| prosumer / tech | +`product` | neutral, accent used for data/rules | `--density: regular`, `--badge-display: none`, `--cta-style: pill` |
| mass / family / default | archetype default | default | default |

#### 8.2.3 Tone & mood
Source: `tone_of_voice` + `moodboard_keywords` (inferred, #14 GAP).

| tone / mood | selection bias | tokens + typography | layout knobs |
|---|---|---|---|
| bold / energetic / loud | +`dynamic`, +`sale` | `--accent-strength: .8`, tighter tracking | `ground-panel`, `--density: compact`, `--cta-style: block`, `--type-scale: 1.05` |
| calm / minimal / clean | +`premium` | `--accent-strength: .15`, wide eyebrow tracking | `ground-vignette`, `--density: airy`, `--cta-style: text`, `--product-scale: .9` |
| warm / organic / earthy | +`editorial` | warm `--accent`, grain ground | `ground-mesh ground-grain`, `--density: regular` |
| playful / fun | +`dynamic` | bright `--accent`, soft radius register | `ground-panel`, `--density: regular`, `--cta-style: block` |
| technical / precise | +`brutalist` | mono labels, electric `--accent` | `ground-flat`, `--density: compact`, `--cta-style: block` |

#### 8.2.4 Platform & ratio
Source: `ratios` (#20, currently ignored — a documented GAP). Applied as CSS reflow + a scale nudge; the ratio class (`ratio-*`) is the mechanism (DESIGN §3.1).

| ratio | selection | tokens + typography | layout knobs |
|---|---|---|---|
| `1:1` | ratio default template | baseline type scale | `--density: regular`, `--product-scale: 1.0` |
| `9:16` | ratio default | less vertical room → `--type-scale: .92` | `--density: compact`, `--product-scale: .85`, badge repositioned **off the 18% right rail**, CTA above the 20% bottom band |
| `16:9` | ratio default | `--type-scale: .95` | `--product-scale: .9` into a wider box, CTA in a right column |
| `A4` | ratio default | `--type-scale: 1.0` (vmin maps to print) | quiet 7% margin, `--product-scale: .9`, full-bleed art allowed behind |

#### 8.2.5 Product image count & shape
Source: `len(clean_image_paths)`; shape from `product_bbox` aspect (DESIGN §5).

| count / shape | selection | tokens | layout knobs |
|---|---|---|---|
| 0 (none) | any | — | render the archetype **placeholder frame** (DESIGN §5), never a grey rectangle |
| 1, tall | +`product` | — | `--product-scale: 1.1`, narrow-tall box anchored to a ground line |
| 1, wide | +`product` | — | `--product-scale: .9`, wide box, CTA below |
| 1, square | any | — | `--product-scale: 1.0`, centred |
| 2–3 | +`product`, +`editorial` | — | `--product-scale: .8`, hero + **secondary bordered cards** (decorative non-slot layers, never a row of equal thumbnails) |

#### 8.2.6 Brand kit (colours & fonts)
Source: `brand_id` → brand kit (REQ-9). **Hard constraint — never overridden by the soft factors above.**

| aspect | selection | tokens + typography | layout knobs |
|---|---|---|---|
| brand colours | does **not** select a template | palette override upstream (`apply_brand_palette`) → `--bg-1/2`, `--text`, `--accent`; `--accent-ink = suggested_foreground(--accent)` (≥4.5:1) | none |
| brand fonts | does **not** select a template | `font_family_preference` overrides the **headline + subtext + disclaimer** family only; chips/CTA keep the archetype face (ARCH §8.1, DESIGN §4.1); an archetype may refuse a kit font in its `notes` | none |
| disclaimers | — | `--disclaimer-text` from kit `default_disclaimer` else per-ratio default | `disclaimer` slot always rendered |

**REQ-4.3 reconciliation:** the four PRD UI archetypes map onto the six template categories — `Clean D2C Modern → {premium, product}`, `Luxury Editorial → editorial`, `High-Impact Retail → {sale, dynamic}`, `Neo-Brutalist → brutalist`. The library is finer-grained; the PRD's four remain representable.

### 8.3 Resolution, precedence & the deterministic seed

1. **Assemble the factor vector.** Goal/audience/tone are read from the variant spec when present, else from Agent 1's inferred `market_intelligence` (so the layer works **before** `poster-input-spec.md`'s new fields land). Ratio and product count/shape come from state.
2. **Hard constraints lock first:** brand kit (palette, fonts, disclaimer), the ratio class, and product presence are never overridden by soft signals.
3. **Template selection = category vote.** Each factor votes for ≥1 of the six categories per §8.2; the variant role breaks ties (`A` prefers feature/product/editorial, `B` prefers urgency/sale); remaining ties resolve by fixed category order. The winning category's registered slug becomes `template_slug`; unknown/invalid → the ratio default (§3.5). Mirrors `_offline_six_angles` (`art_director.py:27–83`).
4. **Knob resolution = layered overrides.** Start from the **archetype defaults** (Pixel's per-template values, expressed as CSS `var(...)` fallbacks). Apply, in ascending precedence: `ratio → product → tone → audience → goal`. Later layers win on conflict; goal is strongest because it is the most explicit intent. Hard constraints (§8.2.6) sit above all.
5. **Micro-variation seed (anti-sameness, still deterministic).** `seed = sha1("goal|audience|tone|ratio|count|shape|slug")[:8]`. It nudges only *continuous* knobs inside safe bounds — `--type-scale ±.02`, `--product-scale ±.03`, `--accent-strength ±.05`, and (when the archetype supports more than one) one ground variant. Same factor vector → identical output (determinism preserved, §6.3); different briefs that land on the same category still diverge. It never moves slot geometry beyond the readback tolerance.
6. **Optional LLM (advisory).** The existing one-shot Gemini call may emit `{template_slug, knobs:{density, ground, badge_display, cta_style, product_scale}}`. Every value is validated against the template registry and the knob enums in §8.4; unknown/invalid values are dropped, not errored. Offline is the fallback and the acceptance baseline. The layer **never raises**.

### 8.4 Injected var / class contract (the R8 extension)

The renderer writes the design plan onto `<body>` — classes plus inline custom properties — exactly as R8 already injects the colour tokens. Templates read each knob with a fallback (`var(--product-scale, <archetype default>)`), so **a template that ignores the layer still renders correctly** — the layer only ever *adds* variation.

| Surface | Values | Consumed by |
|---|---|---|
| `class="ratio-*"` (existing) | `ratio-1-1` … `ratio-a4` | per-ratio reflow |
| `class="ground-*"` | `ground-mesh` `ground-vignette` `ground-panel` `ground-marquee` `ground-flat` `ground-grain` | background recipe (DESIGN §6) |
| `data-goal` / `data-tone` (optional hooks) | `sale|launch|awareness` / tone key | template-specific rules, if authored |
| `--density` | `compact|regular|airy` | block gaps, whether the eyebrow shows |
| `--product-scale` | `0.6–1.2` | product box multiplier (§5 rules) |
| `--badge-display` | `block|none` | badge slot visibility |
| `--cta-style` / `--cta-weight` | `pill|block|text` / weight | CTA treatment |
| `--type-scale` | `0.85–1.15` | multiplies the vmin type scale |
| `--accent-strength` | `0–1` | how much `--accent` the ground/badge/rules use |
| `--headline-scale` (existing actuator var, §5.4) | — | unchanged; the compliance actuator still overrides via its own stylesheet |

Penalty-free by construction: the design knobs and the compliance actuator both write to `<body>`/`[data-slot]` but touch **different** properties, so the actuator's post-audit corrections still win for geometry/colour on the slots they share (`--headline-scale`, `--text`).

### 8.5 Manifest slots filled — unchanged shape

The Art Director selects the **template** and hands the **design plan** to the engine; `template_binder` fills the selected template's slots from the variant spec (§4.1). `canvas_layouts` stays a pure function of (variant_spec, template, brand_kit, design_plan):

- A slot the plan hides (`--badge-display: none`) is **dropped from `canvas_layouts` after readback** when its measured area is zero — no manifest key involved; the compliance critic then audits exactly the rendered elements.
- Secondary product cards and ground/decor art are **decorative non-slot layers** — never in `canvas_layouts`, never audited.

---

## 9. Migration & rollout plan

```mermaid
flowchart TD
    P0["Phase 0 — Seam only"] --> P1["Phase 1 — Templates + HTML engine (flagged off)"]
    P1 --> P2["Phase 2 — Parity harness green -> flip default to html"]
    P2 --> P3["Phase 3 — Art Director template selection"]
    P3 --> P4["Phase 4 (v2.x) — retire PIL renderer"]
```

| Phase | Content | Gate |
|---|---|---|
| **0** | `app/render/` seam; `PilRenderEngine` wraps today's `render_poster_image`; `CLEO_RENDER_ENGINE=pil` default. No behavior change. | Full suite + conformance green; `canvas_builder` output byte-identical. |
| **1** | Pixel's six templates (already started) + `ChromiumRenderEngine` + `template_binder` + readback. Flag stays `pil`. | New template/engine tests pass; HTML path yields 4 valid PNGs for a fixture. |
| **2** | **Parity harness**: same inputs through both engines; assert identical canvas dims, identical element inventory, slot geometry within tolerance, valid PNG, no copy outside safe zones. Flip default to `html`. | Parity green on the fixture set; keep `pil` as the automatic fallback engine. |
| **3** | Art Director emits the **§8 design plan** — `template_slug`/`archetype`/`design_knobs` (offline factor table + optional LLM). | Per-variant template visibly differs; different factor vectors diverge while identical ones are reproducible; A/B shape preserved; conformance green. |
| **4 (v2.x)** | Remove `PilRenderEngine` + the hardcoded skeleton branches once parity holds across the library. | One deprecation cycle. |

### 9.1 Tests to add / keep

| Test | Purpose |
|---|---|
| `test_contract_conformance.py` | **Keep byte-identical** — proves the render swap broke nothing (`GENERATE_KEYS`, `canvas_layouts` element vocab, `RENDER_URL_RE`, on-disk files). |
| Template manifest schema test | Every `templates/*/manifest.json` parses; `slot.type ∈` the 7 types; coordinates ∈ `0..1` with `x+w≤1, y+h≤1`; `category` ∈ the six; `fonts ⊂ FAMILIES`; `ratios ⊆` the four. |
| Template-authoring invariant test | For each template: every painted `[data-slot]` edge sits **inside** its manifest reserved box within `tol ≈ 0.004` (**containment**, DESIGN §4.2) — evaluated at **1:1 only**, since the flat `slots[]` shape cannot express a per-ratio mirror. |
| HTML render integration (marked `html_render`) | 4 ratios → 4 non-empty PNGs at exact dims; offline; deterministic across two runs (hash equal). |
| Engine seam / golden test | `CLEO_RENDER_ENGINE=pil` final state is indistinguishable from today (runtime spec §8); engine selection is a pure swap. |
| Parity test (Phase 2) | PIL vs HTML: same dims, same element ids/types, geometry within tolerance, valid PNG. |
| Actuator-still-works test | A failing layout triggers overrides; iteration 2 readback geometry differs from iteration 1; loop converges ≤3. |
| Brand + logo tests | Existing `test_brand_kit_*` / `test_logo_never_upscaled_past_natural_size` stay green (they exercise `layout_adapter`, reused). |

---

## 10. Risks & open questions

| # | Risk | Mitigation |
|---|---|---|
| R-1 | Chromium pin drift changes rasterization → pixel diffs | Pin Playwright/Chromium; determinism flags; parity compares geometry/dims, not exact pixel hash across versions. |
| R-2 | A template's CSS paints a slot outside its reserved region / outside safe zones | Containment authoring test (painted inside reserved at 1:1, §9.1) + the compliance loop catching safe-zone violations. |
| R-3 | Playwright sync API called on the event loop (pre-D-3) | Engine runs browser work in a private thread unless already off-loop. |
| R-4 | Browser memory/time on constrained hosts | Lazy singleton, per-render timeout, automatic PIL fallback; v1 single-user local. |
| R-5 | Relative `@font-face` paths fail without file access | `<base href file://…>` + `--allow-file-access-from-files`; base64 embed fallback. |
| R-6 | Readback/containment tolerance too tight/loose | ±1 px accepted; painted outside reserved by >2 px warns; `tol ≈ 0.004` normalised; configurable. |
| R-7 | Art Director LLM picks an unregistered slug | Validate against the registry; deterministic default. |
| R-8 | A template omits a ratio | Ratio default template; never stretch. |
| R-9 | Product grade/blend + logo blur create low-contrast copy | DESIGN §9.7 caveat: Inspector confirms the auditor's score holds on real products/logo. |
| R-10 | Image size / CI churn | §7; Deployer owns the Dockerfile. |

**Open (honest gaps):**
1. Exact Playwright/Chromium pin — resolve at install time (do not trust a number here).
2. Final readback tolerance + the two-pass logo-contrast behaviour — validate against real logos with Inspector.
3. Any template needing a genuinely different DOM per ratio (beyond CSS) — that would be a **manifest shape change and must go through Chief + Pixel first**.
4. `template_slug` doc note in `api-contract-v1.md` §3.2 — recommended but **not required** for the gate (subset assertion); Archimedes folds into the next contract touch.
5. Whether the engine should set `--product-image`/`--logo-image` as `url()` **and** fill `<img>` `src` (this blueprint says both, to support either template style).

**Manifest-shape changes the decision layer (§8) could use — FLAGGED, deliberately NOT added.** The frozen `manifest.json` shape is Chief + Pixel's to change; none of the following is needed for §8 to work, so the design plan stays inside the R8 injected-var contract. Each would require Chief + Pixel agreement first:

| Flag | What it would add | Why it is not needed now |
|---|---|---|
| **F-1** | A per-template `knobs`/`supported_grounds` list so the registry can *reject* a knob a template does not honor. | Second-layer validation only; templates express support through `var(...)` fallbacks and the current `notes` field. |
| **F-2** | Declaring a slot *conditionally optional* (e.g. badge absent when the goal is awareness). | Hidden slots are already detected by zero-area readback and dropped from `canvas_layouts` (§8.5). |
| **F-3** | A machine-readable factor→category weight table inside the manifest. | The weights are a product decision, kept in the Art Director's decision table in code (`art_director.py`), not a per-template asset. |

---

## 11. Handoffs

| Owner | Action |
|---|---|
| **BackNode** | Build `app/render/` seam, `ChromiumRenderEngine`, `template_binder`, `TemplateResolver`, DOM readback, flag + factory, tests (§9.1). Build the **§8 decision layer** (factor parsing, rule-table vote, precedence, seed, injected-var/class writer) and write the resulting `design_knobs` onto `<body>`. Do **not** edit `test_contract_conformance.py`; reuse `layout_adapter`'s override/brand/logo functions — do not fork them. |
| **Pixel** | Continue the six templates to the frozen format (no manifest keys added). Author each archetype's **knob defaults** as the `var(--…, <default>)` fallbacks in §8.4 (product scale, density, ground recipe, badge/CTA treatment) so a plan-supplied knob overrides cleanly. Flag if any archetype needs the actuator vars instead of the engine-injected override stylesheet. |
| **Frontline** | No change required — `rendered_image_urls`/`rendered_images`/`canvas_layouts` shapes are identical. |
| **Inspector** | Parity harness, determinism, actuator convergence, template-authoring invariant, conformance-stays-green, real-product contrast. Add a **factor-distinctness test**: two different factor vectors that both select one category must yield measurably different posters (knob values differ), while an identical vector is byte-reproducible. |
| **Deployer** | Chromium in image + CI cache per §7 (Dockerfile deferred). |
| **Archimedes** | Reconciled this blueprint to DESIGN-poster-templates-v1.md (§0.1); owns the §8 factor→output mapping and the injected-var contract; optional `template_slug` contract note; final parity sign-off before the default flips. |

---

*End of ARCHITECTURE-render-v2.md. Docs only — no code, no server, nothing committed.*
