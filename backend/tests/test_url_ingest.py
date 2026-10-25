"""EP-10 tests: REQ-10.1 metadata extraction + REQ-10.2 pipeline seeding.

All outbound HTTP is monkeypatched through ``app.ingest_url.http_get`` so
the suite stays deterministic and offline; the CV step is monkeypatched in
the routes module, like the existing conformance fixtures do.
"""

from __future__ import annotations

import io
import socket
import time
from pathlib import Path

import pytest
from PIL import Image

import app.api.routes as routes
import app.ingest_url as ingest_url_module
from app.ingest_url import (
    ImageCandidate,
    MAX_DOCUMENT_BYTES,
    MAX_IMAGE_BYTES,
    UrlScrapeError,
    _first_float,
    _looks_like_furniture,
    _parse_jsonld_products,
    download_product_image,
    extract_product_metadata,
)

_TEST_DIR = Path(__file__).resolve().parent


def _make_png() -> bytes:
    img = Image.new("RGB", (96, 96), (10, 120, 200))
    for x in range(96):
        for y in range(96):
            img.putpixel((x, y), (240, 60, 60) if x < 48 else (30, 41, 59))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


FAKE_IMAGE_BYTES = _make_png()

FULL_PAGE = """
<html><head>
<title>Lumina Pro Wireless Headphones</title>
<meta property="og:title" content="Lumina Pro Wireless Headphones — ANC">
<meta property="og:description" content="Active Noise Cancelling over-ear headphones with 40h playtime.">
<meta property="og:image" content="/media/hero-shot.jpg">
<meta property="product:price:amount" content="149.00">
<meta property="product:price:currency" content="USD">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Product","name":"Lumina Pro",
 "brand":{"@type":"Brand","name":"Lumina Audio"},
 "image":["https://cdn.example.com/products/lumina-pro_1500x.jpg"],
 "description":"ANC headphones (jsonld)",
 "offers":{"@type":"Offer","price":"129.00","highPrice":"149.00",
           "priceCurrency":"USD"},
 "aggregateRating":{"ratingValue":"4.8","reviewCount":"312"}}
</script>
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[{"@type":"BreadcrumbList","itemListElement":[]}]}
</script>
<script type="application/ld+json">
this-block-is-not-valid-json
</script>
<img src="/media/thumbs/hero-shot-small.jpg">
<img src="/static/sprite-icons.png">
<img src="/static/logo.png">
</head><body>placeholder</body></html>
"""

SCARCE_PAGE = """
<html><head><title>Bare Product</title></head>
<body><img src="/img/product-shot.png"></body></html>
"""


@pytest.fixture()
def fake_http(monkeypatch):
    calls: list[str] = []

    def _get(url, timeout=ingest_url_module.FETCH_TIMEOUT_SECONDS, **kwargs):
        calls.append(url)
        if "product-page.html" in url:
            return "text/html; charset=utf-8", FULL_PAGE.encode("utf-8")
        if "scarce.html" in url:
            return "text/html; charset=utf-8", SCARCE_PAGE.encode("utf-8")
        if "binary-junk.html" in url:
            return "application/octet-stream", b"\x89PNG-corrupt"
        if "images.cdn.example.com" in url or "/media/" in url or "/img/product-shot.png" in url:
            return "image/jpeg", FAKE_IMAGE_BYTES
        raise UrlScrapeError(
            "The store blocked automatic reading (anti-scraping). "
            "Please upload the product photos manually instead.",
            detail="blocked with status 403",
        )

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    return calls


@pytest.fixture()
def fake_segment(monkeypatch):
    img = Image.new("RGBA", (96, 96), (10, 120, 200, 255))
    bbox = {
        "x": 8, "y": 8, "w": 80, "h": 80,
        "relative_x": 0.08, "relative_y": 0.08,
        "relative_w": 0.84, "relative_h": 0.84,
        "gaze_direction": "right",
        "canvas_size": {"width": 96, "height": 96},
    }

    def _segment(path):
        Image.open(path).convert("RGBA")
        return img, bbox

    monkeypatch.setattr(routes, "remove_background_and_segment", _segment)
    palette = {
        "dominant_hex": "#0f172a",
        "accent_hex": "#38bdf8",
        "background_gradient": ["#0f172a", "#1e293b"],
        "recommended_text_color": "#ffffff",
    }
    monkeypatch.setattr(routes, "extract_color_palette", lambda path, num_colors=5: palette)
    return bbox


