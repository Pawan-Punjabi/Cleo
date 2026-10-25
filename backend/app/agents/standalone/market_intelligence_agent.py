"""Standalone Agent 1: CLEO Market Intelligence.

Self-contained (no LangSmith, no graph): owns its agent card, prompt,
LLM connection and deterministic fallback. Runnable alone via::

    python -m app.agents.standalone.market_intelligence_agent --demo
    echo '{"product_name": "Aurora Perfume"}' | python -m app.agents.standalone.market_intelligence_agent

Output contract (same JSON shape as the pipeline node writes into
``state["market_intelligence"]``, so either surface can feed the other):
``{target_audience, core_usp, moodboard_keywords, tone_of_voice,
key_value_props, brand_palette{primary, accent, complementary, gradient}}``.
"""

import json
import logging
import sys

from app.agents.standalone._base import call_agent_llm, get_agent_model

logger = logging.getLogger(__name__)

AGENT_NAME = "CLEO Market Intelligence"
AGENT_DESCRIPTION = (
    "Analyzes a product brief (name, description, offer, extracted brand palette) "
    "and returns target audience, core USP, moodboard keywords, tone of voice, "
    "3 key value props and the brand color palette for downstream agents."
)
AGENT_TOOLS = ["gemini.complete_json"]
AGENT_MODEL_PREFERENCE = "gemini-3.5-flash-lite"

OUTPUT_KEYS = (
    "target_audience",
    "core_usp",
    "moodboard_keywords",
    "tone_of_voice",
    "key_value_props",
)


def build_prompt(inputs: dict) -> str:
    brief_bits = ""
    for key in ("campaign_goal", "audience", "tone_of_voice"):
        value = str(inputs.get(key) or "").strip()
        if value:
            brief_bits += f"- {key.replace('_', ' ').title()} (authoritative): {value}\n"
    palette = inputs.get("palette_data") or {}
    return f"""
Analyze this product for an automated high-converting ad campaign:
- Product Name: {inputs.get("product_name", "")}
- Offer / Objective: {inputs.get("offer_objective", "")}
- Description: {inputs.get("product_description", "")}
- Dominant Color: {palette.get("dominant_hex", "#1e293b")}
- Accent Color: {palette.get("accent_hex", "#38bdf8")}
{brief_bits}
Return ONLY JSON with exactly these keys:
- target_audience: string
- core_usp: string
- moodboard_keywords: list of strings
- tone_of_voice: string
- key_value_props: list of 3 short feature bullet points
"""


def _fallback_intel(inputs: dict) -> dict:
    """Deterministic baseline — same structure the pipeline node guarantees."""
    prod_name = inputs.get("product_name") or "the product"
    palette = inputs.get("palette_data") or {}
    return {
        "target_audience": f"Tech-savvy consumers & professionals interested in premium {prod_name}",
        "core_usp": f"Elevate your lifestyle with {prod_name} - engineered for performance & sleek aesthetics.",
        "moodboard_keywords": ["Modern", "Minimalist", "High Performance", "Sleek", "Premium"],
        "tone_of_voice": "Confident, direct, high-converting, and modern",
        "key_value_props": [
            "Next-Gen Innovation",
            "Ergonomic & Ultra-Durable",
            "Instant Performance Boost",
        ],
    }


def normalize_intel(intel: dict, inputs: dict) -> dict:
    """Fill missing keys, apply the caller's authoritative brief, inject palette."""
    intel = dict(intel or {})
    fallback = _fallback_intel(inputs)
    for key in OUTPUT_KEYS:
        if not intel.get(key):
            intel[key] = fallback.get(key)
    palette = inputs.get("palette_data") or {}
    intel["brand_palette"] = {
        "primary": palette.get("dominant_hex", "#1e293b"),
        "accent": palette.get("accent_hex", "#38bdf8"),
        "complementary": palette.get("complementary_hex", "#f43f5e"),
        "gradient": palette.get("background_gradient", ["#0f172a", "#1e293b"]),
    }
    brief = {key: str(inputs.get(key) or "").strip() for key in ("audience", "tone_of_voice")}
    # REQ-15.2/15.3 parity: the caller's audience and tone are authoritative.
    if brief["audience"]:
        intel["target_audience"] = brief["audience"]
    if brief["tone_of_voice"]:
        intel["tone_of_voice"] = brief["tone_of_voice"]
    return intel


def run(inputs: dict) -> dict:
    """Entry point: ``run(inputs) -> market_intelligence dict`` (never raises)."""
    intel = call_agent_llm("market_intelligence", build_prompt(inputs))
    if not intel:
        intel = _fallback_intel(inputs)
        mode = "fallback"
    else:
        mode = "live"
    result = normalize_intel(intel, inputs)
    result["agent"] = {"name": AGENT_NAME, "model": get_agent_model("market_intelligence"), "mode": mode}
    return result


def _cli(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    if "--demo" in argv:
        inputs = {
            "product_name": "Aurora Eau de Parfum",
            "product_description": "A long-lasting floral-amber fragrance in a sculpted glass flacon.",
            "offer_objective": "Launch week: 20% off the first bottle",
            "palette_data": {
                "dominant_hex": "#2a1e3f",
                "accent_hex": "#e0b64f",
                "complementary_hex": "#7aa7c7",
                "background_gradient": ["#160e24", "#2a1e3f"],
            },
        }
    elif not sys.stdin.isatty():  # piped JSON input
        inputs = json.loads(sys.stdin.read() or "{}")
    else:
        print("Pass --demo or pipe a JSON object on stdin.", file=sys.stderr)
        return 2
    print(json.dumps(run(inputs), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
