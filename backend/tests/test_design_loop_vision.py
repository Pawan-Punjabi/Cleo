"""Product Vision Analyzer tests (design-reasoning loop, step 1 — hybrid CV+Gemini).

Offline-first: conftest pops GEMINI_API_KEY, so the analyzer runs pure CV —
deterministic facts (shape, dominant colors, brightness, contrast, edge
density, material guess) with EMPTY judgment fields. Under pytest no image
generation or network ever happens; images here are synthesized with PIL.
"""

from __future__ import annotations

import copy

import numpy as np
from PIL import Image, ImageDraw

from app.agents.design_loop import compose as design_compose
from app.agents.design_loop import concepts as design_concepts
from app.cv_tools import vision_facts as vf

# --------------------------------------------------------------------------- #
# Pure CV facts on synthesized photos
# --------------------------------------------------------------------------- #


def _flat_image(color: tuple[int, int, int], size: tuple[int, int] = (128, 128)):
    return Image.new("RGB", size, color)


def _checkerboard_image(size: tuple[int, int] = (128, 128), block: int = 16):
    img = Image.new("RGB", size, (20, 20, 20))
    draw = ImageDraw.Draw(img)
    for y in range(0, size[1], block):
        for x in range(0, size[0], block):
            if (x // block + y // block) % 2 == 0:
                draw.rectangle([x, y, x + block - 1, y + block - 1], fill=(230, 230, 230))
    return img


def test_missing_file_returns_none():
    assert vf.analyze_product_image("") is None
    assert vf.analyze_product_image("does_not_exist.png") is None


def test_facts_are_deterministic(tmp_path):
    path = tmp_path / "photo.png"
    _flat_image((18, 22, 30)).save(path)
    first = vf.analyze_product_image(str(path))
    second = vf.analyze_product_image(str(path))
    assert first == second
    assert first is not None


def test_brightness_and_contrast_labels():
    dark = vf.compute_brightness(_flat_image((10, 10, 12)))
    bright = vf.compute_brightness(_flat_image((245, 248, 252)))
    mid = vf.compute_brightness(_flat_image((128, 128, 128)))
    assert dark["label"] == "dark"
    assert bright["label"] == "bright"
    assert mid["label"] == "moderate"

    flat = vf.compute_contrast(_flat_image((128, 128, 128)))
    checker = vf.compute_contrast(_checkerboard_image())
    assert flat["label"] == "low"
    assert checker["label"] in ("moderate", "high")
    assert checker["rms"] > flat["rms"]


def test_edge_density_labels():
    flat = vf.compute_edge_density(_flat_image((128, 128, 128)))
    checker = vf.compute_edge_density(_checkerboard_image())
    assert flat["label"] == "clean"
    assert flat["value"] == 0.0
    assert checker["label"] == "textured"
    assert checker["value"] > flat["value"]


def test_material_guess_glossy_vs_matte():
    # Specular hot-spot on a dark body reads glossy.
    glossy_img = _flat_image((16, 16, 16))
    draw = ImageDraw.Draw(glossy_img)
    draw.rectangle([56, 56, 71, 71], fill=(255, 255, 255))
    edge = vf.compute_edge_density(glossy_img)
    glossy = vf.guess_material(glossy_img, edge["label"])
    assert glossy["value"] == "glossy"

    # Uniform mid-gray, zero saturation reads matte.
    matte_img = _flat_image((128, 128, 128))
    matte = vf.guess_material(matte_img, "clean")
    assert matte["value"] == "matte"
    assert "saturation" in matte["basis"]


def test_shape_orientation():
    portrait = vf.compute_shape(_flat_image((100, 100, 100), (100, 200)))
    landscape = vf.compute_shape(_flat_image((100, 100, 100), (200, 100)))
    square = vf.compute_shape(_flat_image((100, 100, 100), (100, 100)))
    assert portrait["orientation"] == "portrait"
    assert landscape["orientation"] == "landscape"
    assert square["orientation"] == "square"
    assert portrait["ratio"] == 0.5


def test_dominant_colors_format_and_shares():
    img = Image.new("RGB", (100, 100), (255, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([50, 0, 99, 99], fill=(0, 0, 255))
    colors = vf.compute_dominant_colors(img, n=4)
    hexes = [c["hex"] for c in colors]
    assert len(colors) <= 4
    assert all(h.startswith("#") and len(h) == 7 for h in hexes)
    shares = [c["share"] for c in colors]
    assert abs(sum(shares) - 1.0) < 0.01
    # Red half and blue half both survive quantization; order is by mass.
    assert len(colors) == 2
    assert shares[0] >= shares[1]


def test_offline_judgment_fields_empty(tmp_path):
    path = tmp_path / "photo.png"
    _flat_image((40, 40, 40)).save(path)
    result = vf.analyze_product_image(str(path))
    assert result is not None
    assert result["gemini_enriched"] is False
    judgment = result["judgment"]
    assert judgment["category"] == ""
    assert judgment["surface_finish"] == ""
    assert judgment["setting"] == ""
    assert judgment["notable_details"] == []
    # Facts are always present offline.
    assert result["facts"]["shape"]["orientation"]
    assert result["facts"]["dominant_colors"]
    assert result["vision_digest"]


def test_empty_result_floor():
    floor = vf.empty_result()
    assert floor["facts"] == {}
    assert floor["gemini_enriched"] is False
    assert floor["judgment"]["category"] == ""


def test_normalize_judgment_keeps_known_fields_only():
    parsed = {
        "category": "skincare serum",
        "surface_finish": "matte",
        "rogue_field": "ignored",
        "notable_details": ["amber bottle", "pump cap"],
    }
    judgment = vf._normalize_judgment(parsed)
    assert judgment["category"] == "skincare serum"
    assert judgment["notable_details"] == ["amber bottle", "pump cap"]
    assert "rogue_field" not in judgment
    assert judgment["setting"] == ""


def test_build_vision_digest_is_stable_sentence():
    facts = {
        "shape": {"orientation": "portrait"},
        "brightness": {"label": "dark"},
        "contrast": {"label": "moderate"},
        "material_guess": {"value": "matte"},
        "dominant_colors": [{"hex": "#0f172a"}, {"hex": "#1e293b"}],
    }
    digest = vf.build_vision_digest(facts)
    assert digest == vf.build_vision_digest(copy.deepcopy(facts))
    assert "portrait" in digest and "dark" in digest and "matte" in digest


# --------------------------------------------------------------------------- #
# Concept pipeline consumption (step 1 → steps 2+3)
# --------------------------------------------------------------------------- #

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
    "dominant_hex": "#38bdf8",
}

DARK_MATTE_VISION = {
    "facts": {
        "brightness": {"label": "dark"},
        "material_guess": {"value": "matte"},
        "edge_density": {"label": "clean"},
    },
    "vision_digest": "portrait framing, dark photo with moderate contrast, matte surface treatment.",
}


def test_generate_and_select_carries_vision_digest():
    with_digest = vf.empty_result()
    with_digest["vision_digest"] = DARK_MATTE_VISION["vision_digest"]
    block = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        palette_data=COMPLIANT_PALETTE,
        vision=with_digest,
    )
    assert block["vision_digest"] == DARK_MATTE_VISION["vision_digest"]
    assert block["selected"]["A"] is not None


def test_vision_bias_is_deterministic_and_reorders():
    concepts = design_concepts._offline_concepts("X", {}, 5, seed=42)
    ranked, _rejected = design_concepts.filter_concepts(concepts)
    biased = design_concepts._apply_vision_bias(ranked, DARK_MATTE_VISION)
    biased_again = design_concepts._apply_vision_bias(ranked, DARK_MATTE_VISION)
    assert biased == biased_again
    # A cool_studio-led ordering is penalized for a dark matte product: the
    # first cool_studio concept must not stay ahead of a non-penalized one
    # when both exist.
    has_cool = any(c["attributes"].get("lighting") == "cool_studio" for c in biased)
    if has_cool:
        first_cool = next(
            i for i, c in enumerate(biased) if c["attributes"].get("lighting") == "cool_studio"
        )
        # Every non-cool concept ranked before it exists (bias pushed it back).
        assert first_cool > 0 or len(biased) == 1


def test_vision_bias_noop_without_facts():
    concepts = design_concepts._offline_concepts("X", {}, 3, seed=7)
    ranked, _rejected = design_concepts.filter_concepts(concepts)
    assert design_concepts._apply_vision_bias(ranked, {}) == ranked
    assert design_concepts._apply_vision_bias(ranked, None) == ranked


# --------------------------------------------------------------------------- #
# Composer grounding (step 1 → step 4)
# --------------------------------------------------------------------------- #


def test_compose_scene_prompt_grounds_on_vision_facts():
    concept = design_concepts._offline_concepts("Aurora Headphones", {}, 1, seed=9)[0]
    ungrounded = design_compose.compose_scene_prompt(
        concept, product_name="Aurora Headphones"
    )
    grounded = design_compose.compose_scene_prompt(
        concept, product_name="Aurora Headphones", vision=DARK_MATTE_VISION
    )
    assert "Ground the product as shown in the reference photo" not in ungrounded
    assert "Ground the product as shown in the reference photo" in grounded
    assert DARK_MATTE_VISION["vision_digest"].rstrip(".") in grounded


# --------------------------------------------------------------------------- #
# Agent wiring: analyzer runs on real references, skipped otherwise
# --------------------------------------------------------------------------- #


def _agent_state(extra: dict | None = None) -> dict:
    state = {
        "run_id": "run_vision",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch Sale",
        "product_description": "",
        "raw_image_path": None,
        "raw_image_paths": [],
        "clean_image_path": None,
        "clean_image_paths": [],
        "palette_data": dict(COMPLIANT_PALETTE),
        "product_bbox": {},
        "market_intelligence": {"core_usp": "Noise-cancelling over-ear headphones."},
        "variant_a_spec": {},
        "variant_b_spec": {},
        "variants": {},
        "active_variant": "A",
        "canvas_layouts": {},
        "rendered_images": {},
        "rendered_image_urls": {},
        "compliance_report": {},
        "overall_quality_score": 0.0,
        "iteration_count": 1,
        "is_approved": False,
        "self_correction_logs": [],
        "brand_kit": None,
        "image_model": "google/flow",
    }
    state.update(extra or {})
    return state


def test_agent_analyzes_real_reference_and_grounds_prompts(tmp_path):
    from app.agents.art_director import run_art_director_agent

    img = Image.new("RGB", (120, 180), (18, 22, 30))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 60, 80, 130], fill=(180, 184, 192))
    path = tmp_path / "product.png"
    img.save(path)

    result = run_art_director_agent(
        _agent_state({"raw_image_path": str(path), "raw_image_paths": [str(path)]})
    )
    vision = result.get("product_vision")
    assert vision is not None
    assert vision["gemini_enriched"] is False  # offline: judgment stays empty
    assert vision["facts"]["shape"]["orientation"] == "portrait"
    assert vision["judgment"]["category"] == ""

    # Concept grounding: the digest rides the design_concepts block and the
    # composed prompt names the reference-photo facts.
    block = result.get("design_concepts") or {}
    assert block.get("vision_digest") == vision["vision_digest"]
    fresh = result["variant_a_spec"]["image_prompt"]
    assert "Ground the product as shown in the reference photo" in fresh


def test_agent_skips_vision_without_readable_image():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(
        _agent_state({"raw_image_path": "placeholder.png", "raw_image_paths": ["placeholder.png"]})
    )
    assert result.get("product_vision") is None
    block = result.get("design_concepts") or {}
    assert "vision_digest" not in block
    fresh = result["variant_a_spec"]["image_prompt"]
    assert "Ground the product as shown in the reference photo" not in fresh


def test_agent_clean_cutout_wins_over_raw(tmp_path):
    from app.agents.art_director import run_art_director_agent

    clean = tmp_path / "clean.png"
    _flat_image((200, 205, 215)).save(clean)

    result = run_art_director_agent(
        _agent_state(
            {
                "raw_image_path": "placeholder.png",
                "raw_image_paths": ["placeholder.png"],
                "clean_image_path": str(clean),
                "clean_image_paths": [str(clean)],
            }
        )
    )
    vision = result.get("product_vision")
    assert vision is not None
    assert vision["source"] == "clean.png"
    assert vision["facts"]["brightness"]["label"] == "bright"