def test_extraction_from_opengraph_and_jsonld(fake_http):
    metadata = extract_product_metadata("https://store.example.com/product-page.html?session_token=xyz")
    assert metadata.title.startswith("Lumina Pro Wireless Headphones")
    assert "Active Noise Cancelling" in metadata.description
    assert metadata.price_text == "129.00"
    assert metadata.currency == "USD"
    assert metadata.brand == "Lumina Audio"
    assert metadata.rating_value == 4.8
    assert metadata.discount_pct == pytest.approx(13.4, abs=0.1)
    # DRIFT-EP10-02: metadata.description is the RAW og:description.
    assert "Rated" not in metadata.description
    assert "% off" not in metadata.description
    assert any(url.startswith("https://store.example.com/media/hero-shot.jpg") for url in metadata.image_urls)
    assert any("cdn.example.com/products/lumina-pro" in url for url in metadata.image_urls)
    assert not any("sprite" in url or "logo" in url for url in metadata.image_urls)


def test_extraction_is_robust_to_missing_fields(fake_http):
    metadata = extract_product_metadata("https://store.example.com/scarce.html")
    assert metadata.title == "Bare Product"
    assert metadata.price_text == ""
    assert metadata.brand == ""
    assert metadata.image_urls, "page <img> tags are fallback candidates"


def test_extraction_rejects_bad_urls():
    with pytest.raises(UrlScrapeError) as err:
        extract_product_metadata("ftp://example.com/p")
    assert "http://" in err.value.user_message or "https://" in err.value.user_message
    with pytest.raises(UrlScrapeError):
        extract_product_metadata("https://")


def test_extraction_non_2xx_is_blocked_style_error(fake_http):
    with pytest.raises(UrlScrapeError) as err:
        extract_product_metadata("https://offline.example.com/products/x")
    assert "manually" in err.value.user_message


def test_extraction_non_html_content_type(fake_http):
    with pytest.raises(UrlScrapeError) as err:
        extract_product_metadata("https://binary-junk.html/products/x")
    assert "product web page" in err.value.user_message


def test_http_get_maps_outbound_timeout_to_manual_upload_prompt(monkeypatch):
    def _timeout(request, timeout=None):
        raise socket.timeout("outbound timeout")

    monkeypatch.setattr(ingest_url_module.urllib.request, "urlopen", _timeout)
    with pytest.raises(UrlScrapeError) as err:
        ingest_url_module.http_get("https://store.example.com/products/x")
    assert "unreachable" in err.value.user_message


def test_error_messages_never_echo_the_url(fake_http):
    with pytest.raises(UrlScrapeError) as err:
        extract_product_metadata("https://store.example.com/products/x?token=hunter2")
    assert "hunter2" not in err.value.user_message


def test_json_ld_parser_tolerates_bad_blocks():
    blocks = [("this-is-not-json",), ('{"@type":"Product","name":"N"}',)]
    products = _parse_jsonld_products(blocks, "https://x.test/")
    assert len(products) == 1
    assert products[0]["name"] == "N"


def test_ingest_url_seeds_pipeline(fake_http, fake_segment, client):
    bbox = fake_segment
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/product-page.html"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "success"
    assert body["product_name"].startswith("Lumina Pro")
    assert "Active Noise Cancelling" in body["product_description"]
    assert body["price"].startswith("129.00")
    assert body["currency"] == "USD"
    assert len(body["raw_image_urls"]) == 1
    assert body["raw_image_urls"][0].startswith("/static/uploads/scraped_")
    assert Path(body["clean_image_paths"][0]).suffix == ".png"
    assert set(body["palette_data"]) >= {"dominant_hex", "accent_hex"}
    assert body["product_bbox"] == bbox


def test_ingest_url_rejects_unseekable_urls(client):
    for bad in ("", "   ", "not-a-url", "ftp://example.com/p", "mailto:x@y.z"):
        resp = client.post("/api/ingest-url", json={"product_url": bad})
        assert resp.status_code in (400, 422), (bad, resp.status_code)
    resp = client.post("/api/ingest-url", json={})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], list)


