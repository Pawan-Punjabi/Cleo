"""Responsive layout adaptation + Brand Kit stamping (REQ-9, ARCH §8.1)."""

from __future__ import annotations

from PIL import Image

from app.cv_tools.collision_math import check_aabb_intersection, check_platform_safe_zones
from app.cv_tools.typography_engine import canonical_family_key

# ---------------------------------------------------------------------------
# Phase-1 staging: known archetype identifiers.
# ---------------------------------------------------------------------------
_STAGING_ARCHETYPES = frozenset({
    "sandwich_editorial",
    "pedestal_studio",
    "dynamic_splash",
})

# EP-15 REQ-15.6: per-campaign disclaimer override, clamped to the same bound
# the brand-kit API enforces (routes_brand._MAX_DISCLAIMER_CHARS).
DISCLAIMER_LIMIT = 300


def _apply_layout_overrides(layout: dict, variant_spec: dict, aspect_ratio: str) -> dict:
    """Apply the closed-loop ``layout_overrides`` actuator dict (REQ-5.3 AC2).

    Reads ``variant_spec["layout_overrides"]`` (defaults 1.0 / 0 / False / None
    when the key is absent) and transforms the freshly computed layout:

    * ``headline_font_scale``  — multiplies the headline font size (0.50..1.00),
      which re-triggers greenhouse-free greedy word-wrap in the renderer.
    * ``headline_y_offset_px`` — vertically translates the headline (and its
      subtext, to preserve vertical rhythm) without stretching the box.
    * ``clamp_right_rail``     — clamps max X of 9:16 elements to width * 0.82
      so copy/badges cannot overlap the mobile action right-rail.
    * ``enforce_text_color_hex`` — replaces the text color for all Pillow text
      renders sitting on the gradient (headline/subtext/disclaimer).
    """
    overrides = variant_spec.get("layout_overrides") or {}
    font_scale = float(overrides.get("headline_font_scale", 1.0) or 1.0)
    font_scale = max(0.50, min(1.00, font_scale))
    y_offset = int(overrides.get("headline_y_offset_px", 0) or 0)
    y_offset = max(-200, min(200, y_offset))
    clamp_right = bool(overrides.get("clamp_right_rail", False))
    forced_color = overrides.get("enforce_text_color_hex")

    canvas_w, canvas_h = layout["width"], layout["height"]
    rail_max_x = int(canvas_w * 0.82)

    for el in layout.get("elements", []):
        el_type = el.get("type")
        if el_type == "headline":
            if font_scale != 1.0:
                effective_headline_size = max(10, int(el.get("font_size", 48) * font_scale))
                el["font_size"] = effective_headline_size
            if y_offset:
                el["y"] = int(el.get("y", 0) + y_offset)
        elif el_type == "subtext":
            if y_offset:
                el["y"] = int(el.get("y", 0) + y_offset)
        if forced_color and el_type in ("headline", "subtext", "disclaimer"):
            el["color"] = forced_color
        if clamp_right and aspect_ratio == "9:16" and el_type in (
            "headline", "subtext", "badge", "cta", "disclaimer"
        ):
            max_width = rail_max_x - int(el.get("x", 0))
            if max_width > 20 and el.get("w", 0) > max_width:
                el["w"] = max_width

    return layout


def get_aspect_ratio_dimensions(aspect_ratio: str) -> tuple[int, int]:
    mapping = {
        "1:1": (1080, 1080),
        "4:3": (1440, 1080),
        "3:4": (1080, 1440),
        "4:5": (1080, 1350),
        "9:16": (1080, 1920),
        "16:9": (1920, 1080),
        "2:3": (1080, 1620),
        "11:17": (1100, 1700),
        "A4": (1240, 1754),
    }
    return mapping.get(aspect_ratio, (1080, 1080))

