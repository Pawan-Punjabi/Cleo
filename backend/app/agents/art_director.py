import copy
import json
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

from app.agents.state import AdEngineState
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
                return refined.strip()
        except Exception as e:
            logger.warning("Failed to refine image prompt with chat history: %s", e)

    return base_prompt


# ---------------------------------------------------------------------------
# Core Agent 2: Visual Art Director Agent
# ---------------------------------------------------------------------------

def run_art_director_agent(state: AdEngineState) -> AdEngineState:
    """Agent 2: Visual Art Director Agent."""
    intel = state.get("market_intelligence", {})
    palette = state.get("palette_data", {})
    prod_name = state.get("product_name", "Featured Product")
    raw_objective = state.get("offer_objective", "")

    # Archetype resolution
    arch_input = state.get("design_archetype") or state.get("staging_archetype")
    if arch_input and arch_input != "auto":
        resolved_arch = arch_input
    else:
        resolved_arch = "standard"

    variant_a_spec = {
        "headline": f"Experience {prod_name}",
        "subtext": intel.get("core_usp", "Engineered for maximum performance and everyday reliability."),
        "cta_text": "Shop Now",
        "badge_text": "Best Seller",
        "layout_style": "minimal_editorial",
    }
    variant_b_spec = {
        "headline": f"The New Standard in {prod_name}",
        "subtext": intel.get("core_usp", "Designed for those who demand excellence."),
        "cta_text": "Discover More",
        "badge_text": "Limited Edition",
        "layout_style": "bold_commercial",
    }

    state["variant_a_spec"] = variant_a_spec
    state["variant_b_spec"] = variant_b_spec

    offer_obj = state.get("offer_objective", "")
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
    )

    variant_a_spec["image_prompt"] = prompt_a
    variant_b_spec["image_prompt"] = prompt_b

    active_var = state.get("active_variant", "A")
    state["image_prompt"] = prompt_a if active_var == "A" else prompt_b
    logger.info("Crafted commercial image prompt: %.90s...", state["image_prompt"])

    return state
