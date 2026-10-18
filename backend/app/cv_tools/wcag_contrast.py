def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    hex_str = hex_str.lstrip('#')
    if len(hex_str) == 3:
        hex_str = ''.join([c*2 for c in hex_str])
    return (int(hex_str[0:2], 16), int(hex_str[2:4], 16), int(hex_str[4:6], 16))

def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Calculates WCAG 2.1 relative luminance for RGB."""
    rgbs = []
    for val in rgb:
        s = val / 255.0
        if s <= 0.04045:
            rgbs.append(s / 12.92)
        else:
            rgbs.append(((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * rgbs[0] + 0.7152 * rgbs[1] + 0.0722 * rgbs[2]

def calculate_contrast_ratio(foreground_hex: str, background_hex: str) -> float:
    """
    Computes contrast ratio (1:1 to 21:1) between foreground text and background color.
    Formula: (L1 + 0.05) / (L2 + 0.05)
    """
    fg_lum = relative_luminance(hex_to_rgb(foreground_hex))
    bg_lum = relative_luminance(hex_to_rgb(background_hex))
    
    l1 = max(fg_lum, bg_lum)
    l2 = min(fg_lum, bg_lum)
    
    ratio = (l1 + 0.05) / (l2 + 0.05)
    return round(ratio, 2)

def suggested_foreground(background_hex: str) -> str:
    """REQ-5.1 AC4: the higher-contrast binary alternative for a backdrop."""
    bg_lum = relative_luminance(hex_to_rgb(background_hex))
    white = calculate_contrast_ratio("#ffffff", background_hex)
    dark = calculate_contrast_ratio("#111827", background_hex)
    return "#ffffff" if white >= dark else "#111827"


def blend_hexes(start_hex: str, end_hex: str, t: float) -> str:
    """Linear-vertical-gradient interpolation between two hex stops."""
    c1, c2 = hex_to_rgb(start_hex), hex_to_rgb(end_hex)
    mixed = tuple(
        int(round((1 - t) * a + t * b)) for a, b in zip(c1, c2)
    )
    return f"#{mixed[0]:02x}{mixed[1]:02x}{mixed[2]:02x}"


def audit_text_on_gradient(
    foreground_hex: str,
    gradient: list[str],
    element: dict,
    canvas_height: int,
    font_size_pt: float = 16.0,
) -> dict:
    """Multi-point WCAG 2.1 AA audit of text over a vertical gradient (REQ-5.1).

    Background luminance is sampled where the text actually sits on the
    canvas: at the top, center, and bottom bounds of the element's bounding
    box, each point t-interpolated across the ``background_gradient`` stops.

    Normal text (<18pt) must clear 4.5:1 at *all* sample points; large text
    (>=18pt, or bold >=14pt) needs 3.0:1.
    """
    stops = gradient if len(gradient) >= 2 else [gradient[0], gradient[0]] if gradient else ["#0f172a", "#1e293b"]
    y0 = float(element.get("y", 0))
    h = max(1, float(element.get("h", 1)))
    y_mid = y0 + h / 2
    y1 = y0 + h
    # Text size comes from the element unless explicitly overridden.
    font_size_pt = float(element.get("font_size", font_size_pt))

    def _t_for(y: float) -> float:
        span = max(1, float(canvas_height))
        return min(1.0, max(0.0, y / span))

    samples = {
        "top": blend_hexes(stops[0], stops[-1], _t_for(y0)),
        "center": blend_hexes(stops[0], stops[-1], _t_for(y_mid)),
        "bottom": blend_hexes(stops[0], stops[-1], _t_for(y1)),
    }

    is_large: bool = font_size_pt >= 18.0 or bool(
        element.get("is_bold") and font_size_pt >= 14.0
    )
    min_required = 3.0 if is_large else 4.5

    point_ratios = {
        name: calculate_contrast_ratio(foreground_hex, hex_bg)
        for name, hex_bg in samples.items()
    }
    failing_points = [
        name for name, ratio in point_ratios.items() if ratio < min_required
    ]
    passes = len(failing_points) == 0

    suggestion = None
    if not passes:
        # Verify the suggestion itself against EVERY failing sample point;
        # only a color that clears the threshold at all of them is acceptable.
        for candidate in ("#ffffff", "#111827", "#09090b", "#000000"):
            if all(
                calculate_contrast_ratio(candidate, samples[name]) >= min_required
                for name in failing_points
            ):
                suggestion = candidate
                break
        suggestion = suggestion or suggested_foreground(samples["center"])

    return {
        "foreground_hex": foreground_hex,
        "sample_points": samples,
        "contrast_ratios": point_ratios,
        "min_required_aa": min_required,
        "worst_contrast_ratio": round(min(point_ratios.values()), 2),
        "failing_points": failing_points,
        "passes_multi_point_aa": passes,
        "suggested_fg": suggestion,
    }


def audit_text_readability(foreground_hex: str, background_hex: str, font_size_pt: float = 16.0) -> dict:
    ratio = calculate_contrast_ratio(foreground_hex, background_hex)
    
    # WCAG AA requires 4.5:1 for normal text (<18pt), 3.0:1 for large text (>=18pt or >=14pt bold)
    is_large = font_size_pt >= 18.0
    min_required_aa = 3.0 if is_large else 4.5
    min_required_aaa = 4.5 if is_large else 7.0
    
    passes_aa = ratio >= min_required_aa
    passes_aaa = ratio >= min_required_aaa
    
    suggestion = None
    if not passes_aa:
        bg_lum = relative_luminance(hex_to_rgb(background_hex))
        suggestion = "#ffffff" if bg_lum < 0.5 else "#09090b"

    return {
        "contrast_ratio": ratio,
        "passes_wcag_aa": passes_aa,
        "passes_wcag_aaa": passes_aaa,
        "min_required_aa": min_required_aa,
        "suggested_fg": suggestion
    }
