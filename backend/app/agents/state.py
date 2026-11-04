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
    chat_history: Optional[list[dict[str, str]]]

    # Input spec #20: the ratios the user asked for. Absent/empty → all four.
    ratios: Optional[list[str]]

    # EP-16 (REQ-15.1/15.2/15.4): optional offer/price signals consumed by the
    # badge engine (app/agents/badge_engine.py). All additive; absent → today's
    # per-angle discount_tag template.
    campaign_goal: Optional[str]
    discount_percent: Optional[float]
    price_text: Optional[str]
    price_was: Optional[str]
    price_now: Optional[str]
    region: Optional[str]
    locale: Optional[str]

    # EP-15 (REQ-15.2/15.3/15.4/15.6): optional structured brief inputs.
    # Every field is additive; absent/empty reproduces today's inference,
    # templated CTA and per-ratio/brand-kit disclaimer exactly.
    audience: Optional[str]
    tone_of_voice: Optional[str]
    cta_text: Optional[str]
    design_archetype: Optional[str]
    disclaimer_text: Optional[str]
    require_logo: Optional[bool]

    # EP-17 (REQ-17.1 AC1): optional staged-scene factor, ``{"family": ...,
    # "framing": ...}``. Absent/None → today's grounded cut-out (AC1/AC5).
    scene: Optional[dict[str, Any]]

    # Phase-1 depth staging: user-chosen compositing archetype.
    # "auto" (default) → Art Director detects from product category.
    # "sandwich_editorial" → giant display text rendered BEHIND the product.
    # "pedestal_studio"   → 3D procedural podium platform under the product.
    # "dynamic_splash"    → giant text + strong spotlight cone.
    # "standard"          → no depth staging (original flat layout).
    staging_archetype: Optional[str]

    # EP-PromptArchitect: finalized commercial photography prompt & AI image toggle
    image_prompt: Optional[str]
    use_ai_image: Optional[bool]
    image_model: Optional[str]

    # Creative Director Sidebar Controls
    poster_type: Optional[str]
    design_style: Optional[str]
    color_theme: Optional[str]
    custom_hex: Optional[str]
    copy_layout: Optional[str]
    mood_tags: Optional[list[str]]
    aspect_ratio: Optional[str]

    # Plan-first chat router (spec plan-first-chat-router §3/§4). Additive;
    # the sync /api/generate-ad pipeline never reads or writes these — chat
    # turns carry them, absent keys behave as None/[] everywhere.
    plan: Optional[dict[str, Any]]          # live plan object or None
    assigned_agents: Optional[list[str]]    # routing table for this turn
    user_message: Optional[str]             # the raw chat turn text
    planner_intent: Optional[str]           # plan_propose|amend|execute|chit
    planner_messages: Optional[list[str]]   # planner chat bubbles this turn

    # Design-reasoning prompt loop (spec design-reasoning-prompt-loop §4).
    # Additive; absent → steps 2-4 no-op and the template floor stays.
    design_concepts: Optional[dict[str, Any]]   # selected/ranked/considered
    product_vision: Optional[dict[str, Any]]    # Phase D analyzer output
    render_critique: Optional[dict[str, Any]]   # Phase E critic output (additive)