def test_ingest_url_blocked_scrape_prompts_manual_upload(client, monkeypatch):
    def _blocked(url, timeout=None):
        raise UrlScrapeError(
            "The store blocked automatic reading (anti-scraping). "
            "Please upload the product photos manually instead.",
            detail="403",
        )

    monkeypatch.setattr(routes, "extract_product_metadata", _blocked)
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/products/p.html"},
    )
    assert resp.status_code == 400
    assert "manually" in resp.json()["detail"]


def test_ingest_url_no_images_prompts_manual_upload(client, monkeypatch):
    html = b"<html><head><title>No Images</title></head><body></body></html>"

    def _get(url, timeout=ingest_url_module.FETCH_TIMEOUT_SECONDS):
        return "text/html", html

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/products/none.html"},
    )
    assert resp.status_code == 400
    assert "No product images" in resp.json()["detail"]


def test_ingest_url_image_download_failure_is_400(client, monkeypatch):
    def _get(url, timeout=ingest_url_module.FETCH_TIMEOUT_SECONDS, **kwargs):
        if "scarce.html" in url:
            return "text/html", SCARCE_PAGE.encode("utf-8")
        raise UrlScrapeError(
            "The product page is unreachable. Please upload the product "
            "photos manually instead.",
            detail="timeout",
        )

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/scarce.html"},
    )
    assert resp.status_code == 400
    assert "downloaded" in resp.json()["detail"]


# --------------------------------------------------------------------------- #
# QA-REPORT-ep10 regressions (2026-10-17)
# --------------------------------------------------------------------------- #

def test_ep10_01_oversized_first_image_skipped_not_fatal(fake_http, fake_segment, client, monkeypatch):
    oversized = b"\x89PNG" + b"x" * (MAX_IMAGE_BYTES + 1)

    def _get(url, timeout=None, **kwargs):
        if "product-page" in url:
            return "text/html", (
                b'<html><head><meta property="og:image" content="/big.jpg">'
                b'<meta property="og:image" content="/small.jpg"></head><body></body></html>'
            )
        if "/big.jpg" in url:
            return "image/jpeg", oversized
        if "/small.jpg" in url:
            return "image/png", FAKE_IMAGE_BYTES
        raise UrlScrapeError("unreachable", "timeout")

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    resp = client.post(
        "/api/ingest-url", json={"product_url": "https://store.example.com/product-page"}
    )
    assert resp.status_code == 200, resp.text
    raw_url = resp.json()["raw_image_urls"][0]
    # Raw files land in the backend's UPLOAD_DIR; resolve via the routes
    # module so this assertion holds no matter which CWD pytest runs from.
    saved = Image.open(Path(routes.UPLOAD_DIR, Path(raw_url).name))
    assert saved.size == (96, 96), "the valid second candidate was not the one saved"
    assert Path(resp.json()["clean_image_paths"][0]).is_file()


def test_ep10_01_image_byte_cap_is_independent(monkeypatch):
    """Page cap stays 5MB, image cap 15MB, and oversize error reports the cap."""

    class FakeResponse:
        status = 200

        def __init__(self, body):
            self._body = body

        def read(self, n):
            return self._body

        headers = {"Content-Type": "image/png"}

    class FakeContextBytes:
        def __init__(self, body):
            self._body = body

        def __enter__(self):
            return FakeResponse(self._body)

        def __exit__(self, *args):
            return False

    payload = b"\x89PNG" + b"x" * 200

    def _urlopen(request, timeout=None):
        return FakeContextBytes(payload)

    monkeypatch.setattr(ingest_url_module.urllib.request, "urlopen", _urlopen)
    with pytest.raises(UrlScrapeError) as err:
        ingest_url_module.http_get("https://x.test/a.png", max_bytes=100)
    assert err.value.detail.startswith("body exceeds")
    _ctype, body = ingest_url_module.http_get("https://x.test/a.png", max_bytes=100000)
    assert body == payload


def test_ep10_02_extension_less_og_image_is_retained(fake_http, monkeypatch):
    html = (
        b'<html><head><title>Shopify product</title>'
        b'<meta property="og:image" content="https://cdn.shopify.com/s/files/1/1/products/hero?width=1500">'
        b'</head><body></body></html>'
    )

    def _get(url, timeout=None, **kwargs):
        if ".html" in url or "/products" in url:
            return "text/html", html
        return "image/png", FAKE_IMAGE_BYTES

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    metadata = extract_product_metadata("https://store.example.com/products/scarce2.html")
    assert any("hero?width=1500" in u for u in metadata.image_urls)


