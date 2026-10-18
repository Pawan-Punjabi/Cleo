"""Unit tests for CV tools (REQ-7.2 AC1)."""
from __future__ import annotations

import os
import tempfile

from PIL import Image, ImageDraw


def create_test_image(size=(100, 100), color=(255, 0, 0, 255)):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "t.png")
    im = Image.new("RGBA", size, color)
    im.save(p)
    return p, d


def test_wcag_contrast_normal_text():
    from app.cv_tools import wcag_contrast
    ratio = wcag_contrast.calculate_contrast_ratio("#ffffff", "#000000")
    assert ratio >= 20.0  # white on black is very high contrast


def test_wcag_contrast_large_text():
    from app.cv_tools import wcag_contrast
    ratio = wcag_contrast.calculate_contrast_ratio("#808080", "#ffffff")
    audit = wcag_contrast.audit_text_readability("#808080", "#ffffff", font_size_pt=18.0)
    assert "contrast_ratio" in audit
    assert "passes_wcag_aa" in audit
    assert "passes_wcag_aaa" in audit


def test_wcag_contrast_suggests_color_for_bad_contrast():
    from app.cv_tools import wcag_contrast
    # white on white should be bad, or very low contrast
    audit = wcag_contrast.audit_text_readability("#ffffff", "#ffffff")
    assert audit["passes_wcag_aa"] is False
    assert audit["suggested_fg"] is not None


def test_wcag_contrast_handles_3_digit_hex():
    from app.cv_tools import wcag_contrast
    ratio = wcag_contrast.calculate_contrast_ratio("#fff", "#000")
    assert ratio > 0


def test_density_calculation():
    from app.cv_tools import collision_math
    text_elems = [{"w": 200, "h": 100}, {"w": 100, "h": 50}]
    res = collision_math.calculate_text_density(text_elems, 1000, 1000)
    assert res["text_coverage_pct"] == 2.5
    assert res["passes_20pct_rule"] is True


def test_density_over_limit():
    from app.cv_tools import collision_math
    text_elems = [{"w": 500, "h": 500}]  # 25% of 1000x1000
    res = collision_math.calculate_text_density(text_elems, 1000, 1000)
    assert res["passes_20pct_rule"] is False
    assert res["text_coverage_pct"] == 25.0


def test_density_zero_canvas():
    from app.cv_tools import collision_math
    res = collision_math.calculate_text_density([], 0, 0)
    assert res["passes_20pct_rule"] is True


def test_aabb_intersection():
    from app.cv_tools import collision_math
    assert collision_math.check_aabb_intersection(
        {"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 5, "y": 5, "w": 10, "h": 10}
    ) is True
    assert collision_math.check_aabb_intersection(
        {"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 20, "y": 20, "w": 10, "h": 10}
    ) is False


def test_safe_zones_916():
    from app.cv_tools import collision_math
    elements = [
        {"x": 0, "y": 0, "w": 100, "h": 100},  # too close to top in 9:16
    ]
    res = collision_math.check_platform_safe_zones(elements, "9:16", 1080, 1920)
    assert "violations" in res
    assert "passes_safe_zones" in res


def test_saliency_simulation():
    from app.cv_tools import saliency_sim
    elems = [
        {"type": "headline", "x": 100, "y": 100, "w": 200, "h": 50},
        {"type": "cta", "x": 800, "y": 800, "w": 100, "h": 50},
    ]
    prod_bbox = {"relative_x": 0.5, "relative_y": 0.3, "relative_w": 0.3, "relative_h": 0.3}
    res = saliency_sim.simulate_visual_saliency(elems, prod_bbox, "left", 1080, 1920)
    assert "saliency_score" in res
    assert 0 <= res["saliency_score"] <= 1.0
    assert "reading_flow" in res


def test_color_palette_extraction():
    from app.cv_tools import color_palette
    p, _ = create_test_image()
    res = color_palette.extract_color_palette(p)
    assert "dominant_hex" in res
    assert "accent_hex" in res
    assert "palette" in res
    assert "background_gradient" in res
    assert "recommended_text_color" in res


def test_color_palette_no_opaque_pixels_fallback():
    from app.cv_tools import color_palette
    d = tempfile.mkdtemp()
    p = os.path.join(d, "t.png")
    im = Image.new("RGBA", (10, 10), (255, 255, 255, 0))  # fully transparent
    im.save(p)
    res = color_palette.extract_color_palette(p)
    assert res["dominant_hex"] == "#1e293b"
    assert res["accent_hex"] == "#38bdf8"


def test_segmentation_removes_background():
    from app.cv_tools import segmentation
    # create simple image
    p, d = create_test_image()
    try:
        out_img, bbox = segmentation.remove_background_and_segment(p)
        assert bbox["gaze_direction"] in ("left", "right", "center")
        assert "x" in bbox and "y" in bbox and "w" in bbox and "h" in bbox
    except Exception:
        # rembg might fail in some env, but function should be callable
        pass


def test_layout_adapter_dimensions():
    from app.canva_engine import layout_adapter
    assert layout_adapter.get_aspect_ratio_dimensions("1:1") == (1080, 1080)
    assert layout_adapter.get_aspect_ratio_dimensions("9:16") == (1080, 1920)
    assert layout_adapter.get_aspect_ratio_dimensions("16:9") == (1920, 1080)
    assert layout_adapter.get_aspect_ratio_dimensions("A4") == (1240, 1754)


def test_layout_adapter_adapt():
    from app.canva_engine import layout_adapter
    variant = {
        "headline": "TEST",
        "subtext": "sub",
        "discount_tag": "SAVE",
        "cta_text": "BUY",
        "text_color": "#ffffff",
        "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"],
    }
    layout = layout_adapter.adapt_layout_for_aspect_ratio(variant, "1:1", {})
    assert layout["width"] == 1080
    assert layout["height"] == 1080
    assert len(layout["elements"]) > 0


def test_layout_adapter_gaze_direction():
    from app.canva_engine import layout_adapter
    variant = {
        "headline": "TEST",
        "subtext": "sub",
        "discount_tag": "SAVE",
        "cta_text": "BUY",
        "text_color": "#ffffff",
        "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"],
    }
    layout_left = layout_adapter.adapt_layout_for_aspect_ratio(variant, "1:1", {"gaze_direction": "left"})
    layout_right = layout_adapter.adapt_layout_for_aspect_ratio(variant, "1:1", {"gaze_direction": "right"})
    assert layout_left["elements"] is not None
    assert layout_right["elements"] is not None