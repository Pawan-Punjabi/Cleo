import copy
import json
import logging
import os
import re
from typing import Optional

logger = logging.getLogger(__name__)

from app.agents.state import AdEngineState, NEUTRAL_OVERRIDES
from app.agents.badge_engine import apply_badge_engine
from app.agents.design_loop import compose as design_compose
from app.agents.design_loop import concepts as design_concepts
from app.agents.design_loop.lint import lint_prompt
from app.cv_tools.vision_facts import analyze_product_image
from app.db.learning_store import top_attribute_combos
from app.llm.gemini import complete_json, is_live, stream_completion

# ---------------------------------------------------------------------------
# Dynamic Prompt Staging & Style Dictionaries
# ---------------------------------------------------------------------------

STYLE_STAGING_MAP = {
    "modern_minimalist": "refined modern minimalist staging with generous negative space, sleek neutral surface, and soft natural directional lighting (uncluttered, clean, elegant)",
    "luxury_editorial": "luxury editorial staging with elegant geometric plinths, rich tactile textures, and refined specular highlights",
    "cyberpunk_futuristic": "futuristic tech staging with sleek reflective dark planes, electric neon illumination, and atmospheric volumetric depth",
    "organic_nature": "organic botanical staging with natural earthy textures, soft dappled sunlight filtering through greenery, and organic elements",
    "retro_vintage": "nostalgic mid-century commercial staging with warm analog grain, rich vintage textures, and classic tungsten lighting",
}

ARCHETYPE_STAGING_MAP = {
    "pedestal_studio": "pedestal studio staging with luxury 3D geometric plinths and dramatic rim lighting",
    "dynamic_splash": "dynamic splash staging with suspended liquid droplets and energetic high-speed action",
    "sandwich_editorial": "editorial sandwich staging with floating dimensional layers and theatrical spotlighting",
    "standard": "sleek minimalist staging with clean balanced studio elevation",
}

STYLE_TYPOGRAPHY_MAP = {
    "modern_minimalist": "crisp modern grotesque sans-serif display typography with generous negative space surrounding it",
    "luxury_editorial": "sophisticated high-contrast editorial serif display typography",
    "cyberpunk_futuristic": "bold angular geometric cyber-tech display typography",
    "organic_nature": "warm organic botanical typography with soft crafted lettering",
    "retro_vintage": "classic retro slab-serif display typography with authentic vintage character",
}

COLOR_THEME_MAP = {
    "dark_moody_gold": "deep obsidian black with luminous warm gold rim lights and specular highlights",
    "monochrome_neon": "high-contrast monochrome with electric neon accent illumination",
    "warm_earthy": "warm terracotta, sage green, sand, and rich earthy clay",
    "vibrant_pastel": "soft aesthetic pastels of gentle lavender, peach, and mint",
    "electric_vibrant": "electric vibrant cyan, magenta, and saturated dynamic energy",
}

DEFAULT_STYLE_PALETTES = {
    "modern_minimalist": "clean monochrome and neutral tones with subtle natural accents",
    "luxury_editorial": "deep obsidian black with luminous warm gold rim lights and specular highlights",
    "cyberpunk_futuristic": "high-contrast monochrome with electric neon accent illumination",
    "organic_nature": "warm terracotta, sage green, sand, and rich earthy clay",
    "retro_vintage": "warm analog sepia, muted amber, rich ochre, and warm cream tones",
}


def _derive_dynamic_staging(
    arch: str,
    style_key: str,
    custom_directives: str = "",
) -> str:
    """Dynamically resolves the visual staging without forcing heavy plinths on minimalist styles."""
    arch_clean = (arch or "").strip().lower()
    if arch_clean in ARCHETYPE_STAGING_MAP and arch_clean != "auto":
        return ARCHETYPE_STAGING_MAP[arch_clean]

    if custom_directives and any(k in custom_directives.lower() for k in ["table", "surface", "backdrop", "podium", "plinth", "ice", "floating", "stage"]):
        # User specified a scene location directly
        return f"custom scene setting featuring {custom_directives.rstrip('., ')}"

    if style_key in STYLE_STAGING_MAP:
        return STYLE_STAGING_MAP[style_key]

    return "sleek minimalist staging with clean balanced studio elevation"


