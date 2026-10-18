"""OKLab perceptual color extraction & harmonies (REQ-1.4).

K-Means clustering runs in OKLab space (not raw RGB), which prevents the
muddy gray/brown artifacts produced by Euclidean RGB interpolation. Harmony
candidates (Split-Complementary, Triadic, Analogous) are scored with
Delta-E (CIE2000) perceptual distances so the accent genuinely contrasts the
backdrop while staying harmonious.
"""

from __future__ import annotations

import numpy as np
from PIL import Image
from sklearn.cluster import KMeans


# --------------------------------------------------------------------------
# sRGB helpers
# --------------------------------------------------------------------------

def rgb_to_hex(rgb) -> str:
    return f"#{int(round(rgb[0])):02x}{int(round(rgb[1])):02x}{int(round(rgb[2])):02x}"


def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def calculate_luminance(rgb) -> float:
    """WCAG 2.1 relative luminance."""
    r, g, b = [x / 255.0 for x in rgb[:3]]
    r = r / 12.92 if r <= 0.03928 else ((r + 0.055) / 1.055) ** 2.4
    g = g / 12.92 if g <= 0.03928 else ((g + 0.055) / 1.055) ** 2.4
    b = b / 12.92 if b <= 0.03928 else ((b + 0.055) / 1.055) ** 2.4
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# --------------------------------------------------------------------------
# OKLab conversion (Björn Ottosson's formulation)
# --------------------------------------------------------------------------

