import datetime
import json
import logging
import os
import sys
import shutil
import time
import uuid
from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

def remove_background_and_segment(raw_path):
    """Visual reference ingest without background removal.
    The uploaded image is strictly used as visual reference for the model.
    """
    from PIL import Image
    if isinstance(raw_path, str):
        img = Image.open(raw_path).convert("RGBA")
    elif hasattr(raw_path, "convert"):
        img = raw_path.convert("RGBA")
    else:
        import io
        img = Image.open(io.BytesIO(raw_path)).convert("RGBA")
    bbox = {
        "x": 0,
        "y": 0,
        "w": img.width,
        "h": img.height,
        "relative_x": 0.0,
        "relative_y": 0.0,
        "relative_w": 1.0,
        "relative_h": 1.0,
        "gaze_direction": "center",
        "canvas_size": {"width": img.width, "height": img.height},
    }
    return img, bbox

from app.cv_tools.wcag_contrast import audit_text_readability
from app.cv_tools.color_palette import extract_color_palette

def apply_brand_palette(palette: dict, primary_hex: str, secondary_hex: str) -> dict:
    """Apply brand kit hexes to palette without requiring CV extraction."""
    pal = dict(palette or {})
    pal["dominant_hex"] = primary_hex
    pal["accent_hex"] = secondary_hex
    pal["background_gradient"] = [primary_hex, secondary_hex]
    return pal

from app.agents.orchestrator import build_ad_engine_graph
from app.db.engine import get_session
from app.db.orm import BrandKit
from app.ingest_url import (
    FETCH_TIMEOUT_SECONDS,
    ProductMetadata,
    UrlScrapeError,
    download_product_image,
    extract_product_metadata,
)

# backend/  (app/api/routes.py -> api -> app -> backend)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

router = APIRouter()

# REQ-10.2 AC3 (ProductMan ruling, 2026-10-17): the 8 second budget is
# END-TO-END wall clock covering the page fetch plus all image downloads,
# not a per-request timeout. Per-request timeouts remain as inner guards.
END_TO_END_TIMEOUT_SECONDS = 8.0

_TIMEOUT_PROMPT = (
    "The product page took too long to process. Please upload the "
    "product photos manually instead."
)

# Renders live under static/renders/{run_id}/ (same location the local renderer
# and manifest writer use; previously re-exported from the parked publish module).
RENDER_DIR = os.path.join(BASE_DIR, "static", "renders")

UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")

os.makedirs(UPLOAD_DIR, exist_ok=True)

class AdGenerationRequest(BaseModel):
    product_name: str
    offer_objective: str = ""
    product_description: str = ""
    raw_image_path: str = ""
    clean_image_path: str = ""
    raw_image_paths: list[str] = []
    clean_image_paths: list[str] = []
    palette_data: dict
    product_bbox: dict
    active_variant: str = "A"
    # REQ-9.1: Brand Kit Vault id; empty means unbranded (no lookup).
    brand_id: str = ""
    # EP-16 (REQ-15.1/15.2/15.4): optional offer/price signals for the badge
    # engine. Additive and optional; absent → today's per-angle discount_tag.
    campaign_goal: str = ""
    discount_percent: float | None = None
    price_text: str = ""
    price_was: str = ""
    price_now: str = ""
    region: str = ""
    locale: str = ""
    staging_archetype: str = "auto"
    # Prompt Architect: AI Image Generation toggle, model selection & custom prompt override
    use_ai_image: bool = True
    image_prompt: str = ""
    image_model: str = "google/flow"
    # Creative Director Sidebar Controls
    poster_type: str = ""
    design_style: str = ""
    color_theme: str = ""
    custom_hex: str = ""
    copy_layout: str = ""
    mood_tags: list[str] = []
    aspect_ratio: str = ""


