"""Standalone Agent 2: CLEO Visual Art Director.

Self-contained (no LangSmith, no graph): owns its agent card, prompt,
LLM connection and deterministic fallback. Runnable alone via::

    python -m app.agents.standalone.art_director_agent --demo
    echo '{"product_name": "...", "market_intelligence": {...}}' | python -m app.agents.standalone.art_director_agent

Input: a market intelligence dict (Agent 1 output — live, fallback or a
hand-written stub) plus the product brief and palette.
Output: A/B variant design specs, each carrying copy, psychology angle,
typography, colors and layout hints downstream agents consume:
``{variants: {A: spec, B: spec}, selected_angle, variant_a_spec,
variant_b_spec}``.
"""

import json
import logging
import sys

from app.agents.standalone._base import call_agent_llm, get_agent_model

logger = logging.getLogger(__name__)

AGENT_NAME = "CLEO Visual Art Director"
AGENT_DESCRIPTION = (
    "Turns market intelligence into two poster design variants (A: minimalist "
    "feature-focused, B: urgency offer-focused): advertising-psychology angle, "
    "headline, subtext, CTA, fonts and colors, mapped onto a staging archetype "
    "detected from the product category."
)
AGENT_TOOLS = ["gemini.complete_json"]
AGENT_MODEL_PREFERENCE = "gemini-3.5-flash-lite"

# REQ-3.2 AC1 parity with the pipeline node: the six research-backed angles.
ANGLE_KEYS = [
    "social_proof",
    "problem_agitation",
    "feature_breakdown",
    "direct_urgency",
    "lifestyle_identity",
    "value_comparison",
]

_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "beverage": ["drink", "juice", "coffee", "tea", "soda", "water", "bottle", "can",
                 "beverage", "smoothie", "shake", "energy", "whisky", "rum", "gin"],
    "beauty": ["serum", "cream", "lotion", "skincare", "moisturizer", "perfume",
               "fragrance", "makeup", "beauty", "skin", "hair", "glow", "sunscreen"],
    "tech": ["phone", "laptop", "computer", "tablet", "earphone", "headphone", "speaker",
             "camera", "smartwatch", "watch", "gadget", "device", "charger", "keyboard"],
    "fashion": ["shoe", "sneaker", "shirt", "jacket", "bag", "handbag", "clothing",
                "apparel", "dress", "jeans", "cap", "belt", "wallet", "sunglasses"],
    "food": ["food", "snack", "chocolate", "candy", "biscuit", "cookie", "cake", "bread",
             "supplement", "protein", "nutrition", "granola", "sauce", "spice", "honey"],
}

_CATEGORY_ARCHETYPE: dict[str, str] = {
    "beverage": "dynamic_splash",
    "beauty": "pedestal_studio",
    "tech": "sandwich_editorial",
    "fashion": "sandwich_editorial",
    "food": "dynamic_splash",
    "default": "pedestal_studio",
}

_NEUTRAL_OVERRIDES = {
    "headline_font_scale": 1.0,
    "headline_y_offset_px": 0,
    "clamp_right_rail": False,
    "enforce_text_color_hex": None,
}


def _detect_product_category(prod_name: str, prod_desc: str) -> str:
    haystack = f"{prod_name} {prod_desc}".lower()
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if any(word in haystack for word in keywords):
            return category
    return "default"


def build_prompt(inputs: dict) -> str:
    intel = inputs.get("market_intelligence") or {}
    category = inputs.get("detected_category") or _detect_product_category(
        str(inputs.get("product_name", "")), str(inputs.get("product_description", ""))
    )
    return f"""
You are a Visual Art Director for automated high-converting ad posters.
Product: {inputs.get("product_name", "")}
Description: {inputs.get("product_description", "")}
Offer / Objective: {inputs.get("offer_objective", "")}
Product category: {category}
Market intelligence: {json.dumps(intel, ensure_ascii=False)}
Dominant color: {intel.get("brand_palette", {}).get("primary", "#1e293b")}
Accent color: {intel.get("brand_palette", {}).get("accent", "#38bdf8")}

Craft TWO distinct poster variants:
- Variant A: minimal, premium, feature-focused, use one psychology angle from
  {ANGLE_KEYS}
- Variant B: urgency / offer-focused, pick a different angle from the same list.

Return ONLY JSON: {{"selected_angle": string, "angle_B": string,
"variant_A": {{"headline": string, "subtext": string, "cta_text": string,
"headline_font": string, "body_font": string}},
"variant_B": {{"headline": string, "subtext": string, "cta_text": string,
"headline_font": string, "body_font": string}}}}
""".replace("\n\n\n", "\n")


