import logging
import re

from app.agents.state import AdEngineState, NEUTRAL_OVERRIDES
from app.agents.badge_engine import apply_badge_engine
from app.agents.style_packs import deal_hands
from app.cv_tools.typography_engine import canonical_family_key
from app.llm.gemini import complete_json, is_live, stream_completion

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

# ---------------------------------------------------------------------------
# Phase-1: Product category → staging archetype mapping
# ---------------------------------------------------------------------------
_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "beverage": [
        "drink", "juice", "coffee", "tea", "soda", "water", "beer", "wine",
        "bottle", "can", "beverage", "smoothie", "shake", "energy", "cola",
        "whisky", "whiskey", "rum", "vodka", "gin", "kombucha", "tonic",
    ],
    "beauty": [
        "serum", "cream", "lotion", "skincare", "moisturizer", "foundation",
        "lipstick", "perfume", "fragrance", "makeup", "beauty", "skin", "face",
        "hair", "nail", "glow", "vitamin", "collagen", "essence", "toner",
        "sunscreen", "spf", "concealer", "blush", "mascara", "eyeliner",
    ],
    "tech": [
        "phone", "laptop", "computer", "tablet", "earphone", "headphone",
        "speaker", "camera", "smartwatch", "watch", "gadget", "device",
        "wireless", "bluetooth", "usb", "charger", "router", "keyboard",
        "mouse", "monitor", "gpu", "cpu", "drone", "vr", "ar",
    ],
    "fashion": [
        "shoe", "sneaker", "shirt", "jacket", "bag", "handbag", "clothing",
        "apparel", "wear", "dress", "jeans", "accessory", "cap", "hat",
        "belt", "wallet", "sunglasses", "glasses",
    ],
    "food": [
        "food", "snack", "chocolate", "candy", "biscuit", "cookie", "cake",
        "bread", "supplement", "protein", "nutrition", "granola", "cereal",
        "sauce", "spice", "oil", "honey", "jam",
    ],
}

_CATEGORY_ARCHETYPE: dict[str, str] = {
    "beverage": "dynamic_splash",
    "beauty":   "pedestal_studio",
    "tech":     "sandwich_editorial",
    "fashion":  "sandwich_editorial",
    "food":     "dynamic_splash",
    "default":  "pedestal_studio",
}

# Curated hero words per archetype (deterministic fallback pool)
_ARCHETYPE_HERO_WORDS: dict[str, list[str]] = {
    "dynamic_splash":    ["ALIVE", "SURGE", "BURST", "UNLEASH", "FLOW", "RUSH"],
    "pedestal_studio":   ["PURE", "GLOW", "RISE", "ELITE", "LUXE", "REFINE"],
    "sandwich_editorial":["BOLD", "ICONIC", "EDGE", "REIGN", "POWER", "DEFINE"],
    "standard":          [],
}

# Impactful single words to prefer from a product name
_HERO_WORD_STOP = {
    "the", "a", "an", "for", "with", "and", "or", "of", "in", "by",
    "your", "my", "our", "its", "this", "that", "new", "plus",
}


def _detect_product_category(prod_name: str, prod_desc: str) -> str:
    """Keyword-match prod_name + first 200 chars of description to a category."""
    text = (prod_name + " " + prod_desc[:200]).lower()
    scores: dict[str, int] = {cat: 0 for cat in _CATEGORY_KEYWORDS}
    for cat, kws in _CATEGORY_KEYWORDS.items():
        for kw in kws:
            if re.search(r"\b" + re.escape(kw) + r"\b", text):
                scores[cat] += 1
    best = max(scores, key=lambda c: scores[c])
    return best if scores[best] > 0 else "default"


def _resolve_staging_archetype(user_choice: str, prod_name: str, prod_desc: str) -> str:
    """Return the staging archetype for this run.

    Priority order:
    1. Explicit user choice (any value that is not empty / "auto").
    2. Category-based auto-detection.
    Validated against the known set; unknown strings fall back to "auto".
    """
    known = set(_CATEGORY_ARCHETYPE.values()) | {"standard", "auto"}
    choice = (user_choice or "auto").strip().lower()
    if choice in known and choice != "auto":
        return choice
    # Auto-detect from product category
    cat = _detect_product_category(prod_name, prod_desc)
    return _CATEGORY_ARCHETYPE.get(cat, _CATEGORY_ARCHETYPE["default"])