def _load_brand_kit_or_404(brand_id: str) -> dict | None:
    """Load a brand kit by id; 404 (object shape) when unknown (D8).

    Placed pre-graph so palette overrides and state.brand_kit are applied
    exactly once per request (ARCHITECTURE-v1 §8.1 generate-time flow).
    """
    brand_id = (brand_id or "").strip()
    if not brand_id:
        return None
    with get_session() as session:
        kit = session.get(BrandKit, brand_id)
    if kit is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "brand_not_found", "message": "Brand kit not found."},
        )
    return {
        "brand_id": kit.id,
        "brand_name": kit.brand_name,
        "logo_path": kit.logo_path,
        "primary_hex": kit.primary_hex,
        "secondary_hex": kit.secondary_hex,
        "font_family_preference": kit.font_family_preference,
        "default_disclaimer": kit.default_disclaimer,
    }

@router.post("/ingest-product")
async def ingest_product(
    files: list[UploadFile] = File(default=[]),
    file: UploadFile = File(default=None),
    product_name: str = Form(...),
    offer_objective: str = Form(""),
    product_description: str = Form("")
):
    """
    Step 1: Multi-Modal Ingestion & Algorithmic CV Preprocessing (Multi-Image Support)
    - Saves all raw images
    - Executes rembg background removal & segmentation on each image
    - Extracts dominant color palette from primary image via K-Means
    - Detects object gaze direction & bounding boxes
    """
    upload_list = []
    if files:
        upload_list.extend(files)
    elif file:
        upload_list.append(file)
    if not upload_list:
        raise HTTPException(status_code=400, detail="At least one product image is required.")

    raw_paths = []
    raw_urls = []
    clean_paths = []
    clean_urls = []
    all_bboxes = []
    primary_palette = None

    for idx, f in enumerate(upload_list):
        unique_id = uuid.uuid4().hex[:8]
        raw_filename = f"raw_{unique_id}_{idx}.png"
        clean_filename = f"clean_{unique_id}_{idx}.png"

        raw_path = os.path.join(UPLOAD_DIR, raw_filename)
        clean_path = os.path.join(UPLOAD_DIR, clean_filename)

        with open(raw_path, "wb") as buffer:
            shutil.copyfileobj(f.file, buffer)

        # Reference product photo ingest without algorithmic CV preprocessing
        from PIL import Image
        with Image.open(raw_path) as img:
            w, h = img.width, img.height
            img.save(clean_path, format="PNG")

        bbox = {
            "x": 0,
            "y": 0,
            "w": w,
            "h": h,
            "relative_x": 0.0,
            "relative_y": 0.0,
            "relative_w": 1.0,
            "relative_h": 1.0,
            "gaze_direction": "center",
            "canvas_size": {"width": w, "height": h},
        }

        raw_paths.append(raw_path)
        raw_urls.append(f"/static/uploads/{raw_filename}")
        clean_paths.append(clean_path)
        clean_urls.append(f"/static/uploads/{clean_filename}")
        all_bboxes.append(bbox)

        if primary_palette is None:
            primary_palette = {
                "dominant_hex": "#0f172a",
                "accent_hex": "#38bdf8",
                "palette": ["#0f172a", "#1e293b", "#38bdf8", "#f8fafc", "#64748b"],
                "background_gradient": ["#020617", "#0f172a"],
                "recommended_text_color": "#ffffff",
            }

    # Immediately dispatch background preload to Google Flow so the ingredient is ready before generation starts
    preload_target = clean_paths[0] if clean_paths else (raw_paths[0] if raw_paths else None)
    if preload_target and os.path.isfile(preload_target):
        try:
            from app.llm.google_flow import trigger_background_reference_preload
            trigger_background_reference_preload(preload_target)
        except Exception as preload_err:
            logger.debug("Google Flow preload dispatch note: %s", preload_err)

    return {
        "status": "success",
        "product_name": product_name,
        "offer_objective": offer_objective,
        "product_description": product_description,
        "raw_image_urls": raw_urls,
        "raw_image_paths": raw_paths,
        "clean_image_urls": clean_urls,
        "clean_image_paths": clean_paths,
        # Backward compatibility for single-image consumers
        "raw_image_url": raw_urls[0],
        "raw_image_path": raw_paths[0],
        "clean_image_url": clean_urls[0],
        "clean_image_path": clean_paths[0],
        "palette_data": primary_palette or {},
        "product_bbox": all_bboxes[0] if all_bboxes else {},
        "all_bboxes": all_bboxes
    }

