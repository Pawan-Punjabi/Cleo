"""2026-10-27 design: creative variation packs reach the prompt synthesis.

Pins the three user-facing behaviors:
1. A seeded run deals DISTINCT looks to the two variants (no more clone family).
2. Pinned sidebar chips stay locked; the deck administers only unpinned slots.
3. Without a seed the byte-exact legacy template is preserved (compat), and
   the panel's free-text Art Direction rides verbatim into the prompt.
Plus one route test proving /api/generate-ad seeds the variation fields.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.filterwarnings(
    "ignore::DeprecationWarning", "ignore::FutureWarning"
)

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}


def _state(extra: dict | None = None) -> dict:
    state = {
        "run_id": "run_vartest",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch week",
        "product_description": "Noise-cancelling over-ear headphones.",
        "raw_image_path": None,
        "clean_image_path": None,
        "raw_image_paths": [],
        "clean_image_paths": [],
        "palette_data": dict(COMPLIANT_PALETTE),
        "product_bbox": {},
        "market_intelligence": {},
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
    }
    state.update(extra or {})
    return state


# --- seeded runs diversify ------------------------------------------------------


def test_seeded_run_deals_distinct_variant_prompts():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(_state({"variation_seed": "run_diverse"}))
    prompt_a = result["variant_a_spec"]["image_prompt"]
    prompt_b = result["variant_b_spec"]["image_prompt"]
    assert prompt_a != prompt_b
    # flat legacy defaults are gone from both variants
    assert "Modern Commercial" not in prompt_a
    assert "Modern Commercial" not in prompt_b
    # specs record the dealt direction (additive keys ride the payloads)
    label_a = result["variant_a_spec"]["creative_direction"]
    label_b = result["variant_b_spec"]["creative_direction"]
    assert label_a and label_b and label_a != label_b


def test_seeded_prompts_are_replayable_and_seed_sensitive():
    from app.agents.art_director import run_art_director_agent

    run1 = run_art_director_agent(_state({"variation_seed": "run_diverse"}))
    run2 = run_art_director_agent(_state({"variation_seed": "run_diverse"}))
    other = run_art_director_agent(_state({"variation_seed": "run_other"}))
    assert run1["image_prompt"] == run2["image_prompt"]
    assert run1["image_prompt"] != other["image_prompt"]


def test_pinned_style_survives_variation():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(
        _state({"variation_seed": "run_diverse", "design_style": "cyberpunk_futuristic"})
    )
    for spec_key in ("variant_a_spec", "variant_b_spec"):
        prompt = result[spec_key]["image_prompt"]
        assert "Cyberpunk Futuristic" in prompt  # pinned chip, verbatim
    # ... yet the run still records dealt directions for the other slots
    assert result["variant_a_spec"]["creative_direction"]
    assert result["variant_b_spec"]["creative_direction"]


# --- compat: no seed → byte-exact legacy -----------------------------------------


def test_unseeded_call_keeps_exact_legacy_template():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(_state())
    prompt_a = result["variant_a_spec"]["image_prompt"]
    assert "Modern Commercial" in prompt_a
    assert "Sophisticated, Premium, and Confident" in prompt_a
    assert "harmonious commercial palette" in prompt_a
    assert "pristine commercial studio lighting" in prompt_a
    assert "top header zone" in prompt_a
    # no Art Direction section when the panel box is empty
    assert "Art Direction (Studio Brief)" not in prompt_a


# --- the panel's free-text art direction -----------------------------------------


def test_art_direction_text_is_honored_verbatim():
    from app.agents.art_director import run_art_director_agent

    direction = "70s film photography, warm grain, casual humor"
    result = run_art_director_agent(_state({"art_direction_text": direction}))
    prompt_a = result["variant_a_spec"]["image_prompt"]
    assert f"Follow this creative direction first: {direction}" in prompt_a
    assert result["variant_a_spec"]["art_direction"] == direction


def test_art_direction_text_applies_without_a_seed():
    """The free-text box works offline and standalone — no deck required."""
    from app.agents.art_director import run_art_director_agent

    direction = "neon noir, rain-slick streets"
    result = run_art_director_agent(_state({"art_direction_text": direction}))
    prompt_a = result["variant_a_spec"]["image_prompt"]
    assert f"Follow this creative direction first: {direction}" in prompt_a
    assert "Modern Commercial" in prompt_a  # legacy defaults untouched
    assert result["variant_b_spec"]["art_direction"] == direction


# --- route plumbing ---------------------------------------------------------------


def test_sync_route_seeds_variation_fields(client, monkeypatch):
    import app.api.routes as routes

    captured: list[dict] = []

    class _FakeGraph:
        def invoke(self, initial_state):
            captured.append(initial_state)
            return dict(initial_state)

    monkeypatch.setattr(routes, "build_ad_engine_graph", lambda *a, **k: _FakeGraph())
    monkeypatch.setattr(routes, "_write_run_manifest", lambda *a, **k: None)

    resp = client.post(
        "/api/generate-ad",
        json={
            "product_name": "Aurora Headphones",
            "palette_data": dict(COMPLIANT_PALETTE),
            "product_bbox": {},
            "art_direction_text": "70s film photography, warm grain",
        },
    )
    assert resp.status_code == 200
    assert len(captured) == 1
    state = captured[0]
    assert state["art_direction_text"] == "70s film photography, warm grain"
    seed = str(state["variation_seed"])
    assert seed and seed != ""  # defaulted to the run id — per-run novelty free
