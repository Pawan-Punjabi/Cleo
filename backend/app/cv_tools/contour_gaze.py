"""Contour moment inertia gaze estimation (REQ-1.3).

Replaces the naive flashback ``mid_x > width/2`` heuristic with a
deterministic OpenCV analysis of the segmented alpha mask:

* ``cv2.moments`` on the mask gives the mass centroid (x, y) and central
  moments (mu20, mu02, mu11, mu30) of the product silhouette.
* The principal inertia axis angle comes from
  ``theta = 0.5 * atan2(2*mu11, mu20 - mu02)``; ``cv2.minAreaRect`` is used as
  a cross-check for the oriented bounding box of the blob.
* Horizontal mass skewness ``mu30 / mu20**1.5`` and the centroid position map
  deterministically to ``gaze_direction`` in {"left", "right", "center"} so
  the layout adapter can place copy opposite the product's visual weight.
"""

from __future__ import annotations

import numpy as np

# Below this skew + centroid asymmetry the mass is too balanced to call a side.
AMBIGUITY_BAND = 0.06


def estimate_gaze_from_alpha(
    alpha_mask: np.ndarray,
    canvas_width: int,
    canvas_height: int,
) -> dict:
    """Classify gaze direction from the product's alpha mask.

    Returns a dict with ``gaze_direction``, centroid, principal-axis angle,
    skewness and the geometry the ``product_bbox`` contract documents
    (``x``, ``y``, ``w``, ``h`` + relatives). Never raises: an unreadable mask
    degrades to a centered classification.
    """
    fallback_box = _centered_box(canvas_width, canvas_height)
    try:
        import cv2
    except ImportError:
        return _as_result(None, fallback_box, canvas_width, canvas_height)

    mask_u8 = np.clip(alpha_mask, 0, 255).astype(np.uint8)
    if mask_u8.max() > 1:
        mask_u8 = np.where(mask_u8 > 30, 255, 0).astype(np.uint8)
    if cv2.countNonZero(mask_u8) < 25:
        return _as_result(None, fallback_box, canvas_width, canvas_height)

    m = cv2.moments(mask_u8, binaryImage=True)
    if m["m00"] == 0:
        return _as_result(None, fallback_box, canvas_width, canvas_height)

    centroid_x = m["m10"] / m["m00"]
    centroid_y = m["m01"] / m["m00"]

    mu20 = m["mu20"] / m["m00"]
    mu02 = m["mu02"] / m["m00"]
    mu11 = m["mu11"] / m["m00"]
    mu30 = m["mu30"] / m["m00"]

    theta = 0.5 * float(np.arctan2(2 * mu11, mu20 - mu02))
    skew_x = float(mu30) / float(mu20 ** 1.5) if mu20 > 0 else 0.0

    # Gaze semantics (baseline-compatible, see saliency_sim.simulate_visual_
    # saliency): the label names the side the *attention* should flow to, i.e.
    # where layout_adapter places the headline, which is opposite the product's
    # visual weight. Mass-heavy right => "left", mass-heavy left => "right",
    # and a balanced/skew-neutral centroid inside the ambiguity band => "center".
    centroid_over_center = centroid_x > canvas_width / 2
    leanness = abs(centroid_x - canvas_width / 2) / max(1, canvas_width / 2)
    skew_signal = -np.sign(skew_x) if abs(skew_x) > 0.02 else 0.0

    if leanness < AMBIGUITY_BAND and skew_signal == 0.0:
        direction = "center"
    elif skew_signal != 0.0 and leanness < AMBIGUITY_BAND:
        direction = "right" if skew_signal > 0 else "left"
    elif centroid_over_center:
        direction = "left"
    else:
        direction = "right"

    # Oriented bounding box cross-check (documents the physical extent of the
    # blob even though classification is moment-based).
    _, _, minrect = None, None, cv2.minAreaRect(
        np.column_stack(np.where(mask_u8 > 0)).astype(np.float32)
    )
    rect_angle = float(minrect[2])

    x, y, w, h = cv2.boundingRect(mask_u8)
    box = {
        "x": int(x),
        "y": int(y),
        "w": int(w),
        "h": int(h),
        "relative_x": round(x / canvas_width, 3) if canvas_width else 0,
        "relative_y": round(y / canvas_height, 3) if canvas_height else 0,
        "relative_w": round(w / canvas_width, 3) if canvas_width else 0,
        "relative_h": round(h / canvas_height, 3) if canvas_height else 0,
    }
    return _as_result(
        direction, box, canvas_width, canvas_height,
        centroid=(centroid_x, centroid_y), theta=theta,
        skew_x=skew_x, rect_angle=rect_angle,
    )


def _centered_box(canvas_width: int, canvas_height: int) -> dict:
    """Geometric default box used when the silhouette is unreadable."""
    x0, y0 = canvas_width // 5, canvas_height // 5
    w, h = canvas_width // 5 * 3, canvas_height // 5 * 3
    return {
        "x": x0,
        "y": y0,
        "w": w,
        "h": h,
        "relative_x": round(x0 / canvas_width, 3) if canvas_width else 0,
        "relative_y": round(y0 / canvas_height, 3) if canvas_height else 0,
        "relative_w": round(w / canvas_width, 3) if canvas_width else 0,
        "relative_h": round(h / canvas_height, 3) if canvas_height else 0,
    }


def _as_result(
    direction, box, canvas_width, canvas_height,
    centroid=None, theta=None, skew_x=None, rect_angle=None,
) -> dict:
    return {
        "gaze_direction": direction or "center",
        "x": box["x"],
        "y": box["y"],
        "w": box["w"],
        "h": box["h"],
        "relative_x": box["relative_x"],
        "relative_y": box["relative_y"],
        "relative_w": box["relative_w"],
        "relative_h": box["relative_h"],
        "canvas_size": {"width": canvas_width, "height": canvas_height},
        "centroid": None if centroid is None else {
            "x": round(float(centroid[0]), 2),
            "y": round(float(centroid[1]), 2),
        },
        "principal_axis_angle": None if theta is None else round(theta, 6),
        "mass_skewness_x": None if skew_x is None else round(skew_x, 6),
        "min_area_rect_angle": None if rect_angle is None else round(rect_angle, 3),
    }
