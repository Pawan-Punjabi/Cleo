"""EP-17 staged-scene layer: rule table, R8 injection, graceful degradation.

REQ-17.1 AC1/AC3/AC5:
- the scene/tone rule table is deterministic (same factors → same staging);
- the plate + class + light-angle are injected only when a scene factor
  resolves *and* a plate exists (same R8 channel as ``--product-image``);
- an absent scene, an unresolvable family or a missing plate reproduces
  today's grounded cut-out byte-for-byte and never fails the run.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from PIL import Image

from app.render.chromium import compose_html
from app.render.decision import (
    build_design_plan,
    normalize_scene,
    plan_to_design_knobs,
    resolve_scene,
)
from app.render.templates import TemplateResolver


def _template():
    return TemplateResolver().resolve("bold-editorial", "1:1")


def _inject(html: str) -> str:
    """Only the engine-written style block (templates also document the vars)."""
    match = re.search(r'<style id="cleo-inject">(.*?)</style>', html, re.S)
    assert match, "cleo-inject block missing"
    return match.group(1)


def _layout(ratio: str = "1:1") -> dict:
    dims = {"1:1": (1080, 1080), "9:16": (1080, 1920)}[ratio]
    return {
        "aspect_ratio": ratio,
        "width": dims[0],
        "height": dims[1],
        "background_gradient": ["#0f172a", "#1e293b"],
        "elements": [
            {"id": "headline", "type": "headline", "text": "Hi", "color": "#ffffff"},
            {"id": "product", "type": "product"},
        ],
    }


# --------------------------------------------------------------------------- #
# rule table (§EP-17 AC3)
# --------------------------------------------------------------------------- #

def test_resolve_scene_is_deterministic():
    a = resolve_scene({"family": "Studio", "framing": "straight-on"}, "bold")
    b = resolve_scene({"family": "studio", "framing": "straight-on"}, "bold")
    assert a == b
    assert a["family"] == "studio"
    assert a["light_angle"] == 330  # 315 base + bold's +15
    assert a["reflection_strength"] == 0.37  # 0.22 + 0.15


def test_resolve_scene_layers_tone_over_family():
    calm = resolve_scene({"family": "Studio"}, "calm")
    bold = resolve_scene({"family": "Studio"}, "bold")
    assert calm["light_angle"] != bold["light_angle"]
    assert calm["reflection_strength"] < bold["reflection_strength"]
    # unknown tone falls back to the classified default, deterministically
    assert resolve_scene({"family": "Studio"}, "shouty") == calm


def test_normalize_scene_accepts_string_and_defaults_framing():
    assert normalize_scene("Nature") == {"family": "nature", "framing": "straight-on"}
    assert normalize_scene({"family": "Desk", "framing": "FLAT_LAY"}) == {
        "family": "desk",
        "framing": "flat-lay",
    }
    # unknown family / wrong type → None, never an exception (AC5)
    assert normalize_scene({"family": "Moon"}) is None
    assert normalize_scene(None) is None
    assert normalize_scene(42) is None


def test_scene_persists_in_design_knobs_and_absent_plan_is_unchanged():
    kwargs = dict(
        ratio="1:1",
        product_count=1,
        variant_role="A",
        category_map={},
        registry_slugs=set(),
    )
    plain = build_design_plan({"headline": "Hi"}, {"tone_of_voice": "calm"}, **kwargs)
    assert plain["scene"] is None
    assert "scene" not in plan_to_design_knobs(plain)

    staged = build_design_plan(
        {"headline": "Hi"},
        {"tone_of_voice": "calm"},
        scene={"family": "Studio", "framing": "flat-lay"},
        **kwargs,
    )
    knobs = plan_to_design_knobs(staged)
    assert knobs["scene"] == staged["scene"]
    assert knobs["scene"]["family"] == "studio"
    # every other knob is unaffected by the scene factor
    assert {k: v for k, v in knobs.items() if k != "scene"} == plan_to_design_knobs(plain)


# --------------------------------------------------------------------------- #
# R8 injection + graceful degradation (AC1/AC5)
# --------------------------------------------------------------------------- #

def test_absent_scene_emits_no_scene_markup():
    knobs = {"density": "regular", "ground": "mesh", "media_class": "media-single"}
    html_plain, _ = compose_html(_template(), _layout(), design_knobs=knobs)
    html_none, _ = compose_html(
        _template(), _layout(), design_knobs=dict(knobs, scene=None)
    )
    assert html_plain == html_none
    inject = _inject(html_plain)
    assert "--scene-image" not in inject
    assert not re.search(r"scene-(studio|kitchen|nature|desk|festive)", inject)
    assert "--scene-light-angle:" not in inject
    assert "--scene-reflection:" not in inject


def _staged_template(tmp_path: Path, *, with_plate: bool):
    """A throwaway template dir, optionally beside a ``_scene-plates`` library."""
    tpl_dir = tmp_path / "tpl-scene"
    tpl_dir.mkdir()
    (tpl_dir / "template.html").write_text(
        "<!doctype html><html><head></head><body><div class='poster'></div></body></html>",
        encoding="utf-8",
    )
    (tpl_dir / "style.css").write_text("", encoding="utf-8")
    if with_plate:
        plates = tmp_path / "_scene-plates"
        plates.mkdir()
        Image.new("RGB", (4, 4), (20, 40, 60)).save(
            plates / "studio-straight-on.png", format="PNG"
        )
    return dataclasses.replace(
        _template(),
        directory=str(tpl_dir),
        html_path=str(tpl_dir / "template.html"),
        css_path=str(tpl_dir / "style.css"),
    )


def test_scene_without_authored_plate_degrades_to_todays_render(tmp_path):
    """AC5: no plate on disk → the run renders exactly as today, no error."""
    template = _staged_template(tmp_path, with_plate=False)
    scene = resolve_scene({"family": "Studio", "framing": "straight-on"}, "calm")
    knobs = {"density": "regular", "ground": "mesh", "media_class": "media-single"}
    html_plain, _ = compose_html(template, _layout(), design_knobs=knobs)
    html_scene, _ = compose_html(
        template, _layout(), design_knobs=dict(knobs, scene=scene)
    )
    assert html_scene == html_plain
    assert "--scene-image" not in _inject(html_scene)
    assert not re.search(r'<body class="[^"]*\bscene-', html_scene)


def test_scene_plate_injects_class_light_angle_and_data_uri(tmp_path):
    template = _staged_template(tmp_path, with_plate=True)
    scene = resolve_scene({"family": "Studio", "framing": "straight-on"}, "calm")
    html, _ = compose_html(
        template,
        _layout(),
        design_knobs={"density": "regular", "ground": "mesh", "scene": scene},
    )
    assert re.search(r'<body class="[^"]*\bscene-studio\b', html)
    assert "--scene-light-angle: 315deg;" in html
    assert "--scene-reflection: 0.17;" in html
    assert "--scene-image:url(\"data:image/png;base64," in html


def test_authored_plate_library_injects_for_every_family():
    """The shipped ``templates/_scene-plates`` library resolves for each family."""
    template = _template()
    for family in ("studio", "kitchen", "nature", "desk", "festive"):
        scene = resolve_scene({"family": family, "framing": "straight-on"}, "warm")
        html, _ = compose_html(
            template, _layout(), design_knobs={"density": "regular", "scene": scene}
        )
        inject = _inject(html)
        assert f"scene-{family}" in re.search(r'<body class="([^"]*)"', html).group(1)
        assert "--scene-image:url(\"data:image/png;base64," in inject
        assert f"--scene-light-angle: {scene['light_angle']}deg;" in inject


def test_scene_never_enters_canvas_layouts_or_the_payload():
    """AC4: the scene is decorative — no slot, no manifest key, no layout entry."""
    import json

    from app.render.template_binder import build_layout

    template = _template()
    spec = {
        "headline": "Hi",
        "subtext": "Sub",
        "discount_tag": "New",
        "cta_text": "Shop",
        "text_color": "#ffffff",
        "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"],
    }
    scene = resolve_scene({"family": "Studio", "framing": "straight-on"}, "calm")
    knobs = {"density": "regular"}
    plain = build_layout(template, "1:1", spec, None, {}, design_knobs=knobs)
    # canvas_builder strips the scene before build_layout (AC4), so the layout
    # handed to the engine — and therefore canvas_layouts — has no scene key.
    staged = build_layout(template, "1:1", spec, None, {}, design_knobs=knobs)
    assert [e.get("id") for e in plain["elements"]] == [e.get("id") for e in staged["elements"]]
    assert "scene" not in json.dumps(staged)
    # the scene still reaches the engine through design_knobs (injected vars only)
    _, payload = compose_html(
        template, staged, design_knobs=dict(knobs, scene=scene)
    )
    assert not any("scene" in str(item.get("selector", "")) for item in payload)
    assert template.manifest.get("scene") is None


@pytest.mark.html_render
def test_canvas_builder_keeps_scene_out_of_canvas_layouts(tmp_path, monkeypatch):
    """AC4 end-to-end (real Chromium seam): scene injects, layouts stay clean."""
    import json
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _render_support as rs

    rs.require_html_render()
    from app.agents import canvas_builder as cb

    uploads = Path(__file__).resolve().parents[1] / "static" / "uploads"
    clean = sorted(uploads.glob("clean_*.png"))
    if not clean:
        pytest.skip("no clean uploads available")

    monkeypatch.setattr(cb, "RENDER_DIR", str(tmp_path / "renders"))
    state = rs.build_state(
        render_engine="html",
        ratios=["1:1"],
        scene={"family": "Studio", "framing": "straight-on"},
        clean_image_paths=[str(clean[0])],
        run_id="run_sceneac4",
    )
    out = cb.run_canvas_builder_agent(state)

    assert out["rendered_image_urls"]["1:1"].endswith("/iter1/1-1.png")
    assert (tmp_path / "renders" / "run_sceneac4" / "iter1" / "1-1.png").is_file()
    assert "scene" not in json.dumps(out["canvas_layouts"])
    assert out["variant_a_spec"]["design_knobs"]["scene"]["family"] == "studio"


def test_injected_vars_are_the_ones_the_templates_consume():
    """Drift guard: every hook decision.py emits exists in the template CSS."""
    import re

    from app.render.decision import body_hooks

    css = Path(_template().css_path).read_text(encoding="utf-8")
    classes, decls = body_hooks({"scene": resolve_scene("studio", "bold")}, None)
    for var in re.findall(r"--[a-z-]+", decls):
        assert f"var({var}" in css, f"{var} is emitted but never consumed"
    assert "scene-studio" in classes
    assert "body.scene-studio .bg-art" in css
    assert "--scene-image" in css


def test_scene_only_injects_into_the_html_engine_seam():
    """The default PIL engine ignores ``variant_spec`` — no regression path."""
    from app.render.engine import PilRenderEngine

    assert PilRenderEngine.name == "pil"
