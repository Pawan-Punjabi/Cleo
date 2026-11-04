"""Vision Critic + Prompt Reviser tests (design-reasoning loop, steps 6+7).

Offline-first: conftest pops GEMINI_API_KEY, so the critique is pure CV and
the revision loop is a strict no-op (zero rounds, latest good render ships).
Flag→rewrite mapping, the ≤2-round cap and the offline no-op are exercised
through injected fakes — no network, no Flow, no ML.
"""

from __future__ import annotations

import copy

from PIL import Image, ImageDraw

from app.agents.design_loop.revise import (
    FLAG_DIRECTIVES,
    map_flags_to_directives,
    revise_prompt,
    run_critique_rounds,
)
from app.cv_tools.render_critique import critique_render

# --------------------------------------------------------------------------- #
# CV critique on synthesized renders
# --------------------------------------------------------------------------- #


def _gradient_image(size: tuple[int, int] = (128, 128)) -> Image.Image:
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    for y in range(size[1]):
        tone = int(20 + (y / max(1, size[1] - 1)) * 60)
        draw.line([(0, y), (size[0], y)], fill=(tone, tone + 4, tone + 10))
    return img


def test_critique_flags_product_too_small_on_flat_backdrop():
    critique = critique_render(_gradient_image(), aspect_ratio="1:1")
    assert "product too small" in critique["flags"]
    assert critique["measures"]["product_share"] < 0.04
    assert critique["gemini_enriched"] is False
    assert critique["judgment"]["vibe_ok"] == ""
    # Score = 100 minus the fixed penalty of every raised flag.
    expected = 100 - sum(
        25 if f == "product too small" else 10 for f in critique["flags"]
    )
    assert critique["score"] == expected
    assert critique["score"] < 100


def test_critique_sees_a_present_product():
    img = _gradient_image()
    draw = ImageDraw.Draw(img)
    # A distinctly-toned product block across the central region.
    draw.rectangle([40, 40, 88, 88], fill=(240, 60, 40))
    critique = critique_render(img, aspect_ratio="1:1")
    assert critique["measures"]["product_share"] > 0.04
    assert "product too small" not in critique["flags"]