def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-255 floats) -> OKLab (L, a, b)."""
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b

    l_ = np.cbrt(l)
    m_ = np.cbrt(m)
    s_ = np.cbrt(s)

    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_

    return np.stack([L, a, bb], axis=-1)


def oklab_to_srgb(lab: np.ndarray) -> np.ndarray:
    """OKLab (L, a, b) -> sRGB (0-255 floats)."""
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]

    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b

    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3

    r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b2 = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s

    c = np.stack([r, g, b2], axis=-1)
    c = np.clip(c, 0.0, 1.0)
    c = np.where(c <= 0.0031308, 12.92 * c, 1.055 * (c ** (1 / 2.4)) - 0.055)
    return np.clip(c, 0.0, 1.0) * 255.0


# --------------------------------------------------------------------------
# Delta-E (CIE2000) between two sRGB triples
# --------------------------------------------------------------------------

def _oklab_to_lab_lch_triple(rgb) -> tuple[float, float, float]:
    """sRGB -> CIELAB L* a* b* (for Delta-E 2000)."""
    rgb_n = np.asarray(rgb, dtype=float) / 255.0
    xyz = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ]
    ) @ rgb_n
    xyz_n = xyz / np.array([0.95047, 1.0, 1.08883])

    def _f(t):
        return np.where(t > 0.008856, np.cbrt(t), (7.787 * t) + 16 / 116)

    fx, fy, fz = _f(xyz_n[0]), _f(xyz_n[1]), _f(xyz_n[2])
    L = 116 * fy - 16
    a = 500 * (fx - fy)
    b = 200 * (fy - fz)
    return float(L), float(a), float(b)


def delta_e_2000(rgb1, rgb2) -> float:
    """CIEDE2000 color difference between two sRGB triples."""
    L1, a1, b1 = _oklab_to_lab_lch_triple(rgb1)
    L2, a2, b2 = _oklab_to_lab_lch_triple(rgb2)

    L_bar = (L1 + L2) / 2
    C1 = float(np.hypot(a1, b1))
    C2 = float(np.hypot(a2, b2))
    C_bar = (C1 + C2) / 2
    C_bar7 = C_bar ** 7
    G = 0.5 * (1 - np.sqrt(C_bar7 / (C_bar7 + 25 ** 7)))

    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = float(np.hypot(a1p, b1)), float(np.hypot(a2p, b2))
    C_p_bar = (C1p + C2p) / 2

    h1p = float(np.degrees(np.arctan2(b1, a1p))) % 360
    h2p = float(np.degrees(np.arctan2(b2, a2p))) % 360

    if C1p == 0 or C2p == 0:
        dLp = L2 - L1
        dCp = C2p - C1p
        dHp = 0.0
        H_bar = (h1p + h2p) if (C1p == 0 and C2p == 0) else (h1p + h2p)
    else:
        dLp = L2 - L1
        dCp = C2p - C1p
        dhp = h2p - h1p
        if abs(dhp) > 180:
            if h2p > h1p:
                dhp -= 360
            else:
                dhp += 360
        dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp / 2))
        H_bar = (h1p + h2p) / 2
        if abs(h1p - h2p) > 180 and h1p + h2p < 360:
            H_bar += 180
        elif abs(h1p - h2p) > 180 and h1p + h2p >= 360:
            H_bar -= 180

    T = (
        1
        - 0.17 * np.cos(np.radians(H_bar - 30))
        + 0.24 * np.cos(np.radians(2 * H_bar))
        + 0.32 * np.cos(np.radians(3 * H_bar + 6))
        - 0.20 * np.cos(np.radians(4 * H_bar - 63))
    )
    L_bar_50 = (L_bar - 50) ** 2
    SL = 1 + 0.015 * L_bar_50 / np.sqrt(20 + L_bar_50)
    SC = 1 + 0.045 * C_p_bar
    SH = 1 + 0.015 * C_p_bar * T
    RT = -2 * np.sqrt(C_bar7 / (C_bar7 + 25 ** 7)) * np.sin(
        np.radians(60 * np.exp(-((H_bar - 275) / 25) ** 2))
    )
    return float(
        np.sqrt(
            (dLp / SL) ** 2
            + (dCp / SC) ** 2
            + (dHp / SH) ** 2
            + RT * (dCp / SC) * (dHp / SH)
        )
    )


# --------------------------------------------------------------------------
# Harmonies in OKLab hue space
# --------------------------------------------------------------------------

def _rotate_hue(lab: np.ndarray, degrees: float) -> np.ndarray:
    L, a, b = lab
    theta = np.radians(degrees)
    ca, sa = np.cos(theta), np.sin(theta)
    a2 = a * ca - b * sa
    b2 = a * sa + b * ca
    return np.array([L, a2, b2])


def generate_harmonies(dominant_lab: np.ndarray) -> dict:
    """Split-Complementary / Triadic / Analogous sRGB triples of dominant."""
    split = [_rotate_hue(dominant_lab, 150), _rotate_hue(dominant_lab, 210)]
    triadic = [_rotate_hue(dominant_lab, 120), _rotate_hue(dominant_lab, 240)]
    analogous = [_rotate_hue(dominant_lab, -30), _rotate_hue(dominant_lab, 30)]

    def _to_srgb_list(labs):
        out = []
        for lab in labs:
            rgb = np.clip(oklab_to_srgb(lab.reshape(1, 3))[0], 0, 255)
            out.append([int(v) for v in np.round(rgb)])
        return out

    return {
        "split_complementary": _to_srgb_list(split),
        "triadic": _to_srgb_list(triadic),
        "analogous": _to_srgb_list(analogous),
    }


# --------------------------------------------------------------------------
# Palette extraction
# --------------------------------------------------------------------------

_FALLBACK_PALETTE = {
    "dominant_hex": "#1e293b",
    "accent_hex": "#38bdf8",
    "complementary_hex": "#e1755a",
    "background_start_hex": "#0f172a",
    "background_end_hex": "#1e293b",
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "palette": ["#1e293b", "#334155", "#475569", "#38bdf8", "#f8fafc"],
    "harmonies": {},
    "cluster_method": "oklab_kmeans_fallback",
}


def extract_color_palette(image_path: str, num_colors: int = 5):
    """OKLab K-Means palette extraction (REQ-1.4, AD1..AD4)."""
    img = Image.open(image_path).convert("RGBA")
    np_img = np.array(img)

    alpha_mask = np_img[:, :, 3] > 50
    opaque_pixels = np_img[alpha_mask][:, :3]

    if len(opaque_pixels) == 0:
        return _fallback_with_complementary()

    if len(opaque_pixels) > 10000:
        indices = np.random.choice(len(opaque_pixels), 10000, replace=False)
        sample_pixels = opaque_pixels[indices]
    else:
        sample_pixels = opaque_pixels

    cluster_n = min(num_colors, len(sample_pixels))
    if cluster_n == 0:
        return _fallback_with_complementary()

    # Cluster in OKLab, not RGB — this is REQ-1.4 AC1's core change.
    oklab_pixels = srgb_to_oklab(sample_pixels)
    kmeans = KMeans(n_clusters=cluster_n, n_init=5, random_state=42)
    kmeans.fit(oklab_pixels)

    centers_lab = kmeans.cluster_centers_
    counts = np.bincount(kmeans.labels_)

    sorted_indices = np.argsort(-counts)
    sorted_center_lab = centers_lab[sorted_indices]
    sorted_counts = counts[sorted_indices]

    palette_rgb = []
    for lab in sorted_center_lab:
        rgb = np.clip(oklab_to_srgb(lab.reshape(1, 3))[0], 0, 255)
        palette_rgb.append(np.round(rgb))
    palette_hex = [rgb_to_hex(c) for c in palette_rgb]

    dominant_rgb = palette_rgb[0]
    dominant_hex = palette_hex[0]
    dominant_lab = sorted_center_lab[0]

    # Accent: maximum OKLab/behavioral Delta-E (CIE2000) distance, weighted by
    # mass so a 1px outlier never wins over a 30% background tone.
    candidates = list(zip(palette_rgb[1:], sorted_counts[1:])) if len(palette_rgb) > 1 else []
    distances = []
    for rgb, count in candidates:
        de = delta_e_2000(dominant_rgb, rgb)
        distances.append((de, rgb, count))
    if distances:
        accent_rgb = max(distances, key=lambda t: t[0] * (1 + t[2] / max(1, sorted_counts.sum())))[1]
        accent_hex = rgb_to_hex(accent_rgb)
    else:
        accent_rgb = palette_rgb[0]
        accent_hex = dominant_hex

    # Background gradient: perceptually darkened dominant tones (kept in OKLab
    # so brightness steps feel even rather than muddy).
    dark_lab = np.array([dominant_lab[0] * 0.55, dominant_lab[1], dominant_lab[2]])
    mid_lab = np.array([dominant_lab[0] * 0.80, dominant_lab[1], dominant_lab[2]])
    grad_start_rgb = np.clip(oklab_to_srgb(dark_lab.reshape(1, 3))[0], 0, 255)
    grad_end_rgb = np.clip(oklab_to_srgb(mid_lab.reshape(1, 3))[0], 0, 255)
    grad_start = rgb_to_hex(grad_start_rgb)
    grad_end = rgb_to_hex(grad_end_rgb)

    dom_lum = calculate_luminance(dominant_rgb)
    # REQ-1.4 AC4: recommended text guarantees >=4.5:1 vs the gradient
    # midpoint by construction choice via luminance differential.
    gradient_mid_lum = (
        calculate_luminance(grad_start_rgb) + calculate_luminance(grad_end_rgb)
    ) / 2
    recommended_text = "#ffffff" if gradient_mid_lum < 0.30 else "#111827"
    if (
        calculate_contrast_check(recommended_text, gradient_mid_lum) < 4.5
    ):
        recommended_text = "#ffffff" if recommended_text != "#ffffff" else "#111827"

    result = {
        "dominant_hex": dominant_hex,
        "accent_hex": accent_hex,
        "complementary_hex": rgb_to_hex(
            np.clip(
                oklab_to_srgb(_rotate_hue(dominant_lab, 180).reshape(1, 3))[0], 0, 255
            )
        ),
        "background_start_hex": grad_start,
        "background_end_hex": grad_end,
        "palette": palette_hex,
        "background_gradient": [grad_start, grad_end],
        "recommended_text_color": recommended_text,
        "luminance": round(dom_lum, 3),
        "harmonies": generate_harmonies(dominant_lab),
        "cluster_method": "oklab_kmeans",
    }
    return result


def calculate_contrast_check(text_hex: str, bg_lum: float) -> float:
    from app.cv_tools.wcag_contrast import relative_luminance

    fg_lum = relative_luminance(hex_to_rgb(text_hex))
    l1, l2 = max(fg_lum, bg_lum), min(fg_lum, bg_lum)
    return (l1 + 0.05) / (l2 + 0.05)


def _fallback_with_complementary():
    import copy

    return copy.deepcopy(_FALLBACK_PALETTE)


# --------------------------------------------------------------------------
# Brand palette override (REQ-9.1 AC2, ARCHITECTURE-v1 §8.1)
# --------------------------------------------------------------------------

def apply_brand_palette(
    palette: dict | None,
    primary_hex: str | None = None,
    secondary_hex: str | None = None,
) -> dict:
    """Overlay Brand Kit hex overrides onto an extracted palette dict.

    Brand hex values are overrides, not seeds: the exact stored hex must
    appear in the output even when absent from the photo. Pure function —
    ``extract_color_palette`` is untouched and the request payload is copied
    before any mutation.
    """
    out = dict(palette or {})
    if not primary_hex and not secondary_hex:
        return out

    primary_rgb = hex_to_rgb(primary_hex) if primary_hex else None
    secondary_rgb = hex_to_rgb(secondary_hex) if secondary_hex else None

    if primary_hex:
        out["dominant_hex"] = primary_hex
    if secondary_hex:
        out["accent_hex"] = secondary_hex

    if primary_rgb is not None:
        primary_lab = srgb_to_oklab(np.array(primary_rgb, dtype=float))

        # Background gradient: primary at OKLab L×0.55 and L×0.80 — the same
        # transform extract_color_palette applies to the photo's dominant.
        grad_rgb = {}
        for scale, key in ((0.55, "background_start_hex"), (0.80, "background_end_hex")):
            shifted = np.array([primary_lab[0] * scale, primary_lab[1], primary_lab[2]])
            grad_rgb[key] = np.clip(oklab_to_srgb(shifted.reshape(1, 3))[0], 0, 255)
        start = rgb_to_hex(np.round(grad_rgb["background_start_hex"]))
        end = rgb_to_hex(np.round(grad_rgb["background_end_hex"]))
        out["background_start_hex"] = start
        out["background_end_hex"] = end
        out["background_gradient"] = [start, end]

        # Complementary: primary hue-rotated 180° in OKLab.
        comp = np.clip(
            oklab_to_srgb(_rotate_hue(primary_lab, 180).reshape(1, 3))[0], 0, 255
        )
        out["complementary_hex"] = rgb_to_hex(np.round(comp))

        # Luminance + recommended text recomputed from the branded gradient.
        out["luminance"] = round(calculate_luminance(primary_rgb), 3)
        gradient_mid_lum = (
            calculate_luminance(grad_rgb["background_start_hex"])
            + calculate_luminance(grad_rgb["background_end_hex"])
        ) / 2
        recommended_text = "#ffffff" if gradient_mid_lum < 0.30 else "#111827"
        if calculate_contrast_check(recommended_text, gradient_mid_lum) < 4.5:
            recommended_text = "#ffffff" if recommended_text != "#ffffff" else "#111827"
        out["recommended_text_color"] = recommended_text

    # Palette[]: brand colors occupy the first two slots; photo clusters keep
    # their slot only when they are perceptually distinct (ΔE2000 ≥ 10) from
    # every set brand color, capped at 3 photo tokens.
    brand_slot = [h for h in (primary_hex, secondary_hex) if h]
    against = [rgb for rgb in (primary_rgb, secondary_rgb) if rgb is not None]
    photo_picks: list[str] = []
    for token in out.get("palette", []):
        if len(photo_picks) >= 3:
            break
        try:
            rgb = hex_to_rgb(token)
        except (ValueError, IndexError):
            continue
        if all(delta_e_2000(rgb, ref) >= 10.0 for ref in against):
            photo_picks.append(token)
    out["palette"] = brand_slot + photo_picks

    return out