def adapt_layout_for_aspect_ratio(
    variant_spec: dict,
    aspect_ratio: str,
    product_bbox: dict,
    brand_kit: dict | None = None,
    *,
    disclaimer_text: str | None = None,
    require_logo: bool = False,
) -> dict:
    """
    Dynamically repositions product, text, badges, and background elements
    for specified aspect ratio without simple stretching.
    """
    canvas_w, canvas_h = get_aspect_ratio_dimensions(aspect_ratio)
    gaze_dir = product_bbox.get("gaze_direction", "center")
    
    headline_str = str(variant_spec.get("headline") or "").strip()
    subtext_str = str(variant_spec.get("subtext") or "").strip()
    if subtext_str and headline_str and subtext_str.lower() == headline_str.lower():
        subtext_str = "Engineered for peak performance & style."

    kicker_str = str(variant_spec.get("kicker") or "").strip().upper()
    font_family = variant_spec.get("font_family", "plus_jakarta_sans")
    copy_layout = str(variant_spec.get("copy_layout") or "").strip().lower()

    text_color = variant_spec.get("text_color") or "#ffffff"
    accent_color = variant_spec.get("accent_color") or "#38bdf8"
    bg_gradient = variant_spec.get("bg_gradient") or ["#0f172a", "#1e293b"]
    cta_text = str(variant_spec.get("cta_text") or "SHOP NOW").strip()
    discount_tag = str(variant_spec.get("discount_tag") or "SPECIAL OFFER").strip()

    elements = []
    
    if aspect_ratio == "1:1":
        # Square: Side-by-side or stacked central layout
        if gaze_dir == "left":
            # Headline on left, Product on right
            headline_dict = {
                "id": "headline",
                "type": "headline",
                "text": headline_str,
                "x": int(canvas_w * 0.08),
                "y": int(canvas_h * 0.18),
                "w": int(canvas_w * 0.45),
                "h": int(canvas_h * 0.22),
                "font_size": 48,
                "color": text_color,
                "font_family": font_family,
            }
            if kicker_str:
                headline_dict["kicker"] = kicker_str
            elements.append(headline_dict)
            elements.append({
                "id": "subtext",
                "type": "subtext",
                "text": subtext_str,
                "x": int(canvas_w * 0.08),
                "y": int(canvas_h * 0.42),
                "w": int(canvas_w * 0.45),
                "h": int(canvas_h * 0.15),
                "font_size": 24,
                "color": accent_color,
                "font_family": font_family,
            })
            elements.append({
                "id": "product",
                "type": "product",
                "x": int(canvas_w * 0.50),
                "y": int(canvas_h * 0.20),
                "w": int(canvas_w * 0.42),
                "h": int(canvas_h * 0.55)
            })
        else:
            # Centered or right headline
            elements.append({
                "id": "product",
                "type": "product",
                "x": int(canvas_w * 0.08),
                "y": int(canvas_h * 0.20),
                "w": int(canvas_w * 0.45),
                "h": int(canvas_h * 0.55)
            })
            headline_dict = {
                "id": "headline",
                "type": "headline",
                "text": headline_str,
                "x": int(canvas_w * 0.52),
                "y": int(canvas_h * 0.22),
                "w": int(canvas_w * 0.40),
                "h": int(canvas_h * 0.22),
                "font_size": 48,
                "color": text_color,
                "font_family": font_family,
            }
            if kicker_str:
                headline_dict["kicker"] = kicker_str
            elements.append(headline_dict)
            elements.append({
                "id": "subtext",
                "type": "subtext",
                "text": subtext_str,
                "x": int(canvas_w * 0.52),
                "y": int(canvas_h * 0.45),
                "w": int(canvas_w * 0.40),
                "h": int(canvas_h * 0.15),
                "font_size": 24,
                "color": accent_color,
                "font_family": font_family,
            })

        # Discount badge
        elements.append({
            "id": "badge",
            "type": "badge",
            "text": discount_tag,
            "x": int(canvas_w * 0.08),
            "y": int(canvas_h * 0.75),
            "w": int(canvas_w * 0.30),
            "h": int(canvas_h * 0.08),
            "bg_color": accent_color,
            "color": "#ffffff"
        })
        # CTA Button
        elements.append({
            "id": "cta",
            "type": "cta",
            "text": cta_text,
            "x": int(canvas_w * 0.52),
            "y": int(canvas_h * 0.75),
            "w": int(canvas_w * 0.40),
            "h": int(canvas_h * 0.09),
            "bg_color": text_color,
            "color": bg_gradient[0]
        })
        # Legal disclaimer
        elements.append({
            "id": "disclaimer",
            "type": "disclaimer",
            "text": "*Terms & conditions apply. Limited time offer.",
            "x": int(canvas_w * 0.08),
            "y": int(canvas_h * 0.90),
            "w": int(canvas_w * 0.84),
            "h": int(canvas_h * 0.04),
            "font_size": 12,
            "color": "#94a3b8",
            "font_family": font_family,
        })

    elif aspect_ratio == "9:16":
        # Story / Reels Vertical layout (Stacked with top header safe margin & bottom CTA safe margin)
        headline_dict = {
            "id": "headline",
            "type": "headline",
            "text": headline_str,
            "x": int(canvas_w * 0.10),
            "y": int(canvas_h * 0.16),
            "w": int(canvas_w * 0.80),
            "h": int(canvas_h * 0.14),
            "font_size": 56,
            "color": text_color,
            "font_family": font_family,
        }
        if kicker_str:
            headline_dict["kicker"] = kicker_str
        elements.append(headline_dict)
        elements.append({
            "id": "subtext",
            "type": "subtext",
            "text": subtext_str,
            "x": int(canvas_w * 0.10),
            "y": int(canvas_h * 0.30),
            "w": int(canvas_w * 0.80),
            "h": int(canvas_h * 0.08),
            "font_size": 28,
            "color": accent_color,
            "font_family": font_family,
        })
        elements.append({
            "id": "product",
            "type": "product",
            "x": int(canvas_w * 0.15),
            "y": int(canvas_h * 0.40),
            "w": int(canvas_w * 0.70),
            "h": int(canvas_h * 0.32)
        })
        elements.append({
            "id": "badge",
            "type": "badge",
            "text": discount_tag,
            "x": int(canvas_w * 0.10),
            "y": int(canvas_h * 0.73),
            "w": int(canvas_w * 0.35),
            "h": int(canvas_h * 0.05),
            "bg_color": accent_color,
            "color": "#ffffff"
        })
        elements.append({
            "id": "cta",
            "type": "cta",
            "text": cta_text,
            "x": int(canvas_w * 0.48),
            "y": int(canvas_h * 0.73),
            "w": int(canvas_w * 0.34),
            "h": int(canvas_h * 0.05),
            "bg_color": text_color,
            "color": bg_gradient[0]
        })
        elements.append({
            "id": "disclaimer",
            "type": "disclaimer",
            "text": "*T&C Apply. Tap to shop.",
            "x": int(canvas_w * 0.10),
            "y": int(canvas_h * 0.77),
            "w": int(canvas_w * 0.72),
            "h": int(canvas_h * 0.02),
            "font_size": 12,
            "color": "#94a3b8",
            "font_family": font_family,
        })

    elif aspect_ratio in ("16:9", "4:3"):
        # Landscape Web Banner (Horizontal Spread)
        headline_dict = {
            "id": "headline",
            "type": "headline",
            "text": headline_str,
            "x": int(canvas_w * 0.06),
            "y": int(canvas_h * 0.20),
            "w": int(canvas_w * 0.50),
            "h": int(canvas_h * 0.25),
            "font_size": 44,
            "color": text_color,
            "font_family": font_family,
        }
        if kicker_str:
            headline_dict["kicker"] = kicker_str
        elements.append(headline_dict)
        elements.append({
            "id": "subtext",
            "type": "subtext",
            "text": subtext_str,
            "x": int(canvas_w * 0.06),
            "y": int(canvas_h * 0.46),
            "w": int(canvas_w * 0.50),
            "h": int(canvas_h * 0.15),
            "font_size": 22,
            "color": accent_color,
            "font_family": font_family,
        })
        elements.append({
            "id": "product",
            "type": "product",
            "x": int(canvas_w * 0.60),
            "y": int(canvas_h * 0.15),
            "w": int(canvas_w * 0.35),
            "h": int(canvas_h * 0.70)
        })
        elements.append({
            "id": "badge",
            "type": "badge",
            "text": discount_tag,
            "x": int(canvas_w * 0.06),
            "y": int(canvas_h * 0.68),
            "w": int(canvas_w * 0.22),
            "h": int(canvas_h * 0.12),
            "bg_color": accent_color,
            "color": "#ffffff"
        })
        elements.append({
            "id": "cta",
            "type": "cta",
            "text": cta_text,
            "x": int(canvas_w * 0.30),
            "y": int(canvas_h * 0.68),
            "w": int(canvas_w * 0.26),
            "h": int(canvas_h * 0.12),
            "bg_color": text_color,
            "color": bg_gradient[0]
        })
        elements.append({
            "id": "disclaimer",
            "type": "disclaimer",
            "text": "*Terms & conditions apply.",
            "x": int(canvas_w * 0.06),
            "y": int(canvas_h * 0.85),
            "w": int(canvas_w * 0.50),
            "h": int(canvas_h * 0.05),
            "font_size": 12,
            "color": "#94a3b8",
            "font_family": font_family,
        })

    else:
        # A4 Print / Portrait (and 4:5, 2:3, 11:17)
        headline_dict = {
            "id": "headline",
            "type": "headline",
            "text": headline_str,
            "x": int(canvas_w * 0.08),
            "y": int(canvas_h * 0.12),
            "w": int(canvas_w * 0.84),
            "h": int(canvas_h * 0.12),
            "font_size": 52,
            "color": text_color,
            "font_family": font_family,
        }
        if kicker_str:
            headline_dict["kicker"] = kicker_str
        elements.append(headline_dict)
        elements.append({
            "id": "product",
            "type": "product",
            "x": int(canvas_w * 0.15),
            "y": int(canvas_h * 0.26),
            "w": int(canvas_w * 0.70),
            "h": int(canvas_h * 0.42)
        })
        elements.append({
            "id": "subtext",
            "type": "subtext",
            "text": subtext_str,
            "x": int(canvas_w * 0.08),
            "y": int(canvas_h * 0.70),
            "w": int(canvas_w * 0.84),
            "h": int(canvas_h * 0.08),
            "font_size": 26,
            "color": accent_color,
            "font_family": font_family,
        })
        elements.append({
            "id": "badge",
            "type": "badge",
            "text": discount_tag,
            "x": int(canvas_w * 0.08),
            "y": int(canvas_h * 0.80),
            "w": int(canvas_w * 0.40),
            "h": int(canvas_h * 0.06),
            "bg_color": accent_color,
            "color": "#ffffff"
        })
        elements.append({
            "id": "cta",
            "type": "cta",
            "text": cta_text,
            "x": int(canvas_w * 0.52),
            "y": int(canvas_h * 0.80),
            "w": int(canvas_w * 0.40),
            "h": int(canvas_h * 0.06),
            "bg_color": text_color,
            "color": bg_gradient[0]
        })
        elements.append({
            "id": "disclaimer",
            "type": "disclaimer",
            "text": "*Print Disclaimer: Colors may vary in CMYK production.",
            "x": int(canvas_w * 0.08),
            "y": int(canvas_h * 0.88),
            "w": int(canvas_w * 0.84),
            "h": int(canvas_h * 0.04),
            "font_size": 12,
            "color": "#94a3b8",
            "font_family": font_family,
        })

    # Apply bottom_banner layout adaptation if explicitly chosen
    if copy_layout == "bottom_banner":
        for el in elements:
            el_type = el.get("type")
            if el_type == "headline":
                el["y"] = int(canvas_h * 0.59)
                el["x"] = int(canvas_w * 0.08)
                el["w"] = int(canvas_w * 0.84)
            elif el_type == "subtext":
                el["y"] = int(canvas_h * 0.72)
                el["x"] = int(canvas_w * 0.08)
                el["w"] = int(canvas_w * 0.84)
            elif el_type == "badge":
                el["y"] = int(canvas_h * 0.82)
                el["x"] = int(canvas_w * 0.08)
            elif el_type == "cta":
                el["y"] = int(canvas_h * 0.82)
                el["x"] = int(canvas_w * 0.52)
            elif el_type == "disclaimer":
                el["y"] = int(canvas_h * 0.92)
            elif el_type == "product":
                el["y"] = int(canvas_h * 0.08)
                el["h"] = int(canvas_h * 0.44)

    # Ensure all elements have font_family stamped
    for el in elements:
        if "font_family" not in el:
            el["font_family"] = font_family

    layout_dict = _apply_layout_overrides(
        {
            "aspect_ratio": aspect_ratio,
            "width": canvas_w,
            "height": canvas_h,
            "background_gradient": bg_gradient,
            "elements": elements,
            "copy_layout": copy_layout,
        },
        variant_spec,
        aspect_ratio,
    )

    # Phase-1: insert depth staging elements (spotlight / behind_headline / podium)
    # BEFORE the product element so the renderer draws them underneath it.
    _inject_staging_elements(layout_dict["elements"], variant_spec, canvas_w, canvas_h)

    if brand_kit:
        # Order of operations (ARCH §8.1): overrides (above) -> brand stamp
        # (disclaimer text + font_family) -> logo placement LAST, so an
        # actuator-moved headline is respected and never displaced by the
        # watermark.
        _stamp_brand_kit(layout_dict, brand_kit)
        _place_logo(layout_dict, brand_kit, aspect_ratio, required=require_logo)

    # EP-15 REQ-15.6 AC2: the campaign disclaimer wins over the brand kit's
    # default (applied after the stamp so it cannot be overwritten).
    _apply_disclaimer_override(layout_dict, disclaimer_text)

    return layout_dict


