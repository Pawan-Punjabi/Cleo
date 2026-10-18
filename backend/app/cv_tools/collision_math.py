def check_aabb_intersection(boxA: dict, boxB: dict) -> bool:
    """
    Checks if boxA intersects boxB in 2D space.
    Boxes format: {"x": int, "y": int, "w": int, "h": int}
    """
    ax1, ay1 = boxA["x"], boxA["y"]
    ax2, ay2 = ax1 + boxA["w"], ay1 + boxA["h"]
    
    bx1, by1 = boxB["x"], boxB["y"]
    bx2, by2 = bx1 + boxB["w"], by1 + boxB["h"]
    
    # Non-overlapping conditions
    if ax2 < bx1 or bx2 < ax1 or ay2 < by1 or by2 < ay1:
        return False
    return True

def calculate_text_density(text_elements: list[dict], canvas_width: int, canvas_height: int) -> dict:
    """
    Calculates total surface area of text elements vs overall canvas area (20% text rule).
    """
    canvas_area = canvas_width * canvas_height
    if canvas_area == 0:
        return {"text_coverage_pct": 0, "passes_20pct_rule": True}
        
    total_text_area = 0
    for el in text_elements:
        w = el.get("w", 0)
        h = el.get("h", 0)
        total_text_area += (w * h)
        
    coverage_pct = round((total_text_area / canvas_area) * 100, 2)
    passes_20pct = coverage_pct <= 20.0
    
    return {
        "text_area_px": total_text_area,
        "canvas_area_px": canvas_area,
        "text_coverage_pct": coverage_pct,
        "passes_20pct_rule": passes_20pct,
        "max_allowed_pct": 20.0
    }

def check_platform_safe_zones(elements: list[dict], aspect_ratio: str, canvas_w: int, canvas_h: int) -> dict:
    """
    Audits elements against ASYMMETRIC platform-UI safe zones (REQ-5.2).

    ``9:16`` vertical (TikTok / Reels geometry, ARCHITECTURE-v1 §6.5):
      - top exclusion 15% (account handles, sound tags, search)
      - bottom exclusion 20% (captions, music disc, platform CTAs)
      - right-rail exclusion 18% (X > 0.82W) between Y=40% and Y=80%
        (like / comment / share / bookmark buttons)
      - left buffer 8%
    Other ratios: uniform 5% margins.

    Every violation carries the concrete translation delta the
    self-correction actuator needs (REQ-5.2 AC3).
    """
    violations = []

    if aspect_ratio == "9:16":
        top_margin_pct, bottom_margin_pct = 0.15, 0.20
        left_margin_pct, right_margin_pct = 0.08, 0.18
        rail_y0_pct, rail_y1_pct = 0.40, 0.80
    else:
        top_margin_pct = bottom_margin_pct = 0.05
        left_margin_pct = right_margin_pct = 0.05
        rail_y0_pct = rail_y1_pct = 0.0

    min_safe_y = canvas_h * top_margin_pct
    max_safe_y = canvas_h * (1.0 - bottom_margin_pct)
    min_safe_x = canvas_w * left_margin_pct
    rail_top = canvas_h * rail_y0_pct
    rail_bottom = canvas_h * rail_y1_pct
    # Side margin is 8% everywhere; inside the Y-band where the mobile action
    # rail lives (9:16), the exclusion extends further left to 0.82W.
    side_limit = canvas_w * (1.0 - left_margin_pct)
    _band_limit = canvas_w * (1.0 - 0.18) if aspect_ratio == "9:16" else side_limit
    max_safe_x = side_limit

    for el in elements:
        el_id = el.get("id", "element")
        el_x = el.get("x", 0)
        el_y = el.get("y", 0)
        el_w = el.get("w", 0)
        el_h = el.get("h", 0)

        # The effective right limit depends on the element's vertical span:
        # inside the action-rail band it is 0.82W, outside it is 0.92W.
        in_rail_band = rail_y0_pct > 0 and (
            (el_y + el_h) > rail_top and el_y < rail_bottom
        )
        effective_max_x = _band_limit if in_rail_band else side_limit

        if el_y < min_safe_y:
            violations.append({
                "element": el_id,
                "zone": "top_header",
                "message": f"Element '{el_id}' encroaches into top platform header safe zone (Y={el_y} < {int(min_safe_y)})",
                "delta": {
                    "dx": 0,
                    "dy": int(min_safe_y - el_y),
                },
            })
        if (el_y + el_h) > max_safe_y:
            violations.append({
                "element": el_id,
                "zone": "bottom_caption",
                "message": f"Element '{el_id}' encroaches into bottom platform CTA safe zone (Y={el_y + el_h} > {int(max_safe_y)})",
                "delta": {
                    "dx": 0,
                    "dy": -int((el_y + el_h) - max_safe_y),
                },
            })
        if el_x < min_safe_x:
            violations.append({
                "element": el_id,
                "zone": "left_buffer",
                "message": f"Element '{el_id}' exceeds left safe margin",
                "delta": {
                    "dx": int(min_safe_x - el_x),
                    "dy": 0,
                },
            })
        if (el_x + el_w) > effective_max_x:
            in_right_rail = in_rail_band
            violations.append({
                "element": el_id,
                "zone": "right_rail" if in_right_rail else "right_margin",
                "message": (
                    f"Element '{el_id}' overlaps the 9:16 action right-rail (UI buttons zone)"
                    if in_right_rail
                    else f"Element '{el_id}' exceeds right side margin"
                ),
                "delta": {
                    "dx": -int((el_x + el_w) - effective_max_x),
                    "dy": 0,
                },
            })

    zone_names = [
        v["zone"] for v in violations if isinstance(v, dict)
    ]

    return {
        "aspect_ratio": aspect_ratio,
        "passes_safe_zones": len(violations) == 0,
        "violations": violations,
        "failing_zones": sorted(set(zone_names)),
        "safe_bounds": {
            "min_x": int(min_safe_x),
            "max_x": int(max_safe_x),
            "min_y": int(min_safe_y),
            "max_y": int(max_safe_y),
            "right_rail_y_start": int(rail_top),
            "right_rail_y_end": int(rail_bottom),
        },
    }