def _derive_hero_word(prod_name: str, usp: str, archetype: str) -> str:
    """Derive a 1-word (max 12 chars) display hook for the behind-product layer.

    Strategy:
    1. Take the first "interesting" word from the product name (not a stop-word,
       not a number, at least 4 chars).
    2. Fallback: first interesting word from the USP.
    3. Final fallback: category pool word (index 0).
    """
    for source in (prod_name, usp):
        for tok in re.split(r"[\s\-_/]+", source):
            tok_clean = re.sub(r"[^A-Za-z]", "", tok)
            if len(tok_clean) >= 4 and tok_clean.lower() not in _HERO_WORD_STOP:
                return tok_clean.upper()[:12]
    pool = _ARCHETYPE_HERO_WORDS.get(archetype, [])
    return pool[0] if pool else "BOLD"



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
    - Uses default color contrast (no algorithmic palette required)
    """
    intel = state["market_intelligence"]
    prod_name = state["product_name"]
    offer_obj = state.get("offer_objective", "")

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

    # palette_data may arrive from the client or the brand-kit deterministic
    # override (apply_brand_palette in routes). No CV color extraction happens
    # anymore; an absent palette falls back to the studio defaults.
    palette = state.get("palette_data") or {}

    DEFAULT_BG_GRADIENT = ["#0f172a", "#1e293b"]
    DEFAULT_ACCENT_COLOR = "#38bdf8"
    DEFAULT_TEXT_COLOR = "#ffffff"

    variant_a_spec = {
        "variant_id": "Variant A (Feature-Focused)",
        "headline": features["headline"],
        "subtext": features["subtext"],
        "discount_tag": features["discount_tag"],
        "cta_text": features["cta_text"],
        "bg_gradient": list(
            palette.get("background_gradient", DEFAULT_BG_GRADIENT)
        ),
        "text_color": palette.get("recommended_text_color", DEFAULT_TEXT_COLOR),
        "accent_color": palette.get("accent_hex", DEFAULT_ACCENT_COLOR),
        "visual_hierarchy": "F-Pattern Layout with center gaze flow",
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
        "visual_hierarchy": "Z-Pattern Focal Jump with center gaze flow",
        "layout_overrides": dict(NEUTRAL_OVERRIDES),
    }

    state["variant_a_spec"] = variant_a_spec
    state["variant_b_spec"] = variant_b_spec
    # REQ-9.1 (ARCH §8.1): with a brand kit present, Variant B also honors the
    # brand — its colors come from the overridden palette, replacing the
    # hardcoded defaults. apply_brand_palette already rewrote palette_data.
    if state.get("brand_kit"):
        variant_b_spec["bg_gradient"] = list(
            palette.get("background_gradient", DEFAULT_BG_GRADIENT)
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

    # EP-15 REQ-15.4 AC2: an explicit CTA wins over every per-angle template.
    # Clamped (not rejected) to the REQ-3.1 AC3 20-char bound; empty = today.
    cta_override = _clamp_text(state.get("cta_text") or "", 20)
    if cta_override:
        for spec in angles.values():
            if isinstance(spec, dict):
                spec["cta_text"] = cta_override
        variant_a_spec["cta_text"] = cta_override
        variant_b_spec["cta_text"] = cta_override

    # EP-16 (REQ-16.1/16.2/16.3): resolve exactly one badge per spec and bind
    # the claim to the existing ``discount_tag`` (clamped ≤25). Deterministic,
    # offline, never raises; with no EP-16 inputs the per-angle templates stand.
    apply_badge_engine(state)

    # -----------------------------------------------------------------------
    # Phase-1: Resolve staging archetype + hero word, stamp into both specs.
    # -----------------------------------------------------------------------
    user_arch = str(state.get("staging_archetype") or "auto").strip()
    resolved_arch = _resolve_staging_archetype(
        user_arch, prod_name, state.get("product_description", "")
    )
    hero_word = _derive_hero_word(
        prod_name,
        str(intel.get("core_usp") or ""),
        resolved_arch,
    )
    brand_name = state.get("brand_kit", {}).get("brand_name", "") if isinstance(state.get("brand_kit"), dict) else ""
    if brand_name and prod_name:
        kicker_text = f"{brand_name.upper()} • {prod_name.upper()}"
    elif prod_name:
        kicker_text = prod_name.upper()
    elif brand_name:
        kicker_text = brand_name.upper()
    else:
        kicker_text = "EXCLUSIVE EDITION"

    style_font_map = {
        "luxury_editorial": "playfair_display",
        "modern_minimalist": "plus_jakarta_sans",
        "cyberpunk_futuristic": "jetbrains_mono",
        "retro_vintage": "playfair_display",
        "organic_nature": "outfit",
    }
    font_family_pref = (
        style_font_map.get(str(state.get("design_style", "")).lower().strip())
        or "plus_jakarta_sans"
    )

    for spec in (variant_a_spec, variant_b_spec):
        spec["staging_archetype"] = resolved_arch
        spec["hero_word"]         = hero_word
        spec["kicker"]            = kicker_text
        spec["font_family"]       = font_family_pref
        spec["copy_layout"]       = state.get("copy_layout", "")
        spec["product_name"]      = prod_name
    state["staging_archetype"] = resolved_arch
    logger.info(
        "Phase-1 staging: archetype=%s hero_word=%s kicker=%s (user_choice=%r)",
        resolved_arch, hero_word, kicker_text, user_arch,
    )

    # -----------------------------------------------------------------------
    # Prompt Architect: Craft master commercial advertising prompts
    # -----------------------------------------------------------------------
    offer_obj = state.get("offer_objective", "")
    custom_directives = state.get("custom_prompt") or state.get("image_prompt", "")
    campaign_goal = str(state.get("campaign_goal") or "").strip()
    audience = str(state.get("audience") or "").strip()
    tone_of_voice = str(state.get("tone_of_voice") or "").strip()
    image_model = str(state.get("image_model") or "").strip().lower()

    # Creative Director Sidebar Controls
    poster_type = state.get("poster_type", "")
    design_style = state.get("design_style", "")
    color_theme = state.get("color_theme", "")
    custom_hex = state.get("custom_hex", "")
    copy_layout = state.get("copy_layout", "")
    mood_tags = state.get("mood_tags") or []
    aspect_ratio = state.get("aspect_ratio", "")

    # Check if a user reference image is available (raw user upload or clean cutout)
    has_ref_image = bool(
        state.get("raw_image_paths")
        or state.get("raw_image_path")
        or state.get("clean_image_paths")
        or state.get("clean_image_path")
    )
    is_google_flow = any(m in image_model for m in ["google/flow", "google-flow", "flow.google"])
    is_full_poster = is_google_flow or bool(has_ref_image and state.get("full_poster", True))

    # Creative variation packs (2026-10-27): an explicit per-run seed deals
    # fresh look-combos into every control left unset (two variants → hands
    # #0/#1). Only a seed activates it — direct node calls without one keep
    # the exact legacy template. art_direction_text is the panel's free-text
    # creative voice and is honored verbatim (live or offline).
    variation_seed = str(state.get("variation_seed") or "").strip()
    art_direction_text = str(state.get("art_direction_text") or "").strip()
    hands = deal_hands(variation_seed, 2) if variation_seed else None

    prompt_a = _craft_commercial_image_prompt(
        prod_name,
        state.get("product_description", ""),
        intel,
        resolved_arch,
        variant_a_spec.get("headline", ""),
        variant_a_spec.get("subtext", ""),
        offer_obj=offer_obj,
        custom_directives=custom_directives,
        campaign_goal=campaign_goal,
        audience=audience,
        tone_of_voice=tone_of_voice,
        is_full_poster=is_full_poster,
        has_image_reference=has_ref_image,
        poster_type=poster_type,
        design_style=design_style,
        color_theme=color_theme,
        custom_hex=custom_hex,
        copy_layout=copy_layout,
        mood_tags=mood_tags,
        aspect_ratio=aspect_ratio,
        chat_history=state.get("chat_history"),
        variation=hands[0] if hands else None,
        art_direction_text=art_direction_text,
    )
    prompt_b = _craft_commercial_image_prompt(
        prod_name,
        state.get("product_description", ""),
        intel,
        resolved_arch,
        variant_b_spec.get("headline", ""),
        variant_b_spec.get("subtext", ""),
        offer_obj=offer_obj,
        custom_directives=custom_directives,
        campaign_goal=campaign_goal,
        audience=audience,
        tone_of_voice=tone_of_voice,
        is_full_poster=is_full_poster,
        has_image_reference=has_ref_image,
        poster_type=poster_type,
        design_style=design_style,
        color_theme=color_theme,
        custom_hex=custom_hex,
        copy_layout=copy_layout,
        mood_tags=mood_tags,
        aspect_ratio=aspect_ratio,
        chat_history=state.get("chat_history"),
        variation=hands[1] if hands else None,
        art_direction_text=art_direction_text,
    )
    variant_a_spec["image_prompt"] = prompt_a
    variant_b_spec["image_prompt"] = prompt_b
    # Additive spec keys: record the intent + dealt direction so the chat,
    # canvas and registry surfaces can show which look each poster rode on.
    variant_a_spec["art_direction"] = art_direction_text
    variant_b_spec["art_direction"] = art_direction_text
    if hands:
        variant_a_spec["creative_direction"] = str(
            (hands[0].get("style_pack") or {}).get("label") or ""
        )
        variant_b_spec["creative_direction"] = str(
            (hands[1].get("style_pack") or {}).get("label") or ""
        )

    active_var = state.get("active_variant", "A")
    state["image_prompt"] = prompt_a if active_var == "A" else prompt_b
    logger.info("Crafted commercial image prompt: %.90s...", state["image_prompt"])

    return state


def compile_prompt_from_sidebar_inputs(
    prod_name: str,
    prod_desc: str = "",
    offer_obj: str = "",
    poster_type: str = "",
    design_style: str = "",
    color_theme: str = "",
    custom_hex: str = "",
    copy_layout: str = "",
    mood_tags: list[str] | str = "",
    aspect_ratio: str = "",
    archetype: str = "auto",
    custom_directives: str = "",
    has_image_reference: bool = False,
    variation: dict | None = None,
    art_direction_text: str = "",
) -> str:
    """Compiles all UI fields and user inputs into the Generalized Master Prompt Template.

    Structured Template:
    A commercial advertising poster for {product_name} featuring bold graphic design typography reading "{headline}".

    • Headline & Typography (Rendered on Poster):
      Prominently features large, bold, beautifully-typeset display typography with the headline text "{headline}"
      and product name "{product_name}" integrated into the {typography_layout} of the poster composition.

    • Subject & Visual Staging:
      Featuring {product_name}. {description_and_usp} Arranged according to {visual_staging_archetype}.

    • Style & Art Direction:
      {style} commercial advertising poster aesthetic, creative graphic design layout.

    • Color Palette & Mood:
      Color scheme focused on {color_palette}. Overall atmosphere is {mood_and_vibe}.

    • Output Specifications:
      Aspect ratio {aspect_ratio}, ultra-high resolution, 8k.
    """
    # 0. If user directives already contain an assembled master prompt, preserve as-is
    if custom_directives and "• Primary Subject & Composition:" in custom_directives:
        return custom_directives.strip()

    # 1. Purpose
    type_clean = (poster_type or "").strip().lower()
    type_map = {
        "commercial_product": "commercial product advertisement",
        "event_announcement": "event announcement",
        "brand_campaign": "brand campaign",
        "editorial_showcase": "high-fashion editorial showcase",
    }
    if type_clean in type_map:
        purpose = type_map[type_clean]
    elif type_clean:
        purpose = type_clean.replace("_", " ")
    else:
        purpose = "commercial product advertisement"

    # 2. Product Name (Header & Primary Subject)
    name_clean = (prod_name or "").strip()
    if not name_clean:
        name_clean = "the featured commercial product"

    if has_image_reference:
        subject_name = f"{name_clean} (using the uploaded reference product photo as the hero centerpiece)"
    else:
        subject_name = name_clean

    # 3. Description & USP
    desc_clean = (prod_desc or "").strip().rstrip(". ")
    if desc_clean:
        description_and_usp = f"{desc_clean}."
    else:
        description_and_usp = "Engineered with premium craftsmanship, distinctive design, and superior commercial appeal."

    # 4. Visual Staging Archetype
    arch = (archetype or "").strip().lower()
    staging_map = {
        "pedestal_studio": "pedestal studio staging with luxury 3D geometric plinths and dramatic rim lighting",
        "dynamic_splash": "dynamic splash staging with suspended liquid droplets and energetic high-speed action",
        "sandwich_editorial": "editorial sandwich staging with floating dimensional layers and theatrical spotlighting",
        "standard": "sleek minimalist staging with clean balanced studio elevation",
    }
    if arch in staging_map:
        visual_staging_archetype = staging_map[arch]
    elif arch and arch != "auto":
        visual_staging_archetype = f"{arch.replace('_', ' ')} staging"
    else:
        visual_staging_archetype = "pedestal studio staging with luxury 3D geometric plinths and dramatic rim lighting"

    # 5. Prompt Directives (User fine-tune inputs + studio precision)
    directives_clean = (custom_directives or "").strip().rstrip("., ")
    vary_lighting = (variation or {}).get("lighting") or {}
    if directives_clean:
        prompt_directives = f"{directives_clean}, razor-sharp focus, and atmospheric depth"
    elif vary_lighting.get("phrase"):
        prompt_directives = f"{vary_lighting['phrase']}, razor-sharp focus, and atmospheric depth"
    else:
        prompt_directives = "pristine commercial studio lighting, razor-sharp focus, and atmospheric depth"

    # 6. Style & Art Direction
    style_clean = (design_style or "").strip().lower()
    style_map = {
        "modern_minimalist": "Modern Minimalist",
        "luxury_editorial": "Luxury Editorial",
        "cyberpunk_futuristic": "Cyberpunk Futuristic",
        "organic_nature": "Organic Nature",
        "retro_vintage": "Retro Vintage",
    }
    vary_style = (variation or {}).get("style_pack") or {}
    if style_clean in style_map:
        style = style_map[style_clean]
    elif style_clean:
        style = style_clean.replace("_", " ").title()
    elif vary_style.get("phrase"):
        style = str(vary_style["phrase"]).strip()
    else:
        style = "Modern Commercial"

    # 7. Color Palette & Mood
    color_clean = (color_theme or "").strip().lower()
    color_map = {
        "dark_moody_gold": "deep obsidian black with luminous warm gold rim lights and specular highlights",
        "monochrome_neon": "high-contrast monochrome with electric neon accent illumination",
        "warm_earthy": "warm terracotta, sage green, sand, and rich earthy clay",
        "vibrant_pastel": "soft aesthetic pastels of gentle lavender, peach, and mint",
        "electric_vibrant": "electric vibrant cyan, magenta, and saturated dynamic energy",
    }
    color_palette = color_map.get(color_clean, color_clean.replace("_", " ") if color_clean else "")
    hex_clean = (custom_hex or "").strip()
    if hex_clean:
        if color_palette:
            color_palette = f"{color_palette} and custom brand accent {hex_clean}"
        else:
            color_palette = f"custom brand palette featuring {hex_clean} accent illumination"
    vary_color = (variation or {}).get("color") or {}
    if not color_palette:
        if vary_color.get("phrase"):
            color_palette = str(vary_color["phrase"]).strip()
        else:
            color_palette = "harmonious commercial palette with complementary tonal balance"

    # 8. Mood & Vibe
    tags_list: list[str] = []
    if isinstance(mood_tags, list):
        tags_list = [str(t).strip() for t in mood_tags if str(t).strip()]
    elif isinstance(mood_tags, str) and mood_tags.strip():
        tags_list = [t.strip() for t in mood_tags.split(",") if t.strip()]

    vary_moods = (variation or {}).get("moods") or []
    if tags_list:
        mood_and_vibe = ", ".join(t.capitalize() for t in tags_list)
    elif vary_moods:
        mood_and_vibe = ", ".join(str(m) for m in vary_moods)
    else:
        mood_and_vibe = "Sophisticated, Premium, and Confident"

    # 9. Typography Layout & Negative Space
    layout_clean = (copy_layout or "").strip().lower()
    layout_map = {
        "top_header": "top header zone",
        "bottom_banner": "bottom banner third",
        "split_side": "split side margin",
        "centered_hero": "perimeter surrounding the centered hero",
        "open_minimal": "wide open canvas perimeter",
    }
    vary_comp = (variation or {}).get("composition") or {}
    if layout_clean in layout_map:
        typography_layout = layout_map[layout_clean]
    elif layout_clean:
        typography_layout = layout_clean.replace("_", " ")
    elif vary_comp.get("phrase"):
        typography_layout = str(vary_comp["phrase"]).strip()
    else:
        typography_layout = "top header zone"

    # 10. Offer Objective / Headline
    offer_clean = (offer_obj or "").strip().rstrip(". ")
    if not offer_clean:
        offer_clean = f"INTRODUCING {name_clean.upper()}" if name_clean != "the featured commercial product" else "NEW ARRIVAL"

    # 11. Aspect Ratio
    aspect_clean = (aspect_ratio or "").strip()
    if not aspect_clean:
        aspect_clean = "1:1"

    # Art-direction brief (free-text panel intent — highest-priority voice).
    # MUST sit after the assembled-prompt short-circuit (#0): a user-authored
    # master prompt is preserved verbatim, never re-litigated.
    direction_clean = (art_direction_text or "").strip().rstrip(".")
    art_direction_clause = (
        f"• Art Direction (Studio Brief):\n"
        f"  Follow this creative direction first: {direction_clean}.\n\n"
        if direction_clean
        else ""
    )

    # Assemble structured Master Prompt Template with Typography front-loaded
    return (
        f"A commercial advertising poster for {name_clean} featuring bold graphic design typography reading \"{offer_clean}\".\n\n"
        f"{art_direction_clause}"
        f"\u2022 Headline & Typography (Rendered on Poster):\n"
        f"  Prominently features large, bold, beautifully-typeset display typography with the headline text \"{offer_clean}\" "
        f"and product name \"{name_clean}\" integrated into the {typography_layout} of the poster composition, "
        f"designed with high contrast and professional graphic poster typography.\n\n"
        f"• Subject & Visual Staging:\n"
        f"  Featuring {subject_name}. {description_and_usp} "
        f"Arranged according to {visual_staging_archetype}, staged with {prompt_directives}.\n\n"
        f"• Style & Art Direction:\n"
        f"  {style} commercial advertising poster aesthetic, creative graphic design layout, hyper-detailed textures, clean studio lighting.\n\n"
        f"• Color Palette & Mood:\n"
        f"  Color scheme focused on {color_palette}. Overall atmosphere is {mood_and_vibe}.\n\n"
        f"• Output Specifications:\n"
        f"  Aspect ratio {aspect_clean}, ultra-high resolution, 8k. A complete, print-ready commercial advertising poster with integrated typography."
    )


def _craft_commercial_image_prompt(
    prod_name: str,
    prod_desc: str,
    intel: dict,
    archetype: str,
    headline: str = "",
    subtext: str = "",
    offer_obj: str = "",
    custom_directives: str = "",
    campaign_goal: str = "",
    audience: str = "",
    tone_of_voice: str = "",
    is_full_poster: bool = True,
    has_image_reference: bool = False,
    poster_type: str = "",
    design_style: str = "",
    color_theme: str = "",
    custom_hex: str = "",
    copy_layout: str = "",
    mood_tags: list[str] | str = "",
    aspect_ratio: str = "",
    chat_history: list[dict[str, str]] | None = None,
    palette: dict | None = None,
    variation: dict | None = None,
    art_direction_text: str = "",
    **kwargs,
) -> str:
    """Delegates to compile_prompt_from_sidebar_inputs using the active sidebar parameters."""
    offer_combined = offer_obj or campaign_goal or headline
    desc_combined = prod_desc or intel.get("core_usp", "") or subtext
    effective_custom_hex = custom_hex or ("" if not color_theme else "")
    effective_mood = mood_tags if mood_tags else (tone_of_voice or intel.get("brand_tone", ""))

    base_prompt = compile_prompt_from_sidebar_inputs(
        prod_name=prod_name,
        prod_desc=desc_combined,
        offer_obj=offer_combined,
        poster_type=poster_type,
        design_style=design_style,
        color_theme=color_theme,
        custom_hex=effective_custom_hex,
        copy_layout=copy_layout,
        mood_tags=effective_mood,
        aspect_ratio=aspect_ratio,
        archetype=archetype,
        custom_directives=custom_directives,
        has_image_reference=has_image_reference,
        variation=variation,
        art_direction_text=art_direction_text,
    )

    # If chat history is provided, we can use LLM to rewrite the prompt based on conversation.
    if chat_history and len(chat_history) > 0 and is_live():
        chat_context = "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in chat_history])
        sys_prompt = (
            "You are an expert prompt engineer for commercial advertising. "
            "Your task is to refine a base image generation prompt based on the user's latest requests in the chat history.\n\n"

            "Here is the base prompt generated deterministically:\n"
            f"--- BASE PROMPT ---\n{base_prompt}\n--------------------\n\n"

            "Here is the chat history containing user requests:\n"
            f"--- CHAT HISTORY ---\n{chat_context}\n--------------------\n\n"

            "Return ONLY the refined prompt string, incorporating the user's latest desired changes or requests. Do not include markdown formatting or commentary."
        )
        try:
            from app.llm.gemini import get_model_id
            refined = stream_completion('art_director', sys_prompt)
            if refined and refined.strip():
                return refined.strip()
        except Exception as e:
            logger.warning(f"Failed to refine image prompt with chat history: {e}")

    return base_prompt

