from app.agents.state import AdEngineState
from app.llm.gemini import complete_json, is_live


# D-1: the model id lives in app/llm/gemini.py (env GEMINI_MODEL, default
# gemini-3.8-flash). Node files never hardcode a model id; failures there
# surface as log.line{level:"warn"} and via logging — never silently (D-10).


def run_market_intelligence_agent(state: AdEngineState) -> AdEngineState:
    """
    Agent 1: Product & Market Intelligence Agent
    - Extracts target audience demographic from brief inputs
    - Generates moodboard keywords and tone recommendations
    - Uses default color palette (no algorithmic CV required)
    """
    prod_name = state["product_name"]
    prod_desc = state.get("product_description", "")
    offer_obj = state.get("offer_objective", "")

    # EP-15 (REQ-15.1/15.2/15.3): user-supplied brief inputs. Empty strings add
    # no prompt lines and create no overrides, so the baseline prompt/output is
    # unchanged when the caller omits them.
    campaign_goal = str(state.get("campaign_goal") or "").strip()
    audience = str(state.get("audience") or "").strip()
    tone_of_voice = str(state.get("tone_of_voice") or "").strip()
    brief_context = ""
    if campaign_goal:
        brief_context += f"\n            Campaign Goal (authoritative): {campaign_goal}"
    if audience:
        brief_context += f"\n            Target Audience (authoritative): {audience}"
    if tone_of_voice:
        brief_context += f"\n            Tone of Voice (authoritative): {tone_of_voice}"

    prompt = f"""
            Analyze this product for an automated high-converting ad campaign:
            Product Name: {prod_name}
            Offer / Objective: {offer_obj}
            Description: {prod_desc}{brief_context}

            Return JSON with:
            - target_audience: string
            - core_usp: string
            - moodboard_keywords: list of strings
            - tone_of_voice: string
            - key_value_props: list of 3 short feature bullet points
            """

    intel = None
    if is_live():
        # EP-14 / D-1: isolated streaming SDK call; llm.delta frames ride the
        # run emitter while the token stream is consumed. Any failure
        # (mid-run included) returns None here and the deterministic
        # analysis below stays the guaranteed baseline.
        intel = complete_json("market_intelligence", prompt)

    if not intel:
        # Structured deterministic intelligence analysis (no CV palette needed)
        intel = {
            "target_audience": f"Tech-savvy consumers & professionals interested in premium {prod_name}",
            "core_usp": f"Elevate your lifestyle with {prod_name} - engineered for performance & sleek aesthetics.",
            "moodboard_keywords": ["Modern", "Minimalist", "High Performance", "Sleek", "Premium"],
            "tone_of_voice": "Confident, direct, high-converting, and modern",
            "key_value_props": [
                "Next-Gen Innovation",
                "Ergonomic & Ultra-Durable",
                "Instant Performance Boost"
            ]
        }

    # REQ-15.2 AC2 / REQ-15.3 AC2: the caller's audience and tone are
    # authoritative over the inferred values (both live and fallback paths).
    if audience:
        intel["target_audience"] = audience
    if tone_of_voice:
        intel["tone_of_voice"] = tone_of_voice

    # palette_data may carry client values or the brand-kit deterministic
    # override (apply_brand_palette in routes). No CV extraction happens
    # anymore; absent palette falls back to the studio defaults.
    palette = state.get("palette_data") or {}

    # Default color palette (no algorithmic K-Means extraction)
    intel["brand_palette"] = {
        "primary": palette.get("dominant_hex", "#1e293b"),
        "accent": palette.get("accent_hex", "#38bdf8"),
        "complementary": palette.get("complementary_hex", "#f43f5e"),
        "gradient": palette.get("background_gradient", ["#0f172a", "#1e293b"]),
    }

    state["market_intelligence"] = intel
    return state