def _fallback_spec(inputs: dict, letter: str, intel: dict) -> dict:
    """Deterministic A/B specs (premium minimal vs urgency offer)."""
    prod_name = inputs.get("product_name") or "the product"
    usp = intel.get("core_usp") or f"Engineered for performance & sleek aesthetics."
    props = intel.get("key_value_props") or ["Next-Gen Innovation", "Ultra-Durable"]
    palette = inputs.get("palette_data") or {}
    gradient = palette.get("background_gradient") or ["#0f172a", "#1e293b"]
    dominant = palette.get("dominant_hex", gradient[-1])
    accent = palette.get("accent_hex", "#38bdf8")
    if letter == "A":
        return {
            "angle_key": "feature_breakdown",
            "headline": prod_name.upper(),
            "subtext": usp,
            "cta_text": "SHOP NOW",
            "headline_font": "Playfair Display",
            "body_font": "Plus Jakarta Sans",
            "bg_gradient": gradient,
            "text_color": "#ffffff",
            "accent_hex": accent,
            "bg_hex": dominant,
            "discount_tag": "",
        }
    return {
        "angle_key": "direct_urgency",
        "headline": f"LAST CHANCE — {prod_name.upper()}",
        "subtext": f"{props[0] if props else 'Limited stock'}. Offer ends soon.",
        "cta_text": "GRAB THE DEAL",
        "headline_font": "Outfit",
        "body_font": "Plus Jakarta Sans",
        "bg_gradient": gradient,
        "text_color": "#ffffff",
        "accent_hex": accent,
        "bg_hex": dominant,
        "discount_tag": "LIMITED TIME",
    }


def normalize_specs(raw: dict, inputs: dict) -> dict:
    intel = inputs.get("market_intelligence") or {}
    category = _detect_product_category(
        str(inputs.get("product_name", "")), str(inputs.get("product_description", ""))
    )
    archetype = _CATEGORY_ARCHETYPE.get(category, "pedestal_studio")
    raw = raw or {}
    variants = {}
    for letter in ("A", "B"):
        src = raw.get(f"variant_{letter}") or {}
        base = _fallback_spec(inputs, letter, intel)
        merged = dict(base)
        for key in ("headline", "subtext", "cta_text", "headline_font", "body_font"):
            value = str(src.get(key) or "").strip()
            if value:
                merged[key] = value
        merged["angle_key"] = str(
            raw.get("selected_angle" if letter == "A" else "angle_B") or base["angle_key"]
        ).strip() or base["angle_key"]
        if merged["angle_key"] not in ANGLE_KEYS:
            merged["angle_key"] = base["angle_key"]
        merged["layout_overrides"] = dict(_NEUTRAL_OVERRIDES)
        merged["template_slug"] = "product-hero" if letter == "A" else "sale-urgency"
        merged["staging_archetype"] = archetype
        variants[letter] = merged
    return {
        "variants": variants,
        "variant_a_spec": variants["A"],
        "variant_b_spec": variants["B"],
        "selected_angle": variants["A"]["angle_key"],
        "detected_category": category,
        "staging_archetype": archetype,
    }


def run(inputs: dict) -> dict:
    """Entry point: ``run(inputs) -> art direction dict`` (never raises)."""
    raw = call_agent_llm("art_director", build_prompt(inputs))
    mode = "live" if raw else "fallback"
    result = normalize_specs(raw, inputs)
    result["agent"] = {"name": AGENT_NAME, "model": get_agent_model("art_director"), "mode": mode}
    return result


def _cli(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    if "--demo" in argv:
        inputs = {
            "product_name": "Aurora Eau de Parfum",
            "product_description": "A long-lasting floral-amber fragrance in a sculpted glass flacon.",
            "offer_objective": "Launch week: 20% off the first bottle",
            "palette_data": {"dominant_hex": "#2a1e3f", "accent_hex": "#e0b64f",
                             "background_gradient": ["#160e24", "#2a1e3f"]},
            "market_intelligence": {
                "core_usp": "A scent that holds from morning boardroom to midnight.",
                "key_value_props": ["22-hour wear", "Natural amber base", "Refillable flacon"],
                "target_audience": "Professionals 25-40 who value signature scents",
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
