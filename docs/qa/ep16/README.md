# EP-16 price-channel — visual sign-off

Sample renders proving the EP-16 **was/now price pair** renders correctly in every
archetype at every supported ratio, with its layers inside the copy-safe box and
free of collisions. Nothing here is committed.

- **Scope:** the `[data-price]` channel only (EP-16). Reached through the real
  headless-Chromium HTML path (`ChromiumRenderEngine` → `compose_html`).
- **Payload per render:** realistic 25-char `discount_tag` (`UP TO 30% OFF ENDS TODAY!`),
  was/now pair `$129.99` → `$89.99`, a real product cutout
  (`backend/static/uploads/clean_c6d8abb8_1.png`), and archetype copy.
- **Verdict:** 24/24 archetype × ratio combinations PASS
  (`ep16_report.json`).

## What was checked

For each of the six archetypes at `1:1`, `9:16`, `16:9`, `A4`:

1. **Renders at all** — the was/now text is present (non-empty `::before` content).
2. **Struck-through original** — `text-decoration: line-through` on `.price-was`.
3. **Heavier now** — `.price-now` is more prominent than `.price-was`: a heavier
   weight, or a clearly larger size. Mechanism per archetype:

   | archetype | was → now weight | was → now size |
   |---|---|---|
   | bold-editorial | 600 → 900 | 28.1 → 54.0 px |
   | minimal-premium | 500 → 500 (scale) | 25.9 → 45.4 px |
   | product-hero | 600 → 800 | 28.1 → 54.0 px |
   | split-diagonal | 600 → 700 | 27.0 → 51.8 px |
   | sale-urgency | 700 → 700 (scale) | 30.2 → 58.3 px |
   | neo-brutalist | 700 → 700 (scale) | 25.9 → 47.5 px |

   (Three archetypes carry the "heavier" read on type scale rather than the weight
   axis — a deliberate authored choice, flagged here for the designer.)
4. **Inside the copy-safe box** — the price glyph bounding box is checked against
   DESIGN-poster-templates-v1.md §3.2 per ratio, including the 9:16 right-rail
   exclusion (`X>82%`, `Y 40–80%`). **0 violations.**
5. **No collisions** — pixel-accurate: the poster is rendered with and without the
   price layer, the changed pixels give the exact price glyph mask; that is
   intersected with the product cutout's opaque-pixel silhouette (`object-fit:
   contain` mapped) and with every other copy slot's box. **0 product-silhouette
   overlaps and 0 slot-box overlaps.**

## Blocking defect found and fixed

**Every non-`1:1` render was silently using the `1:1` layout.**

`compose_html` injected the ratio class into the document's first `<body…>`, but
the templates legitimately mention the literal string `<body>` inside authoring
comments (e.g. `style.css`: *"the renderer writes the plan onto `<body>` as
classes"*). That comment text is the first match, so the ratio class was written
into a comment and the real `<body class="ratio-1-1">` was left untouched —
`body_hooks`/`RATIO_CLASS` were correct, only the DOM splice was wrong.

- Evidence: `document.body.className === "ratio-1-1"` for a `9:16` render; slot
  geometry was identical across ratios once canvas aspect was accounted for.
- Fix (`backend/app/render/chromium.py`): match the real `<body>` against a
  comment-masked copy of the document (`_mask_comments` blanks HTML/CSS comment
  bodies while preserving offsets) before splicing in the class.
- Coverage gap: `tests/test_design_layer.py:130` unit-tests `body_hooks` in
  isolation. A browser-free regression test,
  `test_compose_html_writes_ratio_class_onto_the_real_body`, now asserts the
  composed body class per ratio (and that comment mentions are untouched).

## Re-anchored layers

With the ratio class actually applying, the price layer collided in four cases.
Only the price anchors were moved; nothing else was re-laid-out.

| case | before | collision | after |
|---|---|---|---|
| bold-editorial `1:1` | `right:6%; top:13.5%` | price sat on the watch (19.5% of glyphs) | `left:6%; top:13.5%` (left column, mirrors the right-hand badge) |
| product-hero `1:1` | `left:6%; top:52%` | struck price crossed the watch's left edge (16.4%) | `left:6%; top:70%` (below the watch body) |
| sale-urgency `16:9` | `right:5%; top:58%` | price inside the product slot (41.7%) | `left:5%; top:58%` (left column) |
| minimal-premium `9:16` | `top:68.5%` | price box overlapped the subtext box (same `y`) | `top:70%` (gap between subtext and CTA) |

## Files

Renders are `docs/qa/ep16/<slug>__<ratio>.png` (ratio `:` → `-`; e.g.
`bold-editorial__9-16.png`, `sale-urgency__16-9.png`). One file per archetype ×
ratio, at native size:

| archetype | 1:1 | 9:16 | 16:9 | A4 |
|---|---|---|---|---|
| bold-editorial | `bold-editorial__1-1.png` | `__9-16.png` | `__16-9.png` | `__A4.png` |
| minimal-premium | `minimal-premium__1-1.png` | `__9-16.png` | `__16-9.png` | `__A4.png` |
| product-hero | `product-hero__1-1.png` | `__9-16.png` | `__16-9.png` | `__A4.png` |
| split-diagonal | `split-diagonal__1-1.png` | `__9-16.png` | `__16-9.png` | `__A4.png` |
| sale-urgency | `sale-urgency__1-1.png` | `__9-16.png` | `__16-9.png` | `__A4.png` |
| neo-brutalist | `neo-brutalist__1-1.png` | `__9-16.png` | `__16-9.png` | `__A4.png` |

Also:

- `ep16_report.json` — per-case geometry, glyph/silhouette overlap, safe-area
  result, strike/heavier flags and verdict.
- `contact_1-1.png`, `contact_9-16.png`, `contact_16-9.png`, `contact_A4.png` —
  six-archetype overview sheets per ratio (for quick eyeballing).
- `ep16_signoff.py` — the reproducible harness that produced all of the above.

## Reproduce

```
CLEO_RENDER_ENGINE=html CLEO_HTML_RENDER=1 python docs/qa/ep16/ep16_signoff.py
```

## Secondary observations (out of the price-layer scope)

- minimal-premium and product-hero render the product image over the subtext line
  (product pixels above the copy), which trims subtext legibility in some ratios.
  This is a product-vs-copy z/scale question, not the EP-16 price channel.
- bold-editorial's headline block and subtext crowd each other at `1:1`.

## Uncommitted working-tree changes

- `backend/app/render/chromium.py` — comment-aware `<body>` class injection.
- `backend/tests/test_design_layer.py` — regression test for the body class.
- `templates/bold-editorial/style.css` — `1:1` price anchor.
- `templates/product-hero/style.css` — `1:1` price anchor.
- `templates/sale-urgency/style.css` — `16:9` price anchor.
- `templates/minimal-premium/style.css` — `9:16` price anchor.
