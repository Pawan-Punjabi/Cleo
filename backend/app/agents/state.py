from typing import TypedDict, Any, Optional

# REQ-5.3 / D-9: the neutral actuator baseline as a single shared constant.
# Previously duplicated in art_director.py and compliance_critic.py; one
# source here so a key added to one can never silently miss the other.
NEUTRAL_OVERRIDES = {
    "headline_font_scale": 1.0,
    "headline_y_offset_px": 0,
    "clamp_right_rail": False,
    "enforce_text_color_hex": None,
}

class AdEngineState(TypedDict):
    run_id: str
    product_name: str
    offer_objective: str
    product_description: str
    raw_image_path: Optional[str]
    clean_image_path: Optional[str]
    raw_image_paths: list[str]
    clean_image_paths: list[str]
    # REQ-9.1: Brand Kit Vault kit applied at generate time (None = unbranded).
    brand_kit: Optional[dict[str, Any]]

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
    canvas_layouts: dict[str, Any]  # Maps aspect ratio ("1:1", "9:16", etc) to layout dict
    rendered_images: dict[str, Any] # Base64 string Renders
    rendered_image_urls: dict[str, str]  # ratio -> /static/renders/{run_id}/{ratio}.png
    
    # Agent 4 Output
    compliance_report: dict[str, Any]
    overall_quality_score: float
    iteration_count: int
    is_approved: bool
    self_correction_logs: list[str]

    # D-6 ack: the concrete applied[] deltas of the most recent critic actuator
    # pass, stored at the top level so per-node update diffs (and the SSE
    # emitter reading the RETURNED state) see the mutation as a real
    # transition instead of relying on shared references. Empty when the
    # critic approved or the loop is exhausted.
    self_correction_applied: Optional[list[str]]

    # D-2: declared live/fallback mode for this run (streaming runtime).
    llm_mode: Optional[str]

    # EP-14: chat session correlator for POST /api/agent/chat.
    session_id: Optional[str]
