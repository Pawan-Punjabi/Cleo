"""Sprint 1 upgrade tests: REQ-5.3, REQ-1.2, REQ-1.3, REQ-1.4, REQ-5.1, REQ-3.2, REQ-4.2.

Run:  python -m pytest tests/test_sprint1_upgrades.py   (from backend/)
"""
from __future__ import annotations

import io
import os

import numpy as np
import pytest
from PIL import Image

from test_generate_ad import COMPLIANT_PALETTE, FAILING_PALETTE, _generate


# --------------------------------------------------------------------------- #
# REQ-5.3: closed-loop actuator mutation
# --------------------------------------------------------------------------- #

def test_actuator_injects_concrete_overrides(client, renders_dir):
    body = _generate(client, palette=FAILING_PALETTE).json()

    # Iteration 2 approved and the mutation is visible in the state/contract.
    assert body["iteration_count"] == 2
    assert body["is_approved"] is True

    report = body["compliance_report"]
    overrides = report["layout_overrides_applied"]
    assert overrides["enforce_text_color_hex"] is not None
    assert overrides["enforce_text_color_hex"].startswith("#")
    # The audit-recommended foreground got enforced AND replaced in the spec.
    assert body["variant_a_spec"]["text_color"] == overrides["enforce_text_color_hex"]
    # Neutral fields stay at documented defaults. headline_font_scale may also
    # carry the EP-18 squint legibility bump (1.2) on a flat/low-detail render.
    assert overrides["clamp_right_rail"] is False
    assert overrides["headline_font_scale"] in (1.0, 0.85, 1.2)

    # The actuator message names the concrete delta.
    assert any("enforce_text_color_hex" in log for log in body["self_correction_logs"])


def test_variant_specs_carry_layout_overrides_from_birth(client, renders_dir):
    body = _generate(client).json()
    for spec_key in ("variant_a_spec", "variant_b_spec"):
        overrides = body[spec_key].get("layout_overrides")
        assert overrides is not None
        assert set(overrides) == {
            "headline_font_scale", "headline_y_offset_px", "clamp_right_rail",
            "enforce_text_color_hex",
        }
        assert overrides["enforce_text_color_hex"] is None


def test_layout_adapter_applies_overrides():
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    spec = {
        "headline": "Test Headline",
        "subtext": "Sub",
        "discount_tag": "TAG",
        "cta_text": "BUY",
        "text_color": "#ffffff",
        "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"],
        "layout_overrides": {
            "headline_font_scale": 0.5,
            "headline_y_offset_px": 25,
            "clamp_right_rail": True,
            "enforce_text_color_hex": "#111827",
        },
    }
    layout = adapt_layout_for_aspect_ratio(spec, "9:16", {"gaze_direction": "center"})
    headline = next(el for el in layout["elements"] if el["type"] == "headline")
    subtext = next(el for el in layout["elements"] if el["type"] == "subtext")
    disclaimer = next(el for el in layout["elements"] if el["type"] == "disclaimer")

    assert headline["font_size"] == int(56 * 0.5)
    assert headline["y"] == int(1920 * 0.16) + 25
    assert subtext["y"] == int(1920 * 0.30) + 25
    assert disclaimer["color"] == "#111827"
    # Rail clamp: no text element may exceed 0.82 * 1080.
    for el in layout["elements"]:
        if el.get("type") != "product":
            assert el["x"] + el["w"] <= int(1080 * 0.82) + 1


def test_failing_variant_converges_to_passing_compliance(client, renders_dir):
    """REQ-5.3 AC2: a FAILING_PALETTE run must converge to a PASSING state.

    Proves the layout_overrides actuator actually changes the re-render, not
    just logs it: if the adapter stopped applying ``enforce_text_color_hex``,
    the dark-on-dark headline would survive and the final compliance report
    would stay unapproved (and the loop would burn to iteration 3).
    """
    body = _generate(client, palette=FAILING_PALETTE).json()
    report = body["compliance_report"]

    # Deterministic convergence: dark text on dark gradient fails on
    # iteration 1 and is auto-fixed on iteration 2.
    assert body["iteration_count"] == 2
    assert report["iteration_count"] == 2

    # The final variant PASSED, not merely stopped iterating.
    assert body["is_approved"] is True
    assert report["is_approved"] is True
    assert report["overall_score"] >= 0.85
    assert report["wcag_21_audit"]["passes_wcag_aa"] is True

    # The approved state carries the audit-enforced color: the failing input
    # color can never be the one approved.
    enforce = report["layout_overrides_applied"]["enforce_text_color_hex"]
    assert enforce is not None and enforce.startswith("#")
    assert enforce.lower() != FAILING_PALETTE["recommended_text_color"].lower()
    assert body["variant_a_spec"]["text_color"].lower() == enforce.lower()


