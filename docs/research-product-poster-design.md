# CLEO — Research: how real product/ad posters are designed

- **Document ID:** `CLEO-DOC-RESEARCH-POSTER-DESIGN-001`
- **Owner:** Research Guy (Researcher)
- **Date:** 2026-10-19
- **Status:** Research brief for Pawan / Pixel / Archimedes. **Docs only — no backend code, no server, nothing committed to git.**
- **Question (Pawan):** look at how product/ad posters are actually designed across the supplied platforms and blogs — composition, typography, colour, imagery/staging, badges/CTA/price, trends — then say how CLEO can automate it.
- **Source list consumed:** `docs/research-product-poster-sites.md` (5 categories).
- **Companion docs read:** `docs/DESIGN-poster-templates-v1.md`, `docs/ARCHITECTURE-render-v2.md` §8, `docs/poster-input-spec.md`.
- **Method / limits:** findings come from the public pages, search-result pages and vendor/docs pages reachable **without a logged-in browser**. The major portfolio networks (Behance, Dribbble, ArtStation, Pinterest) are largely account- or JS-gated for deep case-study pages; there I could read the *result listings, titles, tags and any text that rendered* but not reliably open every project. Every such limitation is flagged in §1 and §7. **No quote or page here is invented**; where I could not open a source I say so.

---

## 0. Answer first (the one-paragraph version)

Real commercial product posters converge on a small, learnable set of mechanisms: **one dominant element**, a **two-distance type scale** (huge hook vs small detail, with little in between), **high-contrast restrained palettes with a single accent reserved for the hook**, **deliberate negative space**, a **grounded product** (contact shadow + reflection, staged in a scene far more often than cut on white), a **badge taxonomy** (discount / new / sold-out / pre-order) anchored to a corner, and a **price hierarchy that inverts normal reading order** (sale price bigger and bolder than the struck-through original). The 2026 trend layer on top of that is **expressive/oversized type, tactile "anti-AI" texture (grain, riso, photocopy), saturated maximalist colour, zine/collage overlap, and exposed grids**. CLEO already has the right *skeleton* — six archetypes, a token system, reserved-region slots, a factor→knob layer — and it already encodes the "single focus / controlled grounds / grounded shadow" half of the craft. What it is **missing** is mostly the *content-and-staging* half: scene staging beyond a cut-out on a ground, a real badge/price system, texture/kinetic type registers, brand colour *pair duos*, a logo placement rule, and a small multi-purpose output set. Section 3 names each gap; §4 splits what is deterministic rules vs what genuinely needs a model.

---

## 1. Cross-platform findings, by the 5 source categories

Legend for coverage: **[read]** = I opened and read real content; **[listing]** = only the search/result listing (titles, tags, counts) rendered, project pages were login/JS-gated; **[gated]** = could not obtain real content; **[none]** = no usable result returned.

### 1.1 Major portfolio & creative networks

