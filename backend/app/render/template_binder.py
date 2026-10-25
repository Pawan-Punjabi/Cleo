"""Template slot binder (ARCHITECTURE-render-v2.md §4.1).

Fills a :class:`~app.render.templates.TemplateSpec`'s manifest slots from the
variant spec / brand kit into the same element-dict shape ``layout_adapter``
produces today, then reuses the **existing** post-processing so the compliance
actuator (``_apply_layout_overrides``), brand-kit stamping
(``_stamp_brand_kit``) and the logo placement ladder (``_place_logo``) stay
single-sourced and are never forked.
"""

from __future__ import annotations

from app.canva_engine.layout_adapter import (
    _apply_disclaimer_override,
    _apply_layout_overrides,
    _place_logo,
    _stamp_brand_kit,
    get_aspect_ratio_dimensions,
)

# Per-ratio disclaimer defaults, mirroring layout_adapter so the two engines
# produce the same starting copy (a brand kit overrides the text).
_DEFAULT_DISCLAIMER = {
    "1:1": "*Terms & conditions apply. Limited time offer.",
    "9:16": "*T&C Apply. Tap to shop.",
    "16:9": "*Terms & conditions apply.",
    "A4": "*Print Disclaimer: Colors may vary in CMYK production.",
}

# Element font-size defaults by slot type (superseded by the actuator for the
# headline). These are starting hints only; the HTML path's readback owns the
# final geometry and the CSS owns the rendered size.
_FONT_SIZE = {
    "headline": 48,
    "subtext": 24,
    "badge": 20,
    "cta": 24,
    "disclaimer": 12,
}


def _slot_element(slot: dict, ratio: str, variant_spec: dict, canvas_w: int, canvas_h: int) -> dict:
    """One layout element dict per manifest slot (same shape as layout_adapter)."""
    slot_type = str(slot.get("type") or "")
    x = int(round(float(slot.get("x", 0.0)) * canvas_w))
    y = int(round(float(slot.get("y", 0.0)) * canvas_h))
    w = int(round(float(slot.get("w", 0.0)) * canvas_w))
    h = int(round(float(slot.get("h", 0.0)) * canvas_h))
    element: dict = {
        "id": slot.get("id"),
        "type": slot_type,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
    }

    gradient = variant_spec.get("bg_gradient") or ["#0f172a", "#1e293b"]
    if slot_type == "headline":
        element["text"] = variant_spec.get("headline", "")
        element["color"] = variant_spec.get("text_color", "#ffffff")
        element["font_size"] = _FONT_SIZE["headline"]
    elif slot_type == "subtext":
        element["text"] = variant_spec.get("subtext", "")
        element["color"] = variant_spec.get("accent_color", "#38bdf8")
        element["font_size"] = _FONT_SIZE["subtext"]
    elif slot_type == "badge":
        element["text"] = variant_spec.get("discount_tag", "")
        element["bg_color"] = variant_spec.get("accent_color", "#ef4444")
        element["color"] = "#ffffff"
        element["font_size"] = _FONT_SIZE["badge"]
    elif slot_type == "cta":
        element["text"] = variant_spec.get("cta_text", "")
        element["bg_color"] = variant_spec.get("text_color", "#38bdf8")
        element["color"] = gradient[0] if gradient else "#0f172a"
        element["font_size"] = _FONT_SIZE["cta"]
    elif slot_type == "disclaimer":
        element["text"] = _DEFAULT_DISCLAIMER.get(ratio, _DEFAULT_DISCLAIMER["1:1"])
        element["color"] = "#94a3b8"
        element["font_size"] = _FONT_SIZE["disclaimer"]
    # product / logo carry no text or font_size.
    return element


def build_elements(
    template,
    ratio: str,
    variant_spec: dict,
    brand_kit: dict | None = None,
) -> list[dict]:
    """One element dict per manifest slot (pre-post-processing)."""
    canvas_w, canvas_h = get_aspect_ratio_dimensions(ratio)
    return [
        _slot_element(slot, ratio, variant_spec, canvas_w, canvas_h)
        for slot in template.slots
    ]


def build_layout(
    template,
    ratio: str,
    variant_spec: dict,
    brand_kit: dict | None = None,
    product_bbox: dict | None = None,
    design_knobs: dict | None = None,
    disclaimer_text: str | None = None,
    require_logo: bool = False,
) -> dict:
    """Full layout dict for the HTML path, reusing layout_adapter's post-steps.

    Order (ARCH §5.3): build → layout_overrides → brand stamp → logo last →
    EP-15 per-campaign disclaimer override.
    """
    canvas_w, canvas_h = get_aspect_ratio_dimensions(ratio)
    gradient = variant_spec.get("bg_gradient") or ["#0f172a", "#1e293b"]
    layout: dict = {
        "aspect_ratio": ratio,
        "width": canvas_w,
        "height": canvas_h,
        "background_gradient": list(gradient),
        "elements": build_elements(template, ratio, variant_spec, brand_kit),
    }
    if design_knobs:
        layout["design_knobs"] = dict(design_knobs)

    layout = _apply_layout_overrides(layout, variant_spec, ratio)
    if brand_kit:
        _stamp_brand_kit(layout, brand_kit)
        _place_logo(layout, brand_kit, ratio, required=require_logo)
    _apply_disclaimer_override(layout, disclaimer_text)
    return layout
