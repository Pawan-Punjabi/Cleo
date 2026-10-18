from typing import TypedDict, Any, Optional

class AdEngineState(TypedDict):
    run_id: str
    product_name: str
    offer_objective: str
    product_description: str
    raw_image_path: Optional[str]
    clean_image_path: Optional[str]
    raw_image_paths: list[str]
    clean_image_paths: list[str]
    palette_data: dict[str, Any]
    product_bbox: dict[str, Any]
    
    # Agent 1 Output
    market_intelligence: dict[str, Any]
    
    # Agent 2 Output
    variant_a_spec: dict[str, Any]
    variant_b_spec: dict[str, Any]
    active_variant: str
    # REQ-3.2 AC3: six-angle psychology matrix, keyed by research angle.
    variants: dict[str, Any]
    
    # Agent 3 Output
    canva_designs: dict[str, Any]  # Maps aspect ratio ("1:1", "9:16", etc) to layout dict
    rendered_images: dict[str, Any] # Base64 string Renders
    rendered_image_urls: dict[str, str]  # ratio -> /static/renders/{run_id}/{ratio}.png
    
    # Agent 4 Output
    compliance_report: dict[str, Any]
    overall_quality_score: float
    iteration_count: int
    is_approved: bool
    self_correction_logs: list[str]
