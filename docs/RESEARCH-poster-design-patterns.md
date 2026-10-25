# CLEO — Research: product-poster design patterns & how to automate them

- **Document ID:** `CLEO-DOC-RESEARCH-POSTER-PATTERNS-001`
- **Owner:** Research Guy (Researcher)
- **Date:** 2026-10-19
- **Status:** Research brief for Pawan / Pixel / Archimedes / ProductMan. **Docs only — no backend code, no server, nothing committed to git.**
- **Question (Pawan via @Chief):** study how product posters are actually designed across the supplied inspiration sources (portfolios, mockup galleries, moodboards, branding/packaging blogs, typography archives); name the recurring patterns and cite the gallery each comes from; then say **how CLEO should automate / add features to reach that quality**, tied to CLEO's real architecture.
- **Source list consumed:** `docs/research-product-poster-sites.md` (5 categories).
- **Companion docs read (facts about CLEO, not sources):** `docs/DESIGN-poster-templates-v1.md` (6 archetypes + manifest slot model), `docs/ARCHITECTURE-render-v2.md` §8 (factor→design-plan layer), repo-root `DESIGN.md` (tokens), `docs/poster-input-spec.md` (pipeline stages + input gaps), `docs/PRD-v1.md`.
- **Prior work built on:** `docs/research-product-poster-design.md` (same researcher, 2026-10-19) — this brief is the pattern-first, pipeline-mapped companion asked for here; it re-reads the sources and adds the automation proposals.

> **Observed vs extrapolated.** Every pattern in §2 is tagged **[observed]** (seen in a named source, cited) or **[extrapolated]** (my inference/design judgement, no direct source). Every proposal in §4 is **[proposal]** — my recommendation, not a CLEO decision. CLEO facts are cited to the CLEO doc, never to a web source.

---

## 0. Answer first

Two things are true at once.

**On the design side**, commercial product posters converge on a small, learnable grammar: **one dominant element**; a **two-distance type scale** (a very large hook vs small detail, little in between); a **restrained palette with one accent reserved for the hook**; **generous negative space**; a **grounded, believable product** (contact shadow + often a scene, not a white cut-out); a **badge taxonomy** (sale / new / pre-order / sold out) that is rule-driven; and a **price hierarchy that inverts reading order** (sale price larger and bolder than the struck-through original). On top of that grammar sits a 2026 trend layer: **expressive/oversized type, tactile "anti-AI" texture (grain, riso, photocopy), and the grid returning as a visible character**.

**On the CLEO side**, its `DESIGN-poster-templates-v1.md` + `ARCHITECTURE-render-v2.md` §8 skeleton **already encodes the grammar half**: six archetypes, a vmin type scale, contrast law + scrims, the grounded product compositing stack (§5), reserved-region slots, and a deterministic factor→knob design-plan layer. What CLEO is **missing is the content-and-offer half** — a badge/price system, a staged scene layer beyond a cut-out on a ground, texture/expressive-type registers, colour-duo discipline, and a *rendered* thumbnail legibility check. §4 proposes **7 concrete, bounded features**, each mapped to the pipeline stage that would own it; the highest-leverage three are the **rule-driven badge+price block (Agent 2/3)**, the **scene-staging stage (new, between ingest and render)**, and the **thumbnail squint/legibility gate (Agent 4)**.

---

## 1. Method & coverage

Findings come from the public pages, search-result pages and vendor/docs pages reachable **without a logged-in browser**; the currently-live pages were re-read 2026-10-19. The major portfolio networks (Behance, Dribbble, ArtStation, Pinterest) remain account-/JS-gated for deep project pages — there I read *result listings, titles, tags and rendered text*, not every project. Labels: **[read]** opened and read real content; **[listing]** only titles/tags/counts rendered; **[gated]** no real content; **[none]** no usable result.

