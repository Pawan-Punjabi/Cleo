"""Product Vision Analyzer (design-reasoning loop, step 1) — hybrid CV + Gemini.

Deterministic CV facts are ALWAYS computed from the actual product photo with
plain NumPy/PIL (no ML, no network): shape, dominant colors, brightness,
contrast, edge density and a rule-based material guess. Semantic JUDGMENT
fields (what is in the frame, surface finish, setting, notable details) are
Gemini-only: they stay EMPTY offline and fill in when a key is present
(``complete_json_vision``), degrading silently on any failure (D-10).

Everything here is pure and deterministic: fixed downsampling, fixed binning,
no randomness — the same image always yields the same facts block.
"""

from __future__ import annotations

import os

import numpy as np
from PIL import Image

from app.llm.gemini import complete_json_vision, is_live

# Fixed analysis resolution: long side downsampled to this before any metric.
ANALYSIS_SIDE = 128

# Label thresholds (tuned once, kept stable — tests pin the labels).
_DARK_LUM = 85.0        # mean luminance below this → "dark"
_BRIGHT_LUM = 170.0     # mean luminance above this → "bright"
_LOW_CONTRAST = 30.0    # luminance std below this → "low"
_HIGH_CONTRAST = 70.0   # luminance std above this → "high"
_CLEAN_EDGE = 0.03      # edge-pixel share below this → "clean"
_TEXTURED_EDGE = 0.12   # edge-pixel share above this → "textured"
_GLOSS_HIGHLIGHT = 0.005  # share of near-white pixels from which "glossy" reads
_MATTE_SAT = 0.12       # mean saturation below this (plus clean edges) → "matte"

# The semantic fields only Gemini may fill; empty offline (judgment, not facts).
_JUDGMENT_FIELDS = {
    "category": "",
    "surface_finish": "",
    "setting": "",
    "lighting_in_photo": "",
    "notable_details": [],
}

_VISION_PROMPT = """You are the vision analyst for an ad studio. Look at this
product photo and answer in STRICT JSON with exactly these keys:
- "category": product category in 1-3 words (e.g. "skincare serum")
- "surface_finish": one of matte / glossy / textured / metallic / translucent
- "setting": what surrounds the product in this photo, one sentence
- "lighting_in_photo": the lighting you observe, one short phrase
- "notable_details": array of up to 5 short visual facts (colors, shape cues,
  printed text, materials) a designer would want the ad scene to respect.
No commentary — JSON only."""


def _load_rgb(image_path: str) -> Image.Image:
    img = Image.open(image_path)
    return img.convert("RGB")


def _downsample(img: Image.Image) -> Image.Image:
    w, h = img.size
    scale = ANALYSIS_SIDE / max(w, h, 1)
    if scale < 1.0:
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.BILINEAR)
    return img


def compute_shape(img: Image.Image) -> dict:
    w, h = img.size
    ratio = round(w / max(1, h), 3)
    if ratio < 0.95:
        orientation = "portrait"
    elif ratio > 1.05:
        orientation = "landscape"
    else:
        orientation = "square"
    return {"width": int(w), "height": int(h), "orientation": orientation, "ratio": ratio}


