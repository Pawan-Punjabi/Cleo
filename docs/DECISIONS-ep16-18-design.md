# CLEO — Design-Contract Decisions for EP-16 / EP-17 / EP-18

- **Document ID:** `CLEO-DOC-DECISIONS-EP16-18-DESIGN-001`
- **Owner:** Pixel (Lead UI/UX Designer) — design side; OQ-4 routed separately to Archimedes/Frontline
- **Date:** 2026-10-19
- **Status:** Decision record. Docs only — no backend code, nothing committed.
- **Consumes:** `PRD-v1.md` §8.4 (OQ table, L598–608), EP-16 (L521), EP-17 (L553), EP-18 (L576); `DESIGN.md` (tokens, §1.2 radius register, §5 grounded compositing); `DESIGN-poster-templates-v1.md` §4/§4.2 (reserved regions, manifest slot model); `ARCHITECTURE-render-v2.md` §3.2 (slot.type enum), §3.3 (decorative non-slot layers), §8.5 (readback/audit); `RESEARCH-poster-design-patterns.md` §4 (Proposals 1–3).

> **Binding constraints honoured in this document**
> 1. **The `manifest.json` shape and the `slot.type` enum are frozen.** `slot.type ∈ {headline, subtext, product, badge, cta, disclaimer, logo}` — exactly seven values (DESIGN §4 L173; ARCH §3.2 L166).
> 2. **`canvas_layouts` element vocabulary is pinned** to those same seven types by the conformance gate (`backend/tests/test_contract_conformance.py:370–372`). ARCH §2.3 (L115) states the suite must remain byte-identical: *"If a change to `test_contract_conformance.py` ever becomes necessary, that is a signal the design drifted."*
> 3. **R-2 ruling (2026-10-18):** a `slots[]` box is the **reserved region at 1:1**, not a painted mirror. The authoring invariant is **containment** (painted edges inside the reserved box, `tol ≈ 0.004`, evaluated at 1:1 only) — DESIGN §4.2 L193–214, ARCH §3.2/§3.4.
> 4. **Decorative non-slot layers** (background art, furniture, scrims, secondary product tiles) are allowed, never enter `canvas_layouts`, and are **never audited** — ARCH §3.3 L178, §8.5 L440.
> 5. **Content can ride the injected custom-property channel** — `--disclaimer-text` is the precedent for injecting a *string* into a template (DESIGN §1.3 L67; ARCH §3.3 L188), so content is not limited to manifest slots.

Nothing in this document adds a `manifest.json` key or a `slot.type` value. Where a recommendation *would* require moving the frozen surface, that is called out explicitly under **"Flag to frozen contract"**.

---

## 0. Summary of recommendations

| OQ | Recommendation | Frozen-surface change? |
|---|---|---|
| **OQ-1** | **No new `price` slot.type.** The badge *claim* stays in the existing `badge` slot (bound to `discount_tag`, ≤25 chars, clamped); the was/now **price pair is a decorative non-slot layer** anchored in the badge cluster. | **No** |
| **OQ-2** | **Staged scene stays background-art-only** (decorative non-slot). The **product cutout stays exact**; **model-assisted product re-lighting is OUT of scope** for v1/v2. | **No** |
| **OQ-3** | **Bind only through the existing `variant_spec.discount_tag`** for the claim; carry the was/now pair as content through injected vars (`--price-*`), mirroring `--disclaimer-text`. **No new required `variant_spec` field.** Structured `badge_kind`/`price_was`/`price_now` are **optional additive** per the R6 precedent. | **No** |

**Bottom line:** all three resolve **without moving the frozen manifest/enum/conformance surface.** OQ-1 and OQ-3 keep every claim-bearing string on an audited, contract-pinned element; OQ-2 keeps the product faithful and the render deterministic. The only additions are (a) per-archetype **data** (reserved-region sizing, a decorative price layer) and (b) one **test-only** extension recommended to Inspector so the decorative price layer is held to the same safe-box discipline as copy.

---

## OQ-1 — Price treatment: dedicated `price` slot vs badge region vs decorative non-slot layer

**Question (PRD §8.4 L604):** Is a dedicated `price` slot (new `slot.type`) wanted, or should the was/now price pair reuse the `badge` slot region / ride as a decorative non-slot layer? Default if unanswered: decorative non-slot layer.

