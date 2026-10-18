"""REQ-10.1/10.2: e-commerce product page metadata extraction (EP-10).

Fetches a public product URL, parses OpenGraph tags, Twitter cards and
Schema.org JSON-LD ``Product`` blocks, and optionally downloads the
highest-resolution product photo so it can seed the normal ingest ->
generate pipeline. Strictly stdlib: ``urllib.request`` with an explicit
outbound timeout (REQ-10.1 AC3, SITE_PRD #2). Nothing fetched is ever
logged and error messages never echo the raw query string of the input URL.

Exposed shape mirrors docs/api-contract-v1.md section 3.4
(``POST /api/ingest-url``).

QA fixes folded in (docs/QA-REPORT-ep10.md, 2026-10-17):
- page fetch (5 MB) and image fetch (15 MB) have independent byte caps and
  an oversized image candidate is skipped, never fatal (EP10-01);
- URLs declared by og:image / twitter:image / JSON-LD are retained even
  without a file extension (EP10-02);
- JSON-LD offers lists / AggregateOffer prefer the sale price (EP10-04);
- ``product:sale_price:amount`` metas are honoured and preferred (EP10-05);
- price parsing detects the decimal separator (EU formats) (EP10-06);
- furniture filtering matches filename token boundaries only (EP10-03);
- ``name="title"`` cannot shadow ``og:title`` (EP10-07);
- image candidates are ranked by inferred resolution before download
  (SPEC-EP10-01, REQ-10.2 AC1).
"""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser

USER_AGENT = (
    "Mozilla/5.0 (compatible; CLEOBot/1.0; +localhost) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko)"
)

FETCH_TIMEOUT_SECONDS = 8.0
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 15 * 1024 * 1024

_SUPPORTED_URL_SCHEMES = ("http", "https")

_IMAGE_EXT_RE = re.compile(r"\.(png|jpe?g|webp|gif)(?:[?#].*)?$", re.I)
# 3- or 6-digit hex with an explicit leading '#'. Kept intentionally strict so
# rgb()/named/malformed theme-color values fall through to the palette source
# instead of yielding a non-hex "primary_hex".
_HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_PRICE_RE = re.compile(r"([0-9][0-9.,]*)")
_DISCOUNT_RE = re.compile(r"(\d{1,2}(?:[.,]\d)?)\s*%\s*off", re.I)
# Furniture tokens must be whole filename path segments / word tokens, so
# "silicone-case.jpg" is never dropped for containing "icon" (EP10-03).
_FURNITURE_RE = re.compile(
    r"(^|[/_\-.])(sprite|logo|favicon|placeholder|icon|banner)([/_\-.]|$)"
)
_RES_HINT_RE = re.compile(r"(\d{2,4})x(\d{2,4})", re.I)


class UrlScrapeError(Exception):
    """Raised when the product page cannot be fetched or parsed usefully."""

    def __init__(self, user_message: str, detail: str = ""):
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


@dataclass
class ImageCandidate:
    url: str
    declared: bool = False
    width: int = 0
    height: int = 0


@dataclass
class ProductMetadata:
    title: str = ""
    description: str = ""
    brand: str = ""
    price_text: str = ""
    currency: str = ""
    discount_pct: float | None = None
    rating_value: float | None = None
    image_urls: list[str] = field(default_factory=list)
    # Pragmatic Brand Kit extraction (Pawan, 2026-10-18): the page's
    # <meta name="theme-color"> when it is a clean hex, else "".
    theme_color: str = ""

    @property
    def pretty_price(self) -> str:
        return f"{self.price_text} {self.currency}".strip()


def _strip_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _normalize_hex_color(value: str) -> str:
    """Return lowercase ``#rrggbb`` for a clean hex theme-color, else "".

    Mirrors ``api/routes_brand._normalize_hex``: 3-digit hex is expanded, and
    any non-hex value (``rgb(...)``, a CSS name, a bogus token) is rejected so
    the caller can fall back to the product palette.
    """
    match = _HEX_COLOR_RE.match((value or "").strip())
    if not match:
        return ""
    body = match.group(1).lower()
    if len(body) == 3:
        body = "".join(char * 2 for char in body)
    return f"#{body}"