# REQ-3.2 AC1: the six research-backed advertising psychology angles.
# Step 0 (2026-11-04): restored as copy-as-data — Google Flow bakes the
# typography (spec amendment v1.1), so these strings feed the prompt text
# block, not a code-drawn layer.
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

    D-1: the model id comes from app/llm/gemini.py. D-10: failures surface
    via logging; none of this is allowed to fail a run.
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
) -> str:
    """Dynamic Prompt Architecture: Synthesizes user brief into a custom commercial prompt.

    Adapts staging, lighting, typography, and negative space to the specific aesthetic
    rather than forcing a rigid, boilerplate pedestal format.
    """
    # 0. Direct Passthrough if user input already contains structured sections
    if custom_directives and "• Primary Subject & Composition:" in custom_directives:
        return custom_directives.strip()

    # 1. Product Name & Reference Identification
    name_clean = (prod_name or "").strip()
    if not name_clean:
        name_clean = "the featured commercial product"

    if has_image_reference:
        subject_name = f"{name_clean} (using the uploaded reference product photo as the hero centerpiece)"
    else:
        subject_name = name_clean

    # 2. Style Key & Art Direction
    style_clean = (design_style or "").strip().lower()
    style_map = {
        "modern_minimalist": "Modern Minimalist",
        "luxury_editorial": "Luxury Editorial",
        "cyberpunk_futuristic": "Cyberpunk Futuristic",
        "organic_nature": "Organic Nature",
        "retro_vintage": "Retro Vintage",
    }
    if style_clean in style_map:
        style = style_map[style_clean]
    elif style_clean:
        style = style_clean.replace("_", " ").title()
    else:
        style = "Modern Commercial"

    # 3. Dynamic Visual Staging
    arch_clean = (archetype or "").strip().lower()
    visual_staging_archetype = _derive_dynamic_staging(arch_clean, style_clean, custom_directives)

    # 4. Description & USP
    desc_clean = (prod_desc or "").strip().rstrip(". ")
    if desc_clean:
        description_and_usp = f"{desc_clean}."
    else:
        description_and_usp = "Engineered with premium craftsmanship, distinctive design, and superior commercial appeal."

    # 5. Prompt Directives (Fine-tune directives tailored to aesthetic)
    directives_clean = (custom_directives or "").strip().rstrip("., ")
    if directives_clean:
        prompt_directives = f"{directives_clean}, razor-sharp focus, and atmospheric depth"
    elif style_clean == "modern_minimalist":
        prompt_directives = "soft natural directional studio lighting, razor-sharp focus, and clean negative space"
    elif style_clean == "luxury_editorial":
        prompt_directives = "pristine commercial studio lighting, razor-sharp focus, and atmospheric depth"
    else:
        prompt_directives = "pristine commercial studio lighting, razor-sharp focus, and atmospheric depth"

    # 6. Color Palette & Mood
    color_clean = (color_theme or "").strip().lower()
    if color_clean in COLOR_THEME_MAP:
        color_palette = COLOR_THEME_MAP[color_clean]
    elif color_clean:
        color_palette = color_clean.replace("_", " ")
    elif style_clean in DEFAULT_STYLE_PALETTES:
        color_palette = DEFAULT_STYLE_PALETTES[style_clean]
    else:
        color_palette = "harmonious commercial palette with complementary tonal balance"

    hex_clean = (custom_hex or "").strip()
    if hex_clean:
        if color_palette:
            color_palette = f"{color_palette} and custom brand accent {hex_clean}"
        else:
            color_palette = f"custom brand palette featuring {hex_clean} accent illumination"

    # 7. Mood & Vibe
    tags_list: list[str] = []
    if isinstance(mood_tags, list):
        tags_list = [str(t).strip() for t in mood_tags if str(t).strip()]
    elif isinstance(mood_tags, str) and mood_tags.strip():
        tags_list = [t.strip() for t in mood_tags.split(",") if t.strip()]

    if tags_list:
        mood_and_vibe = ", ".join(t.capitalize() for t in tags_list)
    elif style_clean == "modern_minimalist":
        mood_and_vibe = "Refined, Crisp, and Minimalist"
    elif style_clean == "cyberpunk_futuristic":
        mood_and_vibe = "Cutting-edge, Electric, and High-Tech"
    elif style_clean == "organic_nature":
        mood_and_vibe = "Pure, Natural, and Refreshing"
    else:
        mood_and_vibe = "Sophisticated, Premium, and Confident"

    # 8. Typography Layout & Aesthetic
    layout_clean = (copy_layout or "").strip().lower()
    layout_map = {
        "top_header": "top header zone",
        "bottom_banner": "bottom banner third",
        "split_side": "split side margin",
        "centered_hero": "perimeter surrounding the centered hero",
        "open_minimal": "wide open canvas perimeter",
    }
    typography_layout = layout_map.get(layout_clean, layout_clean.replace("_", " ") if layout_clean else "top header zone")

    offer_clean = (offer_obj or "").strip().rstrip(". ")
    if not offer_clean:
        offer_clean = f"INTRODUCING {name_clean.upper()}" if name_clean != "the featured commercial product" else "NEW ARRIVAL"

    # 9. Aspect Ratio
    aspect_clean = (aspect_ratio or "").strip() or "1:1"

    # 10. Assemble Dynamic Master Prompt
    return (
        f"A commercial advertising poster for {name_clean} featuring bold graphic design typography reading \"{offer_clean}\".\n\n"
        f"• Headline & Typography (Rendered on Poster):\n"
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
    cta_text: str = "",
    discount_tag: str = "",
    **kwargs,
) -> str:
    """Delegates to compile_prompt_from_sidebar_inputs using the active sidebar parameters."""
    offer_combined = offer_obj or campaign_goal or headline
    desc_combined = prod_desc or (intel or {}).get("core_usp", "") or subtext
    effective_custom_hex = custom_hex or ((palette or {}).get("accent_hex") if not color_theme else "")
    effective_mood = mood_tags if mood_tags else (tone_of_voice or (intel or {}).get("brand_tone", ""))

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
    )

    # If chat history is provided and live LLM is configured, dynamically refine prompt
    final_prompt = base_prompt
    if chat_history and len(chat_history) > 0 and is_live():
        chat_context = "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in chat_history])
        sys_prompt = (
            "You are an expert prompt engineer for commercial advertising. "
            "Your task is to refine a base image generation prompt based on the user's latest requests in the chat history.\n\n"
            "Here is the base prompt generated dynamically:\n"
            f"--- BASE PROMPT ---\n{base_prompt}\n--------------------\n\n"
            "Here is the chat history containing user requests:\n"
            f"--- CHAT HISTORY ---\n{chat_context}\n--------------------\n\n"
            "Return ONLY the refined prompt string, incorporating the user's latest desired changes or requests. Do not include markdown formatting or commentary."
        )
        try:
            refined = stream_completion("art_director", sys_prompt)
            if refined and refined.strip():
                final_prompt = refined.strip()
        except Exception as e:
            logger.warning("Failed to refine image prompt with chat history: %s", e)

    # Spec amendment v1.1 (2026-11-04): Google Flow bakes ALL typography — it
    # is the single text author. On the full-poster path the composer keeps a
    # coherent text block (headline / badge claim / CTA from the variant spec)
    # plus the named text-safe zone, stated in plain language.
    if is_full_poster:
        final_prompt = _append_poster_text_block(
            final_prompt,
            headline=headline,
            cta_text=cta_text,
            discount_tag=discount_tag,
            copy_layout=copy_layout,
        )
    return final_prompt