### Recommendation

**Do not add a `price` slot.type.** Split the feature by *nature of the content*:

- **The saving *claim* ("Save 30%", "Up to 30% off") stays in the existing `badge` slot**, typed `badge`, bound to `variant_spec.discount_tag` (≤25 chars, clamped — REQ-16.1 AC3). It is a copy element, so the Compliance Critic already audits it for contrast and safe zones (`check_platform_safe_zones`, ARCH §5.2).
- **The was/now *price pair* is a decorative non-slot layer** (`[data-price]`, sale-price heavier/larger + struck-through muted original — REQ-16.3 AC1), authored inside the archetype's price cluster and anchored within/near the badge reserved region. It never enters `canvas_layouts` (ARCH §3.3).

This is the hybrid the PRD already anticipates: REQ-16.3 AC2 explicitly offers *"the existing `badge` slot region **or** a decorative non-slot layer."* We take **both**, split by role: the claim on the audited slot, the pair as decoration.

### Rationale

1. **A new `slot.type` would break the conformance gate.** `test_contract_conformance.py:370–372` asserts every `canvas_layouts` element type is one of the seven. A `price` element fails it, and ARCH §2.3 (L115) declares a conformance change a *drift signal*, not a routine edit. The cost (moving DESIGN §4, ARCH §3.2 and the gate in lockstep) is not justified by the feature.
2. **Compliance follows the claim, not the numerals.** The truthful, falsifiable content is the **claim string** — that is what REQ-16.2 (Peregrine "rounds down, never overstates") governs and what a critic can check. Keeping it as the badge `discount_tag` puts it under the existing safe-zone + contrast audit. The struck-through original/sale numerals are a **presentational treatment**; as a decorative layer they may bleed and are not scored (ARCH §3.3), which is correct for retail-catalogue art.
3. **The archetype already budgets for it.** `sale-urgency` (DESIGN §7 #5, L266) is authored with a "starburst discount badge, big price/discount block" — the price cluster is the archetype's own furniture, not a new element class. `product-hero` uses a "badge as a side tab" (L264), a natural home for the badge-claim + pair.
4. **R-2 containment still governs the badge slot.** The badge slot is content-width with an anchored edge (DESIGN §4.2 L211). Enlarging the badge reserved region per archetype is **template data**, not a schema change, and the painted content (badge chip + any price cluster element the archetype marks as a slot) must remain contained (tol ≈ 0.004, 1:1 only). The decorative price pair is positioned in CSS relative to that cluster.

### Contract impact

- **Manifest shape / `slot.type`: unchanged.** Seven types, seven element kinds, gate untouched.
- **`canvas_layouts`: unchanged vocabulary.** The price pair is decorative and absent from `canvas_layouts`; only the `badge` element (the claim) is emitted.
- **Template data additions (allowed, non-contract):** (a) per-archetype badge reserved-region sizing to house the claim (+ pair cluster); (b) a decorative `[data-price]` layer in `style.css`/`template.html`.
- **Recommended test-only extension (Inspector, not a contract change):** extend the template-authoring invariant test (ARCH §9.1) so the **decorative price layer is checked to stay inside the ratio's copy-safe box** (DESIGN §3.2) — the price numerals are visually copy and must not drift into the 9:16 right rail (18%, X>82%) or the bottom band (20%). This closes the one compliance hole a decorative layer would otherwise open, without touching `canvas_layouts`.

### Flag to frozen contract

- **If, later, ProductMan/Pawan want the price pair itself audited as first-class content** (safe-zone + contrast scored, emitted to `canvas_layouts`), that **requires a frozen-surface move**: either a new `slot.type` (`price`) plus the matching conformance-vocabulary change, **or** a documented rule that decorative price layers enter the audit. Both are deliberate drift and must go through **Chief + Pixel** with the conformance suite updated in lockstep. **Not recommended for this epic.**

### What it unblocks

EP-16 REQ-16.1 (taxonomy render), REQ-16.2 (save calculator), REQ-16.3 (was/now pair) — all implementable with zero frozen-surface change.

---

## OQ-2 — Staged scene: background-art-only vs model-assisted product re-lighting

**Question (PRD §8.4 L605):** Does the staged scene stay background-art-only (decorative non-slot, no contract change), or is model-assisted product re-lighting in scope? Feasibility is OQ-4 (Archimedes/Frontline).

### Recommendation

**The staged scene stays background-art-only. The product cutout remains exact. Model-assisted product re-lighting is OUT of scope for v1/v2.**

The staging step rebuilds **only the world around the product** — surface, props, one-direction matched light, contact shadow, floor reflection (REQ-17.1 AC2; `RESEARCH §4 Proposal 2`) — and enters the template as **background art / a decorative non-slot layer** fed through `--bg-*` / scene art (ARCH §3.3, §8.5). The product slot's pixels are never regenerated.

### Rationale

1. **Product fidelity is non-negotiable in a commerce ad.** Re-lighting is image-to-image: it alters the product's pixels, risking changes to packaging, colour and legibility of the thing being sold. REQ-17.1 AC2 mandates the cutout stays **exact**. Aesthetic realism must not outweigh depiction accuracy.
2. **The render path is deterministic and offline** (ARCH §6.3, §7.5: no runtime egress, fixed flags, reproducible screenshots). A model re-light introduces a provider, a credential, non-determinism and network egress — breaking the parity baseline and the determinism test (ARCH §9.1).
3. **The contract already has a home for the backdrop.** Background art may bleed into platform bands and is never audited (DESIGN §3.2, ARCH §3.3). Adding the staged scene there is a **zero-contract** addition; copy still sits on a scrim so contrast never depends on the staged pixels (DESIGN §5.4, REQ-17.1 AC4).
4. **The existing grounded stack already sells the ground** (DESIGN §5: contact + ambient pool + colour grade + rim). Scene art adds the *world*; the compositing stack keeps the product seated and colour-integrated. Re-lighting is an optimisation on top, not a prerequisite for "shot, not pasted."
5. **Graceful degradation is trivial when the product is untouched:** staging unavailable → render today's grounded cut-out (REQ-17.1 AC5), no fallback risk to the product.

### Contract impact

- **Manifest / `slot.type` / `canvas_layouts`: unchanged.**
- **New inputs are additive at the request/state layer, not the render contract:** `scene` (family `{Studio, Kitchen, Nature, Desk, Festive}` + framing `{straight-on, flat-lay}`) and the existing `tone` factor (`poster-input-spec.md` #14) — no manifest key.
- **Scene family + light direction are a deterministic rule table** in the Art Director's factor→knob layer (ARCH §8.2.3 tone/§8.4), feeding `ground-*` / `--spotlight-strength` / `--grade-strength` and a decorative scene-art layer. No new injected-var surface is required beyond existing knobs.
- **OQ-4 dependency (Archimedes/Frontline, routed separately):** whether the Chromium/CSS pipeline can even *reproduce* staging pixels. If it cannot, the fallback is unchanged — today's grounded cut-out, plus at most a CSS-composed scene (surface gradient + prop SVGs); re-lighting stays out regardless.

### Flag to frozen contract

- **Model-assisted product re-lighting, if ever scoped (v2.x),** requires: (a) an explicit **product-exactness / claims policy** decision from ProductMan + Pawan; (b) a staging provider and its credential (via the secure credential flow when needed); (c) acceptance that it ends the deterministic/offline guarantee and the parity baseline. It does **not** inherently need a manifest change (it would alter the `product` slot's *pixels*, not its geometry), but it is a significant posture change and must go through **Chief + Pixel + Archimedes**. **Not in scope.**

### What it unblocks

EP-17 REQ-17.1 AC1–AC5 (scene families, rule-table selection, decorative background art, graceful degradation) with **no contract change**. REQ-17.2 (collections / constant light) stays deferred — it depends on Research Proposal 7 (output sets), out of scope.

---

## OQ-3 — Badge taxonomy & price fields: only `variant_spec.discount_tag`, or new `variant_spec` fields

**Question (PRD §8.4 L606):** Do the badge taxonomy and price fields bind only through the existing `variant_spec.discount_tag` (≤25 chars), or need new `variant_spec` fields?

### Recommendation

**Bind only through the existing `variant_spec.discount_tag` for the claim; carry the was/now pair as *content* through the existing injected custom-property channel; add no new required `variant_spec` field.**

- **Claim → `discount_tag` (existing, ≤25 chars, clamped).** The deterministic taxonomy (REQ-16.1 AC1–AC2) and the saving calculator (REQ-16.2) resolve to a **single bounded string** — "SALE", "NEW", "Save 30%", "Up to 30% off" — which is exactly what `discount_tag` is for (DESIGN §4.1 L185). REQ-16.1 AC3 clamps rather than rejects.
- **Price pair → injected content vars** (`--price-now`, `--price-was`, optionally `--price-claim`), the same channel that already carries `--disclaimer-text` (a content string) into templates (DESIGN §1.3 L67; ARCH §3.3 L188). This keeps the frozen `variant_spec` shape untouched.
- **Structured values are optional and additive only.** If the Art Director wants to persist the machine-readable result (for audit/debug), `badge_kind`, `price_was`, `price_now` may be added as **optional** keys following the R6 precedent (ARCH §0 L24). They are **not required** to render.

### Rationale

1. **`discount_tag` is the frozen binding** for the badge slot (DESIGN §4.1; ARCH §4.1 L220) and already carries the ≤25-char authoring bound (REQ-3.1 AC3). The taxonomy and calculator *produce* that string; nothing about rendering needs a new field.
2. **The variant-spec conformance assertion is subset-based** (`test_contract_conformance.py:354–361` checks documented keys are *present*, not that the set is exact), so additive keys would keep the gate green — but the discipline is to **avoid unnecessary contract touches**, and none is required.
3. **Content-via-custom-property is established precedent,** not a new mechanism: `--disclaimer-text` is a full content string injected by the engine. Price strings use the same channel and require no manifest or variant-spec change.
4. **One field, one bind.** Keeping the claim on `discount_tag` and the pair as a decorative layer keeps each surface single-sourced (mirrors the badge/price split in OQ-1) and avoids overloading `discount_tag` with a composite price payload.

### Contract impact

- **`variant_spec` shape: unchanged and sufficient.** No new required field.
- **Optional additive (documented, non-breaking):** `badge_kind` / `price_was` / `price_now` in the variant spec, under the R6 additive precedent; a one-line note in `api-contract-v1.md` §3.2's variant-spec documentation. The subset assertion is unaffected, so ARCH §2.3's "byte-identical" rule holds.
- **No manifest key, no `slot.type`, no `GenerateResponse` key.**

### Flag to frozen contract

- **None.** OQ-3 resolves entirely inside the frozen surface. The only optional touch is additive variant-spec keys, which the R6 precedent already sanctions and which do not move any gate.

### What it unblocks

EP-16 REQ-16.1 AC1–AC5, REQ-16.2 AC1–AC4, REQ-16.3 AC1–AC4 — with no contract move.

---

## Cross-cutting: R-2 containment applied to these epics

- The **badge reserved region** (example §4 L149: `x .62, y .055, w .32, h .07`) is the *budget* for the badge claim and its cluster. Enlarging it per archetype is data; the painted content must satisfy the containment predicate (DESIGN §4.2 L199–206) at 1:1 within `tol ≈ 0.004`.
- The **decorative price layer** is not a slot, so it is exempt from the containment predicate — but it **must** be authored inside the ratio copy-safe box (DESIGN §3.2). Recommend Inspector enforce this in the authoring test (test-only, no contract change).
- **Staged scene art** is decorative background; it may bleed (DESIGN §3.2) and is never audited. Copy always sits on a scrim (DESIGN §5.4).

## OQ-4 (routed to Archimedes + Frontline — not decided here)

OQ-4 asks whether the Chromium/CSS pipeline can reproduce the ~150px squint heuristic and a staged scene. It is a **runtime feasibility** question, not a contract change, and per the brief is owned by **Archimedes + Frontline** (Chief routing it separately). This document's OQ-2 recommendation is **robust to either OQ-4 answer**: background-art staging ships if reproducible; otherwise the grounded cut-out ships unchanged — and product re-lighting is out of scope either way.

## What stays unverified

- OQ-4 feasibility (squint heuristic + staging reproduction in Chromium/CSS) — Archimedes/Frontline.
- The per-archetype badge reserved-region sizing that houses the claim + price cluster — to be authored and run against the containment test (tol ≈ 0.004, 1:1).
- The recommended test-only extension for the decorative price layer's safe-box containment — Inspector.
- Nothing here is committed; docs only.

*End of DECISIONS-ep16-18-design.md.*