def compute_dominant_colors(img: Image.Image, n: int = 4) -> list[dict]:
    """Coarse 32-step RGB binning → top-n colors with pixel share.

    Deterministic: ties break by hex so the output order is stable.
    """
    small = _downsample(img)
    arr = np.asarray(small, dtype=np.uint8)
    quantized = (arr.astype(np.int16) // 32) * 32 + 16
    quantized = np.clip(quantized, 0, 255)
    flat = quantized.reshape(-1, 3)
    colors, counts = np.unique(flat, axis=0, return_counts=True)
    total = int(counts.sum()) or 1
    order = sorted(
        range(len(counts)),
        key=lambda i: (-int(counts[i]), tuple(int(v) for v in colors[i])),
    )[:n]
    out: list[dict] = []
    for i in order:
        r, g, b = (int(v) for v in colors[i])
        out.append({
            "hex": f"#{r:02x}{g:02x}{b:02x}",
            "share": round(int(counts[i]) / total, 4),
        })
    return out


def compute_brightness(img: Image.Image) -> dict:
    small = _downsample(img)
    arr = np.asarray(small, dtype=np.float32)
    # Rec. 601 luma.
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    mean = float(lum.mean())
    if mean < _DARK_LUM:
        label = "dark"
    elif mean > _BRIGHT_LUM:
        label = "bright"
    else:
        label = "moderate"
    return {"mean": round(mean, 2), "label": label}


def compute_contrast(img: Image.Image) -> dict:
    small = _downsample(img)
    arr = np.asarray(small, dtype=np.float32)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    rms = float(lum.std())
    if rms < _LOW_CONTRAST:
        label = "low"
    elif rms > _HIGH_CONTRAST:
        label = "high"
    else:
        label = "moderate"
    return {"rms": round(rms, 2), "label": label}


def compute_edge_density(img: Image.Image) -> dict:
    small = _downsample(img)
    arr = np.asarray(small.convert("L"), dtype=np.float32)
    gy, gx = np.gradient(arr)
    magnitude = np.hypot(gx, gy)
    edge_share = float((magnitude > 25.0).mean())
    if edge_share < _CLEAN_EDGE:
        label = "clean"
    elif edge_share > _TEXTURED_EDGE:
        label = "textured"
    else:
        label = "moderate"
    return {"value": round(edge_share, 4), "label": label}


def guess_material(img: Image.Image, edge_label: str) -> dict:
    """Rule-based surface guess from highlights, saturation and edge density."""
    small = _downsample(img)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    highlight_share = float((lum > 0.92).mean())
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = float((mx - mn).mean())

    if edge_label == "textured":
        value, basis = "textured", "high edge density across the frame"
    elif highlight_share >= _GLOSS_HIGHLIGHT:
        value, basis = "glossy", f"specular highlights on {highlight_share:.1%} of pixels"
    elif sat <= _MATTE_SAT and edge_label in ("clean", "moderate"):
        value, basis = "matte", "low saturation with clean, shadowless surfaces"
    else:
        value, basis = "mixed", "no single surface rule dominated"
    return {"value": value, "basis": basis}


def _normalize_judgment(parsed: dict | None) -> dict:
    """Keep only the known judgment fields; anything missing stays empty."""
    judgment = {k: (list(v) if isinstance(v, list) else "") for k, v in _JUDGMENT_FIELDS.items()}
    if not isinstance(parsed, dict):
        return judgment
    for key in _JUDGMENT_FIELDS:
        value = parsed.get(key)
        if isinstance(value, list):
            judgment[key] = [str(v) for v in value if str(v).strip()]
        elif isinstance(value, str) and value.strip():
            judgment[key] = value.strip()
    return judgment


def build_vision_digest(facts: dict) -> str:
    """One stable sentence summarizing the facts — the grounding string the
    concept generator and scene composer consume."""
    shape = facts.get("shape", {})
    brightness = facts.get("brightness", {})
    contrast = facts.get("contrast", {})
    material = facts.get("material_guess", {})
    colors = [c.get("hex", "") for c in facts.get("dominant_colors", [])[:2]]
    color_note = f" dominant tones {'/'.join(colors)}" if colors else ""
    return (
        f"{shape.get('orientation', 'square')} framing, "
        f"{brightness.get('label', 'moderate')} photo with {contrast.get('label', 'moderate')} "
        f"contrast, {material.get('value', 'mixed')} surface treatment.{color_note}"
    )


def empty_result() -> dict:
    """The offline floor: facts absent (no image), judgment empty."""
    return {
        "source": "",
        "facts": {},
        "judgment": {k: (list(v) if isinstance(v, list) else "") for k, v in _JUDGMENT_FIELDS.items()},
        "gemini_enriched": False,
        "vision_digest": "",
    }


def analyze_product_image(image_path: str, *, enable_gemini: bool | None = None) -> dict | None:
    """Analyze one product photo. Returns None when the path is missing/unreadable.

    Hybrid contract (locked decision): CV facts always, Gemini judgment when a
    key is present. Never raises — any CV failure degrades to ``None`` and the
    caller skips grounding.
    """
    path = str(image_path or "")
    if not path or not os.path.isfile(path):
        return None

    try:
        img = _load_rgb(path)
        shape = compute_shape(img)
        dominant_colors = compute_dominant_colors(img)
        brightness = compute_brightness(img)
        contrast = compute_contrast(img)
        edge = compute_edge_density(img)
        material = guess_material(img, edge["label"])
    except Exception:
        return None

    facts = {
        "shape": shape,
        "dominant_colors": dominant_colors,
        "brightness": brightness,
        "contrast": contrast,
        "edge_density": edge,
        "material_guess": material,
    }

    judgment = {k: (list(v) if isinstance(v, list) else "") for k, v in _JUDGMENT_FIELDS.items()}
    enriched = False
    if enable_gemini is None:
        enable_gemini = is_live()
    if enable_gemini:
        try:
            parsed = complete_json_vision("art_director", _VISION_PROMPT, path)
            if parsed:
                judgment = _normalize_judgment(parsed)
                enriched = True
        except Exception:
            judgment = {k: (list(v) if isinstance(v, list) else "") for k, v in _JUDGMENT_FIELDS.items()}
            enriched = False

    return {
        "source": os.path.basename(path),
        "facts": facts,
        "judgment": judgment,
        "gemini_enriched": enriched,
        "vision_digest": build_vision_digest(facts),
    }
