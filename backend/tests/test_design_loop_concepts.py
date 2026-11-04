"""Concept Generator + Diversity & Fit Filter + Prompt Composer tests
(design-reasoning loop, steps 2-4).

Offline-first: conftest pops GEMINI_API_KEY, so the seeded slot engine runs —
deterministic, no-replacement, category/color-norm filtered. A = best-fitting,
B = most divergent. The scene composer replaces the template on the Flow
full-poster path only; the template floor is untouched offline.
"""

from __future__ import annotations

import copy

from app.agents.design_loop import compose as design_compose
from app.agents.design_loop import concepts as design_concepts

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
    "dominant_hex": "#38bdf8",
}


def _state(extra: dict | None = None) -> dict:
    state = {
        "run_id": "run_concepts",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch Sale",
        "product_description": "",
        "raw_image_path": "product.png",
        "raw_image_paths": ["product.png"],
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


# --------------------------------------------------------------------------- #
# Concept generator (offline slot engine)
# --------------------------------------------------------------------------- #

def test_offline_concepts_are_deterministic():
    first = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        product_description="Wireless over-ear headphones",
        intel={"core_usp": "Noise-cancelling over-ear headphones."},
        palette_data=COMPLIANT_PALETTE,
    )
    second = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        product_description="Wireless over-ear headphones",
        intel={"core_usp": "Noise-cancelling over-ear headphones."},
        palette_data=COMPLIANT_PALETTE,
    )
    assert first["selected"]["A"] == second["selected"]["A"]
    assert first["ranked"] == second["ranked"]
    assert first["generator"] == "offline_seeded"


def test_offline_concepts_are_three_and_distinct():
    block = design_concepts.generate_and_select(
        product_name="Aurora Headphones", palette_data=COMPLIANT_PALETTE
    )
    ranked = block["ranked"]
    assert block["selected"]["A"] is not None
    signatures = [design_concepts._signature(c) for c in ranked]
    assert len(signatures) == len(set(signatures)), "concept signatures must not repeat"
    # Every concept reserves a named text-safe zone.
    for concept in ranked:
        assert concept["negative_space_zone"] in {
            z for z, _ in design_concepts.ZONE_FAMILIES
        }
        assert concept["scene"] and concept["camera"] and concept["lighting"]


def test_b_is_more_divergent_than_a_reskin():
    block = design_concepts.generate_and_select(
        product_name="Aurora Headphones", palette_data=COMPLIANT_PALETTE
    )
    a, b = block["selected"]["A"], block["selected"]["B"]
    if b is not None:
        distance = design_concepts._pair_distance(a, b)
        assert distance >= 2, "B must be a divergent concept, not a reskin of A"


# --------------------------------------------------------------------------- #
# Diversity & fit filter
# --------------------------------------------------------------------------- #

def test_duplicate_signature_is_rejected():
    base = design_concepts._offline_concepts("X", {}, 3, seed=1)
    duplicated = [base[0], copy.deepcopy(base[0])]
    ranked, rejected = design_concepts.filter_concepts(duplicated)
    assert len(ranked) == 1
    assert len(rejected) == 1
    assert "duplicate" in rejected[0]["reject_reason"]


def test_color_clash_rejects_grade_identical_to_product():
    concepts = design_concepts._offline_concepts("X", {}, 3, seed=2)
    # Force the grade family whose reference equals the product's dominant hex.
    clash = dict(concepts[0])
    clash["attributes"] = {**clash["attributes"], "grade": "clean_neutral"}
    clash["color_grade"] = "a clean, neutral color grade with true whites"
    palette = {"dominant_hex": "#9ca3af"}  # clean_neutral's reference hex
    ranked, rejected = design_concepts.filter_concepts(
        [clash] + concepts[1:], palette_data=palette
    )
    reasons = " ".join(r["reject_reason"] for r in rejected)
    assert "nearly identical to the product color" in reasons


def test_category_norm_rejection():
    concepts = design_concepts._offline_concepts("X", {}, 3, seed=3)
    # beauty bans lighting=neon_accent: force it and confirm the rejection.
    forced = []
    for i, concept in enumerate(concepts):
        c = dict(concept)
        c["attributes"] = {**c["attributes"], "lighting": "neon_accent"}
        forced.append(c)
    ranked, rejected = design_concepts.filter_concepts(forced, category="beauty")
    assert not ranked
    assert all("category norms" in r["reject_reason"] for r in rejected)


