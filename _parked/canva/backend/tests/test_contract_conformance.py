"""Contract conformance: live app vs docs/api-contract-v1.md (REQ-7.1 AC2).

Run:  python -m pytest            (from backend/)

These tests bind three things together so they cannot silently diverge:
  1. the committed artifact's endpoint inventory,
  2. the routes actually registered by ``app.main``,
  3. the response / error shapes and status codes the artifact documents.

Nothing here uses a real Canva or Gemini credential: Canva HTTP traffic is
mocked with respx (``canva_fakes``), the segmentation step is monkeypatched
deterministically, and ``conftest`` clears ``GEMINI_API_KEY`` before the app
imports so the market-intelligence agent uses its deterministic fallback.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import httpx
import pytest
from PIL import Image

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from canva_fakes import CANVA_BASE, canva_mock, make_run, mock_full_publish, token_response

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "docs" / "api-contract-v1.md"

RATIOS = ("1:1", "9:16", "16:9", "A4")

# Exact top-level response keys documented in artifact §3.2 (POST /api/generate-ad).
GENERATE_KEYS = {
    "run_id", "market_intelligence", "variant_a_spec", "variant_b_spec",
    "active_variant", "canva_designs", "rendered_image_urls", "rendered_images",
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

# Exact response keys documented in artifact §4.1 (GET /api/canva/status).
STATUS_KEYS = {"connected", "state", "canva_user_id", "scopes", "expires_at"}

# Exact response keys documented in artifact §4.5 (GET /api/publish/{job_id}).
PUBLISH_JOB_KEYS = {"job_id", "run_id", "status", "results", "error"}

# Exact response keys documented in artifact §4.5 PublishResult.
PUBLISH_RESULT_KEYS = {
    "format", "variant", "status", "design_id", "design_url", "thumbnail_url",
    "clean_product_asset_id", "error",
}

# Exact response keys documented in artifact §4.6 (GET /api/export/{job_id}).
EXPORT_JOB_KEYS = {"job_id", "status", "download_urls", "error"}

RUN_ID_RE = re.compile(r"^run_[0-9a-f]{8}$")
JOB_ID_RE = re.compile(r"^job_[0-9a-f]{12}$")
RENDER_URL_RE = re.compile(r"^/static/renders/run_[0-9a-f]{8}/[A-Za-z0-9-]+\.png$")
EXPIRES_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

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
    assert numbers == ["1", "2", "3", "4", "5", "6"], (
        f"level-2 section numbering is not unique/sequential: {numbers}"
    )


# --------------------------------------------------------------------------- #
# §1 inventory vs live app (routes + OpenAPI)
# --------------------------------------------------------------------------- #

def test_inventory_matches_registered_routes(contract_text):
    documented = _documented_endpoints(contract_text)
    live = _live_endpoints()
    assert len(documented) == 11, f"artifact documents {len(documented)} routes"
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
        # The promised file exists on disk.
        assert (renders_dir / body["run_id"] / url.split("/")[-1]).is_file()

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
    assert set(body["canva_designs"]) == set(RATIOS)
    for layout in body["canva_designs"].values():
        for key in ("aspect_ratio", "width", "height", "background_gradient", "elements"):
            assert key in layout
        assert layout["elements"], "layout has no elements"
        for element in layout["elements"]:
            assert element["type"] in (
                "headline", "subtext", "product", "badge", "cta", "disclaimer"
            )
            for key in ("id", "type", "x", "y", "w", "h"):
                assert key in element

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
    assert body["canva_designs"][report["safe_zone_audit"]["aspect_ratio"]]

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
# §4.1–4.4 Canva status / OAuth / disconnect
# --------------------------------------------------------------------------- #

def test_status_shape_disconnected(client, contract_text):
    _assert_documented(contract_text, STATUS_KEYS)
    body = client.get("/api/canva/status").json()
    assert set(body) == STATUS_KEYS
    assert body["connected"] is False
    assert body["state"] == "not_connected"


def test_status_shape_connected(client, connect):
    connect()
    body = client.get("/api/canva/status").json()
    assert set(body) == STATUS_KEYS
    assert body["connected"] is True
    assert body["state"] == "connected"
    assert EXPIRES_AT_RE.match(body["expires_at"]), body["expires_at"]


def test_authorize_redirects_with_pkce_and_no_secret(client):
    resp = client.get("/api/canva/oauth/authorize", follow_redirects=False)
    assert resp.status_code == 302
    location = resp.headers["location"]
    assert location.startswith("https://www.canva.com/api/oauth/authorize")
    assert "code_challenge=" in location
    assert "code_challenge_method=s256" in location
    assert "client_id=test-client-id" in location
    assert "client_secret" not in location
    assert "redirect_uri=" in location


def test_authorize_is_503_when_client_id_unset(client, monkeypatch):
    monkeypatch.delenv("CANVA_CLIENT_ID", raising=False)
    resp = client.get("/api/canva/oauth/authorize", follow_redirects=False)
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "canva_api_error"


def test_callback_redirect_targets(client, contract_text):
    base = "http://localhost:3000/"
    assert "canva=access_denied" in contract_text
    assert "canva={connected" in contract_text or "?canva=connected" in contract_text

    # §4.3: any truthy `error` param collapses to access_denied; the bare
    # `error` target is reserved for missing code/state or unknown state.
    denied = client.get(
        "/api/canva/oauth/callback",
        params={"error": "access_denied"},
        follow_redirects=False,
    )
    assert denied.status_code == 302
    assert denied.headers["location"] == base + "?canva=access_denied"

    server_error = client.get(
        "/api/canva/oauth/callback",
        params={"error": "server_error", "error_description": "boom"},
        follow_redirects=False,
    )
    assert server_error.status_code == 302
    assert server_error.headers["location"] == base + "?canva=access_denied"

    missing = client.get(
        "/api/canva/oauth/callback",
        follow_redirects=False,
    )
    assert missing.status_code == 302
    assert missing.headers["location"] == base + "?canva=error"

    unknown_state = client.get(
        "/api/canva/oauth/callback",
        params={"code": "abc", "state": "unknown"},
        follow_redirects=False,
    )
    assert unknown_state.status_code == 302
    assert unknown_state.headers["location"] == base + "?canva=error"


def test_callback_happy_path_connects_and_redirects(client):
    begin = client.get("/api/canva/oauth/authorize", follow_redirects=False)
    state = dict(
        pair.split("=", 1) for pair in begin.headers["location"].split("?", 1)[1].split("&")
    )["state"]

    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/oauth/token").mock(
            return_value=httpx.Response(200, json=token_response())
        )
        mock.get(f"{CANVA_BASE}/users/me").mock(
            return_value=httpx.Response(200, json={"team_user": {"user_id": "u-1"}})
        )

        resp = client.get(
            "/api/canva/oauth/callback",
            params={"code": "abc", "state": state},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert resp.headers["location"] == "http://localhost:3000/?canva=connected"

    assert client.get("/api/canva/status").json()["connected"] is True


def test_disconnect_returns_exact_documented_body(client, connect):
    connect()
    body = client.post("/api/canva/disconnect").json()
    assert body == {"connected": False, "state": "not_connected"}
    assert client.get("/api/canva/status").json()["connected"] is False


# --------------------------------------------------------------------------- #
# §4.5 publish
# --------------------------------------------------------------------------- #

def test_publish_unsupported_format_is_422(client, contract_text):
    assert "unsupported_format" in contract_text
    resp = client.post(
        "/api/canva/publish",
        json={"run_id": "run_deadbeef", "formats": ["gif"], "strategy": "image"},
    )
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    # §2: endpoint errors are an object with exactly {code, message}.
    assert detail["code"] == "unsupported_format"
    assert set(detail) == {"code", "message"}


def test_publish_unsupported_strategy_is_422(client):
    # A valid format is required: §4.5 validates formats before strategy.
    resp = client.post(
        "/api/canva/publish",
        json={"run_id": "run_deadbeef", "formats": ["1:1"], "strategy": "autofill"},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "unsupported_strategy"


def test_publish_unknown_run_is_404(client):
    resp = client.post(
        "/api/canva/publish",
        json={"run_id": "run_deadbeef", "formats": ["1:1"], "strategy": "image"},
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "run_not_found"


def test_publish_unapproved_run_is_409(client, renders_dir):
    make_run(renders_dir, run_id="run_cafebabe", approved=False)
    resp = client.post(
        "/api/canva/publish",
        json={"run_id": "run_cafebabe", "formats": ["1:1"], "strategy": "image"},
    )
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "not_approved"


def test_publish_202_job_lifecycle_matches_artifact(client, renders_dir, contract_text):
    _assert_documented(contract_text, PUBLISH_JOB_KEYS)
    _assert_documented(contract_text, PUBLISH_RESULT_KEYS)
    make_run(renders_dir, run_id="run_cafebabe", approved=True)

    start = client.post(
        "/api/canva/publish",
        json={"run_id": "run_cafebabe", "formats": ["1:1"], "strategy": "image"},
    )
    assert start.status_code == 202
    started = start.json()
    assert set(started) == {"job_id", "status"}
    assert JOB_ID_RE.match(started["job_id"]), started["job_id"]
    assert started["status"] == "running"

    # TestClient runs background tasks synchronously: without a Canva
    # connection the job finishes failed with the documented taxonomy code.
    job = client.get(f"/api/canva/publish/{started['job_id']}").json()
    assert set(job) == PUBLISH_JOB_KEYS
    assert job["run_id"] == "run_cafebabe"
    assert job["status"] in ("running", "completed", "partial", "failed")
    assert job["status"] == "failed"
    assert job["error"]["code"] == "token_expired"


def test_publish_happy_path_results_match_publishresult_schema(
    client, renders_dir, connect
):
    connect()
    make_run(renders_dir, run_id="run_cafebabe", approved=True)

    with canva_mock() as mock:
        mock_full_publish(mock)

        start = client.post(
            "/api/canva/publish",
            json={"run_id": "run_cafebabe", "formats": ["1:1"], "strategy": "image"},
        )
        assert start.status_code == 202
        job_id = start.json()["job_id"]

        job = client.get(f"/api/canva/publish/{job_id}").json()

    assert job["status"] == "completed"
    assert job["error"] is None
    assert len(job["results"]) == 1
    for result in job["results"]:
        assert set(result) == PUBLISH_RESULT_KEYS
        assert result["status"] == "success"


def test_publish_unknown_job_is_404(client):
    resp = client.get("/api/canva/publish/job_000000000000")
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "job_not_found"


# --------------------------------------------------------------------------- #
# §4.6 export + §4.7 upstream taxonomy rows
# --------------------------------------------------------------------------- #

def test_export_requires_connection_is_401(client, contract_text):
    assert "token_expired" in contract_text
    resp = client.post("/api/canva/export", json={"design_id": "Dsg123", "format": "png"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "token_expired"


def test_export_unsupported_format_is_422(client):
    resp = client.post("/api/canva/export", json={"design_id": "Dsg123", "format": "gif"})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], list)


@pytest.mark.parametrize(
    "upstream,expected_status,expected_code",
    [
        (401, 401, "token_expired"),
        (403, 403, "insufficient_scope"),
        (422, 422, "plan_restricted"),
        (429, 429, "rate_limited"),
        (500, 502, "canva_unreachable"),
    ],
)
def test_export_upstream_errors_map_per_artifact_taxonomy(
    client, connect, upstream, expected_status, expected_code
):
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/exports").mock(
            return_value=httpx.Response(upstream, json={"message": "boom"})
        )
        resp = client.post("/api/canva/export", json={"design_id": "Dsg123", "format": "png"})

    assert resp.status_code == expected_status
    assert resp.json()["detail"]["code"] == expected_code


def test_export_job_lifecycle_matches_artifact(client, connect):
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/exports").mock(
            return_value=httpx.Response(
                200, json={"job": {"id": "exp-1", "status": "in_progress"}}
            )
        )
        start = client.post("/api/canva/export", json={"design_id": "Dsg123", "format": "png"})
        assert start.status_code == 202
        started = start.json()
        assert set(started) == {"job_id", "status"}
        assert started["job_id"] == "exp-1"
        assert started["status"] == "running"

        mock.get(f"{CANVA_BASE}/exports/exp-1").mock(
            return_value=httpx.Response(
                200,
                json={
                    "job": {
                        "id": "exp-1",
                        "status": "success",
                        "urls": ["https://cdn.example/e1.png"],
                    }
                },
            )
        )
        # Export jobs are keyed by Canva's own id; status is re-read from Canva.
        job = client.get("/api/canva/export/exp-1").json()

    assert set(job) == EXPORT_JOB_KEYS
    assert job["status"] == "completed"
    assert job["download_urls"] == ["https://cdn.example/e1.png"]
    assert job["error"] is None


def test_export_failed_job_maps_error_codes(client, connect):
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/exports").mock(
            return_value=httpx.Response(200, json={"job": {"id": "exp-2", "status": "success"}})
        )
        client.post("/api/canva/export", json={"design_id": "Dsg123", "format": "png"})
        mock.get(f"{CANVA_BASE}/exports/exp-2").mock(
            return_value=httpx.Response(
                200,
                json={
                    "job": {
                        "id": "exp-2",
                        "status": "failed",
                        "error": {"code": "license_required", "message": "Upgrade to export."},
                    }
                },
            )
        )
        job = client.get("/api/canva/export/exp-2").json()

    assert job["status"] == "failed"
    assert job["error"]["code"] == "plan_restricted"
    assert job["download_urls"] == []


# --------------------------------------------------------------------------- #
# §2 / §4.3 auth-gate footnote
# --------------------------------------------------------------------------- #

def test_api_key_gate_matches_artifact_footnote(client, monkeypatch):
    monkeypatch.setenv("CLEO_API_KEY", "sekrit")

    unauth = client.get("/api/canva/status")
    assert unauth.status_code == 401
    assert unauth.json()["detail"]["code"] == "unauthorized"

    ok = client.get("/api/canva/status", headers={"X-API-Key": "sekrit"})
    assert ok.status_code == 200
    assert set(ok.json()) == STATUS_KEYS
