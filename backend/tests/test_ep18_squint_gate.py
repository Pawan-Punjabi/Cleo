"""EP-18 REQ-18.1: thumbnail squint gate.

Covers the deterministic raster helper (``app/cv_tools/squint_gate.py``) and its
wiring into the compliance critic: identical pixels -> identical verdict,
graceful skip on unreadable input, product-dominant failures are report-only,
and the audit appears in ``compliance_report`` without changing the approval
formula (feasibility S1/S3).
"""

from __future__ import annotations

import base64
import io
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _render_support as rs  # noqa: E402

CENTRE_BOX = (200, 200, 600, 600)
CANVAS = (1080, 1080)


def _data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _product_image(path: Path) -> str:
    """A deterministic, detailed product cutout for the real-render matrix."""
    img = Image.new("RGB", (600, 600), (28, 32, 40))
    draw = ImageDraw.Draw(img)
    draw.ellipse([120, 120, 480, 480], fill=(220, 180, 120), outline=(255, 255, 255), width=6)
    draw.rectangle([210, 250, 390, 430], fill=(40, 60, 90))
    for i in range(0, 600, 30):
        draw.ellipse([i - 40, 200 + i // 3, i + 80, 420 + i // 4],
                     fill=(30 + i // 8, 90 + i // 6, 140 + i // 10))
    img.save(path)
    return str(path)


def _render_poster(engine, template, layout, product_path):
    """Render one composed poster and return (PNG data URI, merged layout)."""
    poster = engine.render(layout, template, [product_path], None)
    return _data_uri(poster.convert("RGB")), layout


def _dominant_box(layout: dict, dominant: str):
    el = next((e for e in layout["elements"] if e.get("type") == dominant), None)
    if el is None:
        return None
    return (el["x"], el["y"], el["w"], el["h"])


def _washed_out(img: Image.Image, box) -> Image.Image:
    """75% flat-grey overlay: a deliberately low-contrast negative."""
    img = img.convert("RGB")
    flat = Image.new("RGB", img.size, (128, 128, 128))
    return Image.blend(img, flat, 0.75)


def _blank_region(img: Image.Image, box) -> Image.Image:
    """Erase the region: the 'copy never painted' negative."""
    img = img.convert("RGB")
    x, y, w, h = box
    ImageDraw.Draw(img).rectangle([x, y, x + w, y + h], fill=(20, 20, 20))
    return img


def _striped(size: int = 1080) -> Image.Image:
    img = Image.new("RGB", (size, size), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for x in range(0, size, 40):
        draw.rectangle([x, 0, x + 19, size], fill=(0, 0, 0))
    return img


def _flat(size: int = 1080) -> Image.Image:
    return Image.new("RGB", (size, size), (128, 128, 128))


def test_unreadable_input_skips_without_failing():
    from app.cv_tools.squint_gate import run_squint_gate

    for bad in (None, "", "data:image/png;base64,not-base64!!"):
        audit = run_squint_gate(bad, "headline", CENTRE_BOX, CANVAS)
        assert audit["skipped"] is True
        assert audit["reason"] == "unreadable_render"


def test_verdict_is_deterministic():
    from app.cv_tools.squint_gate import run_squint_gate

    uri = _data_uri(_striped())
    first = run_squint_gate(uri, "headline", CENTRE_BOX, CANVAS)
    second = run_squint_gate(uri, "headline", CENTRE_BOX, CANVAS)
    assert first == second
    assert first["skipped"] is False


def test_detailed_region_is_legible_and_flat_region_is_not():
    from app.cv_tools.squint_gate import run_squint_gate

    detailed = run_squint_gate(_data_uri(_striped()), "headline", CENTRE_BOX, CANVAS)
    assert detailed["is_legible"] is True
    assert detailed["sub_score"] >= 0.5

    flat = run_squint_gate(_data_uri(_flat()), "headline", CENTRE_BOX, CANVAS)
    assert flat["is_legible"] is False
    assert flat["sub_score"] < 0.35
    # A clearly illegible headline region may be repaired.
    assert flat["needs_actuation"] is True


def test_product_dominant_failure_is_report_only():
    from app.cv_tools.squint_gate import run_squint_gate

    audit = run_squint_gate(_data_uri(_flat()), "product", CENTRE_BOX, CANVAS)
    assert audit["is_legible"] is False
    assert audit["report_only"] is True
    assert audit["needs_actuation"] is False


def test_region_outside_canvas_is_clamped():
    from app.cv_tools.squint_gate import region_metrics, downscale, decode_data_uri

    thumb = downscale(decode_data_uri(_data_uri(_striped())))
    metrics = region_metrics(thumb, (5000, 5000, 5000, 5000), CANVAS)
    assert metrics["sub_score"] <= 1.0


def test_critic_reports_squint_audit_without_changing_approval_gate():
    from app.agents.compliance_critic import run_compliance_critic_agent
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    state = rs.build_state()
    spec = state["variant_a_spec"]
    state["canvas_layouts"] = {
        ratio: adapt_layout_for_aspect_ratio(spec, ratio, {}) for ratio in rs.RATIOS
    }
    state["rendered_images"] = {"1:1": _data_uri(_flat())}

    run_compliance_critic_agent(state)

    report = state["compliance_report"]
    assert "squint_audit" in report
    audit = report["squint_audit"]
    assert audit["skipped"] is False
    assert audit["dominant"] == "headline"
    assert "sub_score" in audit and "is_legible" in audit
    # The approval formula is unchanged (EP-18 is advisory in the report).
    assert report["is_approved"] == (report["overall_score"] >= 0.85)


def test_critic_skips_squint_when_render_missing():
    from app.agents.compliance_critic import run_compliance_critic_agent
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    state = rs.build_state()
    spec = state["variant_a_spec"]
    state["canvas_layouts"] = {
        ratio: adapt_layout_for_aspect_ratio(spec, ratio, {}) for ratio in rs.RATIOS
    }
    state["rendered_images"] = {}

    run_compliance_critic_agent(state)

    assert state["compliance_report"]["squint_audit"]["skipped"] is True


# --- calibration on real Chromium renders (EP-18 S1/S3) ---------------------


def test_calibration_on_real_renders(tmp_path):
    """Thresholds calibrated on 6 templates x 4 ratios of real composed posters.

    Legitimate copy/product regions must pass (no false fails); deliberately
    degraded copy regions (heavy blur, 75% flat-grey wash, erased copy) must
    fail. Skips cleanly without Chromium or the render seam.
    """
    pytest.importorskip("app.render")
    rs.check_engine_or_html()

    from app.cv_tools.squint_gate import (
        PRODUCT_LEGIBLE_THRESHOLD,
        LEGIBLE_THRESHOLD,
        run_squint_gate,
    )
    from app.render.chromium import ChromiumRenderEngine
    from app.render.template_binder import build_layout
    from app.render.templates import TemplateResolver

    resolver = TemplateResolver()
    engine = ChromiumRenderEngine()
    product_path = _product_image(tmp_path / "product.png")

    legit_copy: list[tuple[str, float]] = []
    legit_product: list[tuple[str, float]] = []
    negative_failures: list[str] = []

    for slug in sorted(rs.EXPECTED_SLUGS):
        for ratio in rs.RATIOS:
            template = resolver.resolve(slug, ratio)
            assert template is not None, f"{slug}/{ratio}: template did not resolve"
            layout = build_layout(template, ratio, rs.variant_spec())
            dominant = "product" if slug == "product-hero" else "headline"
            uri, merged = _render_poster(engine, template, layout, product_path)
            box = _dominant_box(merged, dominant)
            assert box is not None, f"{slug}/{ratio}: dominant {dominant} not painted"

            canvas = (merged["width"], merged["height"])
            audit = run_squint_gate(uri, dominant, box, canvas)
            label = f"{slug}/{ratio}"
            assert audit["skipped"] is False, label
            if dominant == "product":
                assert audit["sub_score"] >= PRODUCT_LEGIBLE_THRESHOLD, (
                    f"{label}: legitimate product region scored {audit['sub_score']} "
                    f"< {PRODUCT_LEGIBLE_THRESHOLD}"
                )
                assert audit["is_legible"] is True, label
                legit_product.append((label, audit["sub_score"]))
            else:
                assert audit["sub_score"] >= LEGIBLE_THRESHOLD, (
                    f"{label}: legitimate copy region scored {audit['sub_score']} "
                    f"< {LEGIBLE_THRESHOLD}"
                )
                assert audit["is_legible"] is True, label
                legit_copy.append((label, audit["sub_score"]))

            if dominant == "product":
                continue

            poster = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
            variants = {
                "blur25": poster.filter(ImageFilter.GaussianBlur(25)),
                "washed_out": _washed_out(poster, box),
                "blank_region": _blank_region(poster, box),
            }
            for name, degraded in variants.items():
                neg = run_squint_gate(_data_uri(degraded), dominant, box, canvas)
                if neg["is_legible"] or neg["skipped"]:
                    negative_failures.append(
                        f"{label}/{name}: degraded copy was reported legible "
                        f"(sub_score={neg.get('sub_score')})"
                    )

    assert legit_copy and legit_product
    # Calibration evidence: the legitimate floor leaves real margin.
    assert min(score for _, score in legit_copy) >= LEGIBLE_THRESHOLD, (
        "legitimate copy floor fell below the calibrated threshold: "
        f"{min(legit_copy, key=lambda item: item[1])}"
    )
    assert not negative_failures, (
        "calibration negatives were not caught:\n  " + "\n  ".join(negative_failures)
    )


def test_real_render_verdict_is_deterministic(tmp_path):
    """Identical pixels from two real renders -> identical verdict (S3)."""
    pytest.importorskip("app.render")
    rs.check_engine_or_html()

    from app.cv_tools.squint_gate import run_squint_gate
    from app.render.chromium import ChromiumRenderEngine
    from app.render.template_binder import build_layout
    from app.render.templates import TemplateResolver

    template = TemplateResolver().resolve("bold-editorial", "1:1")
    assert template is not None
    engine = ChromiumRenderEngine()
    product_path = _product_image(tmp_path / "product.png")

    layout_a = build_layout(template, "1:1", rs.variant_spec())
    uri_a, merged_a = _render_poster(engine, template, layout_a, product_path)
    layout_b = build_layout(template, "1:1", rs.variant_spec())
    uri_b, merged_b = _render_poster(engine, template, layout_b, product_path)

    assert uri_a == uri_b, "identical renders produced different pixels"
    box_a = _dominant_box(merged_a, "headline")
    box_b = _dominant_box(merged_b, "headline")
    canvas_a = (merged_a["width"], merged_a["height"])
    canvas_b = (merged_b["width"], merged_b["height"])

    first = run_squint_gate(uri_a, "headline", box_a, canvas_a)
    second = run_squint_gate(uri_b, "headline", box_b, canvas_b)
    assert first == second
    assert first["skipped"] is False


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
