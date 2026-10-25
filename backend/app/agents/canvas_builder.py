import logging
import os
import uuid

logger = logging.getLogger(__name__)

from app.agents.state import AdEngineState
from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio
from app.canva_engine.renderer import poster_to_base64
from PIL import Image
from app.llm.image_gen import generate_commercial_ad_ratios, generate_image_from_prompt
from app.render.decision import (
    ARCHETYPE_CATEGORIES,
    attach_design_plan,
    build_design_plan,
    normalize_archetype,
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
    raw_img_path = state.get("raw_image_path")
    raw_paths = state.get("raw_image_paths") or ([raw_img_path] if raw_img_path else [])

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

    # Input spec #20 / EP-15: honour the requested ratio set when the caller
    # supplied one; unknown/blank selections fall back to the four canonical ratios.
    canonical_ratios = ["1:1", "9:16", "16:9", "A4"]
    all_supported_ratios = ["1:1", "16:9", "4:3", "3:4", "9:16", "4:5", "2:3", "11:17", "A4"]
    requested = state.get("ratios") or ([state.get("aspect_ratio")] if state.get("aspect_ratio") else [])
    aspect_ratios = [r for r in requested if r in all_supported_ratios] or canonical_ratios
    canvas_layouts = {}
    rendered_images = {}
    rendered_image_urls = {}

    brand_kit = state.get("brand_kit") or None
    logo_path = (brand_kit or {}).get("logo_path")

    # EP-15: optional structured-input knobs. Empty/None reproduces today's
    # layouts (no forced archetype, per-ratio/brand-kit disclaimer, logo pass
    # exactly as before).
    archetype_override = ARCHETYPE_CATEGORIES.get(
        normalize_archetype(state.get("design_archetype"))
    )
    disclaimer_override = str(state.get("disclaimer_text") or "").strip() or None
    require_logo = bool(state.get("require_logo"))
    # EP-17: optional staged scene; absent/unresolvable resolves to None and
    # the plan (and render) stays byte-identical to today's.
    scene = state.get("scene")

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
                archetype_override=archetype_override,
                scene=scene,
            )
            attach_design_plan(variant_spec, base_plan)

    # Prompt Architect Image Gen: render via Image LLM if prompt is present
    ai_posters = state.get("ai_posters") or {}
    use_ai = state.get("use_ai_image", True)
    prompt = variant_spec.get("image_prompt") or state.get("image_prompt") or state.get("custom_prompt")
    image_model = state.get("image_model")

    # Support pre-generated or externally supplied AI backdrops
    if not ai_posters:
        existing_path = state.get("generated_image_path") or state.get("ai_backdrop_path")
        if existing_path and os.path.isfile(existing_path):
            try:
                base_img = Image.open(existing_path)
                from app.llm.image_gen import AdPostersResult, _fit_to_ratio, RATIO_DIMENSIONS
                ai_posters = AdPostersResult(provider="google/flow", is_full_ai_poster=True)
                for ar in aspect_ratios:
                    tw, th = RATIO_DIMENSIONS.get(ar, (1024, 1024))
                    ai_posters[ar] = _fit_to_ratio(base_img, tw, th)
            except Exception as e:
                logger.warning("Failed to load pre-generated AI backdrop from %s: %s", existing_path, e)

    # Select reference image for multi-modal image generation (Google Flow / Image-to-Image)
    # Prioritizes the user's authentic provided product image, falling back to clean cutout
    ref_image_path = None
    candidate_refs = []
    if raw_paths:
        candidate_refs.extend(raw_paths)
    if state.get("raw_image_path"):
        candidate_refs.append(state.get("raw_image_path"))
    if clean_img_paths:
        candidate_refs.extend(clean_img_paths)
    if state.get("clean_image_path"):
        candidate_refs.append(state.get("clean_image_path"))

    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    upload_dir = os.path.join(backend_dir, "static", "uploads")

    for cand in candidate_refs:
        if cand and isinstance(cand, str):
            cand_clean = cand.strip()
            if os.path.isfile(cand_clean):
                ref_image_path = os.path.abspath(cand_clean)
                break
            # Check relative to uploads directory if given as URL or relative filename
            base = os.path.basename(cand_clean.split("?")[0])
            joined = os.path.join(upload_dir, base)
            if os.path.isfile(joined):
                ref_image_path = os.path.abspath(joined)
                break

    if ref_image_path:
        logger.info("Validated user product reference photo for Google Flow: %s", ref_image_path)
    else:
        logger.info("No product photo available on disk for Google Flow reference ingredient.")

    staging_archetype = state.get("staging_archetype") or state.get("design_archetype")
    if use_ai and prompt:
        ai_posters = generate_commercial_ad_ratios(
            prompt,
            aspect_ratios,
            model=image_model,
            reference_image_path=ref_image_path,
            staging_archetype=staging_archetype,
        )
        if not ai_posters:
            warn_msg = (
                "Image engine returned no background (Google Flow unauthenticated). "
                "Run 'python backend/scripts/setup_google_flow.py' to authenticate Google Flow."
            )
            logger.warning(warn_msg)
            if "self_correction_logs" in state and isinstance(state["self_correction_logs"], list):
                state["self_correction_logs"].append(warn_msg)
        else:
            logger.info(
                "Commercial ad backdrops ready (provider=%s, full_ai_poster=%s)",
                getattr(ai_posters, "provider", "unknown"),
                getattr(ai_posters, "is_full_ai_poster", False),
            )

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
                archetype_override=archetype_override,
                scene=scene,
            )
            template = resolver.resolve(plan["template_slug"], ar)
            if template is not None:
                design_knobs = plan_to_design_knobs(plan)
                # AC4: the staged scene is decorative — it rides the engine's
                # injected-var channel but never enters ``canvas_layouts``.
                layout_knobs = {
                    k: v for k, v in design_knobs.items() if k != "scene"
                }
                layout = build_layout(
                    template, ar, variant_spec, brand_kit, prod_bbox,
                    design_knobs=layout_knobs,
                    disclaimer_text=disclaimer_override,
                    require_logo=require_logo,
                )

        if template is None:
            # PIL path (default) and the html fallback share this layout, so a
            # missing template degrades to today's exact geometry.
            layout = adapt_layout_for_aspect_ratio(
                variant_spec, ar, prod_bbox, brand_kit=brand_kit,
                disclaimer_text=disclaimer_override,
                require_logo=require_logo,
            )

        canvas_layouts[ar] = layout

        # Full-Fledged Poster Composition: when an AI image is generated (Google Flow / Staging),
        # attach it as background_image and render the stylish typographic elements, badges, and CTA
        ai_backdrop = ai_posters.get(ar)
        if ai_backdrop is not None:
            canvas_w = layout.get("width", 1080)
            canvas_h = layout.get("height", 1080)
            backdrop_img = ai_backdrop.copy().convert("RGBA")
            if backdrop_img.size != (canvas_w, canvas_h):
                backdrop_img = backdrop_img.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
            layout["background_image"] = backdrop_img
            # The AI image model renders all text (headline, CTA, discount tag)
            # directly into the image — flag the layout so the renderer skips
            # code-generated text/badge/button overlays entirely.
            layout["full_ai_poster"] = True

        is_full_ai_poster = getattr(ai_posters, "is_full_ai_poster", False) or (ai_backdrop is not None and bool(not clean_img_paths))
        render_clean_paths = [] if is_full_ai_poster else clean_img_paths
        poster = engine.render(
            layout,
            template,
            render_clean_paths,
            logo_path,
            design_knobs=design_knobs,
            variant_spec=variant_spec,
        )

        # Sanitize background_image in layout so canvas_layouts is JSON serializable
        if "background_image" in layout and isinstance(layout["background_image"], Image.Image):
            bg_filename = f"backdrop_{render_filename(ar)}.png"
            bg_path = os.path.join(iter_dir, bg_filename)
            layout["background_image"].save(bg_path, format="PNG")
            layout["background_image"] = f"/static/renders/{run_id}/{iter_dirname}/{bg_filename}"

        rendered_images[ar] = poster_to_base64(poster)

        filename = f"{render_filename(ar)}.png"
        poster.save(os.path.join(iter_dir, filename), format="PNG")
        rendered_image_urls[ar] = f"/static/renders/{run_id}/{iter_dirname}/{filename}"

    state["canvas_layouts"] = canvas_layouts
    state["rendered_images"] = rendered_images
    state["rendered_image_urls"] = rendered_image_urls
    return state
