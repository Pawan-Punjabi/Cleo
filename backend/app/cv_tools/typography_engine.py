"""Bundled-Google-Font typographic engine (REQ-4.2).

Provides:
* font resolution from the OFL variable fonts vendored in
  ``backend/static/fonts/`` (Plus Jakarta Sans, Playfair Display, Outfit,
  JetBrains Mono) with graceful fallback to Pillow's default font,
* automatic greedy word-wrapping via ``ImageDraw.textbbox()``,
* dynamic font relaxation: the size steps down in 2pt increments until the
  wrapped block fits inside the element's vertical box without truncation.
"""

from __future__ import annotations

import os

from PIL import ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONT_DIR = os.path.join(BASE_DIR, "static", "fonts")

FAMILIES = {
    "plus_jakarta_sans": "PlusJakartaSans.ttf",
    "playfair_display": "PlayfairDisplay.ttf",
    "playfair_display_italic": "PlayfairDisplay-Italic.ttf",
    "outfit": "Outfit.ttf",
    "jetbrains_mono": "JetBrainsMono.ttf",
}

# REQ-9: the four canonical font_family_preference tokens the contract
# documents (api-contract-v1.md §3.4), mapped to the FAMILIES key the
# renderer and layout state carry on elements.
FAMILY_DISPLAY = {
    "plus_jakarta_sans": "Plus Jakarta Sans",
    "playfair_display": "Playfair Display",
    "outfit": "Outfit",
    "jetbrains_mono": "JetBrains Mono",
}


def canonical_family_key(name: str | None) -> str | None:
    """Map a documented font family name to its engine key (case-insensitive)."""
    if not name:
        return None
    needle = name.strip().lower()
    for key, display in FAMILY_DISPLAY.items():
        if needle == display.lower() or needle == key:
            return key
    return None

