"""DOM helpers, ratio selection, prompt shaping, and image extraction for Google Flow."""

from __future__ import annotations

import io
import logging
import re
from typing import Optional

from PIL import Image

logger = logging.getLogger(__name__)

_FLOW_RATIOS = ("16:9", "4:3", "1:1", "3:4", "9:16")

_RATIO_ICON_MAP = {
    "16:9": "crop_16_9",
    "4:3": "crop_landscape",
    "1:1": "crop_square",
    "3:4": "crop_portrait",
    "9:16": "crop_9_16",
}

_RATIO_ORIENTATIONS = {
    "9:16": "portrait vertical 9:16",
    "3:4": "portrait 3:4",
    "1:1": "square 1:1",
    "4:3": "landscape 4:3",
    "16:9": "widescreen 16:9",
}

_STRIP_EMPTY_STAGE_PHRASES = (
    "Do NOT draw any product on the pedestal. No watches, no shoes, no devices, no bottles.",
    "Do NOT draw any product on the pedestal.",
    "Empty central platform with clean negative space for product placement.",
    "empty central podium with pristine negative space ready for product placement",
    "clean quiet central stage area with negative space for product placement",
    "clean central focal zone ready for product placement",
    "empty center stage",
    "No text, no letters, no words, no typography, no watermarks.",
)

_HIGH_RES_SIZE_RE = re.compile(r"=s\d+(-[a-z]+)?$")

_TILE_SNAPSHOT_JS = """() => {
    const imgs = Array.from(document.querySelectorAll(
        'flow-grid-tile-container img, flow-image-tile img, img.image, flow-tile-container img'
    )).map(i => i.src || '').filter(Boolean);
    const firstTile = document.querySelector('flow-grid-tile-container, flow-tile-container');
    const firstImg = firstTile ? firstTile.querySelector('img') : null;
    return {
        all: imgs,
        firstSrc: firstImg ? (firstImg.src || null) : null
    };
}"""

_TOP_TILE_INFO_JS = """() => {
    const tile = document.querySelector('flow-grid-tile-container, flow-tile-container');
    if (!tile) return null;
    const img = tile.querySelector('img.image, img[src*="/asb/"], img[src*="flow-content"], img');
    const prog = tile.querySelector('[class*="progress"], [class*="percentage"], [class*="loading"]');
    return {
        hasImg: !!img,
        src: img ? (img.src || null) : null,
        naturalWidth: img ? img.naturalWidth : 0,
        naturalHeight: img ? img.naturalHeight : 0,
        prog: prog ? prog.textContent.trim() : null
    };
}"""

_NEW_TILES_JS = """(seenList) => {
    const seen = new Set(seenList);
    const imgs = Array.from(document.querySelectorAll(
        'flow-grid-tile-container img, flow-image-tile img, img.image'
    ));
    return imgs.map(i => ({
        src: i.src || '',
        w: i.naturalWidth || 0,
        h: i.naturalHeight || 0
    })).filter(x => x.src && !seen.has(x.src) && x.w > 100);
}"""

_MARK_DOM_CANDIDATES_JS = """(seenList) => {
    const seen = new Set(seenList);
    document.querySelectorAll('img[data-cleo-cand]').forEach(e => e.removeAttribute('data-cleo-cand'));
    const pb = document.querySelector("div.ProseMirror, div[contenteditable='true']");
    let promptBox = null;
    if (pb) {
        promptBox = pb.closest('form') || pb.parentElement;
        for (let i = 0; i < 3 && promptBox; i++) {
            promptBox = promptBox.parentElement;
        }
    }
    const marked = [];
    for (const el of document.images) {
        const src = (el.src || '').split('?')[0];
        if (!src || seen.has(src)) continue;
        if (promptBox && promptBox.contains(el)) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 200 || r.height < 200) continue;
        el.setAttribute('data-cleo-cand', 'y');
        marked.push({ w: r.width, h: r.height });
    }
    return marked;
}"""


