"""EP-ImageGen: Commercial Ad Image Generation Engine.

Converts Art-Director-engineered commercial prompts into photorealistic,
high-resolution advertising posters exclusively using Google Flow with reference image ingredients.
All alternative image generation pipelines and fallback generators have been removed.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Optional, Tuple
from PIL import Image

logger = logging.getLogger(__name__)

# Standard aspect ratio dimensions for programmatic ad creatives
RATIO_DIMENSIONS = {
    "1:1": (1024, 1024),
    "16:9": (1344, 768),
    "4:3": (1152, 864),
    "3:4": (864, 1152),
    "9:16": (768, 1344),
    "4:5": (896, 1120),
    "2:3": (832, 1248),
    "11:17": (816, 1264),
    "A4": (832, 1152),
}

DEFAULT_RATIO = "1:1"
DEFAULT_MODEL = "google/flow"
DEFAULT_TIMEOUT = 240

_last_error: str = ""


class ImageGenerationError(RuntimeError):
    """Live image generation produced nothing; no fallback poster may be drawn."""


def get_last_generation_error() -> str:
    """Reason the most recent live generation produced no image."""
    return _last_error


def _set_last_error(message: str) -> None:
    global _last_error
    _last_error = message


class AdPostersResult(dict):
    """Dictionary mapping aspect_ratio -> PIL.Image with provider provenance metadata."""
    def __init__(self, *args, provider: str = "none", is_full_ai_poster: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.provider = provider
        self.is_full_ai_poster = is_full_ai_poster


def _fit_to_ratio(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Smart-crops and scales an image to match the target aspect ratio."""
    target_aspect = target_w / target_h
    current_aspect = img.width / img.height

    if current_aspect > target_aspect:
        new_w = int(img.height * target_aspect)
        offset = (img.width - new_w) // 2
        img = img.crop((offset, 0, offset + new_w, img.height))
    else:
        new_h = int(img.width / target_aspect)
        offset = (img.height - new_h) // 2
        img = img.crop((0, offset, img.width, offset + new_h))

    return img.resize((target_w, target_h), Image.Resampling.LANCZOS)


def fetch_raw_ai_image(
    prompt: str,
    model: Optional[str] = None,
    seed: Optional[int] = None,
    width: int = 1024,
    height: int = 1024,
    timeout: int = DEFAULT_TIMEOUT,
    reference_image_path: Optional[str] = None,
    staging_archetype: Optional[str] = None,
    aspect_ratio: Optional[str] = None,
) -> Tuple[Optional[Image.Image], str, bool]:
    """Generates a master commercial ad poster image exclusively via Google Flow.

    Args:
        aspect_ratio: The user's picked output ratio (e.g. "9:16"). Forwarded
            to the Google Flow automation so Flow selects the SAME ratio tab
            before generating.

    Returns:
        (image, provider_name, is_full_ai_poster)
    """
    _set_last_error("")

    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        logger.debug("Test environment detected; skipping live image generation.")
        return None, "test", False

    if not prompt or not prompt.strip():
        logger.warning("Empty prompt passed to fetch_raw_ai_image.")
        _set_last_error("The image prompt was empty.")
        return None, "none", False

    # Strictly Google Flow Automation - No other image generation pipeline or fallback
    try:
        from app.llm.google_flow import (
            generate_image_google_flow,
            get_last_generation_error,
            is_flow_profile_initialized,
        )
        if is_flow_profile_initialized():
            logger.info("Authenticated Google Flow session active; attempting generation...")
            flow_img = generate_image_google_flow(
                prompt,
                aspect_ratio=aspect_ratio or "1:1",
                timeout=timeout,
                reference_image_path=reference_image_path,
            )
            if flow_img is not None:
                is_full = bool(reference_image_path and os.path.isfile(reference_image_path))
                return flow_img, "google_flow", is_full
            reason = get_last_generation_error() or "Google Flow returned no image."
            logger.warning("Google Flow generation returned no image: %s", reason)
            _set_last_error(reason)
        else:
            from app.llm.google_flow import get_last_login_error
            logger.warning("Google Flow is not authenticated; cannot generate image.")
            _set_last_error(
                get_last_login_error()
                or "Google Flow is not authenticated. Click 'Connect Flow' in the header (or run 'python backend/scripts/setup_google_flow.py') to sign in."
            )
    except Exception as flow_err:
        logger.error("Google Flow execution failed: %s", flow_err)
        _set_last_error(f"Google Flow execution failed: {flow_err}")

    return None, "none", False


def generate_commercial_ad_ratios(
    prompt: str,
    ratios: list[str],
    model: Optional[str] = None,
    seed: Optional[int] = None,
    reference_image_path: Optional[str] = None,
    staging_archetype: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> AdPostersResult:
    """Generates the master ad image exclusively via Google Flow and fits it to all requested ratios."""
    raw_img, provider, is_full_poster = fetch_raw_ai_image(
        prompt,
        model=model or DEFAULT_MODEL,
        seed=seed,
        timeout=timeout,
        reference_image_path=reference_image_path,
        staging_archetype=staging_archetype,
        aspect_ratio=ratios[0] if ratios else None,
    )
    if raw_img is None:
        return AdPostersResult(provider=provider, is_full_ai_poster=False)

    results = AdPostersResult(provider=provider, is_full_ai_poster=is_full_poster)
    for ar in ratios:
        tw, th = RATIO_DIMENSIONS.get(ar, RATIO_DIMENSIONS[DEFAULT_RATIO])
        results[ar] = _fit_to_ratio(raw_img.copy(), tw, th)

    return results


def generate_image_from_prompt(
    prompt: str,
    aspect_ratio: str = DEFAULT_RATIO,
    model: Optional[str] = None,
    seed: Optional[int] = None,
    timeout: int = DEFAULT_TIMEOUT,
    reference_image_path: Optional[str] = None,
    staging_archetype: Optional[str] = None,
) -> Optional[Image.Image]:
    """Generates a single ratio commercial ad image exclusively via Google Flow."""
    tw, th = RATIO_DIMENSIONS.get(aspect_ratio, RATIO_DIMENSIONS[DEFAULT_RATIO])
    raw, _, _ = fetch_raw_ai_image(
        prompt,
        model=model or DEFAULT_MODEL,
        seed=seed,
        width=tw,
        height=th,
        timeout=timeout,
        reference_image_path=reference_image_path,
        staging_archetype=staging_archetype,
        aspect_ratio=aspect_ratio,
    )
    if raw is None:
        return None
    return _fit_to_ratio(raw, tw, th)
