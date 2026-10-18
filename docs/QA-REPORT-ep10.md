# QA Report — EP-10: 1-Click URL-to-Ad Ingestion (Backend Scope)

- **Author:** Inspector (Lead QA Engineer)
- **Date:** 2026-10-17
- **Scope:** REQ-10.1 (AC1–AC3) and REQ-10.2 (AC1–AC2). REQ-10.2 AC3 (`MixboardSidebar.tsx`) is explicitly **out of scope** — owned by Frontline.
- **Artifacts reviewed:** `backend/app/ingest_url.py`, `backend/app/api/routes.py` (`POST /api/ingest-url`), `backend/tests/test_url_ingest.py`, `backend/tests/test_contract_conformance.py`, `docs/api-contract-v1.md` §1/§3.4.
- **Verdict:** **NOT READY.** 6 verified functional defects (2 high, 3 medium, 1 low) plus 1 spec gap and contract drift. No commit made.

---

## Failures First

### DEFECT-EP10-01 — `>5 MB` first image aborts the whole ingestion (HIGH)
**Tag:** verified (unit + route probe)
**Files:** `backend/app/ingest_url.py:91`, `:92-96`, `:422-424`, `:426-430`; route `backend/app/api/routes.py:264-273`

**Action taken:** Product page with two `og:image` candidates; the first is oversized (6 MB) and the second is a valid PNG.
**Expected:** `download_product_image` skips the oversized candidate and downloads the next one (the module defines `MAX_IMAGE_BYTES = 15 MB`, so a 6 MB image is explicitly within the intended limit).
**Actual:** The whole request fails with `400 {"detail": "The product page is too large to read."}` (a document-level message, surfaced for an *image*), and the valid second candidate is never tried.

**Proof (probe output):**
```
P1 RAISED UrlScrapeError: The product page is too large to read. | detail: document exceeds MAX_DOCUMENT_BYTES calls= ['https://cdn.example.com/big.jpg']
R1 status = 400 detail = {'detail': 'The product page is too large to read.'}
```

**Root cause:** `http_get` reads at most `MAX_DOCUMENT_BYTES + 1` (5 MB) for *every* request (`ingest_url.py:91`) and raises `detail="document exceeds MAX_DOCUMENT_BYTES"`. `download_product_image` treats exactly that detail as fatal and re-raises instead of continuing (`ingest_url.py:422-424`). The `MAX_IMAGE_BYTES` (15 MB) cap at `:426-430` is therefore unreachable for any image over 5 MB, and the 5 MB page cap silently governs images too.
**Suggested fix:** In `download_product_image`, do **not** re-raise on `detail.startswith("document exceeds")`; `continue` to the next candidate. Fetch images through a dedicated reader capped at `MAX_IMAGE_BYTES`, or parameterise `http_get(url, max_bytes=...)` so the page cap (5 MB) and image cap (15 MB) are independent. This one is the highest-value fix: "highest-resolution" photos are routinely >5 MB, so this breaks the core happy path for real storefronts.

---

### DEFECT-EP10-02 — Extension-less image URLs are silently dropped (HIGH)
**Tag:** verified (unit probe)
**Files:** `backend/app/ingest_url.py:205-209` (`_is_productish_image`), `:382` (retention filter)

**Action taken:** Page with `<meta property="og:image" content="https://cdn.shopify.com/s/files/1/1/products/hero?width=1500">` (no `.jpg/.png` in the path — common on Shopify/CDN image endpoints).
**Expected:** The declared `og:image` is retained as a candidate (it is an explicit product-image declaration).
**Actual:** `image_urls == []`. The final filter (`:382`) keeps a candidate only if `_is_productish_image()` is true, which requires a file extension — but `og:image`-declared URLs are exempted only when the literal string `"og:image"`/`"twitter:image"` appears *in the URL itself*, which it never does for the resolved content URL. Result: a valid page with a valid high-res image yields `400 "No product images could be extracted..."`.

**Proof (probe output):**
```
P2 ext-less og:image image_urls = []
```

**Suggested fix:** Trust the source: URLs arriving from `og:image` / `twitter:image` / JSON-LD `image` must be exempt from the extension heuristic. Keep `_is_productish_image` only for scraping raw `<img src>` tags, or add a `declared=True` flag.

---

### DEFECT-EP10-04 — Sale price lost when JSON-LD `offers` is a list (MEDIUM)
**Tag:** verified (unit probe)
**Files:** `backend/app/ingest_url.py:265-268`

