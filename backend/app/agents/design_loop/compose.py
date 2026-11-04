"""Prompt Composer (design-reasoning loop, step 4).

Turns the selected concept into ONE natural-language scene paragraph — where
the product sits, what surrounds it, light direction and color, camera angle,
the reserved text-safe zone — plus the single-author typography block
(spec amendment v1.1: Flow bakes ALL text).

Locked decision: the scene composer replaces the structured template on the
**Flow full-poster path only** (both chat and sync routes). The structured
template stays as the D-10 offline floor when Flow is unavailable.
"""

from __future__ import annotations


def text_safe_zone_from_layout(copy_layout: str) -> str:
    """Map the sidebar copy-layout choice to the plain-language text-safe zone."""
    zone_map = {
        "top_header": "the upper area",
        "bottom_banner": "the lower third",
        "split_side": "one side margin",
        "centered_hero": "the border areas around the centered product",
        "open_minimal": "the wide outer border areas",
    }
    return zone_map.get(
        (copy_layout or "").strip().lower(),
        "the upper area",
    )


def append_poster_text_block(
    base_prompt: str,
    *,
    headline: str = "",
    cta_text: str = "",
    discount_tag: str = "",
    copy_layout: str = "",
) -> str:
    """Append the single-author typography block to a Flow scene prompt.

    Google Flow bakes all text (amendment v1.1). This block states exactly
    which words belong on the poster and where they sit — Flow renders them;
    the code layer never draws text on top.
    """
    zone = text_safe_zone_from_layout(copy_layout)
    headline_clean = str(headline or "").strip()
    claim_clean = str(discount_tag or "").strip()
    cta_clean = str(cta_text or "").strip()

    parts: list[str] = []
    if headline_clean:
        parts.append(f'bold display headline "{headline_clean}"')
    if claim_clean:
        parts.append(f'a promotional badge claim reading "{claim_clean}"')
    if cta_clean:
        parts.append(f'a call-to-action button "{cta_clean}"')

    if parts:
        block = (
            "Render the integrated poster typography exactly: "
            + ", ".join(parts)
            + f", typeset in {zone} of the poster, with the surrounding staging "
            "kept clear for the scene composition."
        )
    else:
        block = (
            f"Integrated poster typography is typeset in {zone} of the poster, "
            "with the surrounding staging kept clear for the scene composition."
        )
    return f"{base_prompt}\n\n{block}"


def compose_scene_prompt(
    concept: dict,
    *,
    product_name: str,
    product_description: str = "",
    headline: str = "",
    subtext: str = "",
    cta_text: str = "",
    discount_tag: str = "",
    aspect_ratio: str = "1:1",
    has_reference_image: bool = False,
    custom_directives: str = "",
    vision: dict | None = None,
) -> str:
    """One concept → one natural-language scene paragraph + text block.

    Plain scene description, never a keyword list: where the product sits,
    what surrounds it, light direction and color, camera angle, and which
    area stays clean for the typography. ``vision`` (Phase D analyzer facts)
    adds a grounding sentence so the scene respects the actual photo.
    """
    concept = concept or {}
    product = str(product_name or "the featured product").strip()
    reference = (
        " (using the uploaded reference product photo as the hero centerpiece)"
        if has_reference_image
        else ""
    )
    desc = str(product_description or "").strip().rstrip(". ")
    usp_clause = f" {desc}." if desc else ""

    zone_text = {
        "top-left": "the top-left area",
        "top-right": "the top-right area",
        "bottom-third": "the bottom third",
        "left-margin": "the left margin",
        "right-margin": "the right margin",
    }.get(str(concept.get("negative_space_zone") or "").strip().lower(), "the upper area")

    scene = str(concept.get("scene") or f"{product} on a clean studio pedestal").strip()
    camera = str(concept.get("camera") or "an eye-level hero shot").strip()
    lighting = str(concept.get("lighting") or "soft diffused daylight").strip()
    grade = str(concept.get("color_grade") or "a clean neutral color grade").strip()
    mood = str(concept.get("mood") or "calm and premium").strip()

    sentences = [
        f"A commercial advertising poster scene for {product}{reference}: {scene}.",
        f"Shot as {camera}, with {lighting} and {grade}.",
        f"The overall mood is {mood}.{usp_clause}",
        f"Keep {zone_text} of the frame completely clean and uncluttered as the "
        "reserved text-safe zone — no objects, props or shadows compete with it.",
    ]
    directives = str(custom_directives or "").strip().rstrip(". ")
    if directives:
        sentences.append(f"Honor these creative directives: {directives}.")

    # Phase D: hybrid vision grounding — the scene respects the actual photo.
    vision_digest = str((vision or {}).get("vision_digest") or "").strip().rstrip(".")
    if vision_digest:
        sentences.append(
            f"Ground the product as shown in the reference photo: {vision_digest}."
        )

    base = " ".join(sentences)
    return append_poster_text_block(
        base,
        headline=headline,
        cta_text=cta_text,
        discount_tag=discount_tag,
    )
