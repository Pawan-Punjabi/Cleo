import logging

from app.agents.state import AdEngineState, NEUTRAL_OVERRIDES
from app.llm.gemini import complete_json, is_live

logger = logging.getLogger(__name__)

# D-9: NEUTRAL_OVERRIDES is single-sourced in app.agents.state.

# REQ-3.2 AC1: the six research-backed advertising psychology angles.
ANGLE_KEYS = [
    "social_proof",
    "problem_agitation",
    "feature_breakdown",
    "direct_urgency",
    "lifestyle_identity",
    "value_comparison",
]


def _clamp_text(value: str, limit: int) -> str:
    """REQ-3.1 AC3: bounded copy lengths are also applied to the 6-angle matrix."""
    value = str(value or "").strip()
    return value[:limit].rstrip()


def _offline_six_angles(prod_name: str, intel: dict, offer_obj: str) -> dict:
    """REQ-3.2 AC2: deterministic rule-based templates, zero LLM required."""
    usp = (intel.get("core_usp") or "precision engineered quality").rstrip(".")
    audience = intel.get("target_audience") or "shoppers looking for the best"
    props = intel.get("key_value_props") or []
    prop1 = props[0].rstrip(".") if props else f"{usp}"
    offer = (offer_obj or "Limited-time launch offer").strip()
    return {
        "social_proof": {
            "variant_id": "Social Proof (5-Star Endorsement)",
            "headline": f"Rated 4.9/5 by {audience.split(' ')[0].title()} Fans",
            "subtext": prop1,
            "discount_tag": "Top Rated 2026",
            "cta_text": "Read Reviews",
            "visual_hierarchy": "F-Pattern with social endorsement badge",
        },
        "problem_agitation": {
            "variant_id": "Problem / Agitation (PAS Framework)",
            "headline": "Tired of Products That Underdeliver?",
            "subtext": f"{usp[0].upper() + usp[1:]}. Switch once and stop settling.",
            "discount_tag": "Never Settle",
            "cta_text": "Solve It Today",
            "visual_hierarchy": "Z-Pattern with high-contrast warning hook",
        },
        "feature_breakdown": {
            "variant_id": "Feature Breakdown (Craftsmanship)",
            "headline": prop1[:50],
            "subtext": prop1 if len(prop1) <= 90 else f"{prop1[:87]}...",
            "discount_tag": "Flagship Edition",
            "cta_text": "Explore Specs",
            "visual_hierarchy": "F-Pattern technical specification layout",
        },
        "direct_urgency": {
            "variant_id": "Direct Urgency (Flash Clearance)",
            "headline": f"LIMITED TIME: {prod_name.upper()}",
            "subtext": f"{offer}. Limited stock — order before it sells out.",
            "discount_tag": "Save Today",
            "cta_text": "Claim Discount",
            "visual_hierarchy": "Z-Pattern high-visibility urgency banner",
        },
        "lifestyle_identity": {
            "variant_id": "Lifestyle & Identity (Status Elevation)",
            "headline": "Designed for Those Who Refuse to Blend In",
            "subtext": f"Elevate your everyday {prod_name.lower()} ritual.",
            "discount_tag": "Modern Living",
            "cta_text": "Upgrade Now",
            "visual_hierarchy": "Minimalist centered editorial hierarchy",
        },
        "value_comparison": {
            "variant_id": "Value Comparison (Anchor Economics)",
            "headline": "Premium Without the Price Tag",
            "subtext": "Direct-to-consumer pricing. Same flagship components, half the cost.",
            "discount_tag": "Direct Value",
            "cta_text": "Compare & Save",
            "visual_hierarchy": "Side-by-side anchor comparison flow",
        },
    }


def _llm_six_angles_if_configured(prod_name: str, intel: dict, offer_obj: str) -> dict | None:
    """Req-3.2 AC2 (online branch): one-shot Gemini synthesis; never raises.

    D-1: the model id comes from app/llm/gemini.py (GEMINI_MODEL env,
    default gemini-3.8-flash) — the old hardcoded gemini-1.5-flash was
    shut down 2025-09-29. D-10: failures surface via logging; none of this
    is allowed to fail a run.
    """
    if not is_live():
        return None
    prompt = f"""
        Act as a performance ad director. Product: {prod_name}
        Target audience: {intel.get('target_audience')}
        Core USP: {intel.get('core_usp')}
        Offer/Objective: {offer_obj or 'Special launch offer'}
        Generate STRICT JSON with these 6 keys only:
        social_proof, problem_agitation, feature_breakdown, direct_urgency,
        lifestyle_identity, value_comparison.
        Each value is an object: headline (<=50 chars), subtext (<=90 chars),
        discount_tag (<=25 chars), cta_text (<=20 chars), visual_hierarchy (str).
        """
    parsed = complete_json("art_director", prompt)
    if not isinstance(parsed, dict):
        return None
    return {
        key: parsed[key]
        for key in ANGLE_KEYS
        if isinstance(parsed.get(key), dict)
    }