**Action taken:** JSON-LD `Product.offers` is a list: `[{"price":"149.00"}, {"@type":"AggregateOffer","lowPrice":"129.00","highPrice":"149.00"}]`.
**Expected:** The promotional price `129.00` (AC2 "promotional discount percentage").
**Actual:** `price_text == "149.00"`, `discount == None` — the regular price. This is the exact earlier failure mode (regular 149 returned instead of sale 129), reproduced for the list form.

**Proof (probe output):**
```
P6 offers-list price_text = '149.00' discount= None
```

**Root cause:** `offers = offers[0]` unconditionally picks the first offer. It neither aggregates an `AggregateOffer` (`lowPrice`/`highPrice`) nor prefers the lowest price when several offers exist.
**Suggested fix:** Scan all offers; when an `AggregateOffer` is present prefer its `lowPrice` (sale) and compute discount from `highPrice`; otherwise prefer the minimum explicit price.

---

### DEFECT-EP10-05 — Meta-only pages return regular price; `product:sale_price:amount` unsupported (MEDIUM)
**Tag:** verified (unit probe)
**Files:** `backend/app/ingest_url.py:386-393`

**Action taken:** No JSON-LD; page has `product:price:amount = 149.00` **and** `product:sale_price:amount = 129.00`.
**Expected:** 129.00 (sale) and a discount.
**Actual:** `price_text == "149.00"`, `discount == None`.

**Proof (probe output):**
```
P4 meta price_text = '149.00' currency= USD discount= None
```

**Root cause:** `_meta_candidates` only looks for keys `price:amount`/`price`. `_meta_candidates` matches on the last `:`-delimited token (`:196`), so `product:sale_price:amount` → `sale_price:amount` never matches. No OG/meta discount source is consulted beyond description text.
**Suggested fix:** Add `sale_price:amount` (and other common variants) to the price lookup and prefer the sale value; derive discount from regular-vs-sale metas when both exist.

---

### DEFECT-EP10-06 — Ambiguous/European numeric formats mis-parsed (MEDIUM)
**Tag:** verified (unit probe)
**Files:** `backend/app/ingest_url.py:38` (`_PRICE_RE`), `:253-261` (`_first_float`)

**Action taken:** `_first_float` on common international formats.
**Expected:** `"129,00" → 129.0`, `"1.299,00" → 1299.0`.
**Actual:**
```
P5 _first_float('1.299,00') = 1.299
P5 _first_float('129,00')   = 12900.0   # 100x error
P5 _first_float('1,499.00') = 1499.0    # correct
```
`_first_float` blanks **all** commas and never handles a decimal comma, so EU-format prices are corrupted (and any discount derived from them is wrong).
**Suggested fix:** Detect the decimal separator (last `.`/`,` between digits is the decimal; the other is the thousands separator) before stripping.

---

### DEFECT-EP10-03 — `skip_fragments` substring filter drops legitimate product images (LOW)
**Tag:** verified (unit probe)
**Files:** `backend/app/ingest_url.py:377`, `:380`

**Action taken:** Product image `silicone-case.jpg` (and page `<img>` `products/silicone-cover.jpg`).
**Expected:** Retained as a product image.
**Actual:** Both dropped — `"silicone"` contains the substring `"icon"`, which is in `skip_fragments`.
```
P3 silicone image_urls = []
```
**Root cause:** `if any(token in lowered for token in skip_fragments)` does unbounded substring matching.
**Suggested fix:** Match furniture tokens against the filename stem/token boundaries (e.g. regex `(^|[/_\-.])(sprite|logo|favicon|placeholder|icon|banner)([_\-.]|$)`), or only apply the filter to raw `<img>` fallbacks.

---

### DEFECT-EP10-07 — `name="title"` can shadow `og:title` (LOW)
**Tag:** verified (unit probe)
**Files:** `backend/app/ingest_url.py:314-316`

**Action taken:** No `<title>` tag; `<meta name="title" content="Home | MegaStore">` precedes `<meta property="og:title" content="Lumina Pro Headphones">`.
**Expected:** Product title `"Lumina Pro Headphones"`.
**Actual:** `"Home | MegaStore"` — the wanted set `{"title","og:title"}` conflates the two and returns document order.
```
P7 title = 'Home | MegaStore'
```
**Suggested fix:** Prefer `og:title` over a generic `name="title"` in the fallback chain.

---

## Spec gap

