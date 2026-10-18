import datetime
import json
import os
import sys
import shutil
import uuid
from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from pydantic import BaseModel

from app.cv_tools.segmentation import remove_background_and_segment
from app.cv_tools.color_palette import extract_color_palette
from app.cv_tools.wcag_contrast import audit_text_readability
from app.agents.orchestrator import build_ad_engine_graph
from app.canva_engine.publish_pipeline import RENDER_DIR

router = APIRouter()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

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
    if file and file not in upload_list:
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

        # Algorithmic background removal & bounding box detection
        try:
            clean_img, bbox = remove_background_and_segment(raw_path)
            clean_img.save(clean_path, format="PNG")
        except Exception:
            from PIL import Image
            img = Image.open(raw_path).convert("RGBA")
            img.save(clean_path, format="PNG")
            bbox = {"w": img.width, "h": img.height, "gaze_direction": "center"}

        raw_paths.append(raw_path)
        raw_urls.append(f"/static/uploads/{raw_filename}")
        clean_paths.append(clean_path)
        clean_urls.append(f"/static/uploads/{clean_filename}")
        all_bboxes.append(bbox)

        if primary_palette is None:
            primary_palette = extract_color_palette(clean_path, num_colors=5)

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

    initial_state = {
        "run_id": run_id,
        "product_name": req.product_name,
        "offer_objective": req.offer_objective,
        "product_description": req.product_description,
        "raw_image_path": raw_paths[0] if raw_paths else None,
        "clean_image_path": clean_paths[0] if clean_paths else None,
        "raw_image_paths": raw_paths,
        "clean_image_paths": clean_paths,
        "palette_data": req.palette_data,
        "product_bbox": req.product_bbox,
        "market_intelligence": {},
        "variant_a_spec": {},
        "variant_b_spec": {},
        "variants": {},
        "active_variant": req.active_variant,
        "canva_designs": {},
        "rendered_images": {},
        "rendered_image_urls": {},
        "compliance_report": {},
        "overall_quality_score": 0.0,
        "iteration_count": 1,
        "is_approved": False,
        "self_correction_logs": []
    }
    
    final_state = graph.invoke(initial_state)

    run_id = final_state.get("run_id", run_id)
    rendered_image_urls = final_state.get("rendered_image_urls", {})
    _write_run_manifest(run_id, final_state)

    return {
        "run_id": run_id,
        "market_intelligence": final_state["market_intelligence"],
        "variant_a_spec": final_state["variant_a_spec"],
        "variant_b_spec": final_state["variant_b_spec"],
        "active_variant": final_state["active_variant"],
        "canva_designs": final_state["canva_designs"],
        "rendered_image_urls": rendered_image_urls,
        "rendered_images": final_state["rendered_images"],
        "compliance_report": final_state["compliance_report"],
        "overall_quality_score": final_state["overall_quality_score"],
        "iteration_count": final_state["iteration_count"],
        "is_approved": final_state["is_approved"],
        "self_correction_logs": final_state["self_correction_logs"]
    }


def _write_run_manifest(run_id: str, state: dict) -> None:
    """Persist a run manifest beside its renders so publish can validate approval.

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
            ratio: os.path.join(run_dir, os.path.basename(url))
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

@router.post("/compliance-check")
def check_compliance_standalone(req: ComplianceCheckRequest):
    return audit_text_readability(req.foreground_hex, req.background_hex, req.font_size_pt)