def _apply_disclaimer_override(layout: dict, disclaimer_text: str | None) -> None:
    """Pin an explicit per-campaign disclaimer to every disclaimer element.

    ``None``/blank is a no-op, so absent input preserves the per-ratio default
    (unbranded) or the brand kit's ``default_disclaimer`` (branded).
    """
    value = str(disclaimer_text or "").strip()
    if not value:
        return
    value = value[:DISCLAIMER_LIMIT].rstrip()
    for el in layout.get("elements", []):
        if el.get("type") == "disclaimer":
            el["text"] = value


def _stamp_brand_kit(layout: dict, brand_kit: dict) -> None:
    """Pin kit disclaimer text + stamp kit font family (REQ-9.1 AC3/AC4).

    Per-ratio disclaimer boxes are untouched; only the text changes when the
    kit carries a non-empty ``default_disclaimer``. ``badge``/``cta`` keep
    Plus Jakarta Sans by design (chips stay legible under any brand font).
    """
    font_key = canonical_family_key(brand_kit.get("font_family_preference"))
    disclaimer_text = (brand_kit.get("default_disclaimer") or "").strip()
    for el in layout.get("elements", []):
        el_type = el.get("type")
        if el_type == "disclaimer" and disclaimer_text:
            el["text"] = disclaimer_text
        if font_key and el_type in ("headline", "subtext", "disclaimer"):
            el["font_family"] = font_key


