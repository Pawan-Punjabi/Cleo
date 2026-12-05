"""Contract conformance: live app vs docs/api-contract-v1.md (REQ-7.1 AC2).

Run:  python -m pytest            (from backend/)

These tests bind three things together so they cannot silently diverge:
  1. the committed artifact's endpoint inventory,
  2. the routes actually registered by ``app.main``,
  3. the response / error shapes and status codes the artifact documents.

Nothing here uses a real Gemini credential: the segmentation step is
monkeypatched deterministically, and ``conftest`` clears ``GEMINI_API_KEY``
before the app imports so the market-intelligence agent uses its
deterministic fallback. The former Canva Connect route conformance section
(`/api/canva/*`) is parked out of the active tree (Pawan, 2026-10-17) with
its pristine copy in ``_parked/canva/backend/tests/``.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import pytest
from PIL import Image

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))


CONTRACT_PATH = Path(__file__).resolve().parents[2] / "docs" / "api-contract-v1.md"

RATIOS = ("1:1", "9:16", "16:9", "A4")

# Exact top-level response keys documented in artifact §3.2 (POST /api/generate-ad).
GENERATE_KEYS = {
    "run_id", "market_intelligence", "variant_a_spec", "variant_b_spec",
    "active_variant", "canvas_layouts", "rendered_image_urls", "rendered_images",
    "compliance_report", "overall_quality_score", "iteration_count",
    "is_approved", "self_correction_logs",
}

# Exact top-level response keys documented in artifact §3.1 (POST /api/ingest-product).
INGEST_KEYS = {
    "status", "product_name", "offer_objective", "product_description",
    "raw_image_urls", "raw_image_paths", "clean_image_urls", "clean_image_paths",
    "raw_image_url", "raw_image_path", "clean_image_url", "clean_image_path",
    "palette_data", "product_bbox", "all_bboxes",
}

# Exact response keys documented in artifact §3.3 (POST /api/compliance-check).
COMPLIANCE_KEYS = {
    "contrast_ratio", "passes_wcag_aa", "passes_wcag_aaa",
    "min_required_aa", "suggested_fg",
}

INGEST_URL_KEYS = {
    "status", "product_name", "product_description",
    "brand", "price", "currency", "discount_pct", "rating",
    "raw_image_urls", "clean_image_paths",
    "palette_data", "product_bbox", "suggested_brand_colors",
}

SUGGESTED_BRAND_COLOR_KEYS = {"primary_hex", "secondary_hex", "source"}

RUN_ID_RE = re.compile(r"^run_[0-9a-f]{8}$")
RENDER_URL_RE = re.compile(r"^/static/renders/run_[0-9a-f]{8}/iter\d+/[A-Za-z0-9-]+\.png$")
BRAND_ID_RE = re.compile(r"^brand_[0-9a-f]{12}$")

# Exact BrandKitResponse keys documented in artifact §3.4 (REQ-9).
BRAND_KIT_KEYS = {
    "status", "brand_id", "brand_name", "logo_url", "primary_hex",
    "secondary_hex", "font_family_preference", "default_disclaimer",
}


# A small opaque PNG with alpha (REQ-9.2 logos must be alpha PNGs).
def _logo_png(alpha: bool = True) -> bytes:
    img = Image.new("RGB", (120, 60), (15, 23, 42)).convert("RGBA")
    if not alpha:
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

# A deterministic two-tone product image: multi-color so palette extraction
# exercises the real K-Means path instead of the transparent-image fallback.
def _product_png() -> bytes:
    img = Image.new("RGB", (64, 64))
    for x in range(64):
        for y in range(64):
            img.putpixel((x, y), (240, 60, 60) if x < 32 else (30, 41, 59))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# A deterministic segmentation result (no rembg model download).
def _fake_segment(path):
    img = Image.open(path).convert("RGBA")
    w, h = img.size
    bbox = {
        "x": 8, "y": 8, "w": w - 16, "h": h - 16,
        "relative_x": 0.08, "relative_y": 0.08,
        "relative_w": 0.84, "relative_h": 0.84,
        "gaze_direction": "right",
        "canvas_size": {"width": w, "height": h},
    }
    return img, bbox


# A compliant palette so generate-ad completes on its first iteration.
def _compliant_palette() -> dict:
    return {
        "dominant_hex": "#0f172a",
        "accent_hex": "#38bdf8",
        "background_gradient": ["#0f172a", "#1e293b"],
        "recommended_text_color": "#ffffff",
    }


def _documented_endpoints(text: str) -> set[tuple[str, str]]:
    section = text.split("## 1. Endpoint inventory", 1)[1].split("\n## ", 1)[0]
    return {
        (method, path)
        for _n, method, path in re.findall(
            r"^\|\s*(\d+)\s*\|\s*(GET|POST)\s*\|\s*`([^`]+)`", section, re.M
        )
    }


def _live_endpoints() -> set[tuple[str, str]]:
    from app.main import app

    # This FastAPI version keeps included routers behind a lazy `_IncludedRouter`
    # in `app.routes`; forcing the OpenAPI document flattens them to real paths.
    paths = app.openapi().get("paths", {})
    live: set[tuple[str, str]] = set()
    for path, methods in paths.items():
        if not path.startswith("/api"):
            continue
        for method in methods:
            live.add((method.upper(), path))
    return live


def _assert_documented(text: str, keys) -> None:
    missing = [k for k in keys if f'"{k}"' not in text]
    assert not missing, f"keys missing from contract artifact: {missing}"


@pytest.fixture(scope="module")
def contract_text() -> str:
    assert CONTRACT_PATH.is_file(), f"missing contract artifact: {CONTRACT_PATH}"
    return CONTRACT_PATH.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Artifact integrity
# --------------------------------------------------------------------------- #

def test_contract_artifact_is_present_and_versioned(contract_text):
    assert "# CLEO" in contract_text and "REST API Contract" in contract_text
    assert "REQ-7.1" in contract_text


def test_contract_declares_its_own_conformance_test_and_command(contract_text):
    assert "test_contract_conformance.py" in contract_text
    assert "python -m pytest" in contract_text


def test_contract_sections_are_uniquely_numbered(contract_text):
    numbers = re.findall(r"^## (\d+)\.", contract_text, re.M)
    assert numbers == ["1", "2", "3", "4", "5"], (
        f"level-2 section numbering is not unique/sequential: {numbers}"
    )


# --------------------------------------------------------------------------- #
# §1 inventory vs live app (routes + OpenAPI)
# --------------------------------------------------------------------------- #

def test_inventory_matches_registered_routes(contract_text):
    documented = _documented_endpoints(contract_text)
    live = _live_endpoints()
    # D8: Brand Kit Vault promoted (6 rows). D9: Agent Chat streaming surface
    # promoted (row 7, POST /api/agent/chat) — the documented inventory is now
    # eight rows (the generative-UI steer endpoint is row 8) and must match the
    # live app atomically with routes_agent.py.
    assert len(documented) == 8, f"artifact documents {len(documented)} routes"
    assert documented == live, (
        f"only in artifact: {sorted(documented - live)}; "
        f"only in app: {sorted(live - documented)}"
    )


def test_inventory_matches_openapi_schema(contract_text):
    from app.main import app

    openapi = app.openapi()
    for method, path in _documented_endpoints(contract_text):
        assert path in openapi["paths"], f"{path} missing from OpenAPI paths"
        assert method.lower() in openapi["paths"][path], (
            f"{method} {path} missing from OpenAPI paths"
        )


# --------------------------------------------------------------------------- #
# §3.3 compliance-check
# --------------------------------------------------------------------------- #

def test_compliance_check_keys_match_artifact(client, contract_text):
    _assert_documented(contract_text, COMPLIANCE_KEYS)
    body = client.post(
        "/api/compliance-check",
        json={"background_hex": "#0f172a", "foreground_hex": "#ffffff", "font_size_pt": 14},
    ).json()
    assert set(body) == COMPLIANCE_KEYS


def test_compliance_check_passing_contrast(client):
    body = client.post(
        "/api/compliance-check",
        json={"background_hex": "#0f172a", "foreground_hex": "#ffffff", "font_size_pt": 14},
    ).json()
    assert body["contrast_ratio"] > 4.5
    assert body["passes_wcag_aa"] is True
    assert body["passes_wcag_aaa"] is True
    assert body["min_required_aa"] == 4.5
    assert body["suggested_fg"] is None


def test_compliance_check_large_font_lowers_threshold(client):
    body = client.post(
        "/api/compliance-check",
        json={"background_hex": "#0f172a", "foreground_hex": "#94a3b8", "font_size_pt": 20},
    ).json()
    assert body["min_required_aa"] == 3.0


def test_compliance_check_failing_contrast_suggests_fg(client):
    body = client.post(
        "/api/compliance-check",
        json={"background_hex": "#0f172a", "foreground_hex": "#1e293b", "font_size_pt": 14},
    ).json()
    assert body["passes_wcag_aa"] is False
    assert isinstance(body["suggested_fg"], str)
    assert body["suggested_fg"].startswith("#")


def test_compliance_check_validation_error_uses_framework_list_shape(client):
    resp = client.post("/api/compliance-check", json={})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], list)


# --------------------------------------------------------------------------- #
# §3.1 ingest-product
# --------------------------------------------------------------------------- #

def test_ingest_missing_image_is_400_with_documented_message(client, contract_text):
    assert "At least one product image is required." in contract_text
    resp = client.post("/api/ingest-product", data={"product_name": "Aroma Diffuser"})
    assert resp.status_code == 400
    assert resp.json() == {"detail": "At least one product image is required."}


def test_ingest_response_matches_contract(client, monkeypatch, contract_text):
    import app.api.routes as routes

    monkeypatch.setattr(routes, "remove_background_and_segment", _fake_segment)
    _assert_documented(contract_text, INGEST_KEYS)

    png = _product_png()
    files = [
        ("files", ("diffuser-front.png", io.BytesIO(png), "image/png")),
        ("files", ("diffuser-side.png", io.BytesIO(png), "image/png")),
    ]
    body = client.post(
        "/api/ingest-product",
        data={"product_name": "Aroma Diffuser", "offer_objective": "Clearance"},
        files=files,
    ).json()

    assert set(body) == INGEST_KEYS
    assert len(body["raw_image_urls"]) == 2
    assert len(body["clean_image_paths"]) == 2
    # Legacy singular convenience fields mirror list element 0.
    assert body["raw_image_url"] == body["raw_image_urls"][0]
    assert body["clean_image_path"] == body["clean_image_paths"][0]
    for url in body["raw_image_urls"]:
        assert url.startswith("/static/uploads/")

    palette = body["palette_data"]
    for key in ("dominant_hex", "accent_hex", "background_gradient", "recommended_text_color"):
        assert key in palette

    bbox = body["product_bbox"]
    assert bbox == body["all_bboxes"][0]
    assert bbox["gaze_direction"] in ("left", "right", "center", "up", "down")
    assert set(bbox["canvas_size"]) == {"width", "height"}


# --------------------------------------------------------------------------- #
# §3.2 generate-ad
# --------------------------------------------------------------------------- #

def _product_bbox() -> dict:
    return {
        "x": 8, "y": 8, "w": 48, "h": 48,
        "relative_x": 0.125, "relative_y": 0.125,
        "relative_w": 0.75, "relative_h": 0.75,
        "gaze_direction": "right",
        "canvas_size": {"width": 64, "height": 64},
    }


def test_generate_ad_full_response_matches_contract(client, renders_dir, contract_text):
    _assert_documented(contract_text, GENERATE_KEYS)

    body = client.post(
        "/api/generate-ad",
        json={
            "product_name": "Aroma Diffuser",
            "product_description": "Ceramic ultrasonic diffuser with warm ambient light.",
            "offer_objective": "Clearance",
            "palette_data": _compliant_palette(),
            "product_bbox": _product_bbox(),
        },
    ).json()

    assert set(body) == GENERATE_KEYS

    # §4.4 run/render conventions.
    assert RUN_ID_RE.match(body["run_id"]), body["run_id"]
    assert set(body["rendered_image_urls"]) == set(RATIOS)
    for url in body["rendered_image_urls"].values():
        assert RENDER_URL_RE.match(url), url
        # The promised file exists on disk (D-7: path is iteration-scoped).
        assert (renders_dir / url.split("/static/renders/", 1)[1]).is_file()

    # Market-intelligence sub-schema (artifact §3.2 nested block).
    mi = body["market_intelligence"]
    for key in (
        "target_audience", "core_usp", "moodboard_keywords", "tone_of_voice",
        "key_value_props", "brand_palette",
    ):
        assert key in mi
    assert isinstance(mi["key_value_props"], list) and len(mi["key_value_props"]) == 3
    for key in ("primary", "accent", "complementary", "gradient"):
        assert key in mi["brand_palette"]

    # Variant specs share one documented shape.
    for spec_key in ("variant_a_spec", "variant_b_spec"):
        spec = body[spec_key]
        for key in (
            "variant_id", "headline", "subtext", "discount_tag", "cta_text",
            "bg_gradient", "text_color", "accent_color", "visual_hierarchy",
        ):
            assert key in spec, f"{spec_key} missing {key}"

    # Canvas layouts: one per documented ratio, element vocabulary as documented.
    assert set(body["canvas_layouts"]) == set(RATIOS)
    for layout in body["canvas_layouts"].values():
        for key in ("aspect_ratio", "width", "height", "background_gradient", "elements"):
            assert key in layout
        assert layout["elements"], "layout has no elements"
        for element in layout["elements"]:
            assert element["type"] in (
                "headline", "subtext", "product", "badge", "cta", "disclaimer", "logo",
                "spotlight", "behind_headline", "podium"
            )
            if element["type"] in ("spotlight", "behind_headline", "podium"):
                assert "id" in element
                assert "type" in element
                continue
            for key in ("id", "type", "x", "y", "w", "h"):
                assert key in element
            # The logo element carries no text/font_size (artifact §3.4).
            if element["type"] == "logo":
                assert "text" not in element
                assert "font_size" not in element

    # Compliance report sub-schema (artifact §3.3) and approval gate. The report
    # is a single verdict for the active variant, not one entry per ratio.
    report = body["compliance_report"]
    for key in (
        "overall_score", "is_approved", "wcag_21_audit", "text_density_audit",
        "safe_zone_audit", "saliency_eye_tracking", "iteration_count",
    ):
        assert key in report, f"compliance_report missing {key}"

    for key in (
        "contrast_ratio", "passes_wcag_aa", "passes_wcag_aaa", "min_required_aa", "suggested_fg",
    ):
        assert key in report["wcag_21_audit"]
    for key in (
        "text_area_px", "canvas_area_px", "text_coverage_pct", "passes_20pct_rule", "max_allowed_pct",
    ):
        assert key in report["text_density_audit"]
    for key in ("aspect_ratio", "passes_safe_zones", "violations", "safe_bounds"):
        assert key in report["safe_zone_audit"]
    for key in (
        "saliency_score", "gaze_direction", "gaze_alignment_pass", "reading_flow",
        "focal_weights", "heatmap_matrix",
    ):
        assert key in report["saliency_eye_tracking"]
    focal = report["saliency_eye_tracking"]["focal_weights"]
    for key in ("product_weight", "headline_weight", "cta_weight", "discount_badge_weight"):
        assert key in focal
    assert len(report["saliency_eye_tracking"]["heatmap_matrix"]) == 10

    # The one report describes the active variant's layout only.
    assert body["canvas_layouts"][report["safe_zone_audit"]["aspect_ratio"]]

    assert isinstance(body["overall_quality_score"], (int, float))
    assert body["overall_quality_score"] == pytest.approx(report["overall_score"])
    assert body["is_approved"] is report["is_approved"]
    assert body["is_approved"] == (body["overall_quality_score"] >= 0.85)
    assert 1 <= body["iteration_count"] <= 3
    assert body["iteration_count"] == report["iteration_count"]
    assert isinstance(body["self_correction_logs"], list)


def test_generate_ad_validation_error_uses_framework_list_shape(client):
    resp = client.post("/api/generate-ad", json={})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], list)


# --------------------------------------------------------------------------- #
# §3.4 ingest-url (REQ-10, promoted from the candidate seam)
# --------------------------------------------------------------------------- #

def _fake_url_html() -> bytes:
    return (
        b"<html><head><title>Wireless Headphones</title>"
        b"<meta property=\"og:title\" content=\"Wireless Headphones\">"
        b"<meta property=\"og:image\" content=\"/media/hero.jpg\">"
        b"</head><body></body></html>"
    )


def _fake_url_html_with_theme() -> bytes:
    return (
        b"<html><head><title>Wireless Headphones</title>"
        b"<meta property=\"og:title\" content=\"Wireless Headphones\">"
        b"<meta property=\"og:image\" content=\"/media/hero.jpg\">"
        b"<meta name=\"theme-color\" content=\"#1E3A8A\">"
        b"</head><body></body></html>"
    )


def _fake_url_http(monkeypatch):
    import app.ingest_url as ingest_url

    def _get(url, timeout=ingest_url.FETCH_TIMEOUT_SECONDS, **kwargs):
        if "product-page" in url:
            return "text/html", _fake_url_html()
        return "image/jpeg", _product_png()

    monkeypatch.setattr(ingest_url, "http_get", _get)


def test_ingest_url_response_matches_contract(client, monkeypatch, contract_text):
    _assert_documented(contract_text, INGEST_URL_KEYS)
    _fake_url_http(monkeypatch)
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/products/product-page.html"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == INGEST_URL_KEYS
    assert body["status"] == "success"
    assert body["raw_image_urls"][0].startswith("/static/uploads/")
    assert body["product_bbox"].get("canvas_size")

    # Pragmatic brand extraction (Pawan, 2026-10-18): no og:site_name and no
    # theme-color on this page -> empty name, palette-sourced colours.
    assert body["brand"] == ""
    colors = body["suggested_brand_colors"]
    assert set(colors) == SUGGESTED_BRAND_COLOR_KEYS
    assert colors["source"] == "product-palette"
    assert colors["primary_hex"] == body["palette_data"]["dominant_hex"]
    assert colors["secondary_hex"] == body["palette_data"]["accent_hex"]


def test_ingest_url_theme_color_wins_over_palette(client, monkeypatch):
    """(a) beats (b): a clean hex ``<meta name="theme-color">`` is the source
    of ``suggested_brand_colors`` and is normalized to lowercase ``#rrggbb``."""
    import app.ingest_url as ingest_url

    def _get(url, timeout=ingest_url.FETCH_TIMEOUT_SECONDS, **kwargs):
        if "product-page" in url:
            return "text/html", _fake_url_html_with_theme()
        return "image/jpeg", _product_png()

    monkeypatch.setattr(ingest_url, "http_get", _get)
    resp = client.post(
        "/api/ingest-url",
        json={"product_url": "https://store.example.com/products/product-page.html"},
    )
    assert resp.status_code == 200, resp.text
    colors = resp.json()["suggested_brand_colors"]
    assert colors == {
        "primary_hex": "#1e3a8a",
        "secondary_hex": None,
        "source": "theme-color",
    }