### SPEC-EP10-01 — REQ-10.2 AC1 "highest-resolution" is not implemented (MEDIUM, unverified against a live store)
**Tag:** verified-by-code-read (no resolution ranking exists); the *ranking outcome* is untested against a live store.
**File:** `backend/app/ingest_url.py:405-442`

`download_product_image` downloads the **first** candidate that decodes, in insertion order (OG → JSON-LD → `<img>`). There is no use of `og:image:width/height`, no `width*height` comparison, and no JSON-LD size ranking. AC1 says "Downloads the highest-resolution extracted product photo." Today the result is "first usable photo", which may be a small thumbnail if it is listed first.
**Suggested fix:** Record an inferred resolution score per candidate (`og:image:width`/`height`, JSON-LD `width`/`height`, filename `_1500x` hints) and sort candidates descending before download.

---

## Contract drift (verified)

### DRIFT-EP10-01 — `price` string format differs from the documented example
**File:** `docs/api-contract-v1.md:410` vs `backend/app/api/routes.py:294`
Doc example: `"price": "$149.00"` (symbol-prefixed). Live: `pretty_price` returns `"129.00 USD"` (value + space + code). Confirmed by `test_ingest_url_seeds_pipeline` asserting `body["price"].startswith("129.00")`. Either the doc example or the implementation format must change; also note a currency-less page yields a bare `"129.00"`.

### DRIFT-EP10-02 — `product_description` carries an undocumented suffix
**File:** `docs/api-contract-v1.md:409` vs `backend/app/ingest_url.py:395-401`
Doc shows the raw `og:description`; live appends `" - Rated 4.8/5 by customers · 13.4% off"`. The conformance test only asserts a substring, so it does not catch the divergence.

### DRIFT-EP10-03 — fallback `product_bbox` shape violates "same shape" promise
**Files:** `docs/api-contract-v1.md:415` vs `backend/app/api/routes.py:278-283`
When `remove_background_and_segment` raises, the route synthesises `bbox = {"w","h","gaze_direction"}` — no `canvas_size`, `x`, `y`, `relative_*`. The documented contract says `product_bbox` has "...same shape..." as `/api/ingest-product`. Confirmed live:
```
R2 status = 200 price = '' bbox keys = ['gaze_direction', 'h', 'w']
```

---

## Hardening note (unverified exploitability)

### RISK-EP10-01 — No host/scheme guard on outbound fetches
`extract_product_metadata` validates the input scheme, but `download_product_image`/`_absolutize` do not re-validate candidate URLs. A remote page can declare an image via `file:///…` or `data:` (both supported by `urllib.request.urlopen`); `_is_productish_image` accepts paths ending in an image extension, so a referenced local image file could be fetched. The bytes must still decode as an image, limiting impact, but there is also no SSRF guard against private/link-local hosts (`127.0.0.1`, `169.254.169.254`). I did **not** confirm an exploitable read — flagged for the architect.

**Resolved 2026-10-17 (Archimedes split ruling):** scheme-level guard shipped — `_is_fetchable(url)` restricts every candidate to http/https; `file:`/`data:` candidates are discarded during dedupe and defensively at the top of the download loop (regression: `test_risk_01_*`). Full private/link-local/metadata-IP filtering is **DEFERRED** per contract §5 D7 — v1 is single-user local, images must decode ≥64×64, and error messages never echo fetched URLs; mandatory before any multi-user/production deployment (REQ-7.2).

### MINOR-EP10-01 — "times out within 8s" (AC3) is per-request, not end-to-end
`FETCH_TIMEOUT_SECONDS` is applied per fetch. A page fetch plus N image downloads can far exceed 8 s in aggregate. Whether AC3 means per-connection or total budget is a PRD clarification for ProductMan.

**Resolved 2026-10-17 (ProductMan ruling):** AC3 means total wall clock. `/api/ingest-url` now enforces one 8-second end-to-end deadline (`routes.END_TO_END_TIMEOUT_SECONDS`) over the page fetch plus all image downloads; per-request timeouts remain inner guards. On overrun the route returns the documented 400 manual-upload prompt (regression: `test_ingest_url_end_to_end_deadline_prompts_manual_upload`). Documented in contract §3.4.

---

## Passes (verified)

