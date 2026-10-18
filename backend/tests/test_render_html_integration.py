"""HTML render integration + Phase-2 parity (ARCHITECTURE-render-v2.md §9.1).

Everything here needs BackNode's ``app.render`` seam **and** a real headless
Chromium, so every test skips unless ``CLEO_HTML_RENDER=1`` (§7.4) and the
seam is importable. The default gate stays browser-free.
"""

from __future__ import annotations

import hashlib
import io
import os
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _render_support as rs  # noqa: E402

pytestmark = pytest.mark.html_render


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _render_via_engine(mod, ratio: str, layout: dict, slug: str = "bold-editorial") -> Image.Image:
    """Render one ratio through the Chromium engine, tolerating API-name drift."""
    get_engine = rs.find_attr(mod, "get_render_engine")
    resolver_cls = rs.find_attr(mod, "TemplateResolver")
    if get_engine is None or resolver_cls is None:
        pytest.skip("app.render does not expose get_render_engine/TemplateResolver yet")

    template = resolver_cls().resolve(slug, ratio)
    engine = get_engine({"render_engine": "html"})
    candidates = (
        lambda: engine.render(layout, template, [], None, None),
        lambda: engine.render(layout, template, [], None),
        lambda: engine.render(layout, template, []),
        lambda: engine.render(layout, template),
    )
    last_err: Exception | None = None
    for call in candidates:
        try:
            return call().convert("RGBA")
        except TypeError as err:  # signature mismatch — try the next shape
            last_err = err
    raise AssertionError(f"no known ChromiumRenderEngine.render signature matched: {last_err}")


def _layout_for(ratio: str) -> dict:
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    return adapt_layout_for_aspect_ratio(rs.variant_spec(), ratio, {})


def test_four_ratios_render_exact_dimension_non_empty_pngs():
    mod = rs.check_engine_or_html()
    for ratio in rs.RATIOS:
        img = _render_via_engine(mod, ratio, _layout_for(ratio))
        assert img.size == rs.RATIO_DIMS[ratio], f"{ratio}: got {img.size}"
        raw = _png_bytes(img)
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        assert len(raw) > 1000, f"{ratio}: PNG suspiciously small ({len(raw)} bytes)"
        # non-empty: a blank poster would collapse to a single flat colour
        channels = img.convert("RGB").split()
        assert any(ch.getextrema()[0] != ch.getextrema()[1] for ch in channels), (
            f"{ratio}: rendered PNG is a flat/empty image"
        )


def test_html_render_is_deterministic_across_two_runs():
    mod = rs.check_engine_or_html()
    for ratio in rs.RATIOS:
        layout = _layout_for(ratio)
        h1 = hashlib.sha256(_png_bytes(_render_via_engine(mod, ratio, layout))).hexdigest()
        h2 = hashlib.sha256(_png_bytes(_render_via_engine(mod, ratio, layout))).hexdigest()
        assert h1 == h2, f"{ratio}: HTML render hash differs across identical runs"


def test_pil_and_html_share_dimensions_and_do_not_invent_slots(renders_dir, monkeypatch):
    """Phase-2 parity: same canvas dims + the HTML path invents no new slots.

    Exact inventory equality is NOT a valid contract: the §8 design knobs may
    legitimately suppress a decorative slot on the html path (e.g.
    ``badge_display=none`` for the ``product`` archetype hides the badge, which
    ``merge_readback`` then drops), while the legacy PIL layout always emits it.
    What must hold: identical canvas dims, every element named by one of the
    seven frozen slot types, the core slots present in both, and the html
    inventory a subset of PIL's (no slot appears that the canonical layout lacks).
    """
    mod = rs.check_engine_or_html()
    from app.agents.canvas_builder import run_canvas_builder_agent
    from PIL import Image as _Image

    monkeypatch.setenv("CLEO_HTML_RENDER", "1")

    pil_state = rs.build_state(render_engine="pil")
    run_canvas_builder_agent(pil_state)

    html_state = rs.build_state(render_engine="html")
    run_canvas_builder_agent(html_state)

    core = {"headline", "subtext", "product", "cta", "disclaimer"}
    for ratio in rs.RATIOS:
        pil_layout = pil_state["canvas_layouts"][ratio]
        html_layout = html_state["canvas_layouts"][ratio]
        assert (pil_layout["width"], pil_layout["height"]) == (
            html_layout["width"],
            html_layout["height"],
        ), f"{ratio}: canvas dims differ between engines"

        pil_ids = {el.get("id") for el in pil_layout.get("elements", [])}
        html_ids = {el.get("id") for el in html_layout.get("elements", [])}

        for layout in (pil_layout, html_layout):
            for el in layout.get("elements", []):
                assert el.get("type") in rs.SLOT_TYPES, (
                    f"{ratio}: element {el.get('id')!r} has type {el.get('type')!r} "
                    f"outside the seven frozen slot types"
                )
        # Both engines must still paint the core slots (headline/subtext/product/
        # cta/disclaimer) even if a decorative badge/logo is suppressed.
        assert core <= pil_ids, f"{ratio}: PIL layout missing core slots: {core - pil_ids}"
        assert core <= html_ids, f"{ratio}: HTML layout missing core slots: {core - html_ids}"
        assert html_ids <= pil_ids, (
            f"{ratio}: HTML invented slots absent from the canonical PIL layout: "
            f"{html_ids - pil_ids}"
        )

        for state in (pil_state, html_state):
            data_uri = state["rendered_images"][ratio]
            raw = _b64(data_uri)
            assert raw.startswith(b"\x89PNG\r\n\x1a\n"), f"{ratio}: not a valid PNG"
            assert _Image.open(io.BytesIO(raw)).size == rs.RATIO_DIMS[ratio]


def _b64(data_uri: str) -> bytes:
    import base64

    assert data_uri.startswith("data:image/png;base64,")
    return base64.b64decode(data_uri.split(",", 1)[1])