def _place_logo(
    layout: dict,
    brand_kit: dict,
    aspect_ratio: str,
    *,
    required: bool = False,
) -> None:
    """Watermark placement ladder (REQ-9.2, ARCH §8.1).

    ``required`` is the EP-15 REQ-15.6 ``require_logo`` signal. Today the pass
    already runs whenever a kit carries a ``logo_path``; the flag therefore
    only documents the caller's intent (there is no logo asset to place without
    a kit, so an unbranded run still renders no logo).

    Scale s = min(0.12·W/nat_w, 0.06·H/nat_h) — uniform, smaller logos are
    never upscaled. Candidates top-left → top-right inside the safe box (+
    20 px padding); a candidate is taken only if wholly free of every other
    element. Ladder: TL → TR at full scale → TL → TR at 50% → skip (no logo
    element; the renderer no-ops). The renderer draws it later.
    """
    logo_path = brand_kit.get("logo_path")
    if not logo_path:
        return
    try:
        with Image.open(logo_path) as img:
            nat_w, nat_h = img.size
    except Exception:
        # Missing/unreadable logo: no logo element; renderer must never
        # raise either.
        return
    if nat_w <= 0 or nat_h <= 0:
        return

    canvas_w = int(layout["width"])
    canvas_h = int(layout["height"])
    # Cap at 1.0: a logo smaller than the box renders at its natural size —
    # never upscaled (REQ-9.2 "smaller logos are never upscaled", ARCH §8.1).
    # The 50% shrine fallback below still applies.
    scale = min(1.0, 0.12 * canvas_w / nat_w, 0.06 * canvas_h / nat_h)
    full_w = int(nat_w * scale)
    full_h = int(nat_h * scale)
    if full_w <= 0 or full_h <= 0:
        return

    safe = check_platform_safe_zones([], aspect_ratio, canvas_w, canvas_h)["safe_bounds"]
    min_x = safe["min_x"] + 20
    min_y = safe["min_y"] + 20

    # The right edge steps left to the 9:16 rail band limit only when the box
    # actually crosses that Y-band; at the top of the canvas (where the logo
    # sits) it is the plain safe max_x.
    rail_top, rail_bottom = canvas_h * 0.40, canvas_h * 0.80
    max_x_eff = int(canvas_w * 0.82) if (min_y + full_h) > rail_top and min_y < rail_bottom else safe["max_x"]
    max_y_eff = safe["max_y"]

    elements = layout.get("elements", [])

    def _try(size_w: int, size_h: int) -> bool:
        candidates: list[dict] = []
        top_left = {"x": min_x, "y": min_y, "w": size_w, "h": size_h}
        candidates.append(top_left)
        top_right = {
            "x": max_x_eff - 20 - size_w,
            "y": min_y,
            "w": size_w,
            "h": size_h,
        }
        candidates.append(top_right)
        for box in candidates:
            if box["x"] < min_x or box["y"] < min_y:
                continue
            if box["x"] + box["w"] > max_x_eff or box["y"] + box["h"] > max_y_eff:
                continue
            if any(check_aabb_intersection(box, el) for el in elements):
                continue
            elements.append(
                {
                    "id": "logo",
                    "type": "logo",
                    "x": box["x"],
                    "y": box["y"],
                    "w": box["w"],
                    "h": box["h"],
                }
            )
            return True
        return False

    # Ladder: full scale TL → TR, then 50% TL → TR, else skip.
    if not _try(full_w, full_h):
        _try(max(1, full_w // 2), max(1, full_h // 2))


# ---------------------------------------------------------------------------
# Phase-1: Multi-layer depth staging injector
# ---------------------------------------------------------------------------

def _inject_staging_elements(
    elements: list,
    variant_spec: dict,
    canvas_w: int,
    canvas_h: int,
) -> None:
    """Insert staging depth-layer elements into ``elements`` in-place.

    Rendering order enforced by position in the list:
      [0..N-1]  background helpers already present (headline, subtext …)
      [prod_idx-3] spotlight  → widening light cone from top
      [prod_idx-2] behind_headline → giant display word
      [prod_idx-1] podium     → 3-D platform base (pedestal only)
      [prod_idx]   product    → hero product cutout  (already present)
      [prod_idx+1..] badges / cta / disclaimer  (already present)

    The routine is a no-op for ``staging_archetype == "standard"`` and when
    no product element is found, so all existing tests pass unmodified.
    """
    archetype = variant_spec.get("staging_archetype", "standard")
    if archetype not in _STAGING_ARCHETYPES:
        return

    hero_word   = str(variant_spec.get("hero_word") or "").strip().upper()
    accent      = variant_spec.get("accent_color", "#38bdf8")
    bg_gradient = variant_spec.get("bg_gradient", ["#0f172a", "#1e293b"])
    bg0         = bg_gradient[0] if bg_gradient else "#0f172a"

    # Locate the product element.
    prod_idx = next(
        (i for i, el in enumerate(elements) if el.get("type") == "product"),
        None,
    )
    if prod_idx is None:
        return

    prod_el = elements[prod_idx]
    prod_cx = prod_el["x"] + prod_el["w"] // 2
    prod_cy = prod_el["y"] + prod_el["h"] // 2
    staging: list[dict] = []

    # -------------------------------------------------------------------
    # 1. Spotlight cone (all archetypes except "standard")
    # -------------------------------------------------------------------
    staging.append({
        "id":      "spotlight",
        "type":    "spotlight",
        # Cone tip starts above the canvas centre-top.
        "cx":      prod_cx,
        "cy":      0,
        # Cone widens to cover the product area.
        "bottom_y": prod_el["y"] + prod_el["h"],
        "radius":  int(canvas_w * 0.55),
        # Stronger for the pedestal (studio lighting feel).
        "intensity": 55 if archetype == "pedestal_studio" else 38,
    })

    # -------------------------------------------------------------------
    # 2. Behind-headline (sandwich_editorial and dynamic_splash)
    # -------------------------------------------------------------------
    if archetype in ("sandwich_editorial", "dynamic_splash") and hero_word:
        # Compute a font size that fills ~80 % of the canvas width
        # (the renderer auto-scales within the box, so we give it a large
        # bounding box and a matching font_size hint).
        bh_font_size = int(canvas_h * 0.42)
        bh_w         = int(canvas_w * 0.92)
        bh_h         = int(canvas_h * 0.55)
        bh_x         = int((canvas_w - bh_w) / 2)
        # Vertically centre over the product.
        bh_y         = max(0, prod_cy - bh_h // 2)

        staging.append({
            "id":        "behind_headline",
            "type":      "behind_headline",
            "text":      hero_word,
            "x":         bh_x,
            "y":         bh_y,
            "w":         bh_w,
            "h":         bh_h,
            "font_size": bh_font_size,
            "color":     accent,
            # dynamic_splash and sandwich_editorial get subtle luxury watermark opacity
            "opacity":   0.07 if archetype == "dynamic_splash" else 0.05,
        })

    # -------------------------------------------------------------------
    # 3. Procedural podium (pedestal_studio only)
    # -------------------------------------------------------------------
    if archetype == "pedestal_studio":
        # Sit the podium just below the product's bottom edge.
        pod_w = int(prod_el["w"] * 0.80)
        pod_h = int(canvas_h * 0.14)
        pod_x = prod_el["x"] + (prod_el["w"] - pod_w) // 2
        # Overlap the product bottom slightly so it looks "seated" on top.
        pod_y = prod_el["y"] + prod_el["h"] - int(pod_h * 0.18)

        staging.append({
            "id":           "podium",
            "type":         "podium",
            "x":            pod_x,
            "y":            pod_y,
            "w":            pod_w,
            "h":            pod_h,
            "accent_color": accent,
            "base_color":   bg0,
        })

    # Insert all staging elements directly before the product element.
    for offset, el in enumerate(staging):
        elements.insert(prod_idx + offset, el)
