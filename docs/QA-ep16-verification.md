# QA — EP-16 badge engine + price block (adversarial verification)

**Scope.** Independently verify the EP-16 "rule-driven badge engine + price block" build reported by **BackNode** (backend) and **Frontline** (templates). Ran the real end-to-end seam (state → `variant_spec` → `build_layout` → `compose_html` → Chromium DOM) rather than trusting test names. Nothing was committed.

**Verdict: PASS on all 7 items**, with 4 findings (2 defects, 1 intended-but-visible change, 1 test gap). All are listed first.

Verification tree at time of report (uncommitted):
`git HEAD = f35098e`. Working tree has EP-16 changes staged as modified/untracked.

| # | Item | Result |
|---|------|--------|
| 1 | Seam: EP-16 fields → `variant_spec` **and** `compose_html`; badge claim + was/now in DOM; absent inputs → unchanged | **PASS** (see F3) |
| 2 | Priority resolver: exhaustive, ties deterministic, empty → `custom`, never empty | **PASS** (executed 128/128 subsets) |
| 3 | `round_down_percent`: never overstates; edge cases; determinism | **PASS** (15 edge cases) |
| 4 | Clamp >25 not rejected; fallback tag when claim empty | **PASS** |
| 5 | Frozen surface: no new slot type / manifest key / canvas_layouts vocab; conformance file byte-identical | **PASS** |
| 6 | `[data-price]` stays in ratio copy-safe box, never `canvas_layouts`/`[data-slot]`; Chromium-gated run | **PASS** (24/24) |
| 7 | Is `--price-claim` consumed or dead surface? | **FINDING — dead surface** (see F2) |

---

## Findings (failures first)

### F1 — DEFECT (pre-existing at HEAD, found during this QA, fixed in working tree; verify fix)
The ratio-class body injection swallowed the wrong `<body>`. `chromium.py` inlined `style.css` (which contains an **authoring comment** with the literal word `<body>`), then did `_BODY_RE.sub(_body_sub, html, count=1)` — first match wins, so it rewrote the `<body>` **inside the comment**, leaving the real `<body>` with its default `class="ratio-1-1"`. Symptom: **every ratio rendered with 1:1 geometry**.

- First harness run captured the symptom (`document.body.className` = `ratio-1-1` for 9:16 / 16:9 / A4).
- Root cause pattern present at HEAD: `git show HEAD:backend/app/render/chromium.py` → `_BODY_RE` line 97, `_BODY_RE.sub(_body_sub, html, count=1)` line 307 (no comment masking).
- Working tree fix (uncommitted): `_mask_comments()` added at `backend/app/render/chromium.py:106`, used before the body search at `chromium.py:338-340`.
- **Re-verified after fix:** `document.body.className` correct for **24/24** slug×ratio combos (`diag7.py`). This is the same mechanism the real Chromium readback depends on, so a stale checkout would silently mis-render every non-1:1 poster.
- Repro (against HEAD): compose any non-1:1 template and read `document.body.className`; observe `ratio-1-1`.

### F2 — `--price-claim` is DEAD SURFACE
`compose_html` emits `--price-claim:"<discount_tag>"` at `backend/app/render/chromium.py:311` (value from `variant_spec.discount_tag`, `chromium.py:300`). A full-repo grep (`backend/`, `templates/*/{template.html,style.css}`, `frontend/src`, `docs/`) finds **no consumer** — the templates read `--price-now` / `--price-was` only. The badge claim reaches the DOM by a different path: the badge is a real slot, its `text` is set by `template_binder` from `discount_tag` (`backend/app/render/template_binder.py:66-70`), then `_FILL_JS` writes `textContent` (`chromium.py:59-69`).
→ Either wire `--price-claim` into Frontline's price layer or drop it; it is currently unused. (Note: `--price-now`/`--price-was` **are** consumed by the `[data-price]` layer.)

### F3 — "unchanged from baseline" holds for the spec, not for the HTML bytes (intended change, flagged)
Absent EP-16 inputs, the **`variant_spec` is identical** to HEAD (`badge_kind="custom"`, `discount_tag="Flagship Edition"`, no `price_now`/`price_was`) and **no price is injected** on either side. But the rendered HTML is **not** byte-identical to HEAD:
- All 24 combos gained the new `[data-price]` markup + CSS (collapses to 0 height when unset — measured `w≈14px, h=0`).
- **sale-urgency** lost its previously hard-coded numerals (₹4,199 / ₹2,499): `templates/sale-urgency/template.html` price block replaced by an empty `[data-price]` layer. So a no-input sale-urgency poster now shows **no price** where it used to. This matches the EP-16 decision to make price injected, but it is a user-visible default change worth confirming as intended.