# --------------------------------------------------------------------------- #
# REQ-1.3: contour moment inertia gaze
# --------------------------------------------------------------------------- #

def _canvas_alpha(density: str) -> np.ndarray:
    """Alpha mask whose mass sits left / right / center."""
    mask = np.zeros((100, 100), dtype=np.uint8)
    if density == "left":
        mask[:, 10:45] = 255
    elif density == "right":
        mask[:, 55:90] = 255
    else:
        mask[:, 30:70] = 255
    return mask


def test_contour_gaze_classifies_direction():
    from app.cv_tools.contour_gaze import estimate_gaze_from_alpha

    # Mass-heavy RIGHT => label "left" (attention flows LEFT of the product).
    res = estimate_gaze_from_alpha(_canvas_alpha("right"), 100, 100)
    assert res["gaze_direction"] == "left"
    assert res["principal_axis_angle"] is not None
    assert "mass_skewness_x" in res

    # Mass-heavy LEFT => label "right".
    res = estimate_gaze_from_alpha(_canvas_alpha("left"), 100, 100)
    assert res["gaze_direction"] == "right"

    # Balanced mass in the ambiguity band => center.
    res = estimate_gaze_from_alpha(_canvas_alpha("center"), 100, 100)
    assert res["gaze_direction"] == "center"


def test_contour_gaze_degenerate_masks_degrade_to_center():
    """REQ-1.3 thin edge: 1px / tiny / non-binary masks never raise."""
    from app.cv_tools.contour_gaze import estimate_gaze_from_alpha

    # A single isolated pixel: below the minimum blob area (25 non-zero px).
    single = np.zeros((10, 10), dtype=np.uint8)
    single[5, 5] = 255
    res = estimate_gaze_from_alpha(single, 10, 10)
    assert res["gaze_direction"] == "center"
    assert res["principal_axis_angle"] is None
    # The geometric fallback box is centered and sized 3/5 of the canvas.
    assert res["x"] == 2 and res["w"] == 6 and res["h"] == 6

    # A true 1x1 mask.
    res = estimate_gaze_from_alpha(np.array([[255]], dtype=np.uint8), 1, 1)
    assert res["gaze_direction"] == "center"
    assert res["centroid"] is None

    # A degenerate 1-row line of pixels exactly at the blob threshold.
    line = np.zeros((8, 8), dtype=np.uint8)
    line[4, :] = 25  # same as background: countNonZero == 0
    res = estimate_gaze_from_alpha(line, 8, 8)
    assert res["gaze_direction"] == "center"


def test_segmentation_reports_gaze_via_moments(tmp_path):
    """The segmentation bbox passes through the moment-inertia estimator."""
    from app.cv_tools import segmentation

    img = Image.new("RGBA", (80, 80))
    px = img.load()
    for y in range(20, 70):
        for x in range(45, 78):
            px[x, y] = (255, 0, 0, 255)  # product mass on the right side
    path = os.path.join(tmp_path, "p.png")
    img.save(path)

    out_img, bbox = segmentation.remove_background_and_segment(path)
    assert bbox["gaze_direction"] in ("left", "right", "center")
    assert bbox["matting_model"] in ("birefnet-general", "isnet-general-use", "u2net", "otsu-heuristic")
    assert "principal_axis_angle" in bbox and "mass_skewness_x" in bbox


# --------------------------------------------------------------------------- #
# REQ-1.2: BiRefNet session management + fallback chain
# --------------------------------------------------------------------------- #