def http_get(
    url: str,
    timeout: float = FETCH_TIMEOUT_SECONDS,
    max_bytes: int = MAX_DOCUMENT_BYTES,
):
    """Single outbound GET. Returns ``(content_type, body_bytes)``.

    ``max_bytes`` is the per-request cap: 5 MB for document fetches and
    15 MB for image fetches (EP10-01) — a body beyond it raises
    ``UrlScrapeError`` with a "byte limit" detail that callers can skip
    past instead of aborting.
    """
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            code = getattr(response, "status", None) or response.getcode()
            if code is None or code < 200 or code >= 300:
                raise UrlScrapeError(
                    "The product page could not be fetched.",
                    detail=f"non-2xx status {code}",
                )
            content_type = (response.headers.get("Content-Type") or "").partition(";")[0].strip()
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise UrlScrapeError(
                    "The resource exceeds the byte limit and was skipped.",
                    detail=f"body exceeds {max_bytes} bytes",
                )
            return content_type, body
    except UrlScrapeError:
        raise
    except (
        urllib.error.HTTPError,
        urllib.error.URLError,
        socket.timeout,
        TimeoutError,
        OSError,
        ValueError,
    ) as exc:
        blocker_codes = (403, 404, 410, 429)
        code = getattr(exc, "code", None)
        if code in blocker_codes:
            raise UrlScrapeError(
                "The store blocked automatic reading (anti-scraping). "
                "Please upload the product photos manually instead.",
                detail=f"blocked with status {code}",
            ) from exc
        raise UrlScrapeError(
            "The product page is unreachable. Please upload the product "
            "photos manually instead.",
            detail=type(exc).__name__,
        ) from exc


def fetch_page_html(url: str, timeout: float = FETCH_TIMEOUT_SECONDS) -> str:
    content_type, body = http_get(url, timeout=timeout)
    if not (content_type.startswith("text/") or content_type.endswith("+xml")):
        raise UrlScrapeError(
            "The URL does not point at a product web page.",
            detail=f"content-type '{content_type}'",
        )
    try:
        return body.decode("utf-8", errors="replace")
    except UnicodeDecodeError as exc:  # pragma: no cover - replace never raises
        raise UrlScrapeError(
            "The product page could not be decoded.",
            detail=type(exc).__name__,
        ) from exc