- **Full suite green.** Command: `python -m pytest -q` from `backend\`:
  ```
  80 passed, 1 xfailed, 5 warnings in 100.81s (0:01:40)
  ```
  The single `xfailed` is the pre-existing `DEFECT-01` (`test_ui_backend_integration.py`), unrelated to EP-10.
- **JSON-LD `@graph` traversal** — a `Product` nested inside `@graph` alongside a `BreadcrumbList` is extracted correctly (`P8`).
- **Malformed / non-JSON JSON-LD blocks** are skipped without raising; bad blocks do not abort parsing (`test_json_ld_parser_tolerates_bad_blocks` + code path `:228-230`).
- **Non-HTML content type raises `UrlScrapeError`** → route 400 (`test_extraction_non_html_content_type`, `:125-129`).
- **Outbound timeout raises `UrlScrapeError`** and maps to the manual-upload message (`test_http_get_maps_outbound_timeout_to_manual_upload_prompt`, `:100-120`).
- **Secret-echo guarantee holds** — error messages never include the input URL/query string (`http_get` details carry only status/exception type; `:86-120`), covered by `test_error_messages_never_echo_the_url`.
- **Contract route inventory & key sets** — `POST /api/ingest-url` is registered; live response keys exactly equal the documented `UrlIngestResponse` key set (`test_ingest_url_response_matches_contract`).
- **Validation** — missing/whitespace/bad-scheme `product_url` → 400; missing body → framework 422 list shape.

---

## Recommended fix order
1. **DEFECT-EP10-01** (breaks real >5 MB photos — happy path).
2. **DEFECT-EP10-02** (extension-less OG/CDN images — high false-negative rate).
3. **DEFECT-EP10-04 / -05** (sale-price regressions — the headline concern).
4. **SPEC-EP10-01** (highest-res selection).
5. **DEFECT-EP10-06**, **-03**, **-07**, then resolve **DRIFT-EP10-01..03** with Archimedes.

No commit performed.

---

# Re-QA — EP-10 against the fixed tree (2026-10-17, second pass)

- **Author:** Inspector (Lead QA Engineer), on Chief/Pawan's request.
- **Tree:** `C:\Users\Pawan\Desktop\Cleo` (uncommitted fix set: `backend/app/ingest_url.py`, `backend/app/api/routes.py`, `backend/tests/test_url_ingest.py`).
- **Method:** file:line code read of the fixed tree (not the reports' word) + targeted adversarial probes (7 scripts) + the full suite.
- **Verdict:** **NOT READY.** All 6 defects, SPEC-01, the 3 drifts and the RISK-01/deadline rulings landed — but the AC3 end-to-end budget is enforced **only as a pre-check**, so a new defect (`DEFECT-EP10-08`) still lets a request run arbitrarily past 8 s. One blocking item; everything else verified.

## Raw suite result

Command `python -m pytest -q` from `backend\`:

```
96 passed, 1 xfailed, 6 warnings in 165.45s (0:02:45)
```

The single `xfailed` is the pre-existing `DEFECT-01` (`tests/test_ui_backend_integration.py::test_api_root_health_probe_used_by_frontend`) — unrelated to EP-10. +16 tests vs the 80-passed first pass; all EP-10 regressions pass.

## Failures First

### DEFECT-EP10-08 (NEW) — 8 s end-to-end budget is not enforced inside the image-download loop (MEDIUM)
**Tag:** verified (route wall-clock probe).
**Files:** `backend/app/api/routes.py:268-303`; `backend/app/ingest_url.py:604-646`.

**Action taken:** `END_TO_END_TIMEOUT_SECONDS = 0.5`; page fetch returns instantly; page declares 3 image candidates; each candidate hangs until its per-request timeout and returns non-decodable bytes.
**Expected (AC3 ruling):** total wall clock for page fetch **plus all image downloads** stays ≤ the budget; on overrun the documented timeout prompt is returned (`routes.py:289-290`).
**Actual:** `elapsed = 1.94 s vs 0.5 s budget` (~4×); 4 outbound fetches occurred (`slowpage`, `i1`, `i2`, `i3`), and the response was the generic download-failure prompt, **not** the timeout prompt:
```
budget=0.5s elapsed=1.94s status=400
detail='The product images could not be downloaded. ...'
calls=[('https://x.test/slowpage.html',0.5),('https://x.test/i1.jpg',0.5),('https://x.test/i2.jpg',0.5),('https://x.test/i3.jpg',0.5)]
```
**Root cause:** `routes.py:299` computes `image_timeout = _remaining()` **once** and passes it to `download_product_image`, whose loop (`ingest_url.py:626-646`) reuses that same fixed `timeout` for **every** candidate and never re-reads the clock. The only deadline check is the pre-download `if _remaining() <= 0` at `routes.py:289`. With a real 8 s budget and N slow candidates, worst case is ≈ `8 s × (1 + N)`.
**Suggested fix:** pass the deadline (or a `remaining()` callable) into `download_product_image`, re-check it before each candidate, cap each candidate's timeout to the time left, and make the route return `_TIMEOUT_PROMPT` (not the generic download message) when the loop exits on budget exhaustion.

## Previously reported defects — all verified fixed

| ID | Verdict | Evidence (file:line, fixed tree) |
|---|---|---|
| EP10-01 oversized image skipped, not fatal | fixed | `http_get(url, timeout, max_bytes)` `ingest_url.py:97-129`; image fetch uses `max_bytes=MAX_IMAGE_BYTES` `:631`; download loop `except UrlScrapeError: continue` `:633-634`. Probe: 2 candidates, first oversized → valid second saved. |
| EP10-02 extension-less declared images retained | fixed | `declared=True` on og/twitter/JSON-LD `:430,:450,:475`; retention honours `declared` `:558`. Probe I: JSON-LD `hero?w=1500` kept, extension-less raw `<img>` dropped. |
| EP10-03 furniture substring over-match | fixed | `_FURNITURE_RE` token boundaries `:54-56`; `_looks_like_furniture` `:256-258`. Probe C: `silicone-case.jpg`/`iconic-cover.jpg` kept; `logo.png`/`icon.png` dropped. |
| EP10-04 offers-list / AggregateOffer sale price | fixed | `_prices_from_offers` `:331-399`. Probe E/E2: list + AggregateOffer-inside-Product → `129.00` @ 13.4%. |
| EP10-05 `product:sale_price:amount` | fixed | meta sale block `:570-585`. Probe/test: `149.00` regular + `129.00` sale → `129.00` @ 13.4%. |
| EP10-06 EU numeric formats | fixed | `_first_float` decimal-separator detection `:302-328`. Probe A: `129,00`→129, `1.299,00`→1299, `1,499.00`→1499. |
| EP10-07 `name="title"` shadowing | fixed | precedence og > twitter > `<title>` > generic/site `:506-518`. Probe/test: returns `Lumina Pro Headphones`. |
| SPEC-EP10-01 highest-resolution ranking | fixed | `_resolution_score` `:402-416`; `ranked.sort(..., reverse=True)` `:566`. Probe G: 1500px candidate ordered before 200px. |

## Archimedes / ProductMan rulings — all landed

- **Price format `"{numeric} {ISO-4217}"`** — `pretty_price` `ingest_url.py:88-90`, returned at `routes.py:346`, documented `api-contract-v1.md:406`. ✓
- **Raw `product_description` + `discount_pct`/`rating` response keys** — description returned unmodified (`ingest_url.py:587-589`); keys at `routes.py:348-349`; present in the conformance key set `test_contract_conformance.py:59-64`. ✓
- **Full 10-key fallback bbox in BOTH routes** — `ingest-product` `routes.py:113-124`, `ingest-url` `routes.py:324-335`; parity test `test_ingest_product_fallback_bbox_matches_full_ten_key_shape`. ✓
- **`_is_fetchable` http/https guard** — `ingest_url.py:592-601`, applied at `:560` (candidate filter) and `:627` (download loop). Probe B: `file:`/`data:`/`ftp:`/`javascript:` → False. Private-IP/metadata filtering remains DEFERRED per contract §5 D7 (accepted risk, not a defect). ✓
- **8 s end-to-end deadline** — `routes.py:33,:268-271,:289-290`; **documented** ✓ but **not enforced during downloads** → see DEFECT-EP10-08.

## New-defect hunt (additional probes, no other finding)

- `_first_float("1.000.000")` → `None` (EU millions with 3-dot grouping is not un-grouped). Real-world impact negligible for a product ad; **unverified** severity, not filed as a blocking defect.
- Out-of-order `og:image:width` without `og:image:height` leaves that candidate at score 0 (falls back to filename hint); ordering stays stable — cosmetic, not filed.
- Contract §2 "endpoint errors use `{"detail": {"code","message"}}"`" still differs from the live string `detail` on these legacy routes — pre-existing, out of EP-10 scope, unchanged by this fix set.

## Re-QA conclusion

**NOT READY** — one blocking, verified defect (`DEFECT-EP10-08`, REQ-10.2 AC3 end-to-end budget not enforced mid-download-loop). Every item on the fix checklist is otherwise genuinely landed with file:line evidence and green regressions. Recommended: fix EP10-08 and re-run the suite; no commit performed.

