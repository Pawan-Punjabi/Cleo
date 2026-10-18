"""Render v2 package (ARCHITECTURE-render-v2.md §9 Phase 0/1).

Public seam: ``get_render_engine(state)`` returns the configured engine.

The remaining imports are convenience re-exports the seam/template tests
resolve by name (``PilRenderEngine``, ``ChromiumRenderEngine``,
``TemplateResolver``, ``readback_slots``).
"""

from __future__ import annotations

from app.render.decision import (
    attach_design_plan,
    build_design_plan,
    design_seed,
    extract_factors,
    plan_to_design_knobs,
    resolve_knobs,
    vote_category,
)
from app.render.engine import (
    VALID_ENGINES,
    PilRenderEngine,
    RenderEngine,
    get_render_engine,
)
from app.render.templates import TemplateResolver, TemplateSpec, all_templates
from app.render.template_binder import build_elements, build_layout

__all__ = [
    "VALID_ENGINES",
    "RenderEngine",
    "PilRenderEngine",
    "get_render_engine",
    "TemplateResolver",
    "TemplateSpec",
    "all_templates",
    "build_layout",
    "build_elements",
    "attach_design_plan",
    "build_design_plan",
    "design_seed",
    "extract_factors",
    "plan_to_design_knobs",
    "resolve_knobs",
    "vote_category",
]


def __getattr__(name: str):
    # ChromiumRenderEngine / readback_slots are resolved lazily so importing the
    # package never requires playwright (absent in the browser-free CI path).
    if name == "ChromiumRenderEngine":
        from app.render.chromium import ChromiumRenderEngine

        return ChromiumRenderEngine
    if name == "readback_slots":
        from app.render.chromium import readback_slots

        return readback_slots
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
