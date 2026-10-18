from app.agents.state import AdEngineState
from app.llm.gemini import complete_json, is_live


# D-1: the model id lives in app/llm/gemini.py (env GEMINI_MODEL, default
# gemini-3.8-flash). Node files never hardcode a model id; failures there
# surface as log.line{level:"warn"} and via logging — never silently (D-10).


def run_market_intelligence_agent(state: AdEngineState) -> AdEngineState:
    """
    Agent 1: Product & Market Intelligence Agent
    - Scrapes / analyzes product specs & Unique Selling Proposition (USP)
    - Extracts target audience demographic
    - Combines with algorithmic color palette & moodboard recommendations
    """
    prod_name = state["product_name"]
    prod_desc = state.get("product_description", "")
    offer_obj = state.get("offer_objective", "")
    palette = state.get("palette_data", {})

    prompt = f"""
            Analyze this product for an automated high-converting ad campaign:
            Product Name: {prod_name}
            Offer / Objective: {offer_obj}
            Description: {prod_desc}
            Dominant Color: {palette.get('dominant_hex', '#1e293b')}
            Accent Color: {palette.get('accent_hex', '#38bdf8')}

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
        # Structured deterministic intelligence analysis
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

    # Inject color harmony recommendations
    intel["brand_palette"] = {
        "primary": palette.get("dominant_hex", "#1e293b"),
        "accent": palette.get("accent_hex", "#38bdf8"),
        "complementary": palette.get("complementary_hex", "#f43f5e"),
        "gradient": palette.get("background_gradient", ["#0f172a", "#1e293b"])
    }

    state["market_intelligence"] = intel
    return state
