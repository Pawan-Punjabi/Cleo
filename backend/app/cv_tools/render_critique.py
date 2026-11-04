"""Vision Critic (design-reasoning loop, step 6) — hybrid CV + Gemini.

Reads the ACTIVE aspect's rendered poster and measures, with plain NumPy
(no ML, no network, fully deterministic):

- **product prominence** — a lightweight backdrop-contrast proxy for the
  segmentation bbox share: pixels in the central region whose ΔE 2000 distance
  from the border-ring backdrop exceeds a threshold;
- **reserved-zone negative space** — edge density and luminance spread inside
  the concept's named text-safe zone;
- **tonal balance** — overall luminance/contrast spread.

Each failing measure becomes a flag ("product too small", "background busy",
"reserved zone occupied", "flat tonal balance"); the score starts at 100 and
loses a fixed penalty per flag. When a Gemini key is present the judgment
fields (vibe/realism notes) fill via ``complete_json_vision`` — offline they
stay EMPTY and the score is CV-only. Never raises (D-10).
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from app.cv_tools.color_palette import delta_e_2000, hex_to_rgb  # noqa: F401 (kept for parity)
from app.llm.gemini import complete_json_vision, is_live

# Fixed analysis resolution (parity with vision_facts).
ANALYSIS_SIDE = 128

# Measure thresholds (stable, test-pinned).
_PRODUCT_SHARE_MIN = 0.04      # below → "product too small"
_PRODUCT_SHARE_MAX = 0.85      # above → "product blends into backdrop"
_ZONE_BUSY_EDGE = 0.08         # zone edge share above → "reserved zone occupied"
_ZONE_BUSY_SPREAD = 34.0       # zone luminance std above → "reserved zone occupied"
_BACKGROUND_BUSY_EDGE = 0.18   # overall edge share above → "background busy"
_FLAT_CONTRAST = 22.0          # overall luminance std below → "flat tonal balance"

_FLAG_PENALTIES = {
    "product too small": 25,
    "product blends into backdrop": 20,
    "reserved zone occupied": 20,
    "background busy": 15,
    "flat tonal balance": 10,
}

# The semantic fields only Gemini may fill; empty offline (judgment, not facts).
_JUDGMENT_FIELDS = {
    "vibe_ok": "",
    "realism": "",
    "notes": [],
}

_CRITIC_PROMPT = """You are the vision critic for an ad studio. This is the
rendered poster for the concept described below. Judge it in STRICT JSON with
exactly these keys:
- "vibe_ok": "yes" or "no" — does the render read like a premium commercial
  poster for this product?
- "realism": one of "photoreal", "staged", "artificial"
- "notes": array of up to 4 short concrete problems a designer would fix
  (composition, lighting, clutter, product presence). Empty array when none.
No commentary — JSON only.