# ---------------------------------------------------------------------------
# Core Agent 2: Visual Art Director Agent
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Prompt Composer text block (spec amendment v1.1: Flow is the sole text author)
# ---------------------------------------------------------------------------

# The single-author typography block is owned by design_loop.compose; the
# aliases keep the historical call sites in this module stable.
from app.agents.design_loop.compose import (  # noqa: E402
    append_poster_text_block as _append_poster_text_block,
)
from app.agents.design_loop.compose import (  # noqa: E402,F401
    text_safe_zone_from_layout as _text_safe_zone_from_layout,
)


def _first_existing_product_image(state: AdEngineState) -> str:
    """The analyzer reads the CLEAN cutout first, then the raw upload.

    Returns the first path that exists on disk; empty string when none do
    (offline tests pass placeholder names — the analyzer is skipped then).
    """
    for key in ("clean_image_paths", "raw_image_paths"):
        for path in state.get(key) or []:
            if path and os.path.isfile(str(path)):
                return str(path)
    for key in ("clean_image_path", "raw_image_path"):
        path = state.get(key)
        if path and os.path.isfile(str(path)):
            return str(path)
    return ""


def run_art_director_agent(state: AdEngineState) -> AdEngineState:
    """Agent 2: Visual Art Director Agent.

    Synthesizes the 6-Angle Campaign Psychology Matrix (REQ-3.2) into
    ``state["variants"]`` while keeping ``variant_a_spec`` (Feature-focused)
    and ``variant_b_spec`` (Urgency/Offer-focused) populated for backward
    compatibility (contract D4).

    Step 0 (2026-11-04) restore-vs-supersede: the matrix, contract copy keys
    and badge binding are restored as copy-as-data — Google Flow bakes the
    typography (spec amendment v1.1), so these strings feed the prompt text
    block, not a code-drawn layer. The dynamic sidebar staging maps and the
    chat-history prompt refinement from the dynamic-prompt rewrite are kept.
    """
    intel = state.get("market_intelligence", {})
    palette = state.get("palette_data", {})
    prod_name = state.get("product_name", "Featured Product")
    offer_obj = state.get("offer_objective", "")

    # Archetype resolution (dynamic-prompt rewrite)
    arch_input = state.get("design_archetype") or state.get("staging_archetype")
    if arch_input and arch_input != "auto":
        resolved_arch = arch_input
    else:
        resolved_arch = "standard"

    # --- Six-angle psychology matrix (REQ-3.2, restored) ------------------- #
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

    # --- Prompt crafting (dynamic staging rewrite) ------------------------- #
    custom_directives = state.get("custom_prompt") or state.get("image_prompt", "")
    campaign_goal = str(state.get("campaign_goal") or "").strip()
    audience = str(state.get("audience") or "").strip()
    tone_of_voice = str(state.get("tone_of_voice") or "").strip()
    image_model = str(state.get("image_model") or "").strip().lower()

    poster_type = state.get("poster_type", "")
    design_style = state.get("design_style", "")
    color_theme = state.get("color_theme", "")
    custom_hex = state.get("custom_hex", "")
    copy_layout = state.get("copy_layout", "")
    mood_tags = state.get("mood_tags") or []
    aspect_ratio = state.get("aspect_ratio", "")

    has_ref_image = bool(
        state.get("raw_image_paths")
        or state.get("raw_image_path")
        or state.get("clean_image_paths")
        or state.get("clean_image_path")
    )
    is_google_flow = any(m in image_model for m in ["google/flow", "google-flow", "flow.google"])
    is_full_poster = is_google_flow or bool(has_ref_image and state.get("full_poster", True))

    # --- Product Vision Analyzer (design-reasoning loop, step 1) ----------- #
    # Hybrid CV + Gemini: deterministic facts from the actual photo, semantic
    # judgment only when a key is present. Never raises; absent/skipped when
    # no readable reference image exists.
    product_vision = None
    if has_ref_image:
        ref_path = _first_existing_product_image(state)
        if ref_path:
            try:
                product_vision = analyze_product_image(ref_path)
            except Exception:
                logger.warning("Vision analyzer failed; continuing without grounding.", exc_info=True)
                product_vision = None
            if product_vision:
                state["product_vision"] = product_vision

    # --- Design-reasoning loop (steps 2-4) --------------------------------- #
    # On the Flow full-poster path ONLY: concepts → filter → compose. The
    # structured template stays as the D-10 offline floor (locked decision).
    concept_block: dict | None = None
    if is_full_poster:
        try:
            # Advisory learning bias (step 8): top-scoring combos for this
            # category; a missing/broken store yields [] and biases nothing.
            try:
                learned_combos = top_attribute_combos(
                    design_concepts.detect_category(prod_name, state.get("product_description", ""))
                )
            except Exception:
                learned_combos = []
            concept_block = design_concepts.generate_and_select(
                product_name=prod_name,
                product_description=state.get("product_description", ""),
                intel=intel,
                palette_data=palette,
                seed_extra=f"{offer_obj}|{resolved_arch}",
                vision=product_vision,
                learned_combos=learned_combos or None,
            )
            state["design_concepts"] = concept_block
        except Exception:
            logger.warning("Concept pipeline failed; template floor stays.", exc_info=True)
            concept_block = None

    if concept_block and (concept_block.get("selected") or {}).get("A"):
        selected = concept_block["selected"]
        compose_kwargs = dict(
            product_name=prod_name,
            product_description=state.get("product_description", ""),
            aspect_ratio=aspect_ratio,
            has_reference_image=has_ref_image,
            custom_directives=custom_directives,
            vision=product_vision,
        )
        prompt_a = design_compose.compose_scene_prompt(
            selected["A"],
            headline=variant_a_spec.get("headline", ""),
            subtext=variant_a_spec.get("subtext", ""),
            cta_text=variant_a_spec.get("cta_text", ""),
            discount_tag=variant_a_spec.get("discount_tag", ""),
            **compose_kwargs,
        )
        if selected.get("B"):
            # B is the most divergent concept — never a reskin of A.
            prompt_b = design_compose.compose_scene_prompt(
                selected["B"],
                headline=variant_b_spec.get("headline", ""),
                subtext=variant_b_spec.get("subtext", ""),
                cta_text=variant_b_spec.get("cta_text", ""),
                discount_tag=variant_b_spec.get("discount_tag", ""),
                **compose_kwargs,
            )
        else:
            # Only one concept survived filtering: B falls back to its own
            # template-floor prompt so the two variants keep distinct looks.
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
                palette=palette,
                cta_text=variant_b_spec.get("cta_text", ""),
                discount_tag=variant_b_spec.get("discount_tag", ""),
            )
    else:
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
            palette=palette,
            cta_text=variant_a_spec.get("cta_text", ""),
            discount_tag=variant_a_spec.get("discount_tag", ""),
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
            palette=palette,
            cta_text=variant_b_spec.get("cta_text", ""),
            discount_tag=variant_b_spec.get("discount_tag", ""),
        )

    # Prompt Linter (design-reasoning loop, step 5): the linted prompt is the
    # only prompt Flow sees. Filler is stripped; the text block is validated
    # against the variant spec (Flow bakes the typography, amendment v1.1).
    lint_a = lint_prompt(prompt_a, variant_a_spec)
    lint_b = lint_prompt(prompt_b, variant_b_spec)
    for label, result in (("A", lint_a), ("B", lint_b)):
        if result.removed:
            logger.info("Prompt lint (variant %s) removed: %s", label, ", ".join(result.removed))
        for warning in result.warnings:
            logger.warning("Prompt lint (variant %s): %s", label, warning)

    variant_a_spec["image_prompt"] = lint_a.text
    variant_b_spec["image_prompt"] = lint_b.text

    active_var = state.get("active_variant", "A")
    state["image_prompt"] = lint_a.text if active_var == "A" else lint_b.text
    logger.info("Crafted commercial image prompt: %.90s...", state["image_prompt"])

    return state
