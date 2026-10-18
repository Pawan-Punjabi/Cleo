"""Compliance actuator still works through the render seam (ARCH §5.4, §9.1).

Browser-free half runs today against ``layout_adapter`` + ``compliance_critic``
(the reused, single-sourced subsystem). The HTML-readback half is gated on
BackNode's engine + a real Chromium.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _render_support as rs  # noqa: E402


def _headline(layout: dict) -> dict:
    return next(el for el in layout["elements"] if el["type"] == "headline")


# --- browser-free -----------------------------------------------------------


def test_layout_adapter_honors_every_actuator_override():
    """The four overrides must actually move the layout (REQ-5.3 AC2)."""
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    neutral = adapt_layout_for_aspect_ratio(rs.variant_spec(), "9:16", {})
    forced_spec = rs.variant_spec(
        layout_overrides={
            "headline_font_scale": 0.70,
            "headline_y_offset_px": 40,
            "clamp_right_rail": True,
            "enforce_text_color_hex": "#ffffff",
        }
    )
    forced = adapt_layout_for_aspect_ratio(forced_spec, "9:16", {})

    n, f = _headline(neutral), _headline(forced)
    assert f["font_size"] < n["font_size"], "headline_font_scale had no effect"
    assert f["y"] == n["y"] + 40, "headline_y_offset_px had no effect"
    assert f["color"] == "#ffffff", "enforce_text_color_hex had no effect"
    # clamp_right_rail clamps 9:16 copy widths to the 82% rail.
    assert f["w"] < n["w"], "clamp_right_rail had no effect on the headline width"


def test_critic_applies_overrides_and_loop_terminates_within_three():
    """A failing layout triggers overrides; the loop converges no later than 3."""
    from app.agents.compliance_critic import run_compliance_critic_agent
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    state = rs.build_state(palette=rs.FAILING_PALETTE)

    for _ in range(5):  # safety bound > 3 so a non-converging loop is caught
        spec = state["variant_a_spec"]
        state["canvas_layouts"] = {
            ratio: adapt_layout_for_aspect_ratio(spec, ratio, {}) for ratio in rs.RATIOS
        }
        run_compliance_critic_agent(state)
        if state.get("is_approved"):
            break
        if state["iteration_count"] > 3:
            break

    assert state["iteration_count"] <= 3, "actuator loop did not converge within 3 iterations"
    assert state["self_correction_logs"], "actuator produced no correction log"
    overrides = state["variant_a_spec"].get("layout_overrides", {})
    assert any(
        overrides.get(k) not in (None, 1.0, 0, False)
        for k in ("headline_font_scale", "headline_y_offset_px", "clamp_right_rail", "enforce_text_color_hex")
    ), "a failing layout triggered no actuator override"


# --- engine-dependent readback ----------------------------------------------


@pytest.mark.engine_seam
@pytest.mark.html_render
def test_iteration_two_readback_geometry_differs_from_iteration_one(renders_dir):
    """On the HTML path, iteration-2 readback must differ from iteration 1."""
    mod = rs.check_engine_or_html()
    readback = rs.find_attr(mod, "readback_slots", "read_slots", "readback_geometry")
    if readback is None:
        pytest.skip("readback helper not exposed by app.render yet; name TBD with BackNode")

    from app.agents.canvas_builder import run_canvas_builder_agent

    failing = rs.build_state(palette=rs.FAILING_PALETTE, render_engine="html")
    run_canvas_builder_agent(failing)
    iter1 = failing["canvas_layouts"]["1:1"]

    # Apply a deliberate actuator delta and rebuild as iteration 2.
    spec = failing["variant_a_spec"]
    spec["layout_overrides"] = {
        "headline_font_scale": 1.0,
        "headline_y_offset_px": 30,
        "clamp_right_rail": True,
        "enforce_text_color_hex": None,
    }
    failing["iteration_count"] = 2
    failing["variant_a_spec"] = spec
    run_canvas_builder_agent(failing)
    iter2 = failing["canvas_layouts"]["1:1"]

    def geom(layout):
        return {(el.get("id"), el.get("type")): (el.get("x"), el.get("y"), el.get("w"), el.get("h")) for el in layout.get("elements", [])}

    assert geom(iter1) != geom(iter2), "readback geometry did not change after an actuator delta"
