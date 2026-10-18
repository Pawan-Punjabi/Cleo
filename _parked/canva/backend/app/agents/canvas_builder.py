import os
import uuid

from app.agents.state import AdEngineState
from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio
from app.canva_engine.renderer import render_poster_image, poster_to_base64

# backend/  (app/agents/canvas_builder.py -> agents -> app -> backend)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDER_DIR = os.path.join(BASE_DIR, "static", "renders")


def render_filename(aspect_ratio: str) -> str:
    """Ratio -> file stem. ``1:1`` -> ``1-1``; ``A4`` stays ``A4``."""
    return aspect_ratio.replace(":", "-")


def run_canvas_builder_agent(state: AdEngineState) -> AdEngineState:
    """
    Agent 3: Canva Programmatic Canvas Agent
    - Translates Art Director specs into responsive layout elements across
      ratios (1:1, 9:16, 16:9, A4)
    - Renders each poster via the local Pillow renderer
    - Persists each PNG to static/renders/{run_id}/ and exposes its URL

    The published Canva design is created later, from these rendered bytes, by
    routes_canva. This agent never talks to Canva (ARCHITECTURE-v1 §7).
    """
    active_var = state.get("active_variant", "A")
    variant_spec = state["variant_a_spec"] if active_var == "A" else state["variant_b_spec"]
    prod_bbox = state.get("product_bbox", {})
    clean_img_path = state.get("clean_image_path")
    clean_img_paths = state.get("clean_image_paths") or ([clean_img_path] if clean_img_path else [])

    run_id = state.get("run_id") or f"run_{uuid.uuid4().hex[:8]}"
    state["run_id"] = run_id
    run_dir = os.path.join(RENDER_DIR, run_id)
    os.makedirs(run_dir, exist_ok=True)

    aspect_ratios = ["1:1", "9:16", "16:9", "A4"]
    canva_designs = {}
    rendered_images = {}
    rendered_image_urls = {}

    for ar in aspect_ratios:
        layout = adapt_layout_for_aspect_ratio(variant_spec, ar, prod_bbox)
        canva_designs[ar] = layout

        pil_poster = render_poster_image(
            layout,
            product_img_input=clean_img_path,
            product_images=clean_img_paths,
        )
        rendered_images[ar] = poster_to_base64(pil_poster)

        filename = f"{render_filename(ar)}.png"
        pil_poster.save(os.path.join(run_dir, filename), format="PNG")
        rendered_image_urls[ar] = f"/static/renders/{run_id}/{filename}"

    state["canva_designs"] = canva_designs
    state["rendered_images"] = rendered_images
    state["rendered_image_urls"] = rendered_image_urls
    return state
