"""Learning store tests (design-reasoning loop, step 8).

The store is append-only and best-effort (D-10): a missing table or corrupt
row never fails a run — writes return False, reads return []. The concept
stage bias is advisory: only top-scoring (>= MIN_BIAS_SCORE) validated combos
nudge the seeded offline deck.
"""

from __future__ import annotations

from sqlalchemy import text as sql_text

from app.agents.design_loop import concepts as design_concepts
from app.db.engine import engine, init_db, get_session
from app.db.learning_store import (
    MIN_BIAS_SCORE,
    record_concept_outcome,
    top_attribute_combos,
)

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}

VALID_TECH_COMBO = {
    "scene": "geometric_void",
    "camera": "three_quarter",
    "lighting": "cool_studio",
    "mood": "futuristic_sharp",
    "grade": "cool_cine",
    "zone": "top-right",
}


def test_write_read_roundtrip():
    ok = record_concept_outcome(
        category_slug="tech_roundtrip",
        attributes=dict(VALID_TECH_COMBO),
        score=95.0,
        run_id="run_learn_rt",
    )
    assert ok is True
    combos = top_attribute_combos("tech_roundtrip", min_score=50)
    assert combos, "the recorded combo must be readable"
    assert combos[0] == VALID_TECH_COMBO


def test_read_side_min_score_gate():
    record_concept_outcome(
        category_slug="tech_gate", attributes=dict(VALID_TECH_COMBO), score=60.0
    )
    assert top_attribute_combos("tech_gate") == []  # default gate: >= MIN_BIAS_SCORE
    assert top_attribute_combos("tech_gate", min_score=MIN_BIAS_SCORE) == []
    combos = top_attribute_combos("tech_gate", min_score=50)
    assert combos and combos[0]["scene"] == "geometric_void"


def test_absent_table_is_not_a_failure():
    # Simulate a store that was never migrated: drop the table entirely.
    with get_session() as session:
        session.execute(sql_text("DROP TABLE IF EXISTS prompt_learnings"))
    try:
        assert record_concept_outcome(
            category_slug="tech", attributes=dict(VALID_TECH_COMBO), score=99.0
        ) is False
        assert top_attribute_combos("tech") == []
    finally:
        init_db()  # restore for the rest of the suite


def test_corrupt_attributes_row_is_skipped():
    from app.db.orm import PromptLearning
    import uuid

    row = PromptLearning(
        id=f"learn_{uuid.uuid4().hex[:12]}",
        category_slug="tech_corrupt",
        attributes_json="{not json",
        score=99.0,
    )
    with get_session() as session:
        session.add(row)
    assert top_attribute_combos("tech_corrupt") == []


# --------------------------------------------------------------------------- #
# Advisory concept bias
# --------------------------------------------------------------------------- #


def test_bias_injects_valid_learned_combo():
    base = design_concepts.generate_and_select(
        product_name="Aurora Headphones", palette_data=COMPLIANT_PALETTE
    )
    assert base["generator"] == "offline_seeded"

    biased = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        palette_data=COMPLIANT_PALETTE,
        learned_combos=[dict(VALID_TECH_COMBO)],
    )
    assert biased["generator"] == "offline_seeded+learned"
    learned = [c for c in biased["ranked"] if c["concept_id"].startswith("concept_learned")]
    assert learned, "the learned combo must reach the ranked deck"
    assert learned[0]["attributes"] == VALID_TECH_COMBO

    # Deterministic: same combo, same biased output.
    again = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        palette_data=COMPLIANT_PALETTE,
        learned_combos=[dict(VALID_TECH_COMBO)],
    )
    assert again["ranked"] == biased["ranked"]


def test_invalid_combo_is_ignored():
    bad = {**VALID_TECH_COMBO, "zone": "not-a-zone"}
    result = design_concepts.generate_and_select(
        product_name="Aurora Headphones",
        palette_data=COMPLIANT_PALETTE,
        learned_combos=[bad, {"scene": "unknown_scene"}],
    )
    assert result["generator"] == "offline_seeded"
    assert not any(
        c["concept_id"].startswith("concept_learned") for c in result["ranked"]
    )


# --------------------------------------------------------------------------- #
# Pipeline wiring (read side in art_director, write side in canvas_builder)
# --------------------------------------------------------------------------- #


def _state(extra: dict | None = None) -> dict:
    state = {
        "run_id": "run_learn_wire",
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


def test_art_director_reads_store_advisory():
    from app.agents.art_director import run_art_director_agent

    # Store present (or not) — the run never fails and concepts still generate.
    result = run_art_director_agent(_state())
    block = result.get("design_concepts")
    assert block is not None
    assert block["selected"]["A"] is not None
    assert block["generator"] in ("offline_seeded", "offline_seeded+learned")


def test_canvas_records_outcome_after_critic():
    from app.agents.art_director import run_art_director_agent
    from app.agents.canvas_builder import run_canvas_builder_agent

    state = run_canvas_builder_agent(run_art_director_agent(_state()))
    critique = state.get("render_critique") or {}
    assert isinstance(critique.get("score"), int)

    combos = top_attribute_combos("tech", min_score=0, limit=50)
    assert any(
        c == (state.get("design_concepts") or {}).get("selected", {}).get("A", {}).get("attributes")
        for c in combos
    ), "the selected concept's combo must be recorded with its final score"