def run_art_director_agent(state: AdEngineState) -> AdEngineState:
    """
    Agent 2: Visual Art Director Agent
    - Synthesizes the 6-Angle Campaign Psychology Matrix (REQ-3.2) into
      ``state["variants"]`` while keeping ``variant_a_spec`` (Feature-focused)
      and ``variant_b_spec`` (Urgency/Offer-focused) populated for backward
      compatibility (contract D4).
    - Enforces visual hierarchy rules (Z-pattern / F-pattern reading flow)
    - Dynamically pairs typography & color contrast based on market intelligence
    """
    intel = state["market_intelligence"]
    prod_name = state["product_name"]
    offer_obj = state.get("offer_objective", "")
    palette = state.get("palette_data", {})
    gaze_dir = state.get("product_bbox", {}).get("gaze_direction", "center")

    angles = _llm_six_angles_if_configured(prod_name, intel, offer_obj)
    if not angles or len(angles) < 6:
        offline = _offline_six_angles(prod_name, intel, offer_obj)
        offline.update(angles or {})
        angles = offline

    # Clamp every bounded copy field per REQ-3.1 AC3.
    for key, spec in angles.items():
        spec["headline"] = _clamp_text(spec.get("headline", ""), 50)
        spec["subtext"] = _clamp_text(spec.get("subtext", ""), 90)
        spec["discount_tag"] = _clamp_text(spec.get("discount_tag", ""), 25)
        spec["cta_text"] = _clamp_text(spec.get("cta_text", ""), 20)
        spec["variant_id"] = spec.get(
            "variant_id", spec["headline"] or key.replace("_", " ").title()
        )
        spec["visual_hierarchy"] = str(spec.get("visual_hierarchy", ""))

    features = angles["feature_breakdown"]
    urgency = angles["direct_urgency"]

    variant_a_spec = {
        "variant_id": "Variant A (Feature-Focused)",
        "headline": features["headline"],
        "subtext": features["subtext"],
        "discount_tag": features["discount_tag"],
        "cta_text": features["cta_text"],
        "bg_gradient": list(
            palette.get("background_gradient", ["#0f172a", "#1e293b"])
        ),
        "text_color": palette.get("recommended_text_color", "#ffffff"),
        "accent_color": palette.get("accent_hex", "#38bdf8"),
        "visual_hierarchy": f"F-Pattern Layout with gaze flow pointing {gaze_dir}",
        "layout_overrides": dict(NEUTRAL_OVERRIDES),
    }

    variant_b_spec = {
        "variant_id": "Variant B (Urgency-Focused)",
        "headline": urgency["headline"],
        "subtext": urgency["subtext"],
        "discount_tag": urgency["discount_tag"],
        "cta_text": urgency["cta_text"],
        "bg_gradient": [palette.get("dominant_hex", "#1e1b4b"), "#311b92"],
        "text_color": "#ffffff",
        "accent_color": "#fbbf24",  # Vibrant gold/amber for urgency
        "visual_hierarchy": f"Z-Pattern Focal Jump with gaze flow pointing {gaze_dir}",
        "layout_overrides": dict(NEUTRAL_OVERRIDES),
    }

    state["variant_a_spec"] = variant_a_spec
    state["variant_b_spec"] = variant_b_spec
    # REQ-9.1 (governing decision, ARCH §8.1): with a kit present, Variant B
    # also honors the brand — its colors come from the overridden palette,
    # replacing the hardcoded purple/gold defaults. Variant A already
    # derives from palette_data.
    if state.get("brand_kit"):
        variant_b_spec["bg_gradient"] = list(
            palette.get("background_gradient", ["#0f172a", "#1e293b"])
        )
        variant_b_spec["accent_color"] = palette.get(
            "accent_hex", variant_b_spec["accent_color"]
        )
        variant_b_spec["text_color"] = palette.get(
            "recommended_text_color", variant_b_spec["text_color"]
        )
    state["variants"] = dict(angles)
    if not state.get("active_variant"):
        state["active_variant"] = "A"

    return state
