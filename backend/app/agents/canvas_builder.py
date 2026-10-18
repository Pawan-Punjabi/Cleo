import os
import uuid

from app.agents.state import AdEngineState
from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio
from app.canva_engine.renderer import poster_to_base64
from app.render.decision import (
    attach_design_plan,
    build_design_plan,
    plan_to_design_knobs,
)
from app.render.engine import get_render_engine
from app.render.template_binder import build_layout
from app.render.templates import TemplateResolver, category_slug_map

# backend/  (app/agents/canvas_builder.py -> agents -> app -> backend)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDER_DIR = os.path.join(BASE_DIR, "static", "renders")


def render_filename(aspect_ratio: str) -> str:
    """Ratio -> file stem. ``1:1`` -> ``1-1``; ``A4`` stays ``A4``."""
    return aspect_ratio.replace(":", "-")


def run_canvas_builder_agent(state: AdEngineState) -> AdEngineState:
    """
    Agent 3: Programmatic Canvas Agent
    - Translates Art Director specs into responsive layout elements across
      ratios (1:1, 9:16, 16:9, A4)
    - Renders each poster via the configured render engine (Pillow by default,
      headless-Chromium HTML when ``CLEO_RENDER_ENGINE=html``)
    - Persists each PNG to static/renders/{run_id}/ and exposes its URL
    """
    active_var = state.get("active_variant", "A")
    variant_spec = state["variant_a_spec"] if active_var == "A" else state["variant_b_spec"]
    prod_bbox = state.get("product_bbox", {})
    clean_img_path = state.get("clean_image_path")
    clean_img_paths = state.get("clean_image_paths") or ([clean_img_path] if clean_img_path else [])

    run_id = state.get("run_id") or f"run_{uuid.uuid4().hex[:8]}"
    state["run_id"] = run_id
    run_dir = os.path.join(RENDER_DIR, run_id)

    # D-7: renders are iteration-scoped so a rebuild can never overwrite an
    # earlier pass (static/renders/{run_id}/iter{N}/{stem}.png). The
    # rendered_image_urls state shape {ratio: url} is unchanged; only the
    # URL path gains the iter{N} component.
    try:
        iteration = max(1, int(state.get("iteration_count", 1) or 1))
    except (TypeError, ValueError):
        iteration = 1
    iter_dirname = f"iter{iteration}"
    iter_dir = os.path.join(run_dir, iter_dirname)
    os.makedirs(iter_dir, exist_ok=True)

    aspect_ratios = ["1:1", "9:16", "16:9", "A4"]
    canvas_layouts = {}
    rendered_images = {}
    rendered_image_urls = {}

    brand_kit = state.get("brand_kit") or None
    logo_path = (brand_kit or {}).get("logo_path")

    # Engine selection is a pure swap (ARCH §2.1). ``pil`` (the default) is
    # byte-identical to the pre-seam renderer; ``html`` opts into templates.
    engine = get_render_engine(state)
    use_html = getattr(engine, "name", "pil") == "html"

    resolver = None
    if use_html:
        resolver = TemplateResolver()
        registry_slugs = set(resolver.list_slugs())
        if not registry_slugs:
            use_html = False
        else:
            # §8 design-decision layer: one persisted plan per variant (R6),
            # built from the six-factor vector; ratio-specific knobs are
            # re-derived per canvas below.
            base_plan = build_design_plan(
                variant_spec,
                state.get("market_intelligence"),
                ratio="1:1",
                product_count=len(clean_img_paths),
                product_bbox=prod_bbox,
                variant_role=active_var,
                brand_kit=brand_kit,
                category_map=category_slug_map(),
                registry_slugs=registry_slugs,
            )
            attach_design_plan(variant_spec, base_plan)

    for ar in aspect_ratios:
        template = None
        design_knobs = None

        if use_html:
            plan = build_design_plan(
                variant_spec,
                state.get("market_intelligence"),
                ratio=ar,
                product_count=len(clean_img_paths),
                product_bbox=prod_bbox,
                variant_role=active_var,
                brand_kit=brand_kit,
                category_map=category_slug_map(),
                registry_slugs=set(resolver.list_slugs()),
            )
            template = resolver.resolve(plan["template_slug"], ar)
            if template is not None:
                design_knobs = plan_to_design_knobs(plan)
                layout = build_layout(
                    template, ar, variant_spec, brand_kit, prod_bbox,
                    design_knobs=design_knobs,
                )

        if template is None:
            # PIL path (default) and the html fallback share this layout, so a
            # missing template degrades to today's exact geometry.
            layout = adapt_layout_for_aspect_ratio(
                variant_spec, ar, prod_bbox, brand_kit=brand_kit
            )

        canvas_layouts[ar] = layout
        poster = engine.render(
            layout,
            template,
            clean_img_paths,
            logo_path,
            design_knobs=design_knobs,
            variant_spec=variant_spec,
        )
        rendered_images[ar] = poster_to_base64(poster)

        filename = f"{render_filename(ar)}.png"
        poster.save(os.path.join(iter_dir, filename), format="PNG")
        rendered_image_urls[ar] = f"/static/renders/{run_id}/{iter_dirname}/{filename}"

    state["canvas_layouts"] = canvas_layouts
    state["rendered_images"] = rendered_images
    state["rendered_image_urls"] = rendered_image_urls
    return state
