"""EP-18 REQ-18.1: thumbnail "squint gate" (deterministic raster proxy).

Downscales the *composed* poster (the PNG already in
``state["rendered_images"][ratio]``) to ~150px on its shorter side and measures
whether the dominant element stays legible, using an edge-energy +
luminance-spread heuristic on the region the dominant slot occupies.

Constraints honoured (DECISIONS-ep16-18-feasibility.md §2):
- Pillow + NumPy only (B4/B5): no cv2 / scipy / skimage.
- No model, no network (REQ-18.1 AC4).
- Deterministic: identical pixels -> identical verdict.
- Advisory: a sub-score, not a certificate (S3). Missing/undecodable pixels
  skip the predicate and never fail a run (S4 / §2.4).
"""

from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image, ImageFilter

# ~150px on the shorter side (REQ-18.1 AC1).
SHORT_SIDE = 150

# Normalisation targets for the two deterministic signals. Calibrated
# 2026-10-20 on 144 real Chromium renders (6 templates x 4 ratios x 6 clean
# product cutouts): legit copy regions measure edge ~0.24 (median) / spread
# ~0.89, so these targets sit just under the legitimate lower quartile and
# give full credit to a normal poster instead of saturating at a much lower
# target (the pre-calibration 0.10/0.55 saturated every copy region at 1.0,
# which made the pass/fail threshold meaningless). See
# docs/qa/ep18-squint-calibration.md for the measured distributions.
_EDGE_TARGET = 0.20     # mean FIND_EDGES response for "plenty of detail"
_SPREAD_TARGET = 0.70   # p95-p5 luminance range for "plenty of contrast"

# A copy-dominant region at/above this sub-score is treated as legible.
# Calibrated: legitimate copy renders scored min 0.929 (120/120 samples);
# heavy blur max 0.628 and a 75% flat-grey wash max 0.739, so 0.80 separates
# them with a 0.13 margin below the worst legitimate render.
LEGIBLE_THRESHOLD = 0.80
# Product-dominant regions are photographs, not glyphs: their edge energy is
# naturally low (legit median ~0.04) and the metric is report-only for them
# (REQ-18.1 AC6). A separate floor keeps legitimate product posters from
# being reported as failed (legit min 0.274; blurred/overlaid product regions
# max 0.234).
PRODUCT_LEGIBLE_THRESHOLD = 0.24
# Only a *clearly* illegible copy-dominant region trips the actuator, so a
# borderline proxy reading cannot thrash the <=3-iteration loop (S1). This
# sits 0.10 under LEGIBLE_THRESHOLD: blank/blurred copy actuates, a merely
# washed-out reading stays report-only.
ACTUATION_THRESHOLD = 0.70


def decode_data_uri(data_uri) -> Image.Image | None:
    """Decode a ``data:image/png;base64,...`` (or bare base64) string to RGB.

    Returns ``None`` for anything unreadable so callers can skip gracefully.
    """
    if not data_uri or not isinstance(data_uri, str):
        return None
    payload = data_uri.split(",", 1)[1] if data_uri.startswith("data:") else data_uri
    try:
        raw = base64.b64decode(payload)
        img = Image.open(io.BytesIO(raw))
        img.load()
        return img.convert("RGB")
    except Exception:
        return None


def downscale(img: Image.Image, short_side: int = SHORT_SIDE) -> Image.Image:
    """Resize so the shorter side is ``short_side`` px (LANCZOS, deterministic)."""
    w, h = img.size
    if w <= 0 or h <= 0:
        return img
    scale = float(short_side) / float(min(w, h))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return img.resize(size, Image.LANCZOS)


def _clamp_box(box, width: int, height: int):
    x = max(0, min(int(round(box[0])), width))
    y = max(0, min(int(round(box[1])), height))
    x1 = max(x + 1, min(int(round(box[0] + box[2])), width))
    y1 = max(y + 1, min(int(round(box[1] + box[3])), height))
    return x, y, x1, y1


def region_metrics(thumb: Image.Image, region_box, canvas_size,
                   short_side: int = SHORT_SIDE) -> dict:
    """Edge energy + luminance spread of ``region_box`` (canvas px) on ``thumb``."""
    cw, ch = canvas_size
    if cw <= 0 or ch <= 0:
        return {"edge_energy": 0.0, "luminance_spread": 0.0, "sub_score": 0.0}

    tw, th = thumb.size
    sx, sy = tw / float(cw), th / float(ch)
    box = (region_box[0] * sx, region_box[1] * sy,
           region_box[2] * sx, region_box[3] * sy)
    x0, y0, x1, y1 = _clamp_box(box, tw, th)
    crop = thumb.crop((x0, y0, x1, y1))
    gray = crop.convert("L")

    edge_norm = float(np.asarray(gray.filter(ImageFilter.FIND_EDGES), dtype=np.float32).mean()) / 255.0
    arr = np.asarray(gray, dtype=np.float32)
    if arr.size == 0:
        spread_norm = 0.0
    else:
        p5, p95 = np.percentile(arr, [5, 95])
        spread_norm = float(p95 - p5) / 255.0

    score = (
        0.6 * min(1.0, edge_norm / _EDGE_TARGET)
        + 0.4 * min(1.0, spread_norm / _SPREAD_TARGET)
    )
    sub_score = round(min(1.0, max(0.0, score)), 3)
    return {
        "edge_energy": round(edge_norm, 4),
        "luminance_spread": round(spread_norm, 4),
        "sub_score": sub_score,
    }


def run_squint_gate(rendered_b64, dominant: str, region_box, canvas_size,
                    short_side: int = SHORT_SIDE) -> dict:
    """Audit one composed poster. ``dominant`` is ``"headline"`` or ``"product"``."""
    img = decode_data_uri(rendered_b64)
    if img is None:
        return {"skipped": True, "reason": "unreadable_render", "dominant": dominant}

    metrics = region_metrics(downscale(img, short_side), region_box, canvas_size, short_side)
    sub_score = metrics["sub_score"]
    # Product-dominant regions are photographs and are report-only (AC6), so
    # they use a lower calibration floor than copy-dominant regions.
    legible_threshold = (
        PRODUCT_LEGIBLE_THRESHOLD if dominant == "product" else LEGIBLE_THRESHOLD
    )
    is_legible = sub_score >= legible_threshold
    return {
        "skipped": False,
        "dominant": dominant,
        "short_side_px": short_side,
        "sub_score": sub_score,
        "legible_threshold": legible_threshold,
        "edge_energy": metrics["edge_energy"],
        "luminance_spread": metrics["luminance_spread"],
        "is_legible": is_legible,
        # REQ-18.1 AC6: a product-dominant failure is report-only in v1.
        "report_only": dominant == "product",
        "needs_actuation": (
            (not is_legible) and dominant != "product" and sub_score < ACTUATION_THRESHOLD
        ),
    }
