import logging
import os
import uuid

logger = logging.getLogger(__name__)

from app.agents.state import AdEngineState
from app.agents.design_loop.lint import lint_prompt
from app.agents.design_loop.revise import run_critique_rounds
from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio
from app.canva_engine.renderer import poster_to_base64
from app.cv_tools.render_critique import critique_render
from app.db.learning_store import record_concept_outcome
from PIL import Image
from app.llm.image_gen import generate_commercial_ad_ratios, generate_image_from_prompt
from app.render.engine import PilRenderEngine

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
    # layouts (per-ratio/brand-kit disclaimer, logo pass exactly as before).
    disclaimer_override = str(state.get("disclaimer_text") or "").strip() or None
    require_logo = bool(state.get("require_logo"))

    # Typography single-author (spec amendment v1.1): Google Flow bakes ALL
    # text, so the canvas renders through the PIL scene engine only. The HTML
    # template engine (a code-drawn text author) is retired from the pipeline;
    # its modules stay parked under app/render for their standalone tests.
    engine = PilRenderEngine()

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

    # Product paths & geometry for canvas layout (no CV extraction required)
    clean_img_paths = state.get("clean_image_paths") or ([state.get("clean_image_path")] if state.get("clean_image_path") else [])
    raw_img_paths = state.get("raw_image_paths") or ([state.get("raw_image_path")] if state.get("raw_image_path") else [])
    prod_bbox = state.get("product_bbox") or {"x": 0, "y": 0, "w": 500, "h": 500, "gaze_direction": "center"}

    # Select user product photo for Google Flow reference image ingredient
    ref_image_path = None
    for candidate in (*clean_img_paths, *raw_img_paths):
        if candidate and os.path.isfile(candidate):
            ref_image_path = candidate
            break

    if ref_image_path:
        logger.info("Validated user product reference photo for Google Flow: %s", ref_image_path)
    else:
        logger.info("No product photo available on disk for Google Flow reference ingredient.")

    staging_archetype = state.get("staging_archetype") or state.get("design_archetype")
    if use_ai and prompt:
        # Prompt Linter (design-reasoning loop, step 5): defensively lint again
        # at the Flow boundary — direct `custom_prompt` runs bypass the Art
        # Director, and the lint is idempotent. This output is the only prompt
        # Google Flow sees.
        lints_result = lint_prompt(prompt, variant_spec)
        if lints_result.removed:
            logger.info("Prompt lint at Flow boundary removed: %s", ", ".join(lints_result.removed))
        for warning in lints_result.warnings:
            logger.warning("Prompt lint at Flow boundary: %s", warning)
        prompt = lints_result.text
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

    # The active aspect owns the critique loop (step 6): "1:1" when present,
    # else the first requested ratio.
    active_asp = "1:1" if "1:1" in aspect_ratios else aspect_ratios[0]
    active_poster = None

    for ar in aspect_ratios:
        # Scene-only pipeline: the layout is plan data (including the reserved
        # text zones); the PIL renderer never draws the text elements.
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

        is_full_ai_poster = getattr(ai_posters, "is_full_ai_poster", False)
        render_clean_paths = [] if is_full_ai_poster else []
        poster = engine.render(
            layout,
            None,
            render_clean_paths,
            logo_path,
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

        if ar == active_asp:
            active_poster = poster

    # --- Vision Critic (design-reasoning loop, step 6) --------------------- #
    # CV critique of the ACTIVE aspect's render — facts always, recorded in
    # state["render_critique"]. The revise+re-render loop (step 7) is live-only
    # (offline no-op), ≤2 rounds, improvement-gated: the latest GOOD render
    # ships (D-10). Other ratios keep their derived renders — no extra Flow
    # calls for them; the final (improved) prompt updates the variant spec.
    active_concept = (
        ((state.get("design_concepts") or {}).get("selected") or {}).get(active_var) or {}
    )
    initial_critique = critique_render(
        active_poster,
        aspect_ratio=active_asp,
        negative_space_zone=active_concept.get("negative_space_zone"),
        concept_title=str(active_concept.get("title") or ""),
    )
    state["render_critique"] = initial_critique

    if initial_critique["flags"] and initial_critique["score"] < 70 and is_live():
        def _render_active_with(round_prompt: str):
            layout = canvas_layouts.get(active_asp) or {}
            backdrop = generate_image_from_prompt(
                round_prompt,
                aspect_ratio=active_asp,
                model=image_model,
                reference_image_path=ref_image_path,
                staging_archetype=staging_archetype,
            )
            render_layout = dict(layout)
            if backdrop is not None:
                canvas_w = layout.get("width", 1080)
                canvas_h = layout.get("height", 1080)
                backdrop_img = backdrop.copy().convert("RGBA")
                if backdrop_img.size != (canvas_w, canvas_h):
                    backdrop_img = backdrop_img.resize(
                        (canvas_w, canvas_h), Image.Resampling.LANCZOS
                    )
                render_layout["background_image"] = backdrop_img
                render_layout["full_ai_poster"] = True
            round_poster = engine.render(
                render_layout, None, [], logo_path, variant_spec=variant_spec
            )
            critique_next = critique_render(
                round_poster,
                aspect_ratio=active_asp,
                negative_space_zone=active_concept.get("negative_space_zone"),
                concept_title=str(active_concept.get("title") or ""),
            )
            return critique_next, {
                "poster": round_poster,
                "backdrop": backdrop,
            }

        def _adopt(artifacts: dict) -> None:
            # Adoption persists the round: the poster overwrites the active
            # aspect's file (same iteration-scoped path), the backdrop
            # overwrites its file, and the state dicts point at them.
            artifacts["poster"].save(
                os.path.join(iter_dir, f"{render_filename(active_asp)}.png"), format="PNG"
            )
            if artifacts.get("backdrop") is not None:
                bg_path = os.path.join(iter_dir, f"backdrop_{render_filename(active_asp)}.png")
                artifacts["backdrop"].convert("RGB").save(bg_path, format="PNG")
            rendered_images[active_asp] = poster_to_base64(artifacts["poster"])
            rendered_image_urls[active_asp] = (
                f"/static/renders/{run_id}/{iter_dirname}/{render_filename(active_asp)}.png"
            )

        final_prompt, final_critique, rounds_used = run_critique_rounds(
            prompt,
            initial_critique,
            render_again=_render_active_with,
            adopt=_adopt,
        )
        state["render_critique"] = final_critique
        if rounds_used and final_prompt != prompt:
            # The surviving ratios derive from the final improved prompt —
            # no new Flow calls for them (locked decision).
            variant_spec["image_prompt"] = final_prompt
            state["image_prompt"] = final_prompt

    # Learning store (design-reasoning loop, step 8): append the selected
    # concept's attribute combo + final critic score. Best-effort — a missing
    # table or locked DB never fails a run (D-10, like the manifest).
    if active_concept and isinstance(state.get("render_critique"), dict):
        try:
            record_concept_outcome(
                category_slug=str((state.get("design_concepts") or {}).get("category") or "default"),
                attributes=active_concept.get("attributes") or {},
                score=float(state["render_critique"].get("score", 0) or 0),
                run_id=run_id,
            )
        except Exception:
            logger.warning("Learning store record skipped (best-effort).", exc_info=True)

    state["canvas_layouts"] = canvas_layouts
    state["rendered_images"] = rendered_images
    state["rendered_image_urls"] = rendered_image_urls
    return state