def test_ep10_04_offers_list_aggregate_prefers_sale_price(fake_http, monkeypatch):
    jsonld = (
        '{"@type":"Product","name":"P",'
        '"offers":[{"price":"149.00","priceCurrency":"USD"},'
        '{"@type":"AggregateOffer","lowPrice":"129.00","highPrice":"149.00","priceCurrency":"USD"}]}'
    )
    html = f"<html><head><title>P</title><script type='application/ld+json'>{jsonld}</script></head><body></body></html>"
    _serve_html(monkeypatch, html.encode("utf-8"))
    metadata = extract_product_metadata("https://store.example.com/products/sale.html")
    assert metadata.price_text == "129.00"
    assert metadata.discount_pct == pytest.approx(13.4, abs=0.1)


def test_ep10_05_meta_sale_price_preferred(fake_http, monkeypatch):
    html = (
        b"<html><head><title>P</title>"
        b'<meta property="og:image" content="/hero.jpg">'
        b'<meta property="product:price:amount" content="149.00">'
        b'<meta property="product:sale_price:amount" content="129.00">'
        b'<meta property="product:price:currency" content="USD">'
        b"</head><body></body></html>"
    )
    _serve_html(monkeypatch, html)
    metadata = extract_product_metadata("https://store.example.com/products/meta-sale.html")
    assert metadata.price_text == "129.00"
    assert metadata.discount_pct == pytest.approx(13.4, abs=0.1)


def test_ep10_06_first_float_handles_decimal_separators():
    assert _first_float("129,00") == 129.0
    assert _first_float("1.299,00") == 1299.0
    assert _first_float("1,499.00") == 1499.0
    assert _first_float("149.00") == 149.0
    assert _first_float("129.00") == 129.0


def test_ep10_03_furniture_filter_keeps_icon_substrings():
    assert not _looks_like_furniture("https://store.example.com/products/silicone-case.jpg")
    assert not _looks_like_furniture("https://store.example.com/media/silicone-cover.jpg")
    assert _looks_like_furniture("https://store.example.com/static/logo.png")
    assert _looks_like_furniture("https://store.example.com/sprite-icons.png")


def test_ep10_07_generic_title_meta_cannot_shadow_og_title(fake_http, monkeypatch):
    html = (
        b"<html><head>"
        b'<meta name="title" content="Home | MegaStore">'
        b'<meta property="og:title" content="Lumina Pro Headphones">'
        b'<meta property="og:image" content="/hero.jpg">'
        b"</head><body></body></html>"
    )
    _serve_html(monkeypatch, html)
    metadata = extract_product_metadata("https://store.example.com/products/title.html")
    assert metadata.title == "Lumina Pro Headphones"


def test_spec_ep10_01_candidates_ranked_by_resolution(fake_http, monkeypatch):
    html = (
        b"<html><head>"
        b'<meta property="og:image" content="/thumb_200x200.jpg">'
        b'<script type="application/ld+json">'
        b'{"@type":"Product","name":"P","image":[{"url":"/large_1500x1500.jpg","width":1500,"height":1500}]}'
        b"</script></head><body></body></html>"
    )
    _serve_html(monkeypatch, html)
    metadata = extract_product_metadata("https://store.example.com/products/res.html")
    assert metadata.image_urls[0].endswith("/large_1500x1500.jpg")
    assert metadata.image_urls[-1].endswith("/thumb_200x200.jpg")


def test_spec_ep10_01_download_picks_ranked_first_candidate(fake_http, monkeypatch):
    from PIL import Image

    html = (
        b"<html><head>"
        b'<meta property="og:image" content="/thumb_200x200.jpg">'
        b'<meta property="og:image" content="/large_1500x1500.jpg">'
        b"</head><body></body></html>"
    )
    small = Image.new("RGB", (96, 96), (0, 0, 255))
    big = Image.new("RGB", (96, 96), (255, 0, 0))
    buf_s, buf_b = io.BytesIO(), io.BytesIO()
    small.save(buf_s, format="PNG")
    big.save(buf_b, format="PNG")

    def _get(url, timeout=None, **kwargs):
        if url.startswith("https://store.example.com/res-page"):
            return "text/html", html
        if "/large_1500x1500.jpg" in url:
            return "image/jpeg", buf_b.getvalue()
        return "image/jpeg", buf_s.getvalue()

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    metadata = extract_product_metadata("https://store.example.com/res-page.html")
    target = Path(_TEST_DIR) / "_ep10_rank_probe.png"
    try:
        ok = download_product_image(metadata.image_urls, str(target))
        assert ok is True
        assert Image.open(target).getpixel((0, 0)) == (255, 0, 0)
    finally:
        target.unlink(missing_ok=True)