**Strongly covered [read]:** Mockey AI; Designspiration; Savee; The Dieline (BIS!); Mindsparkle (FOLIO); BP&O (Vans / St Paul's); Fonts In Use (index / Billboard / Poster Bodoni); madegooddesigns (principles / fonts / trends); Muzli; Adobe Express trends; the mockup-craft guides (Mock It / Prodigi / Vorla / GoStudio); the 2026 trend pieces (weandthecolor, Fontfabric); and social-ad breakdowns (AdDogs; Digifist/Milano/Peregrine badge docs; GrowthSuite; NN/g; CrazyEgg).

**Breadth [listing]:** Behance, Dribbble, ArtStation, Freepik / Creative Market / Envato.

**Could not access [gated]/[none], flagged not guessed:** Pinterest; deep project pages of Behance/Dribbble/ArtStation; Coroflot, Krop, Mockup Cloud, Mr. Mockup, Creatoom, Packaging of the World, Visual Journal, The Design Blog, Design You Trust, Brand New, Typographic Posters, Poster Poster, Niice, Abduzeedo; Dieline Pro / BP&O Plus deep case studies. **No quote or page here is invented.**

---

## 2. The recurring design patterns (observed)

### 2.1 Composition & layout
| # | Pattern | Source gallery/author | Tag |
|---|---|---|---|
| P-C1 | **One dominant element**; everything else suppresses itself in size/contrast/placement. | madegooddesigns principles; Muzli; Adhalla | [observed] |
| P-C2 | **Three-tier hierarchy: hook → context → detail**, and it must survive the **thumbnail/squint test** (legible at ~150px / 2 seconds). | madegooddesigns principles; Adhalla; AdDogs | [observed] |
| P-C3 | **An underlying grid even when the result looks organic** (12-col + margin guides; rule-of-thirds tension; deliberate asymmetry over centring). | madegooddesigns principles; Helion360 (premium collection) | [observed] |
| P-C4 | **Negative space is a structural tool** (≥20% of area; often much more for premium). | madegooddesigns; LondonCityPrint; Helion360 | [observed] |
| P-C5 | **A "locked shell + swappable slot" production model** — brand shell fixed, product/colour swapped per launch. | ArtArch (launch posters); Mockey AI "collections" | [observed] |

### 2.2 Typography
| # | Pattern | Source gallery/author | Tag |
|---|---|---|---|
| P-T1 | **Two reading distances → two type sizes, little middle ground** (Muzli: 80–140pt hook vs 10–14pt support; billboard ~1in letter height per 10ft, 7–8 words max). | Muzli; Blip | [observed] |
| P-T2 | **A short, stable face list**: one workhorse family in 2–3 weights + at most one characterful display face. | BP&O (Vans); Fonts In Use index; madegooddesigns fonts | [observed] |
| P-T3 | **Display serifs and ultra-condensed heavy sans are the poster standard** (Helvetica/Futura/Univers; Bebas/Impact/Abril Fatface/Trajan). | Fonts In Use; madegooddesigns fonts | [observed] |
| P-T4 | **Uppercase labels always carry positive tracking; display sizes tighten** (negative tracking grows with size). | madegooddesigns fonts; Digifist badge spec; repo `DESIGN.md` mirrors this | [observed] |
| P-T5 | **Type as the image** — some of the strongest posters have no product photo, just type. | madegooddesigns principles; Savee (Swiss grid) | [observed] |

### 2.3 Colour & contrast
| # | Pattern | Source gallery/author | Tag |
|---|---|---|---|
| P-K1 | **Restraint: 2–3 colours, one accent, accent reserved for the single thing you want looked at.** | Adhalla; madegooddesigns; Adobe Express | [observed] |
| P-K2 | **Neutral base + one saturated brand accent**; colour disciplined as **discrete duos** (red-on-pink, navy-on-duck-egg). | BP&O (Vans; St Paul's) | [observed] |
| P-K3 | **High-contrast pairs measurably lift recall**; text/background contrast is non-negotiable "bad-light insurance". | Blip (black-on-yellow cited +38%); madegooddesigns | [observed] |
| P-K4 | **2026 colour direction:** warm neutrals / reddish-browns / deep plum, plus a maximalist-saturated counter-trend; gradients-as-default are "out". | weandthecolor 2026; madegooddesigns 2026; Adobe 2026 | [observed] |

### 2.4 Imagery, staging & mockup
| # | Pattern | Source gallery/author | Tag |
|---|---|---|---|
| P-I1 | **Grounded product: one global light, contact shadow + ambient pool + floor reflection**, shadow opacity ≈20–50% (fabric 20–40%). | Mock It; Vorla; GoStudio | [observed] |
| P-I2 | **Staged scenes beat cut-out-on-white**; keep the product exact and rebuild only surface + props + lighting; scene "families" (Studio/Kitchen/Nature/Desk/Festive; straight-on vs flat-lay). | Prodigi; Vorla; GoStudio; Mockey AI Photoshoot | [observed] |
| P-I3 | **Multi-angle shot sets / "collections"** holding style, lighting and background constant. | Mockey AI | [observed] |
| P-I4 | **2D-graphic × 3D-photo "wall-break"/overlap** — product physically interlocks with a graphic panel; text sits with depth. | Behance (Speed Can); Dribbble product-manipulation tags; prompt libraries | [observed] |
| P-I5 | **Static-ad layout repertoire:** product-on-background hero, flat-lay, product-in-use, before/after & split-screen, testimonial, comparison/claim-led. | AdDogs (33 Instagram static ads) | [observed] |

### 2.5 Badge / CTA / price
| # | Pattern | Source gallery/author | Tag |
|---|---|---|---|
| P-B1 | **Rule-driven badge taxonomy** — Sale / New / Pre-order / Sold out (+ Best seller / Limited / Custom) — each with a **priority order** (e.g. Sold Out > Sale > New) and per-type colour pairs. | Milano docs; Peregrine docs; Fuel Themes; Digifist | [observed] |
| P-B2 | **Sale badge can state the saving** ("Save 30%", "Up to 30% off", never overstated, percentage rounds down, falls back cleanly). | Peregrine docs; Milano (show-%) | [observed] |
| P-B3 | **Badge + price reinforce each other**: struck-through original beside the sale price; sale price larger/bolder; savings callout; countdown digits in block boxes. | Shopify snippet; GrowthSuite | [observed] |
| P-B4 | **One clear CTA** (competing CTAs dilute); benefit copy; on mobile a persistent CTA lifts add-to-cart 6–15%. | CrazyEgg; Metricuno; Adhalla | [observed] |
| P-B5 | **Discount colour psychology**: red=flash/urgency, orange=save, green=savings, yellow=best value, black=premium. | GrowthSuite | [observed] |
| P-B6 | **A fixed "slot anatomy"** for the hero product ad: headline behind subject, halo/beam, product thrust, detail filmstrip, badge pair. | ArtArch (cinematic product poster) | [observed] |

### 2.6 Trend layer (2026)
| # | Pattern | Source gallery/author | Tag |
|---|---|---|---|
| P-R1 | **Expressive / oversized / variable type as the main character.** | Adobe 2026; weandthecolor 2026; Fontfabric 2026 | [observed] |
| P-R2 | **Tactile "anti-AI" texture** — grain, riso/photocopy, hand marks — imperfection as strategy. | madegooddesigns 2026; Fontfabric 2026 | [observed] |
| P-R3 | **Bold maximalist colour** and unexpected pairings as the counter-trend. | madegooddesigns 2026; Adobe 2026 | [observed] |
| P-R4 | **The grid returns as a visible character**; neo-brutalism (exposed grid, no gradients); anti-design (broken grids, clashing colour). | Fontfabric 2026; weandthecolor 2026; Envato trends | [observed] |
| P-R5 | **The unifying theme is human authorship** — work that looks made by a person, not generated by default. | madegooddesigns 2026; Creative Bloq | [observed] |

---

## 3. What CLEO already has vs the pattern gaps

Mapping §2 onto CLEO's design docs (CLEO facts cited to the CLEO doc; the "gap" is my read).

| Pattern | In CLEO today? | CLEO doc anchor |
|---|---|---|
| P-C1/C2 one focus, 3-tier hierarchy, thumbnail test | Rule stated; **no rendered thumbnail assertion** | DESIGN §2.3 rule 1; §2.1 squint test absent |
| P-C3 underlying grid / deliberate asymmetry | Partly — reserved-region boxes give alignment; **no visible grid device** | DESIGN §3–4 |
| P-C5 locked shell + swappable slot | **Yes, structurally** — archetype = shell, knobs = slots | DESIGN §10; ARCH §8 |
| P-T1 two-distance scale | **Yes** — display 9.5–13 vmin vs subtext 2.2–2.8 vmin (~4×) | DESIGN §2.3 |
| P-T2/T3 short face list | **Partial** — 4 faces; **no ultra-condensed / fat-display register** | DESIGN §2.1–2.2 |
| P-T4 tracking rules | **Yes** | DESIGN §2.4 |
| P-K1/K2/K3 colour restraint, duos, contrast | Restraint + contrast **yes**; **no colour-duo discipline** | DESIGN §1.3 |
| P-I1 grounded product | **Yes** — §5 contact + pool + grade + rim | DESIGN §5 |
| P-I2 staged scene / scene families | **No** — product sits on a coloured ground | DESIGN §5 |
| P-I3 multi-angle sets | **Partial** — `media-single/duo/multi` tiles only | DESIGN §10.1 |
| P-I4 2D×3D overlap | **Closest is `split-diagonal`**, but product does not interlock | DESIGN §7 #4 |
| P-B1/B2 badge taxonomy + saving logic | **No** — single `discount_tag` | DESIGN §4.1 |
| P-B3 price hierarchy | **No** — no was/now, no savings | DESIGN §4.1 |
| P-B4 one-CTA suppression | **No** rule | DESIGN §10.1 |
| P-R1/R2 expressive type + texture | **Partial** — weight/scale knobs; grain ≤4% | DESIGN §10.1, §6 |
| P-R4 visible grid | **Yes** in `neo-brutalist` only | DESIGN §7 #6 |

---

## 4. Automation / feature proposals (my recommendation)

Each proposal states: **what**, **which CLEO pipeline stage owns it**, **how it fits the frozen contract**, and **whether it is deterministic rules or needs a model**. Pipeline stage names follow `poster-input-spec.md` §top: *pre-graph (ingest + brand-kit load) → Agent 1 Market Intelligence → Agent 2 Art Director → Agent 3 Canvas Builder → render layer (Chromium/`app/render/`) → Agent 4 Compliance Critic → self-correction loop → render.*

> **Contract note (all proposals).** CLEO's `manifest.json` shape and `slot.type` enum are **frozen** (DESIGN §4, ARCH §3.2). Nothing below adds a manifest key or element type unless explicitly flagged "**would need Chief + Pixel**". Everything else rides the existing **renderer-injected CSS custom properties + body classes** channel (ARCH §8.4, DESIGN §10.1), exactly like the existing knobs.

### Proposal 1 — Rule-driven badge engine + price block (highest leverage)
- **What:** Replace the single `discount_tag` with a **badge taxonomy** {sale, new, pre-order, sold-out, bestseller, limited, custom} + a **priority resolver** (Sold Out > Pre-order > Sale > New > Custom, per Milano/Peregrine/Fuel Themes) + a **saving calculator** ("Save 30%", "Up to X% off", rounds down, never overstates — Peregrine) + a **was/now price pair** (sale price heavier, original struck-through and muted) + a fixed **badge corner anchor** (top-left of the product, Digifist/GrowthSuite). Copy is bounded (PRD REQ-3.1 AC3), so it stays inside the existing `badge` / a new `price` treatment.
- **Stage:** **Agent 2 Art Director** computes the badge kind + priority + price strings from inputs; **Agent 3 / render layer** renders them. New inputs are already GAP-flagged in `poster-input-spec.md` (#10 discount/price, #9 goal).
- **Contract fit:** the badge is the existing `badge` slot; the price block can be a **decorative non-slot layer** (ARCH §3.3 allows decorative layers) OR reuse the `badge` slot's region — **flag to Chief+Pixel** if a dedicated `price` slot is wanted.
- **Deterministic or model?** **Deterministic** (enum + arithmetic). Only the *wording* can be model-assisted, validated against the enum.
- **Maps to patterns:** P-B1, P-B2, P-B3, P-B5.

### Proposal 2 — Staged-scene layer (biggest realism win)
- **What:** Insert an optional **product-staging step** that keeps the cutout exact and changes only the world around it — **surface + props + matched one-direction light + contact shadow + floor reflection**, chosen from **scene families** (Studio / Kitchen / Nature / Desk / Festive; straight-on vs flat-lay), with **collections** that hold light/background constant across a set.
- **Stage:** a **new stage between pre-graph ingest and Agent 3**, or inside the **render layer** as a compose step. It consumes the existing `clean_image_paths` + `palette_data` (+ new `scene`/`tone` factors) and outputs a staged backdrop/cutout the template uses as `--bg-*`/scene art.
- **Contract fit:** the staged image enters as **background art / decorative layer** — never a new slot. If the *product itself* is re-lit (not just the backdrop), that is the model-assisted image-to-image case and must be validated against the existing grounded-compositing rules (DESIGN §5).
- **Deterministic or model?** **Hybrid** — scene-family + light-direction selection is deterministic (rule table); the actual pixel staging (placing the product on a plausible surface) **needs a model / staging provider** and must degrade gracefully to today's grounded cut-out when unavailable.
- **Maps to patterns:** P-I1, P-I2, P-I3, P-I5.

### Proposal 3 — Thumbnail "squint gate" + fabric-aware rendering in the compliance loop
- **What:** Add a **rendered thumbnail check** to the existing self-correction loop: downscale the composed poster to ~150px and assert the dominant element is still legible (edge/contrast heuristic on the live pixels the readback already produces). Also cap any published "proof" claims (staging conversion, recall) so the copy layer never overstates. Combine with the existing contrast law.
- **Stage:** **Agent 4 Compliance Critic** (already audits real pixels via DOM readback, ARCH §3.4/§5.1) — a natural home; the actuator already loops ≤3 iterations.
- **Contract fit:** no contract change; it adds one audit predicate and (optionally) one `layout_overrides` correction (increase `--type-scale`/contrast when the squint fails).
- **Deterministic or model?** **Deterministic** (image heuristic + threshold).
- **Maps to patterns:** P-C2, P-K3, P-R5.

### Proposal 4 — Colour-duo & one-accent discipline in the design-plan layer
- **What:** Extend the `--accent-strength` work into a small **colour-relationship model**: a neutral base + one accent **reserved for the hook**, and a **duo** rule (accent vs a lightness-shifted tone, e.g. DESIGN's `--bg-3` at ±12% L) so premium/editorial briefs pair two deliberate tones instead of one flat accent. Keep the brand kit as a hard constraint.
- **Stage:** **Agent 2 Art Director** (design-plan/token resolution, ARCH §8.2/§8.3) — it already owns tokens.
- **Contract fit:** rides `--accent`/`--accent-strength`/`--bg-3`; **no new key**. A `colour-duo` value is a knob, not a manifest field.
- **Deterministic or model?** **Deterministic** (token maths); an LLM may only *pick* the duo within validated tokens.
- **Maps to patterns:** P-K1, P-K2, P-K4.

### Proposal 5 — Type-register expansion + expressive-type knob
- **What:** Add **two display registers** the current library lacks — an **ultra-condensed heavy** face (Bebas/Impact register) and a **fat-display** face (Abril Fatface/Cooper register) — so `sale`/`dynamic`/expressive briefs can shout in type rather than rely on weight alone; and add a bounded **`--type-angle`** knob (0 default) so `split-diagonal`/`sale` copy can genuinely ride the diagonal (today it is axis-aligned).
- **Stage:** **render layer / template library** (Pixel owns templates; fonts are `typography_engine.FAMILIES`) + **Agent 2** selects the register via the existing pairing table.
- **Contract fit:** adding faces to `FAMILIES` is a **template-library change** (Pixel/Archimedes); `--type-angle` is an injected knob (ARCH §8.4 channel) — bounded degrees so the readback containment invariant still holds. Any change to the frozen `fonts` enum semantics → **flag Chief + Pixel**.
- **Deterministic or model?** **Deterministic** (enum + bounded knob).
- **Maps to patterns:** P-T2, P-T3, P-T5, P-R1.

### Proposal 6 — Texture register (anti-AI finish) as bounded overlay knobs
- **What:** Promote `ground-grain` into a small **texture register** — `none | grain | riso | photocopy` with `--texture-strength` (cap ~8%, DESIGN §6 already caps grain at 8%) — applied as an overlay layer, never touching slots or contrast.
- **Stage:** **render layer / templates**; **Agent 2** selects it from the `tone` factor (P-R2 maps "editorial warmth" / "retro" / "zine").
- **Contract fit:** overlay is a **decorative non-slot layer**; no manifest change.
- **Deterministic or model?** **Deterministic** (enum + opacity cap).
- **Maps to patterns:** P-R2, P-R4, P-R5.

### Proposal 7 — Output-set derivation + multi-angle "collection" export
- **What:** Derive **one design plan → several outputs** sharing the plan: a studio hero, a campaign visual (message room), and a **store thumbnail** (cropped to the squint-safe composition), plus (with Proposal 2) a **multi-angle shot set** that holds style/light constant. This also feeds the thumbnail gate (Proposal 3) a real deliverable.
- **Stage:** **Agent 3 Canvas Builder** for the multi-ratio/multi-crop renders; **pre-graph/output controls** for choosing the set (`poster-input-spec.md` #20 `ratios` is currently ignored — this makes output selection meaningful).
- **Contract fit:** `rendered_image_urls`/`rendered_images`/`canvas_layouts` keep their shape (ARCH §2.3); the set is exposed as additional ratios/variants, not new response keys. Adding response keys → **flag Chief**.
- **Deterministic or model?** **Deterministic** (crop/derivation rules; multi-angle staging needs Proposal 2's model).
- **Maps to patterns:** P-C5, P-I3, P-I5, P-C2.

### Summary table (proposal → stage → patterns)
| # | Feature | Owning pipeline stage | Deterministic / model | New inputs |
|---|---|---|---|---|
| 1 | Badge engine + price block | Agent 2 (compute) → Agent 3/render (draw) | Deterministic | discount/price (#10), goal (#9) |
| 2 | Staged-scene layer | new stage pre-Agent 3 / render compose | Hybrid (scene rules + model pixels) | scene/tone |
| 3 | Thumbnail squint gate | Agent 4 Compliance Critic | Deterministic | — |
| 4 | Colour-duo + one-accent | Agent 2 Art Director | Deterministic | audience (#12), goal (#9) |
| 5 | Type-register expansion + `--type-angle` | render layer / templates + Agent 2 | Deterministic | — |
| 6 | Texture register | render layer / templates + Agent 2 | Deterministic | tone (#14) |
| 7 | Output-set derivation | Agent 3 Canvas Builder (+ pre-graph) | Deterministic (+ Prop. 2) | ratios (#20, fix), set choice |

Note: **5 of 7 proposals ride the existing injected-var/class channel with no frozen-contract change.** Only proposals 1 and 5 *touch* the frozen surface (a possible `price` slot; the `fonts` enum), and both are explicitly **flagged to Chief + Pixel** rather than assumed — consistent with DESIGN §10.5 "no new manifest key; flag to Chief."

---

## 5. What is my extrapolation (not sourced)

- The **stage assignment** of each proposal is my design judgement against CLEO's docs — Pixel/Archimedes own the real ownership.
- The claim that **"5 of 7 need no contract change"** is my reading of DESIGN §10 / ARCH §8.4, not a signed-off contract decision.
- **Ranking** (badge/price and scene as highest leverage) is my priority call, not a sourced finding.
- The **duo-generation rule** (±12% L shift) is adapted from CLEO's own `--bg-3` convention, not from the sources.

---

## 6. What I could not verify

- No source here is a *primary brand guideline*; the logo-placement ("lower-half / bottom-left") and recall figures (Blip +38%) are vendor/practice statements, directional not proven.
- Whether CLEO's **Chromium/CSS pipeline** can reproduce every mechanism (angled text baselines, riso/photocopy texture, a staged scene) is a **runtime question for Archimedes/Frontline** — not verified here.
- The deep project pages of Behance/Dribbble/ArtStation/Pinterest were **not** opened (account/JS-gated); a logged-in second pass could quote specific posters. This brief deliberately does not invent them.
- The exact **2026 pastel/hex or font choices** the sources imply are examples, not specs.

*End of RESEARCH-poster-design-patterns.md.*