_font_cache: dict[tuple, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_path_warned: set[str] = set()


def fonts_installed() -> bool:
    return os.path.isdir(FONT_DIR) and any(f.endswith(".ttf") for f in os.listdir(FONT_DIR))


def load_font(family: str, size: int, weight: int = 400, italic: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a bundled family at a weight; falls back to Pillow's default."""
    family_key = "playfair_display_italic" if italic and family == "playfair_display" else family
    filename = FAMILIES.get(family_key, "")
    path = os.path.join(FONT_DIR, filename) if filename else ""
    if not path or not os.path.isfile(path):
        if family_key and family_key not in _path_warned:
            _path_warned.add(family_key)
        return ImageFont.load_default(size=max(10, int(size)))

    key = (family_key, int(size), int(weight))
    if key not in _font_cache:
        font = ImageFont.truetype(path, max(6, int(size)))
        try:
            axes = font.get_variation_axes()
        except Exception:
            axes = None
        if axes:
            axis_values = []
            for ax in axes:
                tag = ""
                if isinstance(ax, dict):
                    tag = bytes(ax.get("tag") or ax.get("name") or b"...").decode("latin-1", "ignore")
                if tag and ("wght" in tag or "weight" in tag.lower()):
                    value = max(int(ax.get("minimum", 300)), min(int(ax.get("maximum", 900)), int(weight)))
                else:
                    value = int(ax.get("default", 400)) if isinstance(ax, dict) else 400
                axis_values.append(value)
            try:
                font.set_variation_by_axes(axis_values)
            except Exception:
                pass
        _font_cache[key] = font
    return _font_cache[key]


def measure_text(draw: ImageDraw.ImageDraw, font, text: str) -> tuple[int, int]:
    """Return (width, height) of a single text line."""
    bbox = draw.textbbox((0, 0), text, font=font)
    return (bbox[2] - bbox[0], bbox[3] - bbox[1])


def greedy_wrap(draw: ImageDraw.ImageDraw, font, text: str, max_width: int) -> list[str]:
    """Automated greedy word-wrapping (REQ-4.2 AC2)."""
    max_width = max(1, int(max_width))
    lines: list[str] = []
    for paragraph in str(text).splitlines():
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        current = ""
        for word in paragraph.split():
            candidate = word if not current else f"{current} {word}"
            if measure_text(draw, font, candidate)[0] <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                # A single over-long word gets broken on characters.
                if measure_text(draw, font, word)[0] > max_width:
                    chunk = ""
                    for ch in word:
                        if measure_text(draw, font, chunk + ch)[0] > max_width and chunk:
                            lines.append(chunk)
                            chunk = ch
                        else:
                            chunk += ch
                    current = chunk
                else:
                    current = word
        if current:
            lines.append(current)
    return lines


def fit_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    family: str,
    max_width: int,
    max_height: int,
    start_size: int,
    weight: int = 500,
    min_size: int = 10,
    line_height: float = 1.2,
) -> dict:
    """Dynamic font relaxation (REQ-4.2 AC3).

    Wraps the text and, while the wrapped block's height exceeds the allotted
    vertical box, decrements the size in 2pt steps until it fits.
    """
    size = max(min_size, int(start_size))
    font = load_font(family, size, weight=weight)
    lines = greedy_wrap(draw, font, text, max_width)
    line_w, line_h = measure_text(draw, font, text if text else " ")

    def block_h(font, lines):
        if not lines:
            return 0
        bbox = draw.textbbox((0, 0), "Xg", font=font)
        line_box = max(8, bbox[3] - bbox[1])
        return int(line_box * line_height * len(lines))

    while size > min_size and block_h(font, lines) > max(int(max_height), 8):
        size -= 2
        font = load_font(family, size, weight=weight)
        lines = greedy_wrap(draw, font, text, max_width)

    return {
        "font": font,
        "font_size": size,
        "lines": lines,
        "wrapped_height": block_h(font, lines),
        "start_size": int(start_size),
    }


def draw_block(
    draw: ImageDraw.ImageDraw,
    layout_el: dict,
    *,
    family: str = "plus_jakarta_sans",
    weight: int = 500,
    line_height: float = 1.2,
    color=None,
    min_size: int = 10,
    shadow: bool = False,
) -> int:
    """Render one text element with wrap + relaxation; returns size used.

    ``min_size`` is the relaxation floor (REQ-9.1 AC3: the disclaimer block
    passes 8 so long pinned disclaimers still fit their per-ratio box; the
    caller's own bounds remain the last resort).
    """
    text = str(layout_el.get("text", ""))
    if not text:
        return 0
    x, y = int(layout_el.get("x", 0)), int(layout_el.get("y", 0))
    eff_width = int(layout_el.get("w", 300))
    eff_height = int(layout_el.get("h", 120))
    color = color or layout_el.get("color", "#ffffff")
    start_size = int(layout_el.get("font_size", 28))

    block = fit_text_block(
        draw, text, family, eff_width, eff_height,
        start_size, weight=weight, line_height=line_height,
        min_size=min_size,
    )
    font = block["font"]

    line_box = max(8, draw.textbbox((0, 0), "Xg", font=font)[3] - draw.textbbox((0, 0), "Xg", font=font)[1])
    step = int(line_box * line_height)
    cursor_y = y
    for line in block["lines"]:
        if cursor_y + step > y + eff_height + step:
            break
        if shadow:
            # Multi-offset soft drop shadow for maximum crispness and depth over photographic backdrops
            is_light_text = True
            if isinstance(color, str) and color.startswith("#"):
                try:
                    c_clean = color.lstrip("#")
                    if len(c_clean) == 3:
                        c_clean = "".join(c * 2 for c in c_clean)
                    c_rgb = tuple(int(c_clean[i:i+2], 16) for i in (0, 2, 4))
                    is_light_text = sum(c_rgb) / 3 > 120
                except Exception:
                    is_light_text = True
            shadow_fill = (0, 0, 0, 190) if is_light_text else (255, 255, 255, 140)
            for dx, dy in [(1, 2), (2, 2), (0, 2)]:
                draw.text((x + dx, cursor_y + dy), line, fill=shadow_fill, font=font)
        draw.text((x, cursor_y), line, fill=color, font=font)
        cursor_y += step
    return block["font_size"]