def dismiss_overlays(page) -> None:
    """Closes open Flow dialogs and disables lingering CDK overlay backdrops."""
    try:
        page.keyboard.press("Escape")
        page.evaluate("document.querySelectorAll('.cdk-overlay-backdrop').forEach(e => e.style.pointerEvents = 'none')")
    except Exception:
        pass


def open_stealth_page(context):
    """Returns the active page in context with webdriver detection masked."""
    page = context.pages[0] if context.pages else context.new_page()
    try:
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    except Exception:
        pass
    return page


def normalize_flow_ratio(aspect_ratio: str) -> str:
    """Maps app ratio strings onto Flow's five tabs (16:9, 4:3, 1:1, 3:4, 9:16)."""
    ar = (aspect_ratio or "1:1").strip().upper()
    aliases = {
        "A4": "3:4", "A4 PORTRAIT": "3:4", "A4P": "3:4",
        "3:4": "3:4", "4:5": "3:4", "2:3": "3:4", "11:17": "3:4",
        "9:16": "9:16", "STORY": "9:16", "REELS": "9:16", "VERTICAL": "9:16",
        "1:1": "1:1", "SQUARE": "1:1",
        "16:9": "16:9", "LANDSCAPE": "16:9", "WIDE": "16:9", "BANNER": "16:9",
        "4:3": "4:3",
    }
    if ar in aliases:
        return aliases[ar]
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)$", ar)
    if m:
        w, h = float(m.group(1)), float(m.group(2))
        cand = f"{int(w)}:{int(h)}"
        if cand in _FLOW_RATIOS:
            return cand
        if h > 0:
            ratio = w / h
            targets = {"16:9": 16 / 9, "4:3": 4 / 3, "1:1": 1.0, "3:4": 3 / 4, "9:16": 9 / 16}
            return min(targets, key=lambda k: abs(targets[k] - ratio))
    return "1:1"


def parse_aspect_ratio_float(aspect_ratio: Optional[str]) -> Optional[float]:
    """``"3:4"`` -> 0.75; ``"A4"`` -> 210/297; unknown -> None."""
    if not aspect_ratio:
        return None
    ar = aspect_ratio.strip().upper()
    if ar in ("A4", "A4 PORTRAIT", "A4P"):
        return 210.0 / 297.0
    if ar in ("A4 LANDSCAPE", "A4L"):
        return 297.0 / 210.0
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)$", ar)
    if m:
        h = float(m.group(2))
        return (float(m.group(1)) / h) if h else None
    return None


def select_flow_aspect_ratio(page, aspect_ratio: str) -> bool:
    """Selects the requested output ratio in Flow's settings popover."""
    wanted = normalize_flow_ratio(aspect_ratio)
    expected_icon = _RATIO_ICON_MAP.get(wanted)
    logger.info("Applying requested Flow aspect ratio: %s (normalized: %s)", aspect_ratio, wanted)

    try:
        trigger = page.locator(
            "button.settings-trigger-button, button[aria-label='Settings trigger'], button:has-text('crop_')"
        ).first
        if trigger.is_visible(timeout=3000):
            text = trigger.inner_text() or ""
            if (expected_icon and expected_icon in text) or wanted in text:
                logger.info("Flow output ratio %s is already active.", wanted)
                return True

        popover = page.locator("flow-prompt-box-settings, flow-toggles, mat-button-toggle-group").first
        if not popover.is_visible(timeout=1000):
            if trigger.is_visible():
                trigger.click(force=True)
                page.wait_for_timeout(800)
            else:
                any_settings = page.locator("button[aria-label*='Settings' i], button[aria-label*='options' i]").first
                if any_settings.is_visible(timeout=2000):
                    any_settings.click(force=True)
                    page.wait_for_timeout(800)

        toggle = page.locator(
            f"mat-button-toggle:has-text('{wanted}'), button.mat-button-toggle-button:has-text('{wanted}')"
        ).first
        if not toggle.is_visible(timeout=2000) and expected_icon:
            toggle = page.locator(
                f"mat-button-toggle:has-text('{expected_icon}'), button:has-text('{expected_icon}')"
            ).first

        if not toggle.is_visible(timeout=2000):
            logger.warning("Could not find Flow ratio toggle for %s in popover.", wanted)
            return False

        toggle.click(force=True)
        page.wait_for_timeout(800)
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        except Exception:
            pass
        return True
    except Exception as e:
        logger.warning("Error while selecting Flow ratio %s: %s", wanted, e)
        return False