Evidence: HEAD worktree (`git worktree add %TEMP%/cleo_head f35098e`) vs current, via `baseline_html.py` → per-combo `badge_text` identical (all `Flagship Edition`), `has_price_inject` false/false, `has_data_price_layer` true/false.

### F4 — GAP: the recommended copy-safe containment test is not implemented
Design recommended extending the authoring test to assert the decorative price layer stays inside the DESIGN §3.2 copy-safe box. No such test exists in the suite. I verified this ad hoc via Chromium (item 6, 24/24) but the guard is not in CI. Recommend adding it.

---

## Item-by-item (executed)

### Item 1 — seam reaches spec AND compose_html AND DOM — PASS
Command (harness in this bot's workspace): `python ep16_verify.py C:\Users\Pawan\Desktop\Cleo --chromium`
Inputs: `campaign_goal="clearance"`, `discount_percent=30`, `price_was="100"`, `price_now="70.01"`, `region="US"`.
Executed trace:
- `variant_a_spec.discount_tag == "Save 30%"`, `badge_kind == "sale"`, `price_now == "$70.01"`, `price_was == "$100"` (resolver `badge_engine.py:228-293`).
- `build_layout` badge element `text == "Save 30%"` (`template_binder.py:66-70`).
- `compose_html` output contains `--price-now:"$70.01"`, `--price-was:"$100"`, `--price-claim:"Save 30%"` (`chromium.py:298-311`).
- Chromium DOM: badge `textContent == "Save 30%"`; `[data-price] .price-was::before` content contains `"$100"`; `.price-now::before` contains `"$70.01"`; `[data-price]` has **no** `data-slot`.
Absent inputs → no `--price-now`/`--price-was` injected; badge text unchanged (`Flagship Edition`). See F3 for the HTML-bytes caveat.

### Item 2 — priority resolver — PASS (executed)
`python ep16_verify.py` — enumerated **all 128 subsets** of `BADGE_PRIORITY` (`backend/app/agents/badge_engine.py:48-56`): result == first kind in priority order present in the set (`${k for k in BADGE_PRIORITY if k in combo}`), empty set → `custom`; result never empty; taxonomy == exactly the 7 `BADGE_KINDS` (`badge_engine.py:37-45`). Dedicated suite: `python -m pytest tests/test_ep16_badge_engine.py -q` → **36 passed**.

### Item 3 — `round_down_percent` never overstates — PASS (executed)
15 edge cases incl. `(None,100)`, `(100,0)`, `(100,-5)`, `(120,100)`, `(100,100)`, `("abc",100)` → all `None` where undefined; where defined, result ≤ true value. Deterministic across repeated calls (`badge_engine.py:106-124`). Integration: a bad-math input produced `price_now None` → template fallback retained (no overstatement).

### Item 4 — clamp + fallback — PASS (executed)
`clamp_claim("A"*40)` → 25 chars, **not rejected** (`CLAIM_LIMIT=59`... clamp len 25, `clamp_claim` `badge_engine.py:86-88`). Empty fallback tag → `"OFFER"` via `_DEFAULT_CLAIM` (`badge_engine.py:71`), used by `build_badge`.

### Item 5 — frozen surface — PASS
- Slot types unchanged: `SLOT_TYPES == ("headline","subtext","product","badge","cta","disclaimer","logo")` (`backend/app/render/templates.py:24-26`) — 7, no new type.
- No new manifest key: all 6 `templates/*/manifest.json` top-level keys == `[category, fonts, name, notes, ratios, slots]` (only 5 manifests changed, and only the `badge` slot's geometry).
- No canvas_layouts vocabulary change: layout `element["type"]` values come only from manifest slot types; the `chromium.py` diff adds CSS custom properties only.
- Conformance file **byte-identical**: `certutil -hashfile backend\tests\test_contract_conformance.py SHA256` → `0261616279878cf937749c662c79cbe7a13399261b71bc324bb939aebb0a2720` (matches pinned; **this** is the conformance file, not `docs/api-contract-v1.md`). Conformance ran green inside the targeted run below.
- Backing tests present: manifest-shape `test_render_templates.py:46`, slot-enum `:69`, DOM-slot-match `:102`.

### Item 6 — decorative price layer containment — PASS (executed, real Chromium)
Command: `set CLEO_HTML_RENDER=1 && python -m pytest tests/test_render_templates.py -q` → **43 passed** (readback geometry `test_readback_geometry_matches_manifest_mirror` 6/6 per slug).
Harness (`ep16_verify.py --chromium`): for **24/24** slug×ratio combos the injected `[data-price]` rect is fully inside the DESIGN §3.2 copy-safe box (0 overflow); `[data-price]` is **not** a slot (`hasDataSlotOnPrice=False`, no `[data-slot="price"]`), and `build_layout` has no `"price"` element/type → never in `canvas_layouts`. With inputs the `.price-now`/`.price-was` content is present; unset it collapses to `h=0` (no visual footprint). See F4 (no CI guard yet).

### Item 7 — `--price-claim` consumption — FINDING (F2): dead surface.

---

## Test-run record (exact commands, current build)
| Command | Result |
|---|---|
| `cd backend && python -m pytest -q -p no:cacheprovider` | **212 passed, 12 skipped, 1 xfailed** in 153.6s (`skip` = Chromium/conformance gates off by default; `xfail` = DEFECT-01) |
| `python -m pytest tests/test_ep16_badge_engine.py -q` | **36 passed** |
| `set CLEO_HTML_RENDER=1 && set CLEO_RUN_CONFORMANCE=1 && python -m pytest tests/test_ep16_badge_engine.py tests/test_render_templates.py tests/test_render_seam.py tests/test_render_html_integration.py tests/test_render_actuator.py tests/test_render_conformance_green.py tests/test_contract_conformance.py -q` | **124 passed** (incl. 6 readback + conformance green) |
| `python ep16_verify.py ... --chromium` (harness) | all seam items PASS; containment 24/24 |
| `python baseline_html.py <HEAD-worktree>` vs current | spec unchanged; HTML differs (F3) |

Note: an earlier full-gate run showed 2 **environment-induced** failures (numpy `MemoryError` in `backend/app/canva_engine/renderer.py:22`; `url_ingest` deadline thread-starvation from concurrent browser work) — both pass in isolation (2 passed in 2.58s) and the clean re-run above is fully green. Not an EP-16 defect.

## Artifact hashes (SHA-256, current working tree)
```
backend/app/agents/badge_engine.py     0ac3717adec72443918ba4b1951ea8d4ef873188c36e87d109a04df243be5165
backend/app/agents/art_director.py     09362fd39a93e807f7806972832fca2766979a485e48091667aa623a76f9f936
backend/app/agents/state.py            883845202c1e6deb31aaf3a07853765ad6654310ecff1613d47a174a38f3311c
backend/app/api/routes.py              32412e2e971eed5f225e97835ffc548f1b096ab44bd4b487a3da5a4eba179637
backend/app/api/routes_agent.py        ace198243e3d096c4f94a00466df060078b47b8b8625817fc2629758bcc680c6
backend/app/render/chromium.py         e00857169865a0c07dca8791177ff14a1466075449288e1f268ed51f6ceca4f1
backend/tests/test_ep16_badge_engine.py 9df942188993249dae633e439d685c729cbbae31f7f15577d21cec0f72272539
```
**Caveat:** `chromium.py` and the templates were a moving target during verification (the F1 fix landed mid-run; file changed 23,282 → 24,181 bytes). Re-run the seam + containment harness on the frozen/final revision before sign-off.

## Key file:line evidence
- Badge engine: `BADGE_KINDS` `badge_engine.py:37-45`, `BADGE_PRIORITY` `:48-56`, `_DEFAULT_CLAIM` `:71`, `clamp_claim` `:86-88`, `resolve_badge` `:91-103`, `round_down_percent` `:106-124`, `build_badge` `:228-293`, `apply_badge_engine` `:308-347`.
- Wiring: `art_director.py:205`; EP-16 fields `state.py:66-72`, `routes.py:65-71` + `:241-247`, `routes_agent.py:80-86` + `:198-204`.
- Render: `template_binder.py:66-70` (badge text), `chromium.py:149-153` (`_css_string`), `:298-311` (price vars), `:106` + `:338-340` (`_mask_comments` body fix).
- Templates (price layer): `bold-editorial/template.html:41` & `style.css:139`; `minimal-premium/template.html:31` & `style.css:125`; `neo-brutalist/template.html:34` & `style.css:135`; `product-hero/template.html:31` & `style.css:116`; `sale-urgency/template.html:24` & `style.css:139`; `split-diagonal/template.html:31` & `style.css:121`. Badge slot geometry: `*/manifest.json:8`.
- Frozen/gates: `templates.py:24-26`; `test_render_templates.py:46,69,102,129`; `test_contract_conformance.py` (pinned `0261…`); `_render_support.py:152` skip-gate; `pytest.ini` markers.

## Executed vs reasoned
- **Executed (live):** items 2,3,4 logic; item 1 full seam incl. Chromium DOM; item 6 containment (real Chromium); item 5 key-set/enum/slot checks + conformance hash + suite green; test-run counts; baseline diff; F1 symptom + fix (24/24).
- **Reasoned (not separately executed):** that no other consumer of `--price-claim` exists (from exhaustive grep); that `canvas_layouts` vocabulary is unchanged (from the chromium diff + the fact element types are sourced from `SLOT_TYPES`); that `round_down_percent`'s "never overstates" holds for *all* inputs (proved on the sampled + boundary cases, not an exhaustive float sweep).