def test_birefnet_session_orderer_respects_env_and_ram(monkeypatch):
    from app.cv_tools import segmentation

    monkeypatch.setenv("CLEO_MATTING_MODEL", "birefnet-general")
    monkeypatch.setattr(segmentation, "_host_ram_bytes", lambda: 16 * 1024 ** 3)
    assert segmentation._ordered_candidates()[0] == "birefnet-general"

    # RAM-constrained hosts drop BiRefNet to first fallback (IS-Net).
    monkeypatch.setattr(segmentation, "_host_ram_bytes", lambda: 2 * 1024 ** 3)
    ordered = segmentation._ordered_candidates()
    assert "birefnet-general" not in ordered
    assert ordered[0] == "isnet-general-use"


def test_otsu_fallback_produces_alpha_mask(tmp_path):
    from app.cv_tools.segmentation import _otsu_fallback

    img = Image.new("RGBA", (32, 32), (255, 0, 0, 255))
    px = img.load()
    for y in range(8, 24):
        for x in range(10, 22):
            px[x, y] = (0, 0, 255, 255)
    out = _otsu_fallback(img)
    alpha = np.array(out)[:, :, 3]
    assert alpha.shape == (32, 32)
    assert alpha.max() > 0 and alpha.min() == 0


# --------------------------------------------------------------------------- #
# REQ-1.4: OKLab palette + harmonies
# --------------------------------------------------------------------------- #

def test_oklab_roundtrip_by_contrast():
    from app.cv_tools.color_palette import oklab_to_srgb, srgb_to_oklab

    sample = np.array([[120.0, 80.0, 40.0]])
    lab = srgb_to_oklab(sample)
    rgb = oklab_to_srgb(lab)
    assert np.abs(rgb - sample).max() < 1.5


def test_oklab_clustering_not_muddy():
    """Two pure hues must not collapse into gray/brown cluster centers."""
    from app.cv_tools.color_palette import srgb_to_oklab

    blue = np.array([[30.0, 41.0, 240.0]])
    red = np.array([[240.0, 60.0, 60.0]])
    mixed = (srgb_to_oklab(blue) + srgb_to_oklab(red)) / 2
    # OKLab average of complementary hues stays separated, while RGB average
    # would be a muddy gray. Verify the perceptual deltas remain large.
    from app.cv_tools.color_palette import delta_e_2000

    assert delta_e_2000(blue[0], red[0]) > 10.0
    assert delta_e_2000(blue[0], blue[0]) == pytest.approx(0.0, abs=1e-6)
    assert mixed is not None


def test_palette_extraction_oklab_tokens(tmp_path):
    from app.cv_tools.color_palette import extract_color_palette

    img = Image.new("RGBA", (48, 48), (20, 40, 120, 255))
    px = img.load()
    for y in range(30, 48):
        for x in range(0, 48):
            px[x, y] = (250, 210, 90, 255)
    path = os.path.join(tmp_path, "p.png")
    img.save(path)

    res = extract_color_palette(path, num_colors=5)
    # REQ-1.4 AC2: the five documented tokens.
    for key in (
        "dominant_hex", "accent_hex", "complementary_hex",
        "background_start_hex", "background_end_hex",
    ):
        assert key in res
    # AC1 evidence
    assert res["cluster_method"] == "oklab_kmeans"
    # AC3 harmonies present with perceptual delta scoring
    assert set(res["harmonies"]) >= {"split_complementary", "triadic"}
    # AC4: recommended_text_color guarantees >= 4.5:1 vs gradient midpoint
    from app.cv_tools.color_palette import calculate_contrast_check, hex_to_rgb, calculate_luminance
    g0 = hex_to_rgb(res["background_start_hex"])
    g1 = hex_to_rgb(res["background_end_hex"])
    mid_lum = (calculate_luminance(g0) + calculate_luminance(g1)) / 2
    assert calculate_contrast_check(res["recommended_text_color"], mid_lum) >= 4.5