def prepare_flow_prompt(
    prompt: str,
    *,
    has_uploaded_ref: bool,
    has_ref_file: bool,
    aspect_ratio: str,
    ratio_selected: bool,
) -> str:
    """Strips empty-stage directives and anchors reference-product & orientation instructions."""
    cleaned = prompt.strip()
    for phrase in _STRIP_EMPTY_STAGE_PHRASES:
        cleaned = cleaned.replace(phrase, "")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    if has_uploaded_ref:
        ref_prefix = (
            "IMPORTANT: The attached image chip IS the actual product to advertise. "
            "Do NOT invent or hallucinate a different product. "
            "Render the EXACT packaging from the reference: same label artwork, same brand logo, "
            "same colors, same typography, same shape and proportions — pixel-accurate. "
            "Place THIS exact product (not a generic substitute) in the following scene: "
        )
        if not any(k in cleaned.lower() for k in ("exact packaging", "pixel-accurate", "keep the exact product")):
            cleaned = f"{ref_prefix}{cleaned}"
    elif has_ref_file:
        if not any(k in cleaned.lower() for k in ("commercial advertising", "commercial product", "commercial poster")):
            cleaned = f"Full commercial product advertising poster: {cleaned}"

    if not ratio_selected:
        orientation = _RATIO_ORIENTATIONS.get(normalize_flow_ratio(aspect_ratio))
        if orientation:
            cleaned = (
                f"[Output format: a {orientation} image. Compose the entire poster "
                "in this exact orientation; do not letterbox or add side panels.] "
                + cleaned
            )
    return cleaned


def too_similar_to_reference(
    generated: Image.Image,
    reference: Optional[Image.Image],
    max_mean_diff: float = 0.10,
) -> bool:
    """True when an image is essentially the raw uploaded reference photo."""
    if reference is None:
        return False
    try:
        da = list(generated.convert("L").resize((32, 32)).getdata())
        db = list(reference.convert("L").resize((32, 32)).getdata())
        diff = sum(abs(x - y) for x, y in zip(da, db)) / (len(da) * 255.0)
        return diff < max_mean_diff
    except Exception:
        return False


def _aspect_matches(img: Image.Image, target_aspect: Optional[float]) -> bool:
    if target_aspect is None or img.height == 0:
        return True
    gen_aspect = img.width / float(img.height)
    return abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.20


def accept_candidate_image(
    raw_bytes: bytes,
    ref_img: Optional[Image.Image],
    target_aspect: Optional[float],
    fallback_off_aspect: Optional[Image.Image],
    *,
    allow_off_aspect: bool = False,
) -> tuple[Optional[Image.Image], Optional[Image.Image], bool]:
    """Decodes and validates candidate image bytes.

    Returns ``(accepted_image, updated_fallback, rejected_invalid_or_ref)``.
    """
    try:
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
    except Exception:
        return None, fallback_off_aspect, True

    if too_similar_to_reference(img, ref_img):
        return None, fallback_off_aspect, True

    if _aspect_matches(img, target_aspect) or allow_off_aspect:
        return img, fallback_off_aspect, False

    return None, (fallback_off_aspect or img), False


def fetch_tile_candidate(
    context,
    cand_url: str,
    ref_img: Optional[Image.Image],
    target_aspect: Optional[float],
    fallback_off_aspect: Optional[Image.Image],
    *,
    allow_off_aspect: bool,
) -> tuple[Optional[Image.Image], Optional[Image.Image]]:
    """Downloads a generated Flow tile URL (upgrading =sN size params when available)."""
    high_res_url = _HIGH_RES_SIZE_RE.sub("=s1600-rw", cand_url) if "=s" in cand_url else cand_url
    resp = context.request.get(high_res_url)
    if resp.status != 200 and high_res_url != cand_url:
        resp = context.request.get(cand_url)
    if resp.status != 200:
        return None, fallback_off_aspect

    raw = resp.body()
    img, fallback_off_aspect, _ = accept_candidate_image(
        raw,
        ref_img,
        target_aspect,
        fallback_off_aspect,
        allow_off_aspect=allow_off_aspect,
    )
    if img is not None:
        logger.info("Retrieved generated image from Google Flow tile (%dx%d, %d bytes)", img.width, img.height, len(raw))
    return img, fallback_off_aspect