def test_ingest_url_validation_error_uses_framework_list_shape(client):
    resp = client.post("/api/ingest-url", json={})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], list)


def test_ingest_url_bad_scheme_is_documented_400(client, contract_text):
    assert "http://" in contract_text
    resp = client.post("/api/ingest-url", json={"product_url": "ftp://example.com/p"})
    assert resp.status_code == 400
    assert isinstance(resp.json()["detail"], str)


# --------------------------------------------------------------------------- #
# §3.4 Brand Kit Vault (REQ-9, promoted from the candidate seam — D8)
# --------------------------------------------------------------------------- #


def _brand_form(**overrides):
    form = {
        "brand_name": "Lumina Audio",
        "primary_hex": "#0f172a",
        "secondary_hex": "38BDF8",
        "font_family_preference": "playfair display",
        "default_disclaimer": "Free express shipping & 30-day money-back guarantee.",
    }
    form.update(overrides)
    return form


def test_brand_kit_roundtrip_matches_contract(client, contract_text):
    _assert_documented(contract_text, BRAND_KIT_KEYS)
    resp = client.post("/api/brand-kit", data=_brand_form())
    assert resp.status_code == 200, resp.text
    created = resp.json()
    assert set(created) == BRAND_KIT_KEYS
    assert created["status"] == "success"
    assert BRAND_ID_RE.match(created["brand_id"]), created["brand_id"]

    fetched = client.get(f"/api/brand-kit/{created['brand_id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created, "POST and GET bodies must be identical"

    # Normalization: optional-#'d 3-digit hex -> lowercase #rrggbb.
    assert created["primary_hex"] == "#0f172a"
    assert created["secondary_hex"] == "#38bdf8"
    assert created["font_family_preference"] == "Playfair Display"


def test_brand_kit_omitted_disclaimer_serializes_as_null(client):
    """Contract §3.4: optional fields are null when unset — an omitted
    default_disclaimer must echo null (create) and null (GET), never ""."""
    resp = client.post(
        "/api/brand-kit", data={"brand_name": "Null Disclaimer Kit"}
    )
    assert resp.status_code == 200, resp.text
    created = resp.json()
    assert created["default_disclaimer"] is None

    fetched = client.get(f"/api/brand-kit/{created['brand_id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json() == created, "POST and GET bodies must be identical"
    assert fetched.json()["default_disclaimer"] is None


def test_logo_never_upscaled_past_natural_size(tmp_path, monkeypatch):
    """REQ-9.2 / ARCH §8.1: a logo smaller than the placement box renders at
    its natural pixel size — scale is capped at 1.0 (50% fallback still
    applies)."""
    from app.canva_engine import layout_adapter

    # 40x40 logo: scale would be min(0.12*1080/40, 0.06*1080/40) = 1.62
    # without the cap -> the naive code enlarged it to 65px.
    logo = Image.new("RGBA", (40, 40), (15, 23, 42, 255))
    logo_path = tmp_path / "tiny_logo.png"
    logo.save(logo_path, format="PNG")

    layout = {
        "width": 1080,
        "height": 1080,
        "elements": [{"id": "n1", "type": "disclaimer", "x": 300, "y": 900, "w": 400, "h": 60, "text": "x"}],
    }
    layout_adapter._place_logo(layout, {"logo_path": str(logo_path)}, "1:1")

    logos = [el for el in layout["elements"] if el["type"] == "logo"]
    assert logos, "a small logo must still be placed"
    placed = logos[0]
    assert (placed["w"], placed["h"]) == (40, 40), placed
    # Not one element, and never converted to a text chip:
    assert "text" not in placed


def test_brand_kit_create_with_logo(client, contract_text):
    _assert_documented(contract_text, BRAND_KIT_KEYS)
    resp = client.post(
        "/api/brand-kit",
        data=_brand_form(),
        files={"logo_file": ("logo.png", io.BytesIO(_logo_png()), "image/png")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["logo_url"] == f"/static/uploads/{body['brand_id']}_logo.png"


def test_brand_kit_invalid_hex_is_object_400(client, contract_text):
    resp = client.post("/api/brand-kit", data=_brand_form(primary_hex="nothex"))
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "invalid_hex"


def test_brand_kit_invalid_logo_is_object_400(client, contract_text):
    # A PNG without alpha -> invalid_logo.
    resp = client.post(
        "/api/brand-kit",
        data=_brand_form(),
        files={"logo_file": ("no-alpha.png", io.BytesIO(_logo_png(alpha=False)), "image/png")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "invalid_logo"


def test_brand_kit_invalid_font_family_is_object_400(client, contract_text):
    resp = client.post(
        "/api/brand-kit", data=_brand_form(font_family_preference="Comic Sans")
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "invalid_font_family"


def test_brand_kit_disclaimer_too_long_is_object_400(client, contract_text):
    resp = client.post(
        "/api/brand-kit", data=_brand_form(default_disclaimer="x" * 301)
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "disclaimer_too_long"


def test_brand_kit_blank_name_is_object_400(client, contract_text):
    resp = client.post("/api/brand-kit", data=_brand_form(brand_name="   "))
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "invalid_brand_name"


def test_brand_kit_missing_name_is_framework_422(client):
    resp = client.post("/api/brand-kit", data=_brand_form(brand_name=None))
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], list)


def test_brand_kit_get_unknown_is_404_brand_not_found(client, contract_text):
    resp = client.get("/api/brand-kit/brand_deadbeef0000")
    assert resp.status_code == 404
    detail = resp.json()["detail"]
    assert detail["code"] == "brand_not_found"
    assert "brand_deadbeef0000" in detail["message"]


def test_generate_ad_unknown_brand_id_is_404(client, contract_text):
    resp = client.post(
        "/api/generate-ad",
        json={
            "product_name": "Aroma Diffuser",
            "palette_data": _compliant_palette(),
            "product_bbox": _product_bbox(),
            "brand_id": "brand_deadbeef0001",
        },
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "brand_not_found"


def test_generate_ad_with_brand_kit_applies_branding(client, renders_dir, contract_text):
    _assert_documented(contract_text, GENERATE_KEYS)

    created = client.post(
        "/api/brand-kit",
        data=_brand_form(
            primary_hex="#123456",
            secondary_hex="#fedcba",
        ),
    ).json()
    brand_id = created["brand_id"]

    body = client.post(
        "/api/generate-ad",
        json={
            "product_name": "Aroma Diffuser",
            "product_description": "Ceramic ultrasonic diffuser with warm ambient light.",
            "offer_objective": "Clearance",
            "palette_data": _compliant_palette(),
            "product_bbox": _product_bbox(),
            "brand_id": brand_id,
        },
    ).json()

    # Branding adds no top-level response keys.
    assert set(body) == GENERATE_KEYS

    # Exact stored hexes appear as overrides, not seeds.
    mi = body["market_intelligence"]
    assert mi["brand_palette"]["primary"] == "#123456"
    assert mi["brand_palette"]["accent"] == "#fedcba"

    # Pinned disclaimer text appears in every ratio's disclaimer element.
    for layout in body["canvas_layouts"].values():
        disc = [
            el
            for el in layout["elements"]
            if el["type"] == "disclaimer"
        ]
        assert disc and all(
            el["text"] == "Free express shipping & 30-day money-back guarantee."
            for el in disc
        )

    # Any logo element (only created kits with a stored logo produce one)
    # carries no text/font_size (artifact 3.4).
    for layout in body["canvas_layouts"].values():
        for element in layout["elements"]:
            if element["type"] == "logo":
                assert "text" not in element
                assert "font_size" not in element