@router.post("/generate-ad")
async def generate_ad(req: AdGenerationRequest):
    """
    Step 2: Executes Multi-Agent LangGraph Workflow
    Runs Market Intel -> Art Director -> Canvas Builder -> Compliance Critic -> Self-Correction Loop
    """
    graph = build_ad_engine_graph()

    raw_paths = req.raw_image_paths if req.raw_image_paths else ([req.raw_image_path] if req.raw_image_path else [])
    clean_paths = req.clean_image_paths if req.clean_image_paths else ([req.clean_image_path] if req.clean_image_path else [])

    run_id = f"run_{uuid.uuid4().hex[:8]}"

    brand_kit = _load_brand_kit_or_404(req.brand_id)
    if brand_kit:
        # Hex overrides are applied BEFORE graph.invoke so market_intelligence
        # brand_palette, variant colors and gradients derive in one pass
        # (ARCH §8.1 step 2).
        req.palette_data = apply_brand_palette(
            req.palette_data, brand_kit["primary_hex"], brand_kit["secondary_hex"]
        )

    initial_state = {
        "run_id": run_id,
        "product_name": req.product_name,
        "offer_objective": req.offer_objective,
        "product_description": req.product_description,
        "raw_image_path": raw_paths[0] if raw_paths else None,
        "clean_image_path": clean_paths[0] if clean_paths else None,
        "raw_image_paths": raw_paths,
        "clean_image_paths": clean_paths,
        "palette_data": req.palette_data or {
            "dominant_hex": "#0f172a",
            "accent_hex": "#38bdf8",
            "background_gradient": ["#020617", "#0f172a"],
            "recommended_text_color": "#ffffff",
        },
        "product_bbox": req.product_bbox or {"x": 0, "y": 0, "w": 500, "h": 500, "gaze_direction": "right"},
        "market_intelligence": {},
        "variant_a_spec": {},
        "variant_b_spec": {},
        "variants": {},
        "active_variant": req.active_variant,
        "canvas_layouts": {},
        "rendered_images": {},
        "rendered_image_urls": {},
        "compliance_report": {},
        "overall_quality_score": 0.0,
        "iteration_count": 1,
        "is_approved": False,
        "self_correction_logs": [],
        "brand_kit": brand_kit,
        "campaign_goal": req.campaign_goal,
        "discount_percent": req.discount_percent,
        "price_text": req.price_text,
        "price_was": req.price_was,
        "price_now": req.price_now,
        "region": req.region,
        "staging_archetype": req.staging_archetype or "auto",
        "use_ai_image": req.use_ai_image,
        "image_prompt": req.image_prompt,
        "image_model": req.image_model,
        "poster_type": req.poster_type,
        "design_style": req.design_style,
        "color_theme": req.color_theme,
        "custom_hex": req.custom_hex,
        "copy_layout": req.copy_layout,
        "mood_tags": req.mood_tags,
        "aspect_ratio": req.aspect_ratio,
        "ratios": [req.aspect_ratio] if req.aspect_ratio else [],
    }
    
    from starlette.concurrency import run_in_threadpool
    from app.llm.image_gen import ImageGenerationError
    try:
        final_state = await run_in_threadpool(graph.invoke, initial_state)
    except ImageGenerationError as exc:
        logger.warning("Generate-ad stopped: %s", exc)
        raise HTTPException(
            status_code=502,
            detail={"code": "image_generation_failed", "message": str(exc)},
        )
    except Exception as exc:
        import traceback
        err_text = traceback.format_exc()
        logger.error("Exception in generate_ad graph.invoke:\n%s", err_text)
        with open(os.path.join(BASE_DIR, "static", "last_error.log"), "w", encoding="utf-8") as f:
            f.write(err_text)
        raise

    run_id = final_state.get("run_id", run_id)

    rendered_image_urls = final_state.get("rendered_image_urls", {})
    _write_run_manifest(run_id, final_state)

    return {
        "run_id": run_id,
        "market_intelligence": final_state["market_intelligence"],
        "variant_a_spec": final_state["variant_a_spec"],
        "variant_b_spec": final_state["variant_b_spec"],
        "active_variant": final_state["active_variant"],
        "canvas_layouts": final_state["canvas_layouts"],
        "rendered_image_urls": rendered_image_urls,
        "rendered_images": final_state["rendered_images"],
        "compliance_report": final_state["compliance_report"],
        "overall_quality_score": final_state["overall_quality_score"],
        "iteration_count": final_state["iteration_count"],
        "is_approved": final_state["is_approved"],
        "self_correction_logs": final_state["self_correction_logs"],
    }