def test_ingest_product_fallback_bbox_matches_full_ten_key_shape(client, monkeypatch):
    """Parity: the /api/ingest-product fallback emits the same 10-key shape
    as the /api/ingest-url fallback (saliency_sim needs relative_*)."""

    def _boom(path):
        raise RuntimeError("segmentation unavailable")

    monkeypatch.setattr(routes, "remove_background_and_segment", _boom)

    buf = io.BytesIO()
    _productish_png = Image.new("RGB", (96, 96), (10, 120, 200))
    buf.name = "product.png"
    _productish_png.save(buf, format="PNG")
    buf.seek(0)

    resp = client.post(
        "/api/ingest-product",
        data={"product_name": "Parity Probe"},
        files=[("files", ("product.png", buf, "image/png"))],
    )
    assert resp.status_code == 200, resp.text
    bbox = resp.json()["product_bbox"]
    assert bbox == {
        "x": 0,
        "y": 0,
        "w": 96,
        "h": 96,
        "relative_x": 0.0,
        "relative_y": 0.0,
        "relative_w": 1.0,
        "relative_h": 1.0,
        "gaze_direction": "center",
        "canvas_size": {"width": 96, "height": 96},
    }


def _serve_html(monkeypatch, body: bytes):
    def _get(url, timeout=None, **kwargs):
        return "text/html", body

    monkeypatch.setattr(ingest_url_module, "http_get", _get)


# --------------------------------------------------------------------------- #
# Archimedes / ProductMan rulings (2026-10-17): DRIFT-EP10-01..03, RISK-EP10-01,
# REQ-10.2 AC3 end-to-end deadline
# --------------------------------------------------------------------------- #

DRIFT02_ROUTE_HTML = (
    "<html><head>"
    '<title>Headphones</title>'
    '<meta property="og:title" content="Lumina Pro Headphones">'
    '<meta property="og:image" content="/media/hero.jpg">'
    '<meta property="product:price:amount" content="149.00">'
    '<meta property="product:sale_price:amount" content="129.00">'
    '<meta property="product:price:currency" content="USD">'
    '<script type="application/ld+json">'
    '{"@type":"Product","aggregateRating":{"ratingValue":"4.8"}}'
    "</script></head><body></body></html>"
).encode("utf-8")