def snapshot_pre_generation(page) -> tuple[set[str], Optional[str], set[str]]:
    """Captures existing tile URLs and full-DOM image srcs prior to clicking Start."""
    existing_tile_srcs: set[str] = set()
    first_tile_src_before: Optional[str] = None
    dom_before: set[str] = set()
    try:
        snap = page.evaluate(_TILE_SNAPSHOT_JS)
        existing_tile_srcs = set((snap or {}).get("all") or [])
        first_tile_src_before = (snap or {}).get("firstSrc")
    except Exception as err:
        logger.debug("Tile pre-snapshot note: %s", err)

    try:
        dom_before = set(
            page.evaluate("() => Array.from(document.images).map(i => (i.src || '').split('?')[0]).filter(Boolean)")
            or []
        )
    except Exception as err:
        logger.debug("Full-DOM pre-snapshot note: %s", err)

    logger.info("Pre-generation snapshot: %d tile(s), %d DOM img(s).", len(existing_tile_srcs), len(dom_before))
    return existing_tile_srcs, first_tile_src_before, dom_before


def collect_dom_fallback_candidate(
    page,
    dom_before: set[str],
    ref_img: Optional[Image.Image],
    target_aspect: Optional[float],
    fallback_off_aspect: Optional[Image.Image],
) -> tuple[Optional[Image.Image], Optional[Image.Image]]:
    """Screenshoots newly appeared non-prompt-box <img> elements as a DOM fallback."""
    try:
        marked = page.evaluate(_MARK_DOM_CANDIDATES_JS, list(dom_before)) or []
    except Exception as err:
        logger.debug("DOM candidate marking note: %s", err)
        return None, fallback_off_aspect

    if not marked:
        return None, fallback_off_aspect

    cands = page.locator("img[data-cleo-cand='y']").all()

    def _aspect_rank(i: int):
        w, h = marked[i].get("w", 0), marked[i].get("h", 0)
        el_aspect = (w / h) if h else 0.0
        dist = abs(el_aspect - target_aspect) / max(target_aspect, 1e-6) if target_aspect else 0.0
        return (dist, -(w * h), -i)

    for idx in sorted(range(len(cands)), key=_aspect_rank):
        if idx >= len(cands):
            continue
        try:
            raw = cands[idx].screenshot()
        except Exception:
            continue
        if len(raw) <= 30_000:
            continue
        img, fallback_off_aspect, _ = accept_candidate_image(
            raw, ref_img, target_aspect, fallback_off_aspect, allow_off_aspect=False
        )
        if img is not None:
            logger.info("Scraped fresh rendered image from DOM (%d bytes, %dx%d)", len(raw), img.width, img.height)
            return img, fallback_off_aspect
    return None, fallback_off_aspect


def collect_network_candidate(
    captured_image_bytes: list[bytes],
    ref_img: Optional[Image.Image],
    target_aspect: Optional[float],
    fallback_off_aspect: Optional[Image.Image],
) -> tuple[Optional[Image.Image], Optional[Image.Image]]:
    """Evaluates intercepted response payloads as a final fallback."""
    if not captured_image_bytes:
        return None, fallback_off_aspect

    captured_image_bytes.sort(key=len, reverse=True)
    for raw in list(captured_image_bytes):
        img, fallback_off_aspect, rejected = accept_candidate_image(
            raw, ref_img, target_aspect, fallback_off_aspect, allow_off_aspect=False
        )
        if rejected:
            captured_image_bytes.remove(raw)
            continue
        if img is not None:
            logger.info("Received generated image from network stream (%d bytes, %dx%d)", len(raw), img.width, img.height)
            return img, fallback_off_aspect
    return None, fallback_off_aspect