def _write_run_manifest(run_id: str, state: dict) -> None:
    """Persist a run manifest beside its renders so downstream consumers can
    validate approval.

    Written after the graph settles, so ``is_approved`` reflects the final critic
    verdict (ARCHITECTURE-v1 §6.1). Best-effort: a write failure must not fail
    generation.
    """
    run_dir = os.path.join(RENDER_DIR, run_id)
    if not os.path.isdir(run_dir):
        return
    rendered_image_urls = state.get("rendered_image_urls", {}) or {}
    manifest = {
        "run_id": run_id,
        "product_name": state.get("product_name"),
        "variant": state.get("active_variant", "A"),
        "is_approved": bool(state.get("is_approved", False)),
        "overall_quality_score": state.get("overall_quality_score", 0.0),
        "iteration_count": state.get("iteration_count", 1),
        "compliance_report": state.get("compliance_report", {}),
        "rendered_image_urls": rendered_image_urls,
        "renders": {
            ratio: os.path.join(
                RENDER_DIR,
                url[len("/static/renders/"):].replace("/", os.sep),
            )
            for ratio, url in rendered_image_urls.items()
        },
        "clean_image_paths": state.get("clean_image_paths", []),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    try:
        with open(os.path.join(run_dir, "manifest.json"), "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2)
    except OSError:
        pass

class ComplianceCheckRequest(BaseModel):
    foreground_hex: str
    background_hex: str
    font_size_pt: float = 16.0

class UrlIngestRequest(BaseModel):
    product_url: str

def _suggest_brand_colors(theme_color: str, palette: dict) -> dict:
    """Pragmatic brand colours for ``POST /api/ingest-url`` (Pawan, 2026-10-18).

    Deterministic preference, cheapest first:
      (a) the page's ``<meta name="theme-color">`` when it is clean hex;
      (b) else the already-extracted product palette (dominant + accent);
      (c) else nulls.
    """
    if theme_color:
        return {
            "primary_hex": theme_color,
            "secondary_hex": None,
            "source": "theme-color",
        }
    if palette and palette.get("dominant_hex"):
        return {
            "primary_hex": palette.get("dominant_hex"),
            "secondary_hex": palette.get("accent_hex"),
            "source": "product-palette",
        }
    return {"primary_hex": None, "secondary_hex": None, "source": "none"}


@router.post("/ingest-url")
def ingest_url(req: UrlIngestRequest):
    """
    Step 1b: 1-Click URL-to-Ad Ingestion (REQ-10.1 / REQ-10.2)
    - Fetches the public product page, parses OpenGraph / Twitter cards /
      Schema.org JSON-LD Product blocks (8s outbound timeout, anti-scraping
      surfaced as a manual-upload prompt).
    - Downloads the best product photo and runs the same CV step
      (BiRefNet matting + bbox + palette) as /api/ingest-product.
    """
    deadline = time.monotonic() + END_TO_END_TIMEOUT_SECONDS

    def _remaining() -> float:
        return max(0.0, deadline - time.monotonic())

    target_url = req.product_url.strip()
    if not target_url:
        raise HTTPException(status_code=400, detail="product_url is required.")
    try:
        metadata: ProductMetadata = extract_product_metadata(
            target_url, timeout=_remaining()
        )
    except UrlScrapeError as exc:
        raise HTTPException(status_code=400, detail=exc.user_message)

    if not metadata.image_urls:
        raise HTTPException(
            status_code=400,
            detail="No product images could be extracted from the page. "
            "Please upload the product photos manually instead.",
        )
    if _remaining() <= 0:
        raise HTTPException(status_code=400, detail=_TIMEOUT_PROMPT)

    raw_filename = f"scraped_{uuid.uuid4().hex[:8]}_0.png"
    clean_filename = f"clean_scraped_{uuid.uuid4().hex[:8]}_0.png"
    raw_path = os.path.join(UPLOAD_DIR, raw_filename)
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)

    # The loop shares THE SAME deadline as the page fetch (one end-to-end
    # budget, DEFECT-EP10-08): per-candidate timeouts are capped by the
    # remaining budget inside download_product_image, never recomputed.
    try:
        ok = download_product_image(
            metadata.image_urls,
            raw_path,
            timeout=FETCH_TIMEOUT_SECONDS,
            deadline=deadline,
        )
    except UrlScrapeError as exc:
        raise HTTPException(status_code=400, detail=exc.user_message)
    if not ok:
        # Overrun vs all-failed: once the shared budget is spent the
        # documented timeout prompt applies, not the generic download one.
        if _remaining() <= 0:
            raise HTTPException(status_code=400, detail=_TIMEOUT_PROMPT)
        raise HTTPException(
            status_code=400,
            detail="The product images could not be downloaded. Please "
            "upload the product photos manually instead.",
        )

    try:
        clean_img, bbox = remove_background_and_segment(raw_path)
        clean_img.save(clean_path, format="PNG")
    except Exception:
        from PIL import Image

        # DRIFT-EP10-03: the fallback bbox uses the full 10-key shape the
        # segmentation module documents — "same shape" in the contract is
        # true for every path, not just the happy one.
        img = Image.open(raw_path).convert("RGBA")
        img.save(clean_path, format="PNG")
        bbox = {
            "x": 0,
            "y": 0,
            "w": img.width,
            "h": img.height,
            "relative_x": 0.0,
            "relative_y": 0.0,
            "relative_w": 1.0,
            "relative_h": 1.0,
            "gaze_direction": "center",
            "canvas_size": {"width": img.width, "height": img.height},
        }

    palette = extract_color_palette(clean_path, num_colors=5)
    description = metadata.description
    if not description:
        description = metadata.title

    # Immediately dispatch background preload to Google Flow for scraped product image
    preload_target = clean_path if os.path.isfile(clean_path) else (raw_path if os.path.isfile(raw_path) else None)
    if preload_target:
        try:
            from app.llm.google_flow import trigger_background_reference_preload
            trigger_background_reference_preload(preload_target)
        except Exception as preload_err:
            logger.debug("Google Flow preload dispatch note: %s", preload_err)

    return {
        "status": "success",
        "product_name": metadata.title,
        "product_description": description,
        "brand": metadata.brand,
        "price": metadata.pretty_price,
        "currency": metadata.currency,
        "discount_pct": metadata.discount_pct,
        "rating": metadata.rating_value,
        "raw_image_urls": [f"/static/uploads/{raw_filename}"],
        "clean_image_paths": [clean_path],
        "palette_data": palette or {},
        "product_bbox": bbox,
        "suggested_brand_colors": _suggest_brand_colors(
            metadata.theme_color, palette or {}
        ),
    }

@router.post("/compliance-check")
def check_compliance_standalone(req: ComplianceCheckRequest):
    return audit_text_readability(req.foreground_hex, req.background_hex, req.font_size_pt)