def test_d02_route_exposes_discount_pct_and_rating_raw_description(
    fake_http, fake_segment, client, monkeypatch
):
    def _get(url, timeout=None, **kwargs):
        if "d02-page" in url:
            return "text/html", DRIFT02_ROUTE_HTML
        return "image/jpeg", FAKE_IMAGE_BYTES

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    resp = client.post(
        "/api/ingest-url", json={"product_url": "https://store.example.com/d02-page.html"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["discount_pct"] == pytest.approx(13.4, abs=0.1)
    assert body["rating"] == 4.8
    assert "Rated" not in body["product_description"]
    assert "% off" not in body["product_description"]


def test_d03_fallback_bbox_has_full_ten_key_shape(client, monkeypatch, fake_http, fake_segment):
    """DRIFT-EP10-03: even when segmentation raises, product_bbox carries the
    full 10-key shape documented in the contract ("...same shape...")."""

    def _boom(path):
        raise RuntimeError("segmentation unavailable")

    monkeypatch.setattr(routes, "remove_background_and_segment", _boom)
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/product-page.html"},
    )
    assert resp.status_code == 200, resp.text
    bbox = resp.json()["product_bbox"]
    assert bbox == {
        "x": 0,
        "y": 0,
        "w": 96,
        "h": 96,
        "relative_x": 0.0,
        "relative_y": 0.0,
        "relative_w": 1.0,
        "relative_h": 1.0,
        "gaze_direction": "center",
        "canvas_size": {"width": 96, "height": 96},
    }


def test_risk_01_scheme_guard_discards_non_network_candidates(client, monkeypatch):
    """Pages declaring file:/data: images never reach http_get, and when no
    fetchable candidate remains the documented 400 no-images prompt returns."""
    file_page = (
        '<html><head><title>Leaky</title>'
        '<meta property="og:image" content="file:///C:/Windows/win.ini">'
        '<meta property="og:image" content="data:image/png;base64,AAAA">'
        "</head><body></body></html>"
    ).encode()

    calls: list[str] = []

    def _get(url, timeout=None, **kwargs):
        calls.append(url)
        if "leaky-page" in url:
            return "text/html", file_page
        return "image/png", FAKE_IMAGE_BYTES

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    resp = client.post(
        "/api/ingest-url", json={"product_url": "https://store.example.com/leaky-page.html"}
    )
    assert resp.status_code == 400
    assert "No product images" in resp.json()["detail"]
    assert calls == ["https://store.example.com/leaky-page.html"], calls


def test_risk_01_download_loop_skips_non_fetchable_urls(monkeypatch):
    calls: list[str] = []

    def _get(url, timeout=None, **kwargs):
        calls.append(url)
        return "image/png", FAKE_IMAGE_BYTES

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    ok = download_product_image(
        ["data:image/png;base64,AAAA", "https://cdn.example.com/hero.png"],
        str(Path(_TEST_DIR) / "_risk_schema_probe.png"),
    )
    assert ok is True
    assert calls == ["https://cdn.example.com/hero.png"], calls
    (Path(_TEST_DIR) / "_risk_schema_probe.png").unlink(missing_ok=True)


def test_ingest_url_end_to_end_deadline_prompts_manual_upload(client, monkeypatch):
    """REQ-10.2 AC3 (ProductMan ruling): the 8s budget is end-to-end. With an
    exhausted budget, the route aborts with the documented manual-upload 400
    instead of starting another fetch."""
    page = (
        '<html><head><title>Slow</title>'
        '<meta property="og:image" content="/media/hero.jpg">'
        "</head><body></body></html>"
    ).encode()

    def _get(url, timeout=None, **kwargs):
        assert timeout is not None, "per-request timeout (inner guard) must be set"
        if "slow-page" in url:
            return "text/html", page
        return "image/jpeg", FAKE_IMAGE_BYTES

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    monkeypatch.setattr(routes, "END_TO_END_TIMEOUT_SECONDS", 0.0)
    resp = client.post(
        "/api/ingest-url", json={"product_url": "https://store.example.com/slow-page.html"}
    )
    assert resp.status_code == 400
    assert "manually" in resp.json()["detail"]
    assert resp.json()["detail"].startswith("The product page took too long")


def test_ep10_08_deadline_bounds_hanging_image_candidates(client, monkeypatch):
    """DEFECT-EP10-08 (Inspector probe): fast page + N hanging image
    candidates must stay inside the ONE end-to-end budget, and an overrun
    during downloads returns the documented timeout prompt."""
    page = (
        '<html><head><title>Hangy</title>'
        '<meta property="og:image" content="/media/p1.jpg">'
        '<meta property="og:image" content="/media/p2.jpg">'
        '<meta property="og:image" content="/media/p3.jpg">'
        "</head><body></body></html>"
    )

    TIME_PER_CANDIDATE = 0.15  # deterministic fake sleep, real clock
    BUDGET = 0.4

    def _get(url, timeout=None, **kwargs):
        if timeout is not None:
            time.sleep(min(TIME_PER_CANDIDATE, max(timeout, 0.0)))
        if "hangy-page" in url:
            return "text/html", page.encode()
        raise UrlScrapeError(
            "The product page is unreachable. Please upload the product "
            "photos manually instead.",
            detail="timeout",
        )

    monkeypatch.setattr(ingest_url_module, "http_get", _get)
    monkeypatch.setattr(routes, "END_TO_END_TIMEOUT_SECONDS", BUDGET)

    wall_start = time.monotonic()
    resp = client.post(
        "/api/ingest-url", json={"product_url": "https://store.example.com/hangy-page.html"}
    )
    wall = time.monotonic() - wall_start

    assert resp.status_code == 400
    assert resp.json()["detail"].startswith("The product page took too long"), (
        f"generic download prompt leaked: {resp.json()['detail']}"
    )
    assert wall < BUDGET + 0.5, f"budget exceeded beyond epsilon: {wall}s"
