"""Factor distinctness (ARCHITECTURE-render-v2.md §8.3 / §11).

The six-factor vector drives the §8 design-decision layer. Two guarantees:

* the SAME vector is REPRODUCIBLE — ``build_design_plan`` is a pure function of
  its inputs, so an identical brief yields an identical plan (and byte-identical
  pixels on the html path, §6.3); and
* two DIFFERENT vectors that land on the SAME archetype still DIVERGE — the
  Inspector's unique mandate is that different inputs must not collapse into one
  poster. Divergence is carried by the seed-jittered ``layout_knobs`` (the raw
  pre-jitter ``resolve_knobs`` is intentionally archetype-level and may match).

Uses the real ``app.render.decision`` API; skips cleanly if it is absent.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _render_support as rs  # noqa: E402


def _decision():
    try:
        from app.render import decision
    except Exception as err:  # noqa: BLE001
        pytest.skip(f"§8 design-decision layer not available: {err}")
    return decision


def _brief(tone: str) -> tuple[dict, dict]:
    """A (variant_spec, market_intelligence) pair that votes category ``product``.

    ``visual_hierarchy``/``core_usp`` mention "launch" and the audience reads as
    prosumer, so both briefs select the same archetype and only the tone (hence
    the seed-jitter and the continuous knobs) differs.
    """
    spec = {
        "variant_id": "Launch",
        "visual_hierarchy": "launch announcement hero",
        "headline": "Introducing the new drop",
        "subtext": "Built for the way you work",
        "cta_text": "Shop now",
    }
    intel = {
        "target_audience": "professional prosumer tech enthusiast",
        "tone_of_voice": tone,
        "core_usp": "launch the new release",
    }
    return spec, intel


def _plan(tone: str) -> dict:
    decision = _decision()
    spec, intel = _brief(tone)
    return decision.build_design_plan(spec, intel, ratio="1:1", product_count=1)


def test_identical_factor_vector_is_reproducible():
    decision = _decision()
    spec, intel = _brief("technical and precise")
    assert decision.extract_factors(spec, intel) == decision.extract_factors(spec, intel)
    assert decision.build_design_plan(spec, intel, ratio="1:1", product_count=1) == (
        decision.build_design_plan(spec, intel, ratio="1:1", product_count=1)
    ), "identical factor vector produced a different design plan"


def test_different_vectors_in_one_category_diverge():
    """Two vectors in one archetype must not collapse to identical posters."""
    decision = _decision()
    p1, p2 = _plan("technical and precise"), _plan("calm and understated")

    assert p1.get("template_slug") == p2.get("template_slug"), (
        "test setup: the two vectors were expected to land on the same archetype; "
        f"got {p1.get('template_slug')!r} vs {p2.get('template_slug')!r}"
    )
    assert decision.plan_to_design_knobs(p1) != decision.plan_to_design_knobs(p2), (
        "two different factor vectors in one archetype produced identical design knobs "
        "(same seed-jitter) — different inputs collapsed to the same poster"
    )


@pytest.mark.engine_seam
@pytest.mark.html_render
def test_identical_vector_is_byte_reproducible():
    """Same factor vector -> identical pixels (determinism, ARCH §6.3/§8.3)."""
    rs.check_engine_or_html()
    _decision()  # skip if the layer is absent

    from app.agents.canvas_builder import run_canvas_builder_agent

    def render_bytes():
        import base64

        state = rs.build_state(render_engine="html")
        run_canvas_builder_agent(state)
        return {
            r: hashlib.sha256(
                base64.b64decode(state["rendered_images"][r].split(",", 1)[1])
            ).hexdigest()
            for r in rs.RATIOS
        }

    assert render_bytes() == render_bytes(), "identical factor vector is not byte-reproducible"