def test_avoid_signatures_reject_session_repeats():
    block = design_concepts.generate_and_select(
        product_name="Aurora Headphones", palette_data=COMPLIANT_PALETTE
    )
    seen = [design_concepts._signature(c) for c in block["ranked"]]
    fresh = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        palette_data=COMPLIANT_PALETTE,
        avoid_signatures=seen,
    )
    fresh_sigs = [design_concepts._signature(c) for c in fresh["ranked"]]
    assert not (set(fresh_sigs) & set(seen))


# --------------------------------------------------------------------------- #
# Variant mapping
# --------------------------------------------------------------------------- #

def test_map_concepts_best_then_most_divergent():
    concepts = design_concepts._offline_concepts("X", {}, 3, seed=4)
    ranked, _rejected = design_concepts.filter_concepts(concepts)
    mapping = design_concepts.map_concepts_to_variants(ranked)
    assert mapping["A"] is ranked[0]
    if mapping["B"] is not None:
        assert mapping["B"] is not mapping["A"]
        best_distance = design_concepts._pair_distance(mapping["B"], mapping["A"])
        for other in ranked[1:]:
            assert design_concepts._pair_distance(other, mapping["A"]) <= best_distance


def test_map_single_concept_b_is_none():
    ranked = [{"concept_id": "c1", "attributes": design_concepts._offline_concepts("X", {}, 1, 5)[0]["attributes"]}]
    mapping = design_concepts.map_concepts_to_variants(ranked)
    assert mapping["A"] is ranked[0]
    assert mapping["B"] is None


# --------------------------------------------------------------------------- #
# Prompt Composer
# --------------------------------------------------------------------------- #

def test_compose_scene_prompt_is_natural_language_with_text_block():
    concept = design_concepts._offline_concepts("Aurora Headphones", {}, 1, seed=6)[0]
    prompt = design_compose.compose_scene_prompt(
        concept,
        product_name="Aurora Headphones",
        product_description="Wireless over-ear headphones",
        headline="LIMITED TIME",
        cta_text="Shop Now",
        discount_tag="Save 30%",
        has_reference_image=True,
    )
    lowered = prompt.lower()
    # Scene paragraph: product, concept facts, the named zone — plain language.
    assert "aurora headphones" in lowered
    assert concept["negative_space_zone"] in lowered
    assert "text-safe zone" in lowered
    # Single-author typography block: all three copy pieces named.
    assert '"limited time"' in lowered
    assert '"save 30%"' in lowered
    assert '"shop now"' in lowered
    # No template keywords / filler survive.
    assert "ultra-high resolution" not in lowered
    assert "8k" not in lowered


def test_compose_scene_prompt_includes_user_directives():
    concept = design_concepts._offline_concepts("Aurora Headphones", {}, 1, seed=7)[0]
    prompt = design_compose.compose_scene_prompt(
        concept,
        product_name="Aurora Headphones",
        custom_directives="go ahead, make it warmer",
    )
    assert "go ahead, make it warmer" in prompt


# --------------------------------------------------------------------------- #
# Agent wiring: concepts on the Flow path only; template floor untouched
# --------------------------------------------------------------------------- #

def test_art_director_template_floor_untouched_offline():
    from app.agents.art_director import run_art_director_agent

    state = _state({"image_model": "", "raw_image_paths": [], "raw_image_path": None})
    result = run_art_director_agent(state)
    # Offline floor: no concepts block, template prompt structure survives the
    # linter (which by design strips filler everywhere — "ultra-high
    # resolution" never reaches Flow in any path).
    assert result.get("design_concepts") is None
    assert "• Headline & Typography (Rendered on Poster):" in result["variant_a_spec"]["image_prompt"]
    assert "ultra-high resolution" not in result["variant_a_spec"]["image_prompt"]


def test_art_director_flow_path_uses_concepts():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(_state())
    block = result.get("design_concepts")
    assert block is not None
    assert block["selected"]["A"] is not None
    # Composed scene prompts, not the template.
    fresh = result["variant_a_spec"]["image_prompt"]
    assert "commercial advertising poster scene" in fresh
    assert "• Headline & Typography (Rendered on Poster):" not in fresh
    # Text block present (Flow bakes the typography).
    assert "integrated poster typography" in fresh
    # B is either a divergent concept or falls back to its template floor.
    fresh_b = result["variant_b_spec"]["image_prompt"]
    if block["selected"]["B"] is not None:
        assert "commercial advertising poster scene" in fresh_b
        assert fresh_b != fresh


def test_design_concepts_block_is_considered_note_ready():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(_state())
    block = result.get("design_concepts") or {}
    assert isinstance(block.get("considered"), list)
    for note in block["considered"]:
        assert "title" in note and "reason" in note
    # The advisory learning store may or may not hold high-scoring combos for
    # this category (other suites record them) — both are valid offline decks.
    assert block.get("generator") in ("offline_seeded", "offline_seeded+learned")
