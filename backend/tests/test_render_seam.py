"""Render-engine seam / golden tests (ARCHITECTURE-render-v2.md §2.1, §9 Phase 0).

The seam is ``app.render`` — BackNode's build. Two layers here:

* browser-free and runnable **today**: today's PIL path is deterministic and
  byte-reproducible. This pins the golden baseline the seam must preserve
  ("engine selection is a pure swap").
* engine-gated: the factory picks ``PilRenderEngine`` by default and honors the
  ``CLEO_RENDER_ENGINE`` / ``state["render_engine"]`` override, and
  ``PilRenderEngine.render`` is byte-identical to the direct
  ``renderer.render_poster_image``.
"""

from __future__ import annotations

import base64
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _render_support as rs  # noqa: E402


def _png_sha(data_uri: str) -> str:
    assert data_uri.startswith("data:image/png;base64,"), data_uri[:40]
    raw = base64.b64decode(data_uri.split(",", 1)[1])
    assert raw.startswith(b"\x89PNG\r\n\x1a\n"), "not a PNG payload"
    return hashlib.sha256(raw).hexdigest()


# --- browser-free golden baseline -------------------------------------------


def test_pil_canvas_builder_is_byte_reproducible(renders_dir):
    """Running today's PIL path twice must be byte-identical (golden baseline)."""
    from app.agents.canvas_builder import run_canvas_builder_agent

    first = run_canvas_builder_agent(rs.build_state())
    second = run_canvas_builder_agent(rs.build_state())

    assert set(first["rendered_images"]) == set(rs.RATIOS)
    for ratio in rs.RATIOS:
        assert _png_sha(first["rendered_images"][ratio]) == _png_sha(
            second["rendered_images"][ratio]
        ), f"{ratio} PIL render is not deterministic across runs"
        assert first["rendered_image_urls"][ratio] == f"/static/renders/run_test0000/iter1/{ratio.replace(':', '-')}.png"


def test_pil_renderer_direct_is_byte_reproducible():
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio
    from app.canva_engine.renderer import render_poster_image

    spec = rs.variant_spec()
    layout = adapt_layout_for_aspect_ratio(spec, "1:1", {})
    a = render_poster_image(layout, product_images=[])
    b = render_poster_image(layout, product_images=[])
    assert a.size == rs.RATIO_DIMS["1:1"]
    assert a.tobytes() == b.tobytes(), "PIL render_poster_image is not deterministic"


# --- engine-gated: the seam is a pure swap ----------------------------------


@pytest.mark.engine_seam
def test_factory_defaults_to_pil_engine(monkeypatch):
    mod = rs.require_engine()
    get_engine = rs.find_attr(mod, "get_render_engine")
    if get_engine is None:
        pytest.skip("get_render_engine factory not exposed by app.render yet")

    monkeypatch.delenv("CLEO_RENDER_ENGINE", raising=False)
    default_engine = get_engine({})
    pil_cls = rs.find_attr(mod, "PilRenderEngine")
    if pil_cls is None:
        pytest.skip("PilRenderEngine not exposed by app.render yet")
    assert isinstance(default_engine, pil_cls), "factory default must be the PIL engine"


@pytest.mark.engine_seam
def test_engine_flag_and_state_override_select_the_engine(monkeypatch):
    mod = rs.require_engine()
    get_engine = rs.find_attr(mod, "get_render_engine")
    pil_cls = rs.find_attr(mod, "PilRenderEngine")
    html_cls = rs.find_attr(mod, "ChromiumRenderEngine")
    if get_engine is None or pil_cls is None or html_cls is None:
        pytest.skip("engine factory/classes not exposed by app.render yet")

    monkeypatch.setenv("CLEO_RENDER_ENGINE", "html")
    assert isinstance(get_engine({}), html_cls)
    # state["render_engine"] overrides the env (test hook, ARCH §2.1)
    assert isinstance(get_engine({"render_engine": "pil"}), pil_cls)

    monkeypatch.setenv("CLEO_RENDER_ENGINE", "pil")
    assert isinstance(get_engine({}), pil_cls)


@pytest.mark.engine_seam
def test_pil_engine_output_is_bytes_identical_to_today(monkeypatch):
    """`CLEO_RENDER_ENGINE=pil` must be indistinguishable from today (Phase 0)."""
    mod = rs.require_engine()
    get_engine = rs.find_attr(mod, "get_render_engine")
    pil_cls = rs.find_attr(mod, "PilRenderEngine")
    resolver_cls = rs.find_attr(mod, "TemplateResolver")
    if get_engine is None or pil_cls is None:
        pytest.skip("engine factory/classes not exposed by app.render yet")

    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio
    from app.canva_engine.renderer import render_poster_image

    spec = rs.variant_spec()
    layout = adapt_layout_for_aspect_ratio(spec, "1:1", {})
    baseline = render_poster_image(layout, product_images=[])

    template = None
    if resolver_cls is not None:
        try:
            template = resolver_cls().resolve("bold-editorial", "1:1")
        except Exception:
            template = None

    engine = get_engine({"render_engine": "pil"})
    try:
        got = engine.render(layout, template, [], None, None)
    except TypeError:
        got = engine.render(layout, product_images=[], logo_path=None)

    assert got.size == baseline.size
    assert got.convert(baseline.mode).tobytes() == baseline.tobytes(), (
        "PIL seam is not byte-identical to the pre-seam renderer"
    )