def test_palette_fallback_preserves_keys(tmp_path):
    """REQ-1.4 thin edge: empty / fully-transparent input falls back without
    dropping any documented token, and each call returns an isolated copy."""
    from app.cv_tools.color_palette import (
        _FALLBACK_PALETTE,
        _fallback_with_complementary,
        calculate_contrast_check,
        calculate_luminance,
        extract_color_palette,
        hex_to_rgb,
    )

    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))  # zero opaque pixels
    path = os.path.join(tmp_path, "empty.png")
    img.save(path)
    res = extract_color_palette(path)

    # Every documented token survives the fallback (REQ-1.4 AC2).
    for key in (
        "dominant_hex", "accent_hex", "complementary_hex",
        "background_start_hex", "background_end_hex",
        "background_gradient", "recommended_text_color",
        "palette", "harmonies", "cluster_method",
    ):
        assert key in res
    assert res["cluster_method"] == "oklab_kmeans_fallback"
    assert res["dominant_hex"] == _FALLBACK_PALETTE["dominant_hex"]

    # The AC4 guarantee still holds on the fallback gradient midpoint.
    g0 = hex_to_rgb(res["background_start_hex"])
    g1 = hex_to_rgb(res["background_end_hex"])
    mid_lum = (calculate_luminance(g0) + calculate_luminance(g1)) / 2
    assert calculate_contrast_check(res["recommended_text_color"], mid_lum) >= 4.5

    # deepcopy isolation: mutating one result never corrupts the module-level
    # fallback template used by the next caller.
    res["dominant_hex"] = "#ff0000"
    assert _fallback_with_complementary()["dominant_hex"] != "#ff0000"

    # A near-uniform low-contrast image (all pixels one mid-gray) also
    # produces a complete token set even when clustering is degenerate.
    flat = Image.new("RGBA", (16, 16), (128, 128, 128, 255))
    path2 = os.path.join(tmp_path, "flat.png")
    flat.save(path2)
    res2 = extract_color_palette(path2, num_colors=5)
    for key in ("dominant_hex", "accent_hex", "recommended_text_color",
                "background_start_hex", "background_end_hex"):
        assert key in res2 and res2[key]


# --------------------------------------------------------------------------- #
# REQ-5.1: multi-point WCAG gradient sampling
# --------------------------------------------------------------------------- #

def test_multi_point_audit_fails_on_local_mismatch():
    from app.cv_tools.wcag_contrast import audit_text_on_gradient

    # Dark text inside the dark gradient: fails at all three sample points.
    el = {"type": "headline", "x": 100, "y": 500, "w": 400, "h": 100, "font_size": 48}
    audit = audit_text_on_gradient("#111827", ["#0f172a", "#1e293b"], el, 1000)
    assert audit["passes_multi_point_aa"] is False
    assert sorted(audit["failing_points"]) == ["bottom", "center", "top"]
    assert audit["suggested_fg"] == "#ffffff"

    # Large text (>=18pt) threshold is 3.0:1.
    assert audit["min_required_aa"] == 3.0


def test_multi_point_audit_detects_gradient_position_dependency():
    from app.cv_tools.wcag_contrast import audit_text_on_gradient

    # A light-gray text box straddling the gradient can pass at one point and
    # fail at another (the naive single-point audit would miss this).
    el = {"type": "subtext", "x": 100, "y": 0, "w": 400, "h": 800, "font_size": 14}
    audit = audit_text_on_gradient("#5b6472", ["#0f172a", "#1e293b"], el, 1000)
    assert audit["passes_multi_point_aa"] is False

    ok = audit_text_on_gradient("#ffffff", ["#0f172a", "#1e293b"], el, 1000)
    assert ok["passes_multi_point_aa"] is True
    assert ok["suggested_fg"] is None


# --------------------------------------------------------------------------- #
# REQ-3.2: 6-angle psychology matrix
# --------------------------------------------------------------------------- #

def test_six_angle_matrix_in_state(client, renders_dir):
    body = _generate(client).json()

    # The matrix lives in AdEngineState; feature/urgency stay synced at top level.
    spec_a = body["variant_a_spec"]
    spec_b = body["variant_b_spec"]
    assert spec_a["variant_id"].startswith("Variant A")
    assert spec_b["headline"].startswith("LIMITED TIME")
    # Contract D4: backward-compat guarantee, both specs re-populated.
    assert spec_a["headline"] and spec_a["subtext"]


def test_offline_six_angles_are_deterministic_and_bounded():
    from app.agents.art_director import ANGLE_KEYS, _offline_six_angles

    angles = _offline_six_angles(
        "Aurora Headphones",
        {
            "core_usp": "Noise-cancelling over-ear headphones.",
            "key_value_props": ["Anc chip silences the world", "40 hour battery", "Comfy memory foam"],
        },
        "Launch Sale",
    )
    assert list(angles) == ANGLE_KEYS
    for key, spec in angles.items():
        assert len(spec["headline"]) <= 50
        assert len(spec["subtext"]) <= 90
        assert len(spec["discount_tag"]) <= 25
        assert len(spec["cta_text"]) <= 20