class _ProductPageParser(HTMLParser):
    """Collects meta tags, JSON-LD script bodies, <title> and <img> srcs
    from possibly-malformed HTML (self-closing tags, mis-nested elements,
    missing quotes are tolerated by the stdlib parser)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.metas: list[tuple[dict, str]] = []
        self.jsonld_raw: list[str] = []
        self.img_srcs: list[str] = []
        self.title: str = ""
        self._in_title = False
        self._in_script = 0
        self._script_is_jsonld = False
        self._buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = {k: (v if isinstance(v, str) else "") for k, v in attrs}
        if tag == "meta":
            content = attributes.get("content") or ""
            self.metas.append((attributes, _strip_whitespace(content)))
        elif tag == "title":
            self._in_title = True
        elif tag == "script":
            self._script_is_jsonld = (
                attributes.get("type", "") == "application/ld+json"
            )
            self._in_script += 1
        elif tag == "img":
            for key in ("src", "data-src", "data-lazy-src"):
                src = attributes.get(key)
                if src:
                    self.img_srcs.append(_strip_whitespace(src))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_script:
            self._in_script -= 1
            if self._script_is_jsonld and self._buffer:
                self.jsonld_raw.append("".join(self._buffer))
            self._buffer = []
            self._script_is_jsonld = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_script and self._script_is_jsonld:
            self._buffer.append(data)


def _meta_candidates(metas, wanted_keys) -> list[str]:
    """Suffix matching as implemented: a key matches any ``ns:key`` or bare
    ``key`` property/name. Name collisions are resolved by the caller's
    preference order (e.g. og:title is consulted before a generic
    name="title"), which is what keeps the product title clean (EP10-07)."""
    values: list[str] = []
    for attributes, content in metas:
        if not content:
            continue
        value = (attributes.get("property", "") or attributes.get("name", "")).lower()
        for key in wanted_keys:
            lowered = key.lower()
            if value == lowered or value.endswith(":" + lowered):
                values.append(content)
                break
    return values


def _meta_first(metas, wanted_keys) -> str:
    values = _meta_candidates(metas, wanted_keys)
    return values[0] if values else ""


def _absolutize(base_url: str, url: str) -> str:
    return urllib.parse.urljoin(base_url, url.strip())


def _is_productish_image(url: str) -> bool:
    """Extension heuristic for raw <img> tags only; declared sources are
    always trusted instead (EP10-02)."""
    path = url.split("?")[0].lower()
    return bool(_IMAGE_EXT_RE.search(path))


def _looks_like_furniture(url: str) -> bool:
    filename = url.split("?")[0].rstrip("/").split("/")[-1]
    return bool(_FURNITURE_RE.search(filename.lower()))


def _discount_from_price_remarks(price_texts) -> float | None:
    for text in price_texts:
        match = _DISCOUNT_RE.search(text or "")
        if match:
            try:
                return float(match.group(1))
            except ValueError:  # pragma: no cover
                continue
    return None


def _parse_jsonld_products(blocks, base_url: str):
    products = []
    for raw in blocks:
        payload_text = "".join(raw)
        try:
            payload = json.loads(payload_text)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        queue = payload if isinstance(payload, list) else [payload]
        while queue:
            node = queue.pop(0)
            if isinstance(node, list):
                queue.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            graph = node.get("@graph")
            if isinstance(graph, list):
                queue.extend(graph)
            type_value = node.get("@type")
            type_names = (
                [t.lower() for t in type_value]
                if isinstance(type_value, list)
                else [str(type_value).lower()] if type_value else []
            )
            if "product" in type_names:
                products.append(node)
    return products


def _first_float(value) -> float | None:
    """Parse a price string honouring the decimal separator (EP10-06).

    ``1,499.00`` and ``1.299,00`` both resolve to 1499.0; ``129,00``
    resolves to 129.0 (decimal comma) while ``1,299`` (comma followed by
    more than two digits) is a thousands separator, not a decimal.
    """
    match = _PRICE_RE.search(str(value or ""))
    if not match:
        return None
    text = match.group(1)
    has_dot, has_comma = "." in text, "," in text
    if has_dot and has_comma:
        decimal = "." if text.rfind(".") > text.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        text = text.replace(thousands, "").replace(decimal, ".")
    elif has_comma:
        if re.search(r",\d{1,2}$", text):
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")
    elif has_dot and re.search(r"\.\d{3}$", text) and len(re.findall(r"\.", text)) == 1:
        text = text.replace(".", "")
    try:
        return float(text)
    except ValueError:  # pragma: no cover
        return None


def _prices_from_offers(node) -> tuple[str, str, float | None]:
    """Prefer the sale price across JSON-LD offers forms (EP10-04).

    ``offers`` may be a dict, a list of offers, or an AggregateOffer (or a
    list that contains one). Sale candidates are ``lowPrice``/``AggregateOffer``
    forms and any offer whose ``price`` is undercut by a sibling
    ``highPrice``; the lowest sale candidate wins.
    """
    offers_raw = node.get("offers")
    if isinstance(offers_raw, list):
        offers = [item for item in offers_raw if isinstance(item, dict)]
    elif isinstance(offers_raw, dict):
        offers = [offers_raw]
    else:
        offers = []
    fallback_price = node.get("price")
    if fallback_price is not None and not offers:
        offers = [node]

    currency = ""
    sale_candidates: list[tuple[float | None, str]] = []
    for offer in offers:
        if not currency:
            currency = str(offer.get("priceCurrency", "") or "")
        low_value = offer.get("lowPrice")
        high_value = offer.get("highPrice")
        price_value = offer.get("price")
        price_text = ""
        if isinstance(price_value, dict):
            price_text = str(price_value.get("price", ""))
            currency = currency or str(price_value.get("priceCurrency", ""))
            price_value = price_value.get("price")
        if isinstance(low_value, dict):
            low_value = low_value.get("price") or low_value.get("lowPrice")
        if isinstance(high_value, dict):
            high_value = high_value.get("price") or high_value.get("highPrice")
        if low_value is not None:
            sale_candidates.append((_first_float(low_value), str(low_value)))
        elif price_value is not None:
            price_str = str(price_value)
            price_num = _first_float(price_str)
            high_num = _first_float(high_value) if high_value is not None else None
            if high_num is not None and price_num is not None:
                sale_candidates.append(
                    (min(price_num, high_num), price_str if price_num <= high_num else str(high_value))
                )
            elif price_num is not None:
                sale_candidates.append((price_num, price_str))

    price_text = ""
    discount = None
    if sale_candidates:
        priced = [(num, txt) for num, txt in sale_candidates if num is not None]
        if priced:
            best_num, price_text = min(priced, key=lambda pair: pair[0])
            highs = [
                _first_float(str(offer.get("highPrice") or ""))
                for offer in offers
                if offer.get("highPrice") is not None
            ]
            high_values = [h for h in highs if h is not None]
            if high_values and best_num < max(high_values):
                discount = round((max(high_values) - best_num) / max(high_values) * 100.0, 1)
    if not price_text and fallback_price is not None:
        if isinstance(fallback_price, dict):
            price_text = str(fallback_price.get("price", ""))
        else:
            price_text = str(fallback_price)
    return price_text, currency or "", discount


def _resolution_score(candidate: ImageCandidate) -> int:
    """SPEC-EP10-01: inferred pixel area for highest-res ranking."""
    if candidate.width and candidate.height:
        return candidate.width * candidate.height
    match = _RES_HINT_RE.search(candidate.url)
    if match:
        w, h = int(match.group(1)), int(match.group(2))
        if 32 <= w <= 10000 and 32 <= h <= 10000:
            return w * h
    filename = candidate.url.split("?")[0].split("/")[-1]
    hint = re.search(r"[_\-.](\d{2,4})(?:x(\d{2,4}))?(?:\.(?:png|jpe?g|webp|gif))?$", filename, re.I)
    if hint:
        value = int(hint.group(1))
        return value * value
    return 0


def _collect_image_candidates(parser, page_url: str) -> list[ImageCandidate]:
    """Gather candidates with their declared-source flag and size hints."""
    candidates: list[ImageCandidate] = []
    metas = parser.metas
    followup_width = followup_height = 0
    for attributes, content in metas:
        if not content:
            continue
        name = (attributes.get("property", "") or attributes.get("name", "")).lower()
        suffix = name.split(":", 1)[-1]
        if suffix == "image" or name.endswith("og:image"):
            candidates.append(ImageCandidate(url=_absolutize(page_url, content), declared=True))
            followup_width = followup_height = 0
            continue
        if name.endswith("og:image:width"):
            try:
                followup_width = int(float(content))
            except ValueError:
                pass
            continue
        if name.endswith("og:image:height"):
            try:
                followup_height = int(float(content))
            except ValueError:
                pass
            if candidates and (followup_width or followup_height):
                candidates[-1].width = followup_width
                candidates[-1].height = followup_height
            followup_width = followup_height = 0
            continue
        if name.endswith("twitter:image"):
            candidates.append(ImageCandidate(url=_absolutize(page_url, content), declared=True))

    for src in parser.img_srcs:
        absolute = _absolutize(page_url, src)
        if _is_productish_image(absolute):
            candidates.append(ImageCandidate(url=absolute, declared=False))

    for node in _parse_jsonld_products(parser.jsonld_raw, page_url):
        node_images = node.get("image")
        entries: list[tuple[str, int, int]] = []
        if isinstance(node_images, list):
            for value in node_images:
                if isinstance(value, dict):
                    url_value = str(value.get("url", value.get("contentUrl", "")))
                    entries.append((url_value, int(value.get("width", 0) or 0), int(value.get("height", 0) or 0)))
                else:
                    entries.append((str(value), 0, 0))
        elif isinstance(node_images, dict):
            url_value = str(node_images.get("url", node_images.get("contentUrl", "")))
            entries.append((url_value, int(node_images.get("width", 0) or 0), int(node_images.get("height", 0) or 0)))
        elif node_images:
            entries.append((str(node_images), 0, 0))
        for url_value, width, height in entries:
            if url_value:
                candidates.append(
                    ImageCandidate(url=_absolutize(page_url, url_value), declared=True, width=width, height=height)
                )
    return candidates


def extract_product_metadata(url: str, timeout: float = FETCH_TIMEOUT_SECONDS) -> ProductMetadata:
    """REQ-10.1: OpenGraph + Twitter card + Schema.org JSON-LD extraction."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in _SUPPORTED_URL_SCHEMES:
        raise UrlScrapeError(
            "product_url must start with http:// or https://.", detail="bad scheme"
        )
    if not parsed.netloc:
        raise UrlScrapeError(
            "product_url must be a full public URL, e.g. "
            "'https://store.example.com/products/item'.", detail="no netloc"
        )

    html = fetch_page_html(url, timeout=timeout)
    parser = _ProductPageParser()
    try:
        parser.feed(html)
    except Exception as exc:
        raise UrlScrapeError(
            "The product page markup could not be parsed. Please upload the "
            "product photos manually instead.",
            detail=type(exc).__name__,
        ) from exc

    meta = ProductMetadata()

    doc_title = _strip_whitespace(parser.title)
    og_title = _meta_candidates(parser.metas, {"og:title"})
    twitter_title = _meta_candidates(parser.metas, {"twitter:title"})
    generic_title = _meta_candidates(parser.metas, {"title"})
    site_name = _meta_candidates(parser.metas, {"site_name"})
    if og_title:
        meta.title = og_title[0]
    elif twitter_title:
        meta.title = twitter_title[0]
    elif doc_title:
        meta.title = doc_title
    elif generic_title or site_name:
        meta.title = (generic_title or site_name)[0]

    description = _meta_candidates(parser.metas, {"og:description", "twitter:description"})
    if not description:
        description = _meta_candidates(parser.metas, {"description"})
    meta.description = description[0] if description else ""

    brand = _meta_candidates(parser.metas, {"og:site_name", "site_name"})
    meta.brand = brand[0] if brand else ""

    theme_color = _meta_candidates(parser.metas, {"theme-color"})
    if theme_color:
        meta.theme_color = _normalize_hex_color(theme_color[0])

    candidate_list = _collect_image_candidates(parser, url)

    for node in _parse_jsonld_products(parser.jsonld_raw, url):
        price_text, currency, discount = _prices_from_offers(node)
        if price_text:
            meta.price_text = price_text
            meta.currency = meta.currency or currency
        if discount:
            meta.discount_pct = meta.discount_pct or discount
        if not meta.brand:
            brand_node = node.get("brand")
            if isinstance(brand_node, dict):
                meta.brand = str(brand_node.get("name", ""))
            elif brand_node:
                meta.brand = str(brand_node)
        rating = node.get("aggregateRating")
        if isinstance(rating, dict) and rating.get("ratingValue"):
            try:
                meta.rating_value = float(rating["ratingValue"])
            except (TypeError, ValueError):
                pass

    if meta.discount_pct is None:
        meta.discount_pct = _discount_from_price_remarks([meta.description])

    seen: set[str] = set()
    ranked: list[ImageCandidate] = []
    for candidate in candidate_list:
        if _looks_like_furniture(candidate.url):
            continue
        if not candidate.declared and not _is_productish_image(candidate.url):
            continue
        if not _is_fetchable(candidate.url):
            continue
        if candidate.url in seen:
            continue
        seen.add(candidate.url)
        ranked.append(candidate)
    ranked.sort(key=_resolution_score, reverse=True)
    meta.image_urls = [c.url for c in ranked]

    if not meta.price_text:
        currency_meta = _meta_candidates(parser.metas, {"price:currency", "sale_price:currency", "currency"})
        meta.currency = meta.currency or (currency_meta[0] if currency_meta else "")
        sale_meta = _meta_candidates(parser.metas, {"sale_price:amount"})
        regular_meta = _meta_candidates(parser.metas, {"price:amount"}) or _meta_candidates(parser.metas, {"price"})
        if sale_meta:
            meta.price_text = sale_meta[0]
            regular_value = _first_float(regular_meta[0]) if regular_meta else None
            sale_value = _first_float(sale_meta[0])
            if regular_value and sale_value and regular_value > sale_value:
                meta.discount_pct = meta.discount_pct or round(
                    (regular_value - sale_value) / regular_value * 100.0, 1
                )
        elif regular_meta:
            match = _PRICE_RE.search(regular_meta[0])
            if match:
                meta.price_text = match.group(1)

    # DRIFT-EP10-02: description is returned raw — never mutated with
    # "Rated x/5" / "% off" suffixes; discount_pct/rating are separate keys.
    return meta


def _is_fetchable(url: str) -> bool:
    """RISK-EP10-01 (v1 ruling): only http/https image URLs are fetched.
    ``file:``/``data:`` and other non-network schemes are discarded, never
    resolved. Full private/link-local/metadata-IP filtering is deferred —
    see docs/api-contract-v1.md §5."""
    try:
        scheme = urllib.parse.urlsplit(url).scheme.lower()
    except ValueError:
        return False
    return scheme in _SUPPORTED_URL_SCHEMES


def download_product_image(
    image_urls: list[str] | list[ImageCandidate],
    save_path: str,
    timeout: float = FETCH_TIMEOUT_SECONDS,
    deadline: float | None = None,
) -> bool:
    """REQ-10.2 AC1: persist the highest-resolution product photo.

    Candidates arrive ranked by inferred resolution (SPEC-EP10-01). Each
    fetch uses the 15 MB image byte cap; a candidate that is too large,
    unreachable or not a real image is skipped and the next one tried
    (EP10-01) — only when every candidate fails does this return False.

    ``deadline`` (monotonic absolute) is the route's ONE end-to-end budget
    (DEFECT-EP10-08): before each candidate the remaining budget is
    recomputed and the per-candidate timeout is capped by it; no candidate
    may start work past the deadline, so N hanging candidates can never
    inflate the wall clock beyond the shared budget.
    """
    import time as _time

    from io import BytesIO

    from PIL import Image

    urls: list[str] = []
    for entry in image_urls:
        if isinstance(entry, ImageCandidate):
            urls.append(entry.url)
        elif isinstance(entry, str):
            urls.append(entry)
    for image_url in urls:
        effective_timeout = timeout
        if deadline is not None:
            remaining = deadline - _time.monotonic()
            if remaining <= 0:
                break
            effective_timeout = min(effective_timeout, remaining)
        if not _is_fetchable(image_url):
            continue  # defensive: non-network schemes never reach http_get
        try:
            _content_type, body = http_get(
                image_url, timeout=effective_timeout, max_bytes=MAX_IMAGE_BYTES
            )
        except UrlScrapeError:
            continue
        try:
            img = Image.open(BytesIO(body))
            img.verify()
            img = Image.open(BytesIO(body))
            img.load()
            if (img.width or 0) * (img.height or 0) < 64 * 64:
                continue
        except Exception:
            continue
        with open(save_path, "wb") as handle:
            handle.write(body)
        return True
    return False
