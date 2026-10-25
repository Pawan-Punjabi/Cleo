"""EP-ImageGen: Commercial Ad Image Generation Engine.

Converts Art-Director-engineered commercial prompts into photorealistic,
high-resolution advertising posters using Google Flow with reference image ingredients,
with automatic fallback to curated commercial staging plates and online generators.
"""

from __future__ import annotations

import io
import logging
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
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

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
SCENE_PLATES_DIR = Path(__file__).resolve().parents[3] / "templates" / "_scene-plates"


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


def get_archetype_staging_plate(
    archetype: Optional[str] = None,
    prompt: Optional[str] = None,
) -> Optional[Image.Image]:
    """Resolves curated commercial staging plates from static assets."""
    arch = (archetype or "").lower().strip()
    p_lower = (prompt or "").lower()

    plate_map = {
        "pedestal_studio": STATIC_DIR / "phase1_pedestal_studio_1-1.png",
        "dynamic_splash": STATIC_DIR / "phase1_dynamic_splash_1-1.png",
        "sandwich_editorial": STATIC_DIR / "phase1_sandwich_editorial_1-1.png",
        "standard": STATIC_DIR / "phase1_standard_1-1.png",
    }

    chosen_path: Optional[Path] = None

    if arch in plate_map and plate_map[arch].exists():
        chosen_path = plate_map[arch]
    elif any(k in p_lower for k in ["splash", "water", "beverage", "ice", "liquid"]):
        chosen_path = plate_map["dynamic_splash"]
    elif any(k in p_lower for k in ["pedestal", "marble", "podium", "luxury", "gold", "perfume", "cosmetic"]):
        chosen_path = plate_map["pedestal_studio"]
    elif any(k in p_lower for k in ["floating", "editorial", "shoe", "sneaker", "tech", "headphone"]):
        chosen_path = plate_map["sandwich_editorial"]
    elif plate_map["standard"].exists():
        chosen_path = plate_map["standard"]

    if chosen_path and chosen_path.exists():
        try:
            return Image.open(chosen_path).convert("RGBA")
        except Exception as e:
            logger.warning("Failed to open staging plate %s: %s", chosen_path, e)

    # Check templates/_scene-plates fallback
    scene_fallback = SCENE_PLATES_DIR / "studio-straight-on.png"
    if scene_fallback.exists():
        try:
            return Image.open(scene_fallback).convert("RGBA")
        except Exception:
            pass

    return None


def fetch_pollinations_image(
    prompt: str,
    width: int = 1024,
    height: int = 1024,
    seed: Optional[int] = None,
    timeout: int = 15,
) -> Optional[Image.Image]:
    """Generates an image via Pollinations AI with graceful error handling."""
    if not prompt or not prompt.strip():
        return None
    try:
        params = urllib.parse.urlencode({
            "width": width,
            "height": height,
            "nologo": "true",
            "seed": seed or 42,
        })
        url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            return Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception as e:
        logger.debug("Pollinations image request skipped: %s", e)
        return None


def fetch_raw_ai_image(
    prompt: str,
    model: Optional[str] = None,
    seed: Optional[int] = None,
    width: int = 1024,
    height: int = 1024,
    timeout: int = 80,
    reference_image_path: Optional[str] = None,
    staging_archetype: Optional[str] = None,
    aspect_ratio: Optional[str] = None,
) -> Tuple[Optional[Image.Image], str, bool]:
    """Generates or resolves a master commercial ad poster image.

    Args:
        aspect_ratio: The user's picked output ratio (e.g. "9:16"). Forwarded
            to the Google Flow automation so Flow selects the SAME ratio tab
            before generating — without it Flow keeps whatever ratio its
            settings row last had.

    Returns:
        (image, provider_name, is_full_ai_poster)
    """
    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        logger.debug("Test environment detected; skipping live image generation.")
        return None, "test", False

    if not prompt or not prompt.strip():
        logger.warning("Empty prompt passed to fetch_raw_ai_image.")
        return None, "none", False

    # Tier 1: Google Flow Automation (only attempted if session is authenticated)
    try:
        from app.llm.google_flow import is_flow_profile_initialized, generate_image_google_flow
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
            logger.info("Google Flow returned no image; engaging automatic commercial fallback pipeline.")
        else:
            logger.info("Google Flow not authenticated; activating commercial staging plate engine.")
    except Exception as flow_err:
        logger.warning("Google Flow execution note: %s", flow_err)

    # Tier 2: Curated Commercial Staging Plates
    staging_plate = get_archetype_staging_plate(archetype=staging_archetype, prompt=prompt)
    if staging_plate is not None:
        logger.info("Commercial staging plate resolved for archetype=%s", staging_archetype or "auto")
        return staging_plate, "staging_plate", False

    # Tier 3: Online AI Generation (Pollinations)
    online_img = fetch_pollinations_image(prompt, width=width, height=height, seed=seed)
    if online_img is not None:
        return online_img, "pollinations", False

    return None, "none", False


def generate_commercial_ad_ratios(
    prompt: str,
    ratios: list[str],
    model: Optional[str] = None,
    seed: Optional[int] = None,
    reference_image_path: Optional[str] = None,
    staging_archetype: Optional[str] = None,
) -> AdPostersResult:
    """Generates the master ad image and fits it to all requested ratios.

    The FIRST requested ratio drives the Google Flow run — Flow itself is
    told to generate in that ratio (its settings tab is clicked). In this
    app a Generate click always carries exactly one user-picked ratio, so
    the master image already matches it exactly.
    """
    raw_img, provider, is_full_poster = fetch_raw_ai_image(
        prompt,
        model=model or DEFAULT_MODEL,
        seed=seed,
        reference_image_path=reference_image_path,
        staging_archetype=staging_archetype,
        aspect_ratio=ratios[0] if ratios else None,
    )
    if raw_img is None:
        return AdPostersResult(provider="none", is_full_ai_poster=False)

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
    timeout: int = 80,
    reference_image_path: Optional[str] = None,
    staging_archetype: Optional[str] = None,
) -> Optional[Image.Image]:
    """Generates a single ratio commercial ad image."""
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