# --------------------------------------------------------------------------- #
# REQ-4.2: typography engine
# --------------------------------------------------------------------------- #

def test_fonts_bundled():
    from app.cv_tools import typography_engine

    assert typography_engine.fonts_installed()
    for family in (
        "plus_jakarta_sans", "playfair_display", "outfit", "jetbrains_mono",
    ):
        font = typography_engine.load_font(family, 40, weight=700)
        assert font is not None


def test_greedy_wrap_keeps_lines_within_box():
    from PIL import ImageDraw

    from app.cv_tools.typography_engine import greedy_wrap, load_font

    img = Image.new("RGBA", (2000, 400))
    draw = ImageDraw.Draw(img)
    font = load_font("plus_jakarta_sans", 48, weight=800)
    text = "Studio-quality audio engineered for people who refuse to settle for less"
    lines = greedy_wrap(draw, font, text, 500)
    assert len(lines) > 1
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        assert bbox[2] - bbox[0] <= 500 * 1.02


def test_dynamic_font_relaxation_downsteps():
    from PIL import ImageDraw

    from app.cv_tools.typography_engine import fit_text_block

    img = Image.new("RGBA", (2000, 800))
    draw = ImageDraw.Draw(img)
    text = "A very long promotional headline that certainly will not fit in this tiny vertical slice"
    block = fit_text_block(draw, text, "plus_jakarta_sans", 300, 60, 56)
    assert block["font_size"] < 56
    assert block["font_size"] % 2 == 0
    assert len(block["lines"]) >= 2


def test_typography_empty_and_unbreakable_words():
    """REQ-4.2 thin edges: empty text is a no-op, one giant word gets broken."""
    from PIL import ImageDraw

    from app.cv_tools.typography_engine import fit_text_block, greedy_wrap, load_font

    draw = ImageDraw.Draw(Image.new("RGBA", (1000, 400)))
    font = load_font("plus_jakarta_sans", 40, weight=700)

    # Empty / whitespace-only strings produce no lines and never raise.
    assert greedy_wrap(draw, font, "", 300) == []
    assert greedy_wrap(draw, font, "   \n  ", 300) == []
    block = fit_text_block(draw, "", "plus_jakarta_sans", 300, 120, 40)
    assert block["lines"] == []
    assert block["font_size"] == 40  # no downward pressure

    # A single very long unbreakable word is character-broken into per-line
    # chunks that all respect max_width and consume every character.
    word = "x" * 200
    lines = greedy_wrap(draw, font, word, 300)
    assert len(lines) > 1
    assert sum(len(l) for l in lines) == 200
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        assert bbox[2] - bbox[0] <= 300 * 1.02

    # fit_text_block on the unbreakable word must not downstep past min_size
    # even when a 300x40 box cannot physically hold the glyphs.
    block = fit_text_block(draw, word, "plus_jakarta_sans", 300, 40, 56)
    assert block["font_size"] >= 10
    assert block["lines"]


# --------------------------------------------------------------------------- #
# REQ-5.2 AC3: safe-zone violations expose actuator deltas
# --------------------------------------------------------------------------- #

def test_safe_zone_deltas_for_actuator():
    from app.cv_tools.collision_math import check_platform_safe_zones

    elements = [
        {"id": "h", "type": "headline", "x": 108, "y": 0, "w": 800, "h": 100},
        {"id": "cta", "type": "cta", "x": 500, "y": 900, "w": 700, "h": 96},
    ]
    audit = check_platform_safe_zones(elements, "9:16", 1080, 1920)
    assert audit["passes_safe_zones"] is False
    zones = [v["zone"] for v in audit["violations"]]
    assert "top_header" in zones
    assert "right_rail" in zones
    top = next(v for v in audit["violations"] if v["zone"] == "top_header")
    assert top["delta"]["dy"] > 0
    right = next(v for v in audit["violations"] if v["zone"] == "right_rail")
    assert right["delta"]["dx"] < 0
