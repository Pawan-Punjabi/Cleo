"""Contract tests for the self-reliant ``app.agents.standalone`` agents.

These run fully offline: ``conftest.py`` clears ``GEMINI_API_KEY``, so every
agent exercises its deterministic fallback (parity with the graph-node test
convention). The fallback path is the guaranteed baseline — a live Gemini
quota exhaustion must never change these outcomes.

Each agent owns its metadata card; the tests enforce that the card stays
populated so the ``standalone`` surface never regresses into bare functions.
"""

import importlib

import pytest

from app.agents.standalone import (
    art_director_agent,
    canvas_builder_agent,
    compliance_critic_agent,
    market_intelligence_agent,
)

_ALL_AGENTS = (
    market_intelligence_agent,
    art_director_agent,
    canvas_builder_agent,
    compliance_critic_agent,
)


@pytest.mark.parametrize("module", _ALL_AGENTS, ids=lambda m: m.__name__)
def test_agent_card_is_populated(module):
    assert module.AGENT_NAME.startswith("CLEO")
    assert isinstance(module.AGENT_DESCRIPTION, str) and len(module.AGENT_DESCRIPTION) > 40
    assert isinstance(module.AGENT_TOOLS, list) and module.AGENT_TOOLS


def test_market_intelligence_fallback_shape():
    result = market_intelligence_agent.run({"product_name": "Aurora Perfume"})
    for key in market_intelligence_agent.OUTPUT_KEYS:
        assert key in result
    assert result["brand_palette"]["primary"]
    assert result["agent"]["mode"] == "fallback"


def test_market_intelligence_authoritative_brief():
    result = market_intelligence_agent.run(
        {"product_name": "X", "audience": "Rooftop bar owners", "tone_of_voice": "Retro"}
    )
    assert result["target_audience"] == "Rooftop bar owners"
    assert result["tone_of_voice"] == "Retro"


def test_art_director_fallback_variants():
    result = art_director_agent.run(
        {
            "product_name": "Aurora Perfume",
            "product_description": "long-lasting floral-amber fragrance bottle",
            "market_intelligence": {"core_usp": "holds from morning to midnight"},
        }
    )
    assert result["variant_a_spec"] and result["variant_b_spec"]
    a, b = result["variant_a_spec"], result["variant_b_spec"]
    for letter, spec in (("A", a), ("B", b)):
        assert spec["headline"]
        assert spec["angle_key"] in art_director_agent.ANGLE_KEYS
        assert spec["layout_overrides"]["headline_font_scale"] == 1.0
    assert a["angle_key"] != b["angle_key"]


def test_canvas_builder_ratios_and_geometry():
    spec = art_director_agent.run({"product_name": "Aurora Perfume"})["variant_a_spec"]
    result = canvas_builder_agent.run(
        {
            "variant_spec": spec,
            "product_bbox": {"x": 0.32, "y": 0.34, "w": 0.36, "h": 0.38},
            "ratios": ["1:1", "9:16", "bogus"],
        }
    )
    layouts = result["canvas_layouts"]
    assert set(layouts) == {"1:1", "9:16"}  # unknown ratios dropped
    for ratio, layout in layouts.items():
        assert layout["width"], f"{ratio}: width missing"
        types = {el["type"] for el in layout["elements"]}
        assert {"product", "headline", "subtext", "cta"} <= types


def test_compliance_critic_end_to_end_offline():
    spec = art_director_agent.run({"product_name": "Aurora Perfume"})["variant_b_spec"]
    layouts = canvas_builder_agent.run(
        {"variant_spec": spec, "product_bbox": {"x": 0.3, "y": 0.3, "w": 0.4, "h": 0.4}}
    )["canvas_layouts"]
    report = compliance_critic_agent.run(
        {"canvas_layouts": layouts, "variant_spec": spec,
         "product_bbox": {"gaze_direction": "center"}}
    )
    assert 0.0 <= report["overall_score"] <= 1.0
    assert isinstance(report["is_approved"], bool)
    assert isinstance(report["suggested_fixes"], list)


def test_compliance_critic_empty_input_is_reported_not_raised():
    report = compliance_critic_agent.run({"canvas_layouts": {}, "variant_spec": {}})
    assert report["overall_score"] == 0.0
    assert not report["is_approved"]
    assert report["suggested_fixes"]


def test_standalone_modules_never_import_langsmith():
    """The standalone surface must not drag tracing/external agents in."""
    for name, module in list(importlib.sys.modules.items()):
        if name.startswith("app.agents.standalone") and module is not None:
            source_names = {m.__name__ for m in getattr(module, "__dict__", {}).values()
                            if hasattr(m, "__name__")}
            assert not any("langsmith" in n.lower() for n in source_names), name
