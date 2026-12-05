"""End-to-end ``/api/generate-ad`` (no Canva, no Gemini; real PIL rendering)."""

from __future__ import annotations

import base64

import pytest

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}

# Dark text on a dark background: fails WCAG on iteration 1, auto-fixed on 2.
FAILING_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#0f172a",
    "accent_hex": "#38bdf8",
}

RATIOS = {"1:1", "9:16", "16:9", "A4"}


def _generate(client, palette=COMPLIANT_PALETTE, **overrides):
    payload = {
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch week 25% off",
        "product_description": "Noise-cancelling over-ear headphones.",
        "palette_data": palette,
        "product_bbox": {},
    }
    payload.update(overrides)
    return client.post("/api/generate-ad", json=payload)


def test_generate_ad_full_run_renders_and_approves(client, renders_dir):
    response = _generate(client)
    assert response.status_code == 200
    body = response.json()

    assert body["run_id"].startswith("run_")
    assert body["is_approved"] is True
    assert body["overall_quality_score"] >= 0.85
    assert body["iteration_count"] == 1
    assert set(body["rendered_image_urls"]) == RATIOS
    assert set(body["rendered_images"]) == RATIOS

    run_dir = renders_dir / body["run_id"]
    for ratio in RATIOS:
        stem = ratio.replace(":", "-")
        # D-7: renders are iteration-scoped; this run converges on iteration 1.
        assert (run_dir / "iter1" / f"{stem}.png").is_file()
        assert body["rendered_image_urls"][ratio] == f"/static/renders/{body['run_id']}/iter1/{stem}.png"

        # The payloads are data URIs; the base64 tail must decode to PNG bytes.
        data_uri = body["rendered_images"][ratio]
        assert data_uri.startswith("data:image/png;base64,")
        payload = base64.b64decode(data_uri.split(",", 1)[1])
        assert payload.startswith(b"\x89PNG\r\n\x1a\n")

    assert (run_dir / "manifest.json").is_file()


def test_generate_ad_manifest_records_approval(client, renders_dir):
    import json

    body = _generate(client).json()
    manifest = json.loads((renders_dir / body["run_id"] / "manifest.json").read_text("utf-8"))
    assert manifest["run_id"] == body["run_id"]
    assert manifest["is_approved"] is True


def test_generate_ad_self_corrects_contrast_and_converges(client, renders_dir):
    response = _generate(client, palette=FAILING_PALETTE)
    assert response.status_code == 200
    body = response.json()

    assert body["iteration_count"] == 2
    assert body["is_approved"] is True
    assert any("contrast" in log.lower() for log in body["self_correction_logs"])
    assert body["compliance_report"]["is_approved"] is True
    assert set(body["rendered_images"]) == RATIOS


def test_generate_ad_honors_active_variant_b(client, renders_dir):
    response = _generate(client, active_variant="B")
    assert response.status_code == 200
    body = response.json()
    assert body["active_variant"] == "B"
    assert body["variant_b_spec"]["headline"].startswith("LIMITED TIME")
    assert set(body["rendered_images"]) == RATIOS
    assert set(body["rendered_image_urls"]) == RATIOS


def test_generate_ad_active_variant_lowercase_b_is_interpreted(client, renders_dir):
    response = _generate(client, active_variant="b")
    assert response.status_code == 200
    body = response.json()
    assert body["active_variant"] == "b" or body["active_variant"] == "B"
    assert set(body["rendered_images"]) == RATIOS


@pytest.mark.parametrize("missing", ["palette_data", "product_bbox", "product_name"])
def test_generate_ad_requires_core_fields(client, renders_dir, missing):
    payload = {
        "product_name": "X",
        "palette_data": COMPLIANT_PALETTE,
        "product_bbox": {},
    }
    payload.pop(missing)
    response = client.post("/api/generate-ad", json=payload)
    assert response.status_code == 422


def test_generate_ad_fails_without_writing_a_fallback_poster(
    client, renders_dir, monkeypatch
):
    """A dead image engine must surface as an error — never a placeholder render."""
    import app.agents.canvas_builder as canvas_builder
    from app.llm.image_gen import AdPostersResult, _set_last_error

    monkeypatch.setattr(
        canvas_builder,
        "generate_commercial_ad_ratios",
        lambda *a, **k: AdPostersResult(provider="none"),
    )
    _set_last_error("Google Flow did not finish generating within 180s.")

    response = _generate(
        client,
        product_name="Broken Flow",
        image_prompt="a product on a podium",
    )

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["code"] == "image_generation_failed"
    assert "Google Flow did not finish" in detail["message"]
    assert not list(renders_dir.glob("run_*/iter1/*.png"))


def test_ingest_product_requires_at_least_one_image(client):
    response = client.post("/api/ingest-product", data={"product_name": "X"})
    assert response.status_code == 400


def test_compliance_check_standalone(client):
    response = client.post(
        "/api/compliance-check",
        json={"foreground_hex": "#ffffff", "background_hex": "#0f172a"},
    )
    assert response.status_code == 200
    assert response.json()["passes_wcag_aa"] is True