def test_critique_detects_busy_reserved_zone():
    clean = critique_render(
        _gradient_image(), aspect_ratio="1:1", negative_space_zone="top-left"
    )
    busy_img = _gradient_image()
    draw = ImageDraw.Draw(busy_img)
    for y in range(0, 42, 6):
        for x in range(0, 64, 6):
            if (x // 6 + y // 6) % 2 == 0:
                draw.rectangle([x, y, x + 5, y + 5], fill=(250, 250, 250))
    busy = critique_render(busy_img, aspect_ratio="1:1", negative_space_zone="top-left")
    assert "reserved zone occupied" in busy["flags"]
    assert "reserved zone occupied" not in clean["flags"]
    assert busy["measures"]["zone_edge_density"] > clean["measures"]["zone_edge_density"]


def test_critique_is_deterministic():
    img = _gradient_image()
    first = critique_render(img, aspect_ratio="1:1", negative_space_zone="top-left")
    second = critique_render(img, aspect_ratio="1:1", negative_space_zone="top-left")
    assert first == second


def test_critique_never_raises_on_degenerate_image():
    tiny = Image.new("RGB", (2, 2), (0, 0, 0))
    critique = critique_render(tiny, aspect_ratio="9:16", negative_space_zone="top-left")
    assert isinstance(critique["score"], int)


# --------------------------------------------------------------------------- #
# Flag → rewrite mapping
# --------------------------------------------------------------------------- #


def test_every_known_flag_maps_to_a_directive():
    for flag in FLAG_DIRECTIVES:
        assert map_flags_to_directives([flag]) == [FLAG_DIRECTIVES[flag]]


def test_unknown_flags_are_ignored_and_duplicates_deduped():
    out = map_flags_to_directives(
        ["product too small", "mystery flag", "product too small"]
    )
    assert out == [FLAG_DIRECTIVES["product too small"]]


def test_revise_prompt_appends_revision_focus():
    prompt = "A commercial poster scene for Aurora Headphones."
    critique = {"flags": ["product too small", "background busy"]}
    revised = revise_prompt(prompt, critique)
    assert "Revision focus:" in revised
    assert FLAG_DIRECTIVES["product too small"] in revised
    assert FLAG_DIRECTIVES["background busy"] in revised
    assert prompt in revised  # base scene paragraph preserved


def test_revise_prompt_without_flags_returns_base():
    prompt = "A scene. Revision focus: old directives."
    assert revise_prompt(prompt, {"flags": []}) == "A scene."


def test_revise_prompt_is_idempotent_per_critique():
    prompt = "A commercial poster scene."
    critique = {"flags": ["product too small"]}
    once = revise_prompt(prompt, critique)
    twice = revise_prompt(once, critique)
    assert once == twice  # block replaced, never accumulated


# --------------------------------------------------------------------------- #
# Round cap + offline no-op + D-10 ship-latest-good
# --------------------------------------------------------------------------- #


def _low_critique(score: int = 40) -> dict:
    return {"aspect_ratio": "1:1", "measures": {}, "flags": ["product too small"], "score": score}


def test_loop_is_offline_noop():
    calls = []

    def render_again(_prompt):
        calls.append(_prompt)
        return {"score": 95, "flags": []}, {"poster": object()}

    prompt, critique, rounds = run_critique_rounds(
        "original", _low_critique(), render_again=render_again, is_live_fn=lambda: False
    )
    assert rounds == 0 and calls == []
    assert prompt == "original"
    assert critique["score"] == 40


def test_loop_caps_at_two_rounds():
    calls = []
    adopted = []

    def render_again(_prompt):
        calls.append(_prompt)
        return {"score": 45, "flags": ["product too small"]}, {"poster": f"p{len(calls)}"}

    prompt, critique, rounds = run_critique_rounds(
        "original",
        _low_critique(score=40),
        render_again=render_again,
        adopt=adopted.append,
        is_live_fn=lambda: True,
    )
    assert rounds == 2 and len(calls) == 2
    assert len(adopted) == 2  # equal-or-better scores adopt (>= semantics)
    assert critique["score"] == 45
    assert "Revision focus:" in prompt


def test_loop_stops_when_render_fails_latest_good_ships():
    calls = []

    def render_again(_prompt):
        calls.append(_prompt)
        return None, None  # Flow/automation failure

    prompt, critique, rounds = run_critique_rounds(
        "original",
        _low_critique(score=40),
        render_again=render_again,
        is_live_fn=lambda: True,
    )
    assert rounds == 1 and len(calls) == 1
    assert prompt == "original"  # nothing adopted
    assert critique["score"] == 40


def test_loop_discards_a_worse_round():
    adopted = []

    def render_again(_prompt):
        return {"score": 10, "flags": ["product too small"]}, {"poster": "worse"}

    prompt, critique, rounds = run_critique_rounds(
        "original",
        _low_critique(score=40),
        render_again=render_again,
        adopt=adopted.append,
        is_live_fn=lambda: True,
    )
    assert rounds == 1 and adopted == []
    assert prompt == "original"
    assert critique["score"] == 40  # the good render stands


def test_loop_noop_when_score_already_good():
    calls = []

    def render_again(_prompt):
        calls.append(_prompt)
        return None, None

    _prompt, _critique, rounds = run_critique_rounds(
        "original",
        {"flags": [], "score": 90},
        render_again=render_again,
        is_live_fn=lambda: True,
    )
    assert rounds == 0 and calls == []


# --------------------------------------------------------------------------- #
# Canvas wiring (offline): critique recorded, zero revision rounds
# --------------------------------------------------------------------------- #

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}


def _state(extra: dict | None = None) -> dict:
    state = {
        "run_id": "run_critic",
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


def test_canvas_records_critique_and_never_revises_offline(tmp_path):
    from app.agents.art_director import run_art_director_agent
    from app.agents.canvas_builder import run_canvas_builder_agent

    state = run_art_director_agent(_state())
    prompt_before = str(state["variant_a_spec"]["image_prompt"])
    state = run_canvas_builder_agent(state)

    critique = state.get("render_critique")
    assert isinstance(critique, dict)
    assert critique["aspect_ratio"] == "1:1"  # active aspect default
    assert critique["gemini_enriched"] is False
    assert isinstance(critique["flags"], list)
    assert isinstance(critique["score"], int)
    # Offline no-op: the prompt stands, exactly one render per ratio.
    assert str(state["variant_a_spec"]["image_prompt"]) == prompt_before
    assert set(state["rendered_image_urls"]) == {"1:1", "9:16", "16:9", "A4"}


def test_canvas_critique_is_deterministic_across_runs():
    from app.agents.art_director import run_art_director_agent
    from app.agents.canvas_builder import run_canvas_builder_agent

    def one_run() -> dict:
        return run_canvas_builder_agent(
            run_art_director_agent(_state())
        )["render_critique"]

    first = one_run()
    second = one_run()
    assert first == second


def test_critique_survives_copy_roundtrip():
    from app.agents.art_director import run_art_director_agent
    from app.agents.canvas_builder import run_canvas_builder_agent

    state = run_canvas_builder_agent(run_art_director_agent(_state()))
    snapshot = copy.deepcopy(state["render_critique"])
    assert snapshot == state["render_critique"]