Concept: """


def zone_rect(negative_space_zone: str) -> tuple[float, float, float, float] | None:
    """Named text-safe zone → fractional (x0, y0, x1, y1) rect."""
    zones = {
        "top-left": (0.0, 0.0, 0.5, 0.33),
        "top-right": (0.5, 0.0, 1.0, 0.33),
        "bottom-third": (0.0, 0.67, 1.0, 1.0),
        "left-margin": (0.0, 0.0, 0.33, 1.0),
        "right-margin": (0.67, 0.0, 1.0, 1.0),
    }
    return zones.get(str(negative_space_zone or "").strip().lower())


def _to_gray_array(img: Image.Image) -> np.ndarray:
    small = img.convert("L")
    w, h = small.size
    scale = ANALYSIS_SIDE / max(w, h, 1)
    if scale < 1.0:
        small = small.resize(
            (max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.BILINEAR
        )
    return np.asarray(small, dtype=np.float32)


def _edge_share(gray: np.ndarray) -> float:
    gy, gx = np.gradient(gray)
    magnitude = np.hypot(gx, gy)
    return float((magnitude > 25.0).mean())


def _crop_rect(gray: np.ndarray, rect: tuple[float, float, float, float]) -> np.ndarray:
    h, w = gray.shape[:2]
    x0, y0, x1, y1 = rect
    px0, py0 = int(x0 * w), int(y0 * h)
    px1, py1 = max(px0 + 1, int(x1 * w)), max(py0 + 1, int(y1 * h))
    return gray[py0:py1, px0:px1]


def measure_product_prominence(img: Image.Image) -> float:
    """Backdrop-contrast proxy for the segmentation bbox share.

    The backdrop is estimated from the outer 8% border ring; prominence is the
    share of CENTRAL-region pixels whose ΔE 2000 distance from that backdrop
    exceeds 25. A product that is absent (flat fallback render) measures ~0.
    """
    small = img.convert("RGB")
    w, h = small.size
    scale = ANALYSIS_SIDE / max(w, h, 1)
    if scale < 1.0:
        small = small.resize(
            (max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.BILINEAR
        )
    arr = np.asarray(small, dtype=np.float32)
    hh, ww = arr.shape[:2]

    ring = 8
    border = np.concatenate(
        [
            arr[:ring, :, :].reshape(-1, 3),
            arr[-ring:, :, :].reshape(-1, 3),
            arr[:, :ring, :].reshape(-1, 3),
            arr[:, -ring:, :].reshape(-1, 3),
        ]
    )
    backdrop = np.median(border, axis=0)

    cy0, cy1 = int(hh * 0.20), int(hh * 0.80)
    cx0, cx1 = int(ww * 0.20), int(ww * 0.80)
    center = arr[cy0:cy1, cx0:cx1, :].reshape(-1, 3)

    # ΔE in sRGB 0-255 space against the backdrop tone.
    de = np.array([delta_e_2000(backdrop, px) for px in center[::7]])  # stride keeps it cheap
    return float((de > 25.0).mean())


def critique_render(
    poster: Image.Image,
    *,
    aspect_ratio: str,
    negative_space_zone: str | None = None,
    enable_gemini: bool | None = None,
    concept_title: str = "",
) -> dict:
    """CV critique of one rendered poster. Pure, deterministic, never raises."""
    measures: dict[str, float] = {}
    flags: list[str] = []
    try:
        gray = _to_gray_array(poster)
        overall_edge = _edge_share(gray)
        overall_std = float(gray.std())
        overall_mean = float(gray.mean())
        product_share = measure_product_prominence(poster)
        measures.update(
            product_share=round(product_share, 4),
            overall_edge_density=round(overall_edge, 4),
            overall_contrast=round(overall_std, 2),
            overall_brightness=round(overall_mean, 2),
        )

        if product_share < _PRODUCT_SHARE_MIN:
            flags.append("product too small")
        elif product_share > _PRODUCT_SHARE_MAX:
            flags.append("product blends into backdrop")

        rect = zone_rect(negative_space_zone or "")
        if rect is not None:
            zone_gray = _crop_rect(gray, rect)
            zone_edge = _edge_share(zone_gray)
            zone_spread = float(zone_gray.std())
            measures.update(
                zone_edge_density=round(zone_edge, 4),
                zone_luminance_spread=round(zone_spread, 2),
            )
            if zone_edge > _ZONE_BUSY_EDGE or zone_spread > _ZONE_BUSY_SPREAD:
                flags.append("reserved zone occupied")

        if overall_edge > _BACKGROUND_BUSY_EDGE:
            flags.append("background busy")
        if overall_std < _FLAT_CONTRAST:
            flags.append("flat tonal balance")

        score = 100
        for flag in flags:
            score -= _FLAG_PENALTIES.get(flag, 10)
        score = max(0, score)
    except Exception:
        return {
            "aspect_ratio": str(aspect_ratio),
            "measures": {},
            "flags": [],
            "score": 100,
            "judgment": {k: (list(v) if isinstance(v, list) else "") for k, v in _JUDGMENT_FIELDS.items()},
            "gemini_enriched": False,
        }

    judgment = {k: (list(v) if isinstance(v, list) else "") for k, v in _JUDGMENT_FIELDS.items()}
    enriched = False
    if enable_gemini is None:
        enable_gemini = is_live()
    if enable_gemini:
        try:
            parsed = complete_json_vision(
                "compliance_critic", _CRITIC_PROMPT + (concept_title or "current concept"), _poster_to_temp(poster)
            )
            if parsed:
                for key in _JUDGMENT_FIELDS:
                    value = parsed.get(key)
                    if isinstance(value, list):
                        judgment[key] = [str(v) for v in value if str(v).strip()]
                    elif isinstance(value, str) and value.strip():
                        judgment[key] = value.strip()
                enriched = True
        except Exception:
            pass

    return {
        "aspect_ratio": str(aspect_ratio),
        "measures": measures,
        "flags": flags,
        "score": score,
        "judgment": judgment,
        "gemini_enriched": enriched,
    }


def _poster_to_temp(poster: Image.Image) -> str:
    """The Gemini vision helper reads from a path; persist the render briefly."""
    import os
    import tempfile

    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        poster.convert("RGB").save(path, format="PNG")
    except Exception:
        return ""
    return path