| Site | Coverage | What I actually saw |
|---|---|---|
| **Behance** | [read] (2 galleries) + [listing] | The Uniqlo poster series (https://www.behance.net/gallery/52111461/Uniqlo-Poster-Design) is a clean case of **concept-driven product marketing posters**: series 1 turns each store's local initial ("Ю", "Y") into the hero graphic to signal global presence; series 2 dresses film characters in the same basics under one slogan ("The Foundation that Matters"). A second gallery, *Premium Product Poster Design* (https://www.behance.net/gallery/225958383/Premium-Product-Poster-Design), explicitly sells "creative poster designs for watches, perfume, shoes, headphones and AirPods — ideal for e-commerce and digital marketing", and *Product Poster Designs* (https://www.behance.net/gallery/221118751/Product-Poster-Designs) tags e-commerce / social post / advertising. Search result pages (e.g. `/search/projects/product%20layout`) confirm the dominant recurring **categories: advertising, packaging, print, brochure, brand identity, social post**. |
| **Dribbble** | [listing] | Tag pages `/tags/product-poster` (196 designs), `/tags/product-post`, `/tags/social-media-post-design`, `/tags/marketing-poster`, `/search/poster-ad` show the **social-ad vocabulary**: "Luxury Product Poster Design — Premium Advertising Concept", "Nike Air Force Poster concept", "Eco-Glide — Sustainable Drone Product Poster Design", "Golden Nectar — Product Manipulation Ad Design", "Wireless Earphone Social Media Post Banner/Poster", "Skincare product poster design new". Recurring tags: *high contrast, minimalism, product manipulation, 3D, retro, typography*. |
| **ArtStation** | [listing] (project pages gated) | Titles confirm the **high-end 3D render / product-visualisation** register: "Estee Lauder — 3D Product Visualization (Cinema 4D + Redshift)" (https://www.artstation.com/artwork/eaAZn3), generic "3D Product Visualization" (https://www.artstation.com/artwork/3Eo3EJ), "Airplane Seat 3D Product Rendering for U.S." (https://www.artstation.com/artwork/6LWXVV), and a "FREE 3d product promotion scene" resource (https://www.artstation.com/marketplace/p/JwvWq/free-3d-product-promotion-scene-blender-2-79-3-5). A Titanic-ad breakdown (https://haroldobraga.artstation.com/projects/v2YYda) lists the discipline pillars explicitly: **lighting, layout, textures, lookdev, rendering, composition**. |
| **Coroflot** | [none] | No usable result returned in this pass; not accessed. |
| **Krop** | [none] | No usable result returned in this pass; not accessed. |

**Takeaway for the network category:** the *portfolio* half is dominated by two registers — **concept-led brand posters** (one big idea, disciplined typography; Behance) and **social-ad product posters** (product manipulation, 3D, strong contrast; Dribbble) — with ArtStation adding a **Cinema4D/Blender-render craft layer** (lookdev, lighting, staging) that the cheaper workflows fake with shadows.

### 1.2 Mockup & product-presentation galleries

| Site | Coverage | What I actually saw |
|---|---|---|
| **Mockey AI** | [read] | The richest accessible "how it is built" source of the whole list. 30,000+ templates across 60+ product categories (apparel, print, packaging, tech, jewelry, home, seasonal); workflow = pick template → upload PNG/JPG/WEBP → browser editor → export watermark-free. Named mechanisms: **Warping** (fit a design round a 3D surface), **Multi Shot** (auto front/back/side/close-up angle set), **AI Photoshoot** (place the design in AI-generated scenes), **Custom Mockup** (any uploaded product, editable shadows/highlights), **Mockup Collection** (a whole set in *consistent style, lighting and background*), 3D + video mockups. (https://mockey.ai/mockups, /product-mockups, /about-us, /llms.txt) |
| **Mockup Cloud / Mr. Mockup / Creatoom** | [none]/[gated] | No usable content returned; not accessed. |
| **Freepik** | [read] (catalogue) | Poster/template catalogue (https://www.freepik.com/templates/posters, /psd/poster) — editable PSD/vector poster templates; Freepik (now "Magnific") also runs an **online mockup editor** that applies designs to pre-built scenes/3D mockups (Envato vs Freepik comparison, https://elements.envato.com/learn/envato-vs-freepik). |
| **Creative Market** | [read] | Poster template marketplace (https://creativemarket.com/templates-themes/print/posters, 1,718 products) whose own copy names the mechanism value: templates "ensure a **balanced layout, readable typography, and effective use of visual hierarchy**" and let non-designers stay "visually coherent". |
| **Envato Elements / GraphicRiver** | [read] | GraphicRiver's "product poster" set (https://graphicriver.net/product+poster-in-graphics, 6,032 assets) shows the **offer-poster genre** by name: "Great Discount Advertisement Poster", "Discount Product Offer Flyer/Poster", "Hemp Product Poster Template". Envato's trend piece (https://elements.envato.com/learn/creative-trend-predictions) names anti-design, Y2K/vintage and dark-mode as the template-selling trends. |
| **Mockup craft guidance** | [read] | Two vendor guides give the *rules* behind realistic mockups: Mock It (https://mock-it.co/mockups/10-common-mockup-mistakes-and-how-to-avoid-them) — one **global light source**, cast shadows at **20–40% opacity under fabric / 20–50% generally**, highlight on lit edges, inner shadow for contours, correct scale (300 DPI); and Prodigi (https://www.prodigi.com/blog/ai-mockup-generator) — contextual shots beat white-background shots, and the *reliable* pipeline is **hand-posed, well-lit 3D render → then drop into an AI scene**, not pure generation. Vorla (https://www.vorla.ai/product-staging) and GoStudio (https://www.gostudio.ai/integrate-product) both describe the same recipe: **keep the product exact, rebuild only the surface + props + lighting, add a contact shadow and a floor reflection matched to the scene's light**, with scene "families" (Studio / Kitchen / Nature / Desk / Festive; straight-on vs flat-lay). |

**Takeaway:** the mockup ecosystem has already **productised the exact mechanisms** CLEO needs — scene families, contact shadow + reflection, global-light consistency, multi-angle shot sets, and "collections" that hold style/lighting constant across a range. That is a direct blueprint for CLEO's §5 product compositing.

### 1.3 Curated design galleries & moodboards

| Site | Coverage | What I actually saw |
|---|---|---|
| **Designspiration** | [read] | Saved-item pages expose the mechanism directly: a "Typography Poster Composition" save (https://www.designspiration.com/save/58080414210), and a Helvetica/Hustwit **Experimental Jetset** save (https://www.designspiration.com/save/17741399478046) tagged *#grid #typography*. Crucially each save also exposes the **extracted colour palette** (hex chips) — i.e. designers index posters by 5-colour palettes. |
| **Savee** | [read] | Saves show the **grid/Swiss-minimal** current: "A4 Swiss Grid System for InDesign" (https://savee.com/i/eVKXd7x/), "10 Poster Design Ideas" (https://savee.com/i/lUTBt2x/). Inspiration Grid's profile of Savee (https://theinspirationgrid.com/editorial/inspiration-without-the-noise-is-savee-the-new-pinterest) confirms the product features that matter for a **moodboard-to-CLEO** pipeline: each image carries its **source, extracted colour palette and AI tags**, and you can search **by keyword, by colour, or by uploading an image**. |
| **Inspiration Grid** | [read] | https://theinspirationgrid.com/ — daily multi-discipline feed (Graphic Design, Art, Fashion & Beauty, Photography). |
| **Muzli** | [read] | The Muzli poster-inspiration editorial (https://muz.li/inspiration/poster-design-inspiration/) states the poster fundamentals in one place: "**high contrast, a single dominant element, readable typography at distance**"; the most-viewed posters share "an immediate visual idea that communicates in under two seconds at 10 meters"; and **two reading distances justify two type sizes — often 80–140pt headline vs 10–14pt supporting, with very little middle ground**. |
| **Pinterest** | [gated] | No usable content returned (login-gated for this method). Flagged. |
| **Niice / Abduzeedo** | [none] | No usable content returned; not accessed. |

**Takeaway:** the moodboard layer is not just inspiration — it is a **structured dataset** (image → palette → tags → source). Savee/Designspiration effectively expose a "search by colour / by image" API-shaped surface. That is directly relevant to CLEO's "moodboard_keywords" input.

### 1.4 Branding & packaging blogs

| Site | Coverage | What I actually saw |
|---|---|---|
| **The Dieline** | [read] + [gated deeper] | The BIS! ice-cream case (https://thedieline.com/bis-is-a-theatrical-take-on-ice-cream-packaging) is a packaging **built *as* a poster**: three "poster-like, choreographic, hyper-realistic compositions", with the back-of-pack "designed to resemble … the poster of a play, announcing each gelato and its flavour", plus a naming/identity language ("Bis!", "Bravo! Encore!") — i.e. **identidentity + type + imagery carry one theatrical concept**. Home page and Glenfiddich rebrand are readable; full case studies are behind Dieline Pro. |
| **Mindsparkle Mag** | [read] + [gated] | `/creative/poster` category and case studies; FOLIO Coffee (https://mindsparklemag.com/designs/folio-coffeepackaging) is a clean recent example — **"confident typography with expressive illustrations"** as a flexible system across cups, menus, storefronts and lifestyle applications. Top-10 lists index "New Poster Design", "Typography", "Packaging", "Editorial". Some Pro/Plus content gated. |
| **BP&O** | [read] + [gated] | The best *analysis* source accessible here. Vans (Accept & Proceed) (https://bpando.org/2026/08/11/vans-skateshoes-rebrand-accept-proceed): **two weights of one grotesque (Fann) for hierarchy**, a contrasting tertiary display (Pitch) for personality, a **neutral palette (beige/black/white) with one letterbox-bright accent (Vans red)**, and illustrations/icons that "anchor the entire brand" while letting each comms piece differ. St Paul's Cathedral (Pentagram) (https://bpando.org/2026/04/28/st-pauls-cathedral-by-pentagram): an **off-kilter typographic detail** as the memorable device, and colour kept to **discrete duos** (red-on-pink, duck-egg-on-navy, maroon-on-pillar-box-red) drawn from the building. Going (https://bpando.org/2023/05/30/branding-travel-company-going): **green-dominant palette with orange/blue/purple accents**, a reverse-loop logomark, spherical warping unifying type + photography. BP&O Plus is £6/mo. |
| **Packaging of the World** | [none] | No usable content returned; not accessed. |
| **Visual Journal / The Design Blog / Design You Trust / Brand New** | [none] | No usable content returned; not accessed. |

**Takeaway:** the branding-blog layer supplies the **system** instincts CLEO's archetypes need: one workhorse family used in two weights for hierarchy, one characterful accent face, a neutral base with a single saturated brand accent, and colour disciplined as **duos** rather than a flat set.

### 1.5 Specialized typography & poster archives

| Site | Coverage | What I actually saw |
|---|---|---|
| **Fonts In Use** | [read] | The archive's own index (https://fontsinuse.com/about) is a quantitative map of the field: it indexes **Posters/Flyers (6,185), Packaging (2,639), Social Media (1,310), Object/Product (1,228)**, and its most-used faces are **Helvetica (1,534), Futura (1,244), Univers (659), Akzidenz-Grotesk (442), Neue Helvetica (422), News Gothic (394), Suisse Int'l (371), Times New Roman (357)** — a blunt confirmation that commercial posters live on a handful of grotesques + Futura + a few serifs. A *Billboard* magazine entry (https://fontsinuse.com/uses/47994/billboard-magazine-2021) documents a **multi-face editorial system** (Flecha display + Acumin/Heroic Condensed/Neue Haas/Circular). The **Poster Bodoni** entry (https://fontsinuse.com/typefaces/7370/poster-bodoni) shows the display-serif lineage (Poster/Ultra Bodoni) used across record covers and event posters. |
| **General poster-font guidance** | [read] | madegooddesigns "Fonts for Posters" (https://madegooddesigns.com/fonts-for-posters/) names the workhorses and their roles: **Bebas Neue** (tall condensed, "single-word or short-phrase headlines"), **Impact** ("extremely heavy … designed specifically for headlines and advertising"), **Futura Bold** (modern, precise), **Abril Fatface** (extreme stroke contrast = luxury/drama, single display weight by design), **Cooper Black** (rounded, warm/nostalgic), **Trajan** (the film-poster default). Key rule stated there: **one decorative font per poster is almost always enough.** |
| **Typographic Posters / Poster Poster** | [none] | No usable content returned; not accessed. |

**Takeaway:** the type archive gives CLEO a **short, defensible face list + role mapping**, and confirms the discipline "one display face does the shouting, everything else stays quiet" — exactly the rule already written into `DESIGN-poster-templates-v1.md` §2.

---

## 2. The recurring design mechanisms (the catalogue)

The findings below are the cross-platform mechanisms, each with its source. "Already in CLEO" points at `DESIGN-poster-templates-v1.md` / `ARCHITECTURE-render-v2.md` §8.

### 2.1 Layout archetypes & grid / negative-space habits
- **One dominant element per poster** (headline, product, or a bold image); two competing foci cancel out. (Adobe Express, https://www.adobe.com/express/learn/blog/poster-layout-design; madegooddesigns, https://madegooddesigns.com/poster-design-guide/; Muzli, https://muz.li/inspiration/poster-design-inspiration/.) — *Already in CLEO:* §2.3 hierarchy rule 1.
- **Three-level hierarchy: hook → context → detail.** Level 1 largest/dominant; level 2 explanatory; level 3 the fine print. (Adobe Express, ibid.) — *Already in CLEO:* type scale + slot roles.
- **Underlying grid even for expressive work**; alignment and a shared edge make a design "intentional". (madegooddesigns guide; Savee "A4 Swiss Grid System", https://savee.com/i/eVKXd7x/; Designspiration Experimental Jetset, https://www.designspiration.com/save/17741399478046.) — *Partial in CLEO:* reserved-region boxes give alignment but there is **no visible grid device** (see gap G3).
- **Deliberate negative space / "let it breathe".** (Adobe Express; madegooddesigns; academic poster guides: ~40% graphics / 20% text / 40% white space, https://research.uams.edu/scicom/wp-content/uploads/sites/6/2026/01/poster-guidance_SRD_2026.pdf.) — *Already in CLEO:* the airy/regular/compact `--density` knob and the spacing scale.
- **Asymmetry / controlled chaos / zine-editorial layouts** as the 2026 counter-reaction to the "AI-default" flat look. (Adobe 2026 trends, https://www.adobe.com/express/learn/blog/design-trends-2026; Fontfabric 2026, https://www.fontfabric.com/blog/10-design-trends-shaping-the-visual-typographic-landscape-in-2026/; madegooddesigns 2026, https://madegooddesigns.com/graphic-design-trends-2026.) — *Already in CLEO:* `bold-editorial`, `split-diagonal`, `neo-brutalist` encode asymmetry.
- **The squint / thumbnail test** — shrink to thumbnail; if you can't tell the subject and where to look, contrast is too weak. (madegooddesigns guide.) — *Not in CLEO.*

### 2.2 Typography
- **Two reading distances → two type sizes**, with little middle ground (Muzli: headline 80–140pt vs supporting 10–14pt). Commercial-clearest version: **billboard rule — ~1 inch of letter height per 10 feet of viewing distance; 7–8 words max; sans-serif with thick strokes**. (Muzli, ibid.; Blip, https://www.blipbillboards.com/blog/visual-advertising-techniques-and-how-to-use-them-on-billboards.) — *Already in CLEO:* display 9.5–13 vmin vs subtext 2.2–2.8 vmin (a ~4× gap).
- **One workhorse family in two weights for hierarchy + at most one characterful accent face.** (BP&O Vans; madegooddesigns fonts.) — *Already in CLEO:* §2.2 pairings.
- **Display serifs and ultra-condensed heavy sans are the poster standard**; the face list is short and stable (Helvetica/Futura/Univers; Bebas/Impact/Abril Fatface/Cooper/Trajan). (Fonts In Use index; madegooddesigns fonts.) — *Partial in CLEO:* CLEO's four bundled faces cover editorial/premium/retail/technical but **no ultra-condensed "Impact/Bebas" or fat-display "Abril/Cooper" register** (gap G4).
- **Expressive/oversized/variable type as the 2026 headline trend** — letters that stretch, shrink, overlap, wave; type as "main character". (Adobe 2026; weandthecolor 2026, https://weandthecolor.com/design-forecast-2026-color-palettes-typography-youll-see-first/205925; Fontfabric 2026; madegooddesigns 2026.) — *Not in CLEO* beyond weight/scale knobs.
- **Uppercase labels always carry positive tracking; display sizes tighten.** (madegooddesigns fonts; Digifist badge spec: uppercase + letter-spacing 0.14rem, https://www.digifist.com/en/help-center/documentation/theme/release/custom-badges.) — *Already in CLEO:* §2.3/2.4.

### 2.3 Contrast
- **Strong text/background contrast is non-negotiable insurance** because posters are seen at distance and in bad light. (madegooddesigns guide; Blip.) — *Already in CLEO:* the contrast law + scrims (§1.3, §5).
- **High-contrast colour pairs measurably lift recall** (black-on-yellow cited at +38% recall). (Blip, ibid.) — *Partial in CLEO:* contrast is enforced for legibility, but there is **no recall-oriented "loud pair" register** (gap G6).

### 2.4 Imagery / staging / mockup style
- **Grounded product: contact shadow + ambient pool + floor reflection**, all lit from one global source. (Mock It, https://mock-it.co/mockups/10-common-mockup-mistakes-and-how-to-avoid-them; Vorla, https://www.vorla.ai/product-staging; GoStudio, https://www.gostudio.ai/integrate-product.) — *Already in CLEO:* §5 grounded contact + pool shadow + grade + rim light.
- **Staging in a scene (surface + props + matched light) beats a cut-out on white**, and contextual images are reported to convert far better. (Prodigi, https://www.prodigi.com/blog/ai-mockup-generator; Vorla; Atelio, https://atelio.xyz/product-staging-ai; ImagineImageAI, https://imagineimageai.com/product-photography.) — *Missing from CLEO:* staged scene layer (gap G1).
- **Keep the product exact; change the world around it** — "shape, colour, material, label and logo text come through unchanged". (Vorla; Atelio; ImagineImageAI.) — *Already in CLEO:* product cutout partial, but no scene.
- **Multi-angle shot sets and "collections" that hold style/lighting/background constant.** (Mockey AI, https://mockey.ai/product-mockups.) — *Missing from CLEO:* only `media-single/duo/multi` tiles.
- **The 2D-graphic × 3D-photo "wall-break" overlap** — the subject/product physically overlaps a graphic panel; shapes bleed across the seam; text sits with 3D depth behind/over the subject. (Recurring in current AI-ad prompt libraries, e.g. https://makeimg.ai/ja-JP/explore/2026316195977146728 and https://wan2-7ai.com/image-prompts/muted-editorial-brand-grid ("sandwich effect").) — *Already in CLEO:* `split-diagonal` is the closest, but the product does not overlap the copy panel.
- **Muted editorial grid: 2×2 grid, matte flat colour blocks with zero gradients, one balancing prop, soft diffused light, no harsh shadows.** (https://wan2-7ai.com/image-prompts/muted-editorial-brand-grid.) — *Not in CLEO* (CLEO's grounds are gradients/vignettes, deliberately anti-flat).

### 2.5 Badge / CTA / price conventions
- **Badge taxonomy**, not a single discount tag: **custom / discount / sold-out / pre-order**, positioned start or end, discount badge default **#EF2D2D on white**, uppercase, 1–3 badges maximum. (Digifist, https://www.digifist.com/en/help-center/documentation/theme/release/custom-badges.) — *Partial in CLEO:* only `discount_tag` on the `badge` slot.
- **Badge placed top-left of the product image; price hierarchy inverted** — sale price larger and bolder, original price **muted grey, struck through**; savings callout in green/bold; **countdown digits in block-shaped boxes**. (GrowthSuite, https://www.growthsuite.net/questions/how-do-color-psychology-and-design-affect-discount-conversion-rates.) — *Missing from CLEO:* no was/now price pair, no timer, no savings callout (gap G2).
- **Discount colour psychology:** red = urgency/flash, orange = CTA/save, green = savings, yellow = "best value", black = premium. (GrowthSuite, ibid.) — *Partial in CLEO:* `--accent` is single and brand-bound.
- **CTAs:** primary action prominent above the fold, high contrast, **one clear CTA (competing CTAs dilute)**, first-person/benefit copy, urgency microcopy; on mobile a **sticky/persistent CTA lifts add-to-cart 6–15%**. (CrazyEgg, https://www.crazyegg.com/blog/high-converting-cta-buttons; Metricuno, https://www.metricuno.com/product-page-ux; webtwizz, https://webtwizz.com/blog/ecommerce-website-design-best-practices.) — *Partial in CLEO:* `--cta-style` pill/block/text; no rule that exactly one CTA leads.
- **Discounts shown repeatedly, close to the price, at every stage.** (NN/g, https://www.nngroup.com/articles/communicating-discounts.) — *N/A to a static poster*, but it justifies a *dedicated* price block.
- **The functional checkout skeleton** (headline → subheadline → hero image → CTA → trust → product name/price) is the same hierarchy posters use, minus the checkout. (ThriveCart, https://thrivecart.helpscoutdocs.com/article/402-editor-2-0-design-tips-tricks-build-better-pages-faster.) — *Already in CLEO:* slot roles map onto it.

### 2.6 Colour strategies
- **Restraint: one or two harmonious colours, subtle background, one accent reserved for the hook.** (Adobe Express; madegooddesigns guide; academic guide, https://www.uoguelph.ca/ib/sites/uoguelph.ca.ib/files/public/Creating%20an%20Effective%20Scientific%20Poster.pdf.) — *Already in CLEO:* single `--accent`.
- **Colour as discrete *duos* rather than a flat set** (red-on-pink, duck-egg-on-navy). (BP&O St Paul's.) — *Missing from CLEO* (gap G5).
- **Neutral base + one saturated brand accent.** (BP&O Vans.) — *Already in CLEO.*
- **2026 palette direction:** warm neutrals/reddish-browns and deep plum, plus **maximalist saturated** as the counter-trend; gradients-as-default are "out". (weandthecolor 2026; madegooddesigns 2026; Adobe 2026.) — *Partial:* CLEO's tonal-mesh/vignette is more restrained than the maximalist pole.

### 2.7 Current trend signals (2026)
- Expressive/oversized/variable type as the main character. (Adobe 2026; weandthecolor 2026; Fontfabric 2026.)
- **Tactile "anti-AI" texture** — grain, riso/photocopy, hand-made marks, imperfection as strategy. (madegooddesigns 2026; Adobe 2026; Fontfabric 2026.)
- **Bold maximalist colour** and unexpected pairings. (madegooddesigns 2026; Adobe 2026.)
- **Kinetic/motion type**, scroll-activated. (weandthecolor 2026.)
- **Retro/analog revival** referencing process (screen-print misalignment) rather than copying aesthetics. (Fontfabric 2026; Envato trends.)
- **Neo-brutalism** with monochrome + exposed grid, no gradients; **anti-design** (broken grids, clashing colour). (weandthecolor 2026; Envato trends.)
- **The grid returns as a visible character**, and **heritage as a design engine**. (Fontfabric 2026.)
- **The unifying theme: human authorship — work that looks made by a person, not generated by default.** (madegooddesigns 2026; Creative Bloq, https://www.creativebloq.com/design/fonts-typography/the-one-design-trend-i-want-to-see-more-of-in-2026.)

---

## 3. Mapping to CLEO's six archetypes and six factors

### 3.1 Per-archetype: what it encodes vs what it is missing

**1. `bold-editorial` (editorial)**
- *Encodes:* oversized Playfair headline, thin hairline rule, off-kilter eyebrow, product breaking the top-right corner, vignette ground, magazine-cover serif-authority pairing. Matches the "concept-led brand poster" register (Behance Uniqlo; Dieline BIS! poster-as-packaging) and the Fonts-In-Use editorial multi-face system.
- **Missing (named gaps):**
  - **G-e1 — Tactile ground register.** No riso/grain/photocopy texture beyond the optional 3–4% grain; 2026 editorial is explicitly tactile (madegooddesigns 2026; Fontfabric 2026).
  - **G-e2 — Display-face range.** Only Playfair; no ultra-condensed heavy display (Bebas/Impact register) or fat-display (Abril/Cooper) for the louder editorial briefs (madegooddesigns fonts).
  - **G-e3 — Heritage/process device.** No systematic "reference an archive form" device (Fontfabric 2026), even though the content often calls for it.

**2. `minimal-premium` (premium)**
- *Encodes:* centred stack in a hairline inner frame, huge whitespace, single thin accent rule, CTA as underlined text link, near-monochrome ground. Matches Savee/Swiss-minimal and BP&O "neutral base + one accent".
- **Missing:**
  - **G-m1 — Visible grid device.** Minimal-premium has whitespace but no *exposed* grid/ticks; the Swiss current makes the grid a character (Savee A4 Swiss; Fontfabric 2026).
  - **G-m2 — Colour duos.** No disciplined colour-pair system (BP&O St Paul's duos) — premium posters often pair two close tones deliberately; CLEO has one accent only.
  - **G-m3 — Type-as-image.** No "huge type alone as the composition" mode (Muzli; Cinematypographic posters), which is the premium minimal's strongest move.

**3. `product-hero` (product)**
- *Encodes:* product is the poster, spotlight beam + reflected ground, headline above / subtext below, badge side tab, contact + pool shadow + rim light.
- **Missing:**
  - **G-p1 — Staged scene layer.** Product floats on a coloured ground; real work stages it on a surface with props and matched light (Vorla/GoStudio/Atelio; Prodigi) or in an AI scene (Mockey AI Photoshoot). This is the single biggest realism gap.
  - **G-p2 — 2D/3D wall-break overlap.** No overlap of product with a graphic panel (the current AI-ad signature).
  - **G-p3 — Scene families.** No notion of Studio/Kitchen/Nature/Desk scene sets or straight-on vs flat-lay framing (Vorla).

**4. `split-diagonal` (dynamic)**
- *Encodes:* diagonal accent panel, copy on the solid side, product straddling the seam, mono label riding the diagonal.
- **Missing:**
  - **G-s1 — Type riding the seam.** Copy stays axis-aligned; the energetic current stacks type *at dynamic angles mirroring the subject's pose* (Creative Bloq; Muzli). "Riding the diagonal" is claimed but not type-angled.
  - **G-s2 — Layered collage / sandwich.** No true cut-out layering with background shapes (wan2-7ai "sandwich effect"); CLEO composites product over panel but does not interleave.
  - **G-s3 — A second graphic device.** One wedge only; current dynamic work mixes arcs, slashes and blocks (makeimg.ai; neon-stadium cookbook).

**5. `sale-urgency` (sale)**
- *Encodes:* marquee strips, starburst discount badge, big price block, bold full-width CTA, mono digits.
- **Missing:**
  - **G-u1 — Was/now price pair + savings callout.** No struck-through original price or "You save X" (GrowthSuite) — the highest-signal sale mechanism.
  - **G-u2 — Countdown/block-digit timer.** No urgency timer (GrowthSuite).
  - **G-u3 — Full badge taxonomy.** Only a discount badge; no New / Sold-out / Pre-order / Bestseller (Digifist).
  - **G-u4 — Badge placement rule.** No fixed corner anchor (Digifist: top-left of product).

**6. `neo-brutalist` (brutalist)**
- *Encodes:* 3px black borders, hard offset shadow blocks, mono uppercase labels, grid ticks, electric accent, flat ground + optional grain.
- **Missing:**
  - **G-b1 — Exposed-grid system.** Grid ticks exist but not a full visible modular grid/labels (Fontfabric 2026; weandthecolor 2026).
  - **G-b2 — Photocopy/riso register.** No photocopy/zine texture option (Fontfabric 2026).
  - **G-b3 — Anti-design clash.** No deliberate broken-grid / clashing-colour mode (weandthecolor 2026; Envato).

**Cross-archetype gaps**
- **G-x1 — Logo placement rule.** No rule for where the logo lands; best practice observed is **lower half / bottom-left** (Spotify on billboards, Blip) — CLEO places logo top-left/right by convention only.
- **G-x2 — Output set / thumbnail variant.** No "studio hero / lifestyle / campaign visual (room for message) / store thumbnail" set (ImagineImageAI) and no enforced squint/thumbnail legibility check (madegooddesigns).
- **G-x3 — Brand colour pairing discipline** (see G-m2) and **one-accent-for-the-hook** rule across all archetypes.
- **G-x4 — Scene/staging is archetype-global**, not just product-hero: every archetype with a product benefits from surface + props.

### 3.2 Per-factor: what the factor layer moves vs what it misses
Factors are ARCH §8.2; "moves" = knobs it already drives (DESIGN §10.3).

| Factor | Already moves | Missing (named) |
|---|---|---|
| **1 Campaign goal** | `ground-*`, `--accent-strength`, `--badge-display`, `--cta-style`, `--density`; goal→template vote | **G-f1a** no price/was-now or savings treatment, **G-f1b** no countdown, **G-f1c** no badge taxonomy (New/Pre-order), **G-f1d** no multi-CTA suppression rule |
| **2 Audience segment** | `--density`, `--cta-style/weight`, `--product-scale`, `--type-scale` | **G-f2a** no colour-duo / one-accent-hook rule, **G-f2b** no persona/scene staging tied to audience, **G-f2c** no copy-length/reading-distance adaptation beyond scale |
| **3 Tone & mood** | `--spotlight/vignette-strength`, `ground-*`, `--grade-strength` | **G-f3a** no texture register (riso/photocopy/grain beyond `ground-grain`), **G-f3b** no kinetic/angled-type register, **G-f3c** no "heritage/process" or "maximalist" tone mapping |
| **4 Platform & ratio** | `ratio-*` reflow, `--type-scale`, `--product-scale`, `--density` | **G-f4a** no viewing-distance rule (billboard 1in/10ft), **G-f4b** no enforced thumbnail/2-second legibility check, **G-f4c** no two-distance type rule as an assertion, **G-f4d** no platform-UI-aware CTA/sticky analogue |
| **5 Image count & shape** | `media-*`, `shape-*`, `--product-scale`, `--shadow-strength` | **G-f5a** no staged scene/surface/props, **G-f5b** no multi-angle shot set, **G-f5c** no flat-lay vs straight-on framing, **G-f5d** no scene-family selection |
| **6 Brand kit** | none (hard constraint by design) | **G-f6a** no colour-pair "duos" discipline, **G-f6b** no logo placement rule, **G-f6c** no brand-accent "reserved for the hook" enforcement |

---

## 4. Automatable vs needs-a-model

**Deterministic (rules / injected CSS vars / template knobs — no model needed).** These are all expressible today as either hard CSS, token maths, or bounded knob enums, and can be unit-tested:

1. **Hierarchy & type scale** — the two-distance ratio, display:subtext ≥ 2.5×, uppercase tracking, tightening display leading. *Already a rule; add a **squint/thumbnail assertion** (render at 128px, assert contrast of the dominant element).* (§2.1–2.2)
2. **Contrast law, scrims, safe zones** — already deterministic. (§2.3)
3. **Grounded product stack** — contact ellipse + pool + grade + rim, with global-light consistency and shadow opacity bands (20–50%; fabric 20–40%). *Pure CSS/token work; a **shadow-opacity cap** and **single global light angle** are new constants.* (§2.4)
4. **Badge system** — a **fixed badge taxonomy** (discount / new / sold-out / pre-order), fixed **corner anchor (top-left)**, uppercase + tracking, max 1–3 badges, discount default red. *Enums + CSS.* (§2.5)
5. **Price hierarchy** — was/now: sale price `font-weight:800`, original muted grey + line-through, savings callout in green/bold, digits in mono/block. *Deterministic once the two price fields exist.* (§2.5)
6. **Colour discipline** — one accent reserved for the hook; **colour-duo** pairing generated by a fixed rule (e.g. accent vs a 12%-shifted tone) rather than free mixing. *Token maths.* (§2.6)
7. **Ground/texture recipes** — the six `ground-*` recipes plus new **texture tokens** (`grain`, `riso`, `photocopy`) as bounded overlay opacity knobs. (§2.7)
8. **Logo placement rule** — bottom-left default with an override enum. (§2.7)
9. **Template selection & knob resolution** — already a deterministic rule table + seed (ARCH §8.2/8.3).
10. **The multi-purpose output set** — one deterministic derivation: same design plan rendered at hero / campaign (message room) / thumbnail crops with different safe areas.

**Needs a model (genuinely generative or judgement).** Keep these advisory and **validated against enums**, never able to raise:
1. **Scene/staging synthesis** — putting the exact product on a plausible surface with props and matched light. This is inherently image-to-image; use **staging providers/AI** (Mockey-style Photoshoot, GoStudio/Vorla) rather than rules. (§2.4, G-p1)
2. **Copy** — headline/subtext/CTA/badge wording and the value proposition (already Agent 1/2 territory).
3. **Moodboard-keyword → visual direction** — mapping "warm/earthy" or "gen-z/street" to a scene, palette and texture combination; the rule table gives defaults, the model handles the *specific* pairing when the brief is unusual. (§2.7)
4. **Which archetype for an ambiguous brief** — when the factor vote ties or the goal is unstated.
5. **The 2D×3D overlap composition** — deciding what interlocks where (wall-break/sandwich) requires a spatial judgement call; model-proposed, rule-validated (product stays inside reserved product region; copy stays inside its region; containment invariant holds). (§2.4, G-p2/G-s2)
6. **Trend-fitting a one-off** — e.g. "make it feel like a 2026 riso zine" is a taste call.

**Rule of thumb for CLEO:** anything that can be a **bounded enum, a token formula, or a CSS recipe** is deterministic; anything that must **synthesise pixels (a scene) or choose between tasteful options under a fuzzy brief** is model-assisted and must be clamped to the frozen manifest / knob contract.

---

## 5. Practical hooks for CLEO (concrete, non-binding)
These are pointers, not a spec — Pixel/Archimedes own the shape.

- **New deterministic knobs** (same injection channel as DESIGN §10, no new manifest key): `--badge-count`/badge-kind enum; `--price-frame` (was/now | single); `--texture` (none|grain|riso|photocopy) with `--texture-strength`; `--type-angle` (0 for baseline, bounded degrees for split/sale); `--logo-corner` enum; `--scene-prompt` (passed to a staging step, falls back to the current grounded cut-out).
- **New input fields already flagged in `poster-input-spec.md`** that unblock the biggest gaps: **discount/price** (#10) → price hierarchy + badge; **explicit CTA** (#11); **campaign goal** (#9) → badge taxonomy + texture register; **audience** (#12) → colour duos + scene.
- **A "poster set" derivation** instead of one image: hero / campaign / thumbnail, sharing one design plan.
- **A badge/price/logo conformance test** in the same spirit as the existing contract-conformance and geometry tests: assert exactly-one dominant element, badge corner, contrast, and logo in the safe zone.

---

## 6. Honest coverage summary
- **Depth (highest-signal, actually read):** The Dieline (BIS! case), BP&O (Vans / St Paul's / Going), Mindsparkle (FOLIO), Mockey AI (the fullest mechanism source), the mockup-craft guides (Mock It / Prodigi / Vorla / GoStudio), Fonts In Use (index + Billboard + Poster Bodoni), madegooddesigns (guide, trends, fonts), Muzli, Adobe Express/Threads, Savee/Designspiration/Inspiration Grid, GrowthSuite + Deals/CTA sources (NN/g, CrazyEgg, Metricuno, Digifist), and current AI-ad prompt libraries that name the 2026 composition devices.
- **Breadth (listing-level only):** Behance, Dribbble, ArtStation, Freepik/Creative Market/Envato — enough to characterise the register and the recurring tags/titles, not to quote individual projects.
- **Could not access (flagged, not guessed):** Pinterest and the deep project pages of Behance/Dribbble/ArtStation (account/JS-gated); Coroflot, Krop, Mockup Cloud, Mr. Mockup, Creatoom, Packaging of the World, Visual Journal, The Design Blog, Design You Trust, Brand New, Typographic Posters, Poster Poster, Niice, Abduzeedo (no usable content with a non-logged-in method). Dieline/B&O/Mindsparkle deep case studies are library-gated (Dieline Pro / BP&O Plus).
- **A gap in this method worth naming:** a logged-in browse of Behance/Dribbble/Pinterest would let a second pass quote specific posters. This brief deliberately does **not** invent them.

---

## 7. What I could not verify
- No source here is a *primary* brand guideline (e.g. Spotify's actual logo-placement rule); "logo lower half / bottom-left" is a billboard-practice recommendation (Blip), not a brand spec.
- The +38% recall (Blip) and "contextual images ×60% / conversion up to 94%" (Prodigi) figures are vendor-stated marketing numbers, not independently reproduced — treat as directional.
- Whether CLEO's Chromium/CSS pipeline can reproduce every mechanism (blend modes, angled text baselines, pinned overlays) is a **runtime question for Archimedes/Frontline**, not verified here.
- The mappings in §3 are my reading of CLEO's design docs against the sources; Pixel owns whether each "missing" mechanism is actually wanted v1 vs deferred.

*End of research-product-poster-design.md.*
