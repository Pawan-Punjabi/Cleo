"""Phase-1 tests for the render seam + §8 design-decision layer (BuildNode).

Complements Inspector's ``test_render_*`` suite: this pins the resolver's
never-raise/ratio-default contract, the §8 knob precedence + R6 persisted shape,
and the injected-var/class writer. Browser-free by design — the real-Chromium
path lives in ``test_render_html_integration.py`` (gated on ``CLEO_HTML_RENDER``).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


# --- TemplateResolver: never raises, ratio-default fallback -----------------


def test_resolver_unknown_slug_falls_back_to_ratio_default():
    from app.render.templates import DEFAULT_SLUG, TemplateResolver

    resolved = TemplateResolver().resolve("does-not-exist", "1:1")
    assert resolved is not None
    assert resolved.slug == DEFAULT_SLUG


def test_resolver_none_slug_uses_default():
    from app.render.templates import DEFAULT_SLUG, TemplateResolver

    resolved = TemplateResolver().resolve(None, "9:16")
    assert resolved is not None and resolved.slug == DEFAULT_SLUG


def test_resolver_empty_registry_returns_none_without_raising(tmp_path):
    from app.render.templates import TemplateResolver

    assert TemplateResolver(template_dir=str(tmp_path)).resolve("bold-editorial", "1:1") is None


def test_resolver_load_rejects_missing_and_malformed(tmp_path):
    from app.render.templates import TemplateResolver

    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "manifest.json").write_text("{not json", encoding="utf-8")
    resolver = TemplateResolver(template_dir=str(tmp_path))
    assert resolver.load("broken") is None
    assert resolver.load("absent") is None


# --- engine factory ---------------------------------------------------------


def test_factory_default_and_env_and_state_override(monkeypatch):
    from app.render import get_render_engine
    from app.render.engine import PilRenderEngine

    monkeypatch.delenv("CLEO_RENDER_ENGINE", raising=False)
    assert isinstance(get_render_engine({}), PilRenderEngine)
    assert isinstance(get_render_engine({"render_engine": "pil"}), PilRenderEngine)

    monkeypatch.setenv("CLEO_RENDER_ENGINE", "nonsense")
    assert isinstance(get_render_engine({}), PilRenderEngine)  # unknown → default


# --- §8 knob precedence + R6 persisted shape --------------------------------


def _factors(**over):
    base = {
        "goal": "launch", "audience": "mass", "tone": "calm", "ratio": "1:1",
        "count": 0, "shape": "square", "brand": "unbranded",
    }
    base.update(over)
    return base


def test_knob_precedence_goal_beats_tone_beats_ratio():
    from app.render.decision import _GOAL_LAYER, _TONE_LAYER, resolve_knobs

    knobs = resolve_knobs(_factors(goal="sale", tone="calm"))
    for key, value in _TONE_LAYER["calm"].items():
        if key in _GOAL_LAYER["sale"]:
            assert knobs[key] == _GOAL_LAYER["sale"][key], f"{key} should be goal-won"
        else:
            assert knobs[key] == value
    # ratio layer is the lowest precedence: with no tone/goal override it shows
    ratio_knobs = resolve_knobs(_factors(ratio="9:16", tone="", goal=""))
    assert ratio_knobs["density"] == "compact"


def test_attach_design_plan_writes_the_r6_shape():
    from app.render.decision import attach_design_plan, build_design_plan

    spec = {"headline": "A new drop", "subtext": "Built for work"}
    plan = build_design_plan(spec, {"core_usp": "launch"}, ratio="1:1", product_count=1)
    attach_design_plan(spec, plan)

    assert spec["template_slug"] == plan["template_slug"]
    assert spec["archetype"] == plan["archetype"]
    assert spec["design_knobs"]["ground"] == plan["ground"]
    assert set(spec["design_knobs"]) >= {"density", "product_scale", "ground", "media_class", "shape_class"}


def test_plan_is_pure_function_of_its_inputs():
    from app.render.decision import build_design_plan

    spec = {"headline": "Introducing the new drop", "visual_hierarchy": "launch hero"}
    intel = {"target_audience": "prosumer tech", "tone_of_voice": "technical"}
    once = build_design_plan(spec, intel, ratio="1:1", product_count=1)
    twice = build_design_plan(spec, intel, ratio="1:1", product_count=1)
    assert once == twice


# --- injected-var / class writer (§8.4) -------------------------------------


def test_body_hooks_emits_ratio_ground_and_knob_declarations():
    from app.render.decision import body_hooks, plan_to_design_knobs

    plan = {
        "layout_knobs": {"density": "compact", "cta_style": "block", "type_scale": 1.05},
        "ground": "panel",
        "media_class": "media-duo",
        "shape_class": "shape-tall",
    }
    classes, declarations = body_hooks(plan, ratio_class="ratio-9-16")

    assert "ratio-9-16" in classes
    assert "ground-panel" in classes
    assert "density-compact" in classes
    assert "cta-block" in classes
    assert "media-duo" in classes and "shape-tall" in classes
    assert "--density: compact" in declarations
    assert "--type-scale: 1.05" in declarations

    # The persisted knob dict round-trips the injected declarations.
    assert plan_to_design_knobs(plan)["ground"] == "panel"


def test_compose_html_writes_ratio_class_onto_the_real_body():
    """The ratio class must reach the document's real ``<body>`` — not a
    ``<body>`` mentioned inside an authoring comment (which used to swallow it,
    leaving every non-1:1 render on the authored 1:1 layout)."""
    from app.render.chromium import compose_html
    from app.render.template_binder import build_layout
    from app.render.templates import TemplateResolver

    from _render_support import TEMPLATES_DIR

    if not TEMPLATES_DIR.is_dir():
        pytest.skip("templates directory not present")

    template = TemplateResolver(str(TEMPLATES_DIR)).load("bold-editorial")
    if template is None:
        pytest.skip("bold-editorial template not present")

    spec = {"headline": "H", "subtext": "S", "cta_text": "C"}
    html, _ = compose_html(
        template, build_layout(template, "9:16", spec), variant_spec=spec
    )

    assert '<body class="ratio-9-16"' in html  # real body carries the class
    assert '<body class="ratio-1-1"' not in html  # authored default replaced
    assert "onto <body>" in html  # comment mention left intact


@pytest.mark.engine_seam
def test_lazy_engine_module_import_is_playwright_free(monkeypatch):
    """Importing ``app.render`` must not require Playwright (browser-free CI)."""
    import importlib

    import app.render as render_pkg

    monkeypatch.delenv("CLEO_RENDER_ENGINE", raising=False)
    importlib.reload(render_pkg)  # resolves ChromiumRenderEngine lazily only
    assert isinstance(render_pkg.get_render_engine({}), render_pkg.PilRenderEngine)
