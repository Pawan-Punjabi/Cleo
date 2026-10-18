"""Background removal & sub-pixel alpha matting (REQ-1.2).

Engine: ``rembg.new_session("birefnet-general")`` held as a lazy singleton so
the ONNX weights load once per process. When host RAM is constrained (<4GB)
or the BiRefNet session/model is unavailable, the initializer falls back
gracefully to ``isnet-general-use`` (then the legacy ``u2net`` network).
If neural inference fails or stalls beyond ``CLEO_MATTING_TIMEOUT`` (12s), an
adaptive Otsu edge-preserving thresholding pass rescues the ingest request
(REQ-1.2 AC3). Gaze classification is delegated to
:mod:`app.cv_tools.contour_gaze` (REQ-1.3), replacing the legacy
``mid_x > width/2`` heuristic.
"""

from __future__ import annotations

import io
import os
import queue
import threading

import numpy as np
from PIL import Image

# Documentary names, in preference order. The first entry may be overridden.
PREFERRED_MODELS = ("birefnet-general", "isnet-general-use", "u2net")

_session = None
_session_model = None
_session_lock = threading.Lock()


def _host_ram_bytes() -> int | None:
    try:
        import psutil

        return int(psutil.virtual_memory().total)
    except Exception:
        return None


def _configured_model() -> str:
    return os.getenv("CLEO_MATTING_MODEL", PREFERRED_MODELS[0])


def _ordered_candidates() -> list[str]:
    preferred = _configured_model()
    ordered = [preferred] + [m for m in PREFERRED_MODELS if m != preferred]
    # RAM-constrained hosts cannot afford the full BiRefNet weights.
    ram = _host_ram_bytes()
    if ram is not None and ram < 4 * 1024 ** 3:
        ordered = [m for m in ordered if m != "birefnet-general"]
    return ordered


def get_matting_session():
    """Return the persisted rembg session for the highest viable model."""
    global _session, _session_model
    with _session_lock:
        if _session is not None:
            return _session, _session_model
        from rembg import new_session, remove  # noqa: F401  (import check)

        last_error = None
        for name in _ordered_candidates():
            try:
                _session = new_session(name)
                _session_model = name
                return _session, _session_model
            except Exception as exc:  # model download / ONNX init failure
                last_error = exc
                continue
        raise RuntimeError(f"no rembg session could be initialized: {last_error}")


def _otsu_fallback(raw_img: Image.Image) -> Image.Image:
    """Adaptive Otsu edge-preserving fallback matting (REQ-1.2 AC3)."""
    import cv2

    img_np = np.array(raw_img.convert("RGB"))
    gray = cv2.cvtColor(img_np, cv2.COLOR_RGB2GRAY)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    edges = cv2.Canny(gray, 60, 180)
    mask = cv2.bitwise_or(mask, edges)

    result = np.array(raw_img)
    result[:, :, 3] = mask
    # Feather the alpha channel for softer, anti-aliased edges.
    alpha = cv2.GaussianBlur(result[:, :, 3].astype(np.uint8), (3, 3), 0)
    result[:, :, 3] = alpha
    result[:, :, 3] = alpha
    return Image.fromarray(result)


def _run_rembg_model(raw_img: Image.Image, session) -> Image.Image:
    """Execute one neural inference pass, honoring the configured timeout.

    Inference runs on a daemon worker so a stall never blocks the request:
    on timeout we immediately raise and the caller applies the Otsu fallback
    (REQ-1.2 AC3).
    """
    from rembg import remove

    timeout_s = float(os.getenv("CLEO_MATTING_TIMEOUT", "12"))
    out_queue: queue.SimpleQueue = queue.SimpleQueue()

    def _worker() -> None:
        try:
            out_queue.put(("ok", remove(raw_img, session=session)))
        except Exception as exc:
            out_queue.put(("error", exc))

    threading.Thread(
        target=_worker, daemon=True, name="cleo-matting-inference"
    ).start()
    try:
        status, payload = out_queue.get(timeout=timeout_s)
    except queue.Empty:
        raise TimeoutError(f"neural matting exceeded {timeout_s}s")

    if status == "error":
        raise RuntimeError(str(payload))
    return payload


def remove_background_and_segment(image_input) -> tuple[Image.Image, dict]:
    """
    Isolates the product from a raw image via BiRefNet (or fallback) matting
    and returns ``(transparent_RGBA_Image, bbox_with_gaze_dict)``.
    """
    if isinstance(image_input, str):
        raw_img = Image.open(image_input).convert("RGBA")
    elif isinstance(image_input, bytes):
        raw_img = Image.open(io.BytesIO(image_input)).convert("RGBA")
    else:
        raw_img = image_input.convert("RGBA")

    width, height = raw_img.size

    try:
        session, model_name = get_matting_session()
        out_img = _run_rembg_model(raw_img, session)
        model_used = model_name
    except Exception as exc:
        print(f"rembg fallback triggered ({type(exc).__name__}): {exc}")
        out_img = _otsu_fallback(raw_img)
        model_used = "otsu-heuristic"

    alpha = np.array(out_img)[:, :, 3]

    # Gaze + geometry off the matting result (REQ-1.3).
    from app.cv_tools.contour_gaze import estimate_gaze_from_alpha

    gaze = estimate_gaze_from_alpha(alpha, width, height)

    bbox = dict(gaze)
    bbox["canvas_size"] = {"width": width, "height": height}
    bbox["matting_model"] = model_used
    return out_img, bbox
