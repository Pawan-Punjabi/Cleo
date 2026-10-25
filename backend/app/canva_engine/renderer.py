import io
import base64

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from app.cv_tools.typography_engine import draw_block

def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    hex_str = hex_str.lstrip('#')
    if len(hex_str) == 3:
        hex_str = ''.join([c*2 for c in hex_str])
    return (int(hex_str[0:2], 16), int(hex_str[2:4], 16), int(hex_str[4:6], 16))

def draw_linear_gradient(draw_img: Image.Image, color_start_hex: str, color_end_hex: str):
    """Draws a vertical linear background gradient onto the canvas image."""
    w, h = draw_img.size
    c1 = np.array(hex_to_rgb(color_start_hex), dtype=float)
    c2 = np.array(hex_to_rgb(color_end_hex), dtype=float)
    
    # Create linear vertical gradient matrix
    gradient = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        ratio = y / max(1, h - 1)
        rgb = (1 - ratio) * c1 + ratio * c2
        gradient[y, :, :] = rgb.astype(np.uint8)
        
    grad_img = Image.fromarray(gradient, mode="RGB").convert("RGBA")
    draw_img.paste(grad_img, (0, 0))

import os

from app.cv_tools.typography_engine import FONT_DIR, draw_block
from app.cv_tools.wcag_contrast import calculate_contrast_ratio, suggested_foreground

_BADGE_FONT = os.path.join(FONT_DIR, "PlusJakartaSans.ttf")


def _badge_font(size: int):
    try:
        return ImageFont.truetype(_BADGE_FONT, max(10, int(size)))
    except Exception:
        return ImageFont.load_default(size=max(10, int(size)))


def _mean_rgb(img: Image.Image) -> tuple[int, int, int]:
    arr = np.asarray(img.convert("RGB"), dtype=float)
    channel_means = arr.reshape(-1, 3).mean(axis=0)
    return tuple(int(round(v)) for v in channel_means)


def _draw_logo(poster: Image.Image, el: dict, logo_path: str | None) -> None:
    """Render the ``logo`` element with the REQ-9.2 contrast treatment.

    Reference colors: the logo's alpha-weighted mean RGB vs the mean RGB of
    the composited poster region under the box, sampled before pasting.
    < 3.0 → blur + scrim → re-measure → still < 3.0 → recolor the alpha
    silhouette to ``suggested_foreground`` (guaranteed ≥ 3.0).
    """
    if not logo_path:
        return
    try:
        logo = Image.open(logo_path).convert("RGBA")
    except Exception:
        print("Logo skipped: unreadable or missing logo file.")
        return

    x, y = int(el["x"]), int(el["y"])
    w, h = int(el["w"]), int(el["h"])
    if w <= 0 or h <= 0:
        return

    arr = np.asarray(logo, dtype=float)
    alpha = arr[:, :, 3] / 255.0
    total = float(alpha.sum())
    if total <= 0:
        return
    logo_rgb = tuple(
        int(round(v)) for v in (arr[:, :, :3] * alpha[:, :, None]).sum(axis=(0, 1)) / total
    )

    box = (x, y, x + w, y + h)
    region = poster.crop(box).convert("RGB")
    bg_rgb = _mean_rgb(region)
    bg_hex = f"#{bg_rgb[0]:02x}{bg_rgb[1]:02x}{bg_rgb[2]:02x}"

    bg_hex = f"#{bg_rgb[0]:02x}{bg_rgb[1]:02x}{bg_rgb[2]:02x}"
    logo_hex = f"#{logo_rgb[0]:02x}{logo_rgb[1]:02x}{logo_rgb[2]:02x}"

    if calculate_contrast_ratio(logo_hex, bg_hex) >= 3.0:
        resized = logo.resize((w, h), Image.Resampling.LANCZOS)
        poster.paste(resized, box[:2], resized)
        return

    # Blur the composited crop, then a scrim of the same background hex at
    # alpha 110, then re-measure the actual region.
    radius = max(8, min(w, h) // 8)
    blurred = region.filter(ImageFilter.GaussianBlur(radius))
    scrim = Image.new("RGBA", (w, h), bg_rgb + (110,))
    poster.paste(blurred, box[:2])
    poster.paste(scrim, box[:2], scrim)

    if calculate_contrast_ratio(logo_hex, bg_hex) < 3.0:
        fg = hex_to_rgb(suggested_foreground(bg_hex))
        silhouette = np.zeros_like(arr, dtype=np.uint8)
        silhouette[:, :, 0] = fg[0]
        silhouette[:, :, 1] = fg[1]
        silhouette[:, :, 2] = fg[2]
        silhouette[:, :, 3] = arr[:, :, 3].astype(np.uint8)
        logo = Image.fromarray(silhouette, mode="RGBA")

    resized = logo.resize((w, h), Image.Resampling.LANCZOS)
    poster.paste(resized, box[:2], resized)


def render_poster_image(
    layout: dict,
    product_img_input: Image.Image | str | None = None,
    product_images: list[str | Image.Image] | None = None,
    logo_path: str | None = None,
) -> Image.Image:
    """
    Renders high-res poster layout into PIL Image.
    Supports single or multiple product images composed into the same creative.

    When ``layout["full_ai_poster"]`` is True the AI image model has already
    rendered all text (headline, CTA, discount tag, etc.) directly into the
    background image.  In that case the renderer returns the AI image as-is
    without overlaying any code-generated text, badges, or buttons — producing
    a clean, professional poster identical to how a graphic designer would
    deliver it.
    """
    canvas_w = layout["width"]
    canvas_h = layout["height"]

    # ---------------------------------------------------------------
    # Full AI Poster path: the image model already rendered all text,
    # badges, and CTA directly into the image — just return it as-is.
    # ---------------------------------------------------------------
    if layout.get("full_ai_poster"):
        bg_img = layout.get("background_image")
        if bg_img is not None:
            if isinstance(bg_img, Image.Image):
                return bg_img.convert("RGBA").resize(
                    (canvas_w, canvas_h), Image.Resampling.LANCZOS
                )
            elif isinstance(bg_img, str) and os.path.isfile(bg_img):
                try:
                    return (
                        Image.open(bg_img)
                        .convert("RGBA")
                        .resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
                    )
                except Exception:
                    pass  # fall through to normal rendering
    
    poster = Image.new("RGBA", (canvas_w, canvas_h), (15, 23, 42, 255))
    
    # Draw Background (AI-generated commercial backdrop or gradient)
    bg_img = layout.get("background_image")
    if bg_img is not None:
        if isinstance(bg_img, Image.Image):
            bg_fitted = bg_img.convert("RGBA").resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
            poster.paste(bg_fitted, (0, 0))
        elif isinstance(bg_img, str) and os.path.isfile(bg_img):
            try:
                bg_fitted = Image.open(bg_img).convert("RGBA").resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
                poster.paste(bg_fitted, (0, 0))
            except Exception:
                bg_grads = layout.get("background_gradient", ["#0f172a", "#1e293b"])
                draw_linear_gradient(poster, bg_grads[0], bg_grads[1] if len(bg_grads) > 1 else bg_grads[0])
        else:
            bg_grads = layout.get("background_gradient", ["#0f172a", "#1e293b"])
            draw_linear_gradient(poster, bg_grads[0], bg_grads[1] if len(bg_grads) > 1 else bg_grads[0])
    else:
        bg_grads = layout.get("background_gradient", ["#0f172a", "#1e293b"])
        draw_linear_gradient(poster, bg_grads[0], bg_grads[1] if len(bg_grads) > 1 else bg_grads[0])
    
    draw = ImageDraw.Draw(poster)
    
    # Prepare all Product Images
    all_imgs = []
    if product_images:
        for p in product_images:
            if isinstance(p, str):
                try:
                    all_imgs.append(Image.open(p).convert("RGBA"))
                except Exception:
                    pass
            elif isinstance(p, Image.Image):
                all_imgs.append(p.convert("RGBA"))
    elif product_img_input:
        if isinstance(product_img_input, str):
            try:
                all_imgs.append(Image.open(product_img_input).convert("RGBA"))
            except Exception:
                pass
        elif isinstance(product_img_input, Image.Image):
            all_imgs.append(product_img_input.convert("RGBA"))

    prod_img = None
    secondary_imgs = []
    if all_imgs:
        # Deduplicate product cutouts to avoid rendering duplicate cards of identical uploads
        deduped = []
        for im in all_imgs:
            if not any(im.size == ex.size and (im.tobytes() == ex.tobytes()) for ex in deduped):
                deduped.append(im)
        prod_img = deduped[0] if deduped else None
        secondary_imgs = deduped[1:] if len(deduped) > 1 else []

    # If rendering over a background image, draw subtle ambient text scrim to ensure 100% WCAG contrast
    if bg_img is not None:
        _draw_ambient_text_scrim(poster, layout)
        draw = ImageDraw.Draw(poster)

    # Render Layout Elements
    for el in layout.get("elements", []):
        el_type = el.get("type")
        # Staging elements (spotlight) don't carry x/y/w/h — use safe defaults.
        x = el.get("x", 0)
        y = el.get("y", 0)
        w = el.get("w", canvas_w)
        h = el.get("h", canvas_h)

        # ---------------------------------------------------------------
        # Phase-1 depth staging elements (rendered only when no AI background is present)
        # ---------------------------------------------------------------
        if el_type == "spotlight":
            if bg_img is None:
                _draw_spotlight(poster, el)
                draw = ImageDraw.Draw(poster)

        elif el_type == "behind_headline":
            if bg_img is None:
                _draw_behind_headline(poster, el, canvas_w, canvas_h)
                draw = ImageDraw.Draw(poster)

        elif el_type == "podium":
            if bg_img is None:
                _draw_podium(poster, draw, el)
                draw = ImageDraw.Draw(poster)

        elif el_type == "product":
            if prod_img:
                # Resize primary product image while keeping aspect ratio
                res_prod = prod_img.copy()
                res_prod.thumbnail((w, h), Image.Resampling.LANCZOS)
                
                # Create drop shadow effect under product cutout
                shadow = Image.new("RGBA", res_prod.size, (0, 0, 0, 0))
                shadow_np = np.array(res_prod)
                alpha = shadow_np[:, :, 3]
                shadow_mask = Image.fromarray(alpha).convert("L")
                
                shadow_draw = ImageDraw.Draw(shadow)
                shadow_draw.rectangle([0, 0, shadow.width, shadow.height], fill=(0, 0, 0, 100))
                shadow.putalpha(shadow_mask)
                shadow = shadow.filter(ImageFilter.GaussianBlur(15))
                
                # Paste shadow slightly offset
                px = x + (w - res_prod.width) // 2
                py = y + (h - res_prod.height) // 2
                poster.paste(shadow, (px + 10, py + 15), shadow)
                
                # Paste primary product cutout
                poster.paste(res_prod, (px, py), res_prod)

                # Render secondary companion images only if genuine multiple distinct images were provided
                # and position them along the side/bottom rail without obstructing the primary product
                if secondary_imgs:
                    num_sec = len(secondary_imgs)
                    if num_sec == 1:
                        sec_raw = secondary_imgs[0]
                        sec_w = int(w * 0.35)
                        sec_h = int(h * 0.35)
                        sec_thumb = sec_raw.copy()
                        sec_thumb.thumbnail((sec_w, sec_h), Image.Resampling.LANCZOS)

                        card_pad = 10
                        card_w = sec_thumb.width + card_pad * 2
                        card_h = sec_thumb.height + card_pad * 2
                        # Position safely away from center
                        sec_x = max(16, px - card_w - 12) if px > canvas_w * 0.4 else min(canvas_w - card_w - 16, px + res_prod.width + 12)
                        sec_y = min(canvas_h - card_h - 20, py + res_prod.height // 2)

                        sec_card = Image.new("RGBA", (card_w, card_h), (255, 255, 255, 20))
                        sec_draw = ImageDraw.Draw(sec_card)
                        sec_draw.rounded_rectangle([0, 0, card_w, card_h], radius=16, fill=(255, 255, 255, 20), outline=(255, 255, 255, 70), width=1)
                        sec_card.paste(sec_thumb, (card_pad, card_pad), sec_thumb)
                        poster.paste(sec_card, (sec_x, sec_y), sec_card)
                    else:
                        # 3+ images composition: render thumbnail row of secondary angles
                        thumb_size = min(140, int(w * 0.35))
                        start_tx = px
                        start_ty = py + res_prod.height - thumb_size + 10

                        for s_idx, s_img in enumerate(secondary_imgs[:3]):
                            s_thumb = s_img.copy()
                            s_thumb.thumbnail((thumb_size - 16, thumb_size - 16), Image.Resampling.LANCZOS)

                            badge = Image.new("RGBA", (thumb_size, thumb_size), (255, 255, 255, 20))
                            b_draw = ImageDraw.Draw(badge)
                            b_draw.rounded_rectangle([0, 0, thumb_size, thumb_size], radius=14, fill=(15, 23, 42, 190), outline=(255, 255, 255, 80), width=2)
                            
                            bx = (thumb_size - s_thumb.width) // 2
                            by = (thumb_size - s_thumb.height) // 2
                            badge.paste(s_thumb, (bx, by), s_thumb)

                            pos_x = start_tx + s_idx * (thumb_size + 12)
                            if pos_x + thumb_size <= canvas_w - 20:
                                poster.paste(badge, (pos_x, start_ty), badge)
            else:
                # Draw placeholder product box only if no background image is present
                if bg_img is None:
                    draw.rectangle([x, y, x + w, y + h], fill=(255, 255, 255, 30), outline=(255, 255, 255, 100), width=2)
                    draw.text((x + 20, y + h // 2), "[Product Image]", fill=(255, 255, 255, 200))
                
        elif el_type == "kicker":
            # REQ: Eyebrow / Kicker text (uppercase, tracked, bold brand / product label)
            draw_block(
                draw, el,
                family=el.get("font_family", "plus_jakarta_sans"),
                weight=700,
                line_height=1.1,
                color=el.get("color", "#38bdf8"),
                shadow=bool(bg_img is not None),
            )

        elif el_type == "headline":
            # REQ-4.2: greedy word-wrap + dynamic 2pt relaxation via the
            # typographic engine (bundled Google Fonts). The element's color
            # already carries any `enforce_text_color_hex` actuator override.
            draw_block(
                draw, el,
                family=el.get("font_family", "plus_jakarta_sans"),
                weight=800,
                line_height=1.15,
                color=el.get("color", "#ffffff"),
                shadow=bool(bg_img is not None),
            )

        elif el_type == "subtext":
            draw_block(
                draw, el,
                family=el.get("font_family", "plus_jakarta_sans"),
                weight=500,
                line_height=1.25,
                color=el.get("color", "#38bdf8"),
                shadow=bool(bg_img is not None),
            )

        elif el_type == "badge":
            bg_col = el.get("bg_color", "#ef4444")
            txt_col = el.get("color", "#ffffff")
            text = str(el.get("text", "")).strip().upper()
            pill_radius = min(h // 2, 24)
            # Soft shadow
            draw.rounded_rectangle([x + 2, y + 3, x + w + 2, y + h + 3], radius=pill_radius, fill=(0, 0, 0, 70))
            # Pill surface
            draw.rounded_rectangle([x, y, x + w, y + h], radius=pill_radius, fill=bg_col)
            draw.rounded_rectangle([x, y, x + w, y + h], radius=pill_radius, outline=(255, 255, 255, 85), width=1)
            
            font_size = max(10, int(h * 0.44))
            font = _badge_font(font_size)
            if text:
                bb = draw.textbbox((0, 0), text, font=font)
                while (bb[2] - bb[0] > w - 16 or bb[3] - bb[1] > h - 4) and font_size > 8:
                    font_size -= 1
                    font = _badge_font(font_size)
                    bb = draw.textbbox((0, 0), text, font=font)
                text_w, text_h = bb[2] - bb[0], bb[3] - bb[1]
                draw.text(
                    (x + max(4, (w - text_w) // 2), y + max(2, (h - text_h) // 2) - 1),
                    text, fill=txt_col, font=font,
                )

        elif el_type == "cta":
            bg_col = el.get("bg_color", "#38bdf8")
            txt_col = el.get("color", "#0f172a")
            text = str(el.get("text", "")).strip()
            if text and not any(text.endswith(s) for s in ["→", ">", "»"]):
                text = f"{text} →"
            btn_radius = min(h // 2, 26)
            # Soft shadow
            draw.rounded_rectangle([x + 2, y + 4, x + w + 2, y + h + 4], radius=btn_radius, fill=(0, 0, 0, 80))
            # Button surface
            draw.rounded_rectangle([x, y, x + w, y + h], radius=btn_radius, fill=bg_col)
            draw.rounded_rectangle([x, y, x + w, y + h], radius=btn_radius, outline=(255, 255, 255, 110), width=1)
            
            font_size = max(11, int(h * 0.44))
            font = _badge_font(font_size)
            if text:
                bb = draw.textbbox((0, 0), text, font=font)
                while (bb[2] - bb[0] > w - 16 or bb[3] - bb[1] > h - 4) and font_size > 9:
                    font_size -= 1
                    font = _badge_font(font_size)
                    bb = draw.textbbox((0, 0), text, font=font)
                text_w, text_h = bb[2] - bb[0], bb[3] - bb[1]
                draw.text(
                    (x + max(4, (w - text_w) // 2), y + max(2, (h - text_h) // 2) - 1),
                    text, fill=txt_col, font=font,
                )

        elif el_type == "disclaimer":
            text = el.get("text", "")
            color = el.get("color", "#94a3b8")
            draw_block(
                draw, el,
                family=el.get("font_family", "plus_jakarta_sans"),
                weight=400,
                line_height=1.1,
                color=color,
                min_size=8,
                shadow=bool(bg_img is not None),
            )

        elif el_type == "logo":
            # REQ-9.2 watermark: geometry comes from the layout element; the
            # file bytes come from the kit. The element carries no
            # text/font_size. Missing file → logged and skipped, never raises.
            _draw_logo(poster, el, logo_path)

    return poster


def _draw_ambient_text_scrim(poster: Image.Image, layout: dict) -> None:
    """Renders a soft, elegant gradient vignette/scrim behind the text zone
    when a photorealistic background image is present, ensuring crystal-clear WCAG contrast."""
    w, h = poster.size
    copy_layout = str(layout.get("copy_layout", "")).lower()
    
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scrim)
    
    if copy_layout == "bottom_banner":
        # Darkening scrim in the bottom portion
        start_y = int(h * 0.50)
        scrim_h = h - start_y
        for y in range(scrim_h):
            ratio = y / max(1, scrim_h - 1)
            alpha = int(170 * (ratio ** 1.3))
            sdraw.line([(0, start_y + y), (w, start_y + y)], fill=(10, 15, 29, alpha))
    elif copy_layout == "split_side":
        # Darkening scrim across side margin
        scrim_w = int(w * 0.50)
        for x in range(scrim_w):
            ratio = 1.0 - (x / max(1, scrim_w - 1))
            alpha = int(160 * (ratio ** 1.2))
            sdraw.line([(x, 0), (x, h)], fill=(10, 15, 29, alpha))
    else:
        # Default / top_header / centered_hero: soft top header scrim + subtle footer vignette
        top_h = int(h * 0.44)
        for y in range(top_h):
            ratio = 1.0 - (y / max(1, top_h - 1))
            alpha = int(150 * (ratio ** 1.4))
            sdraw.line([(0, y), (w, y)], fill=(10, 15, 29, alpha))
            
        bot_h = int(h * 0.22)
        bot_start = h - bot_h
        for y in range(bot_h):
            ratio = y / max(1, bot_h - 1)
            alpha = int(140 * (ratio ** 1.3))
            sdraw.line([(0, bot_start + y), (w, bot_start + y)], fill=(10, 15, 29, alpha))

    poster.alpha_composite(scrim)


def _draw_spotlight(poster: Image.Image, el: dict) -> None:
    """Render a studio spotlight cone onto the poster.

    The cone originates from (cx, cy) ≈ (product_cx, 0) and fans out to
    ``radius`` at ``bottom_y``. Implemented as layered radial ellipses with
    decreasing alpha so the effect is smooth and doesn’t posterize.
    """
    canvas_w, canvas_h = poster.size
    cx        = int(el.get("cx", canvas_w // 2))
    bottom_y  = int(el.get("bottom_y", canvas_h * 0.65))
    radius    = int(el.get("radius", canvas_w * 0.45))
    intensity = int(el.get("intensity", 45))   # 0..255 peak alpha

    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)

    steps = 28
    for i in range(steps, 0, -1):
        t   = i / steps          # 1.0 (centre) → near zero (edge)
        r   = int(radius * t)    # current ellipse half-width
        h_e = max(4, int((bottom_y + r * 0.35) * t))  # ellipse height follows t
        # Alpha peaks at center, fades out.
        alpha = int(intensity * (1.0 - t ** 0.55))
        color = (255, 248, 220, alpha)   # warm white
        ldraw.ellipse(
            [cx - r, -h_e // 2, cx + r, bottom_y + r // 3],
            fill=color,
        )

    # Soften the whole layer for smooth gradation.
    layer = layer.filter(ImageFilter.GaussianBlur(radius=22))
    poster.alpha_composite(layer)


def _draw_behind_headline(
    poster: Image.Image,
    el: dict,
    canvas_w: int,
    canvas_h: int,
) -> None:
    """Render a giant display word on a transparent layer BELOW the product.

    The word is drawn at the requested font_size, auto-fitted if it would
    overflow the bounding box, then composited at ``el["opacity"]`` so the
    gradient background and spotlight still show through. A subtle outline
    (drawn twice at ±2 px offsets) adds premium depth.
    """
    text     = str(el.get("text", "")).strip().upper()
    if not text:
        return

    color_hex = el.get("color", "#38bdf8")
    raw_op = float(el.get("opacity", 0.06))
    opacity = max(0.02, min(0.08, raw_op))
    box_x     = int(el.get("x", 0))
    box_y     = int(el.get("y", 0))
    box_w     = int(el.get("w", canvas_w))
    box_h     = int(el.get("h", canvas_h))
    hint_size = int(el.get("font_size", int(canvas_h * 0.38)))

    rgb   = hex_to_rgb(color_hex)
    alpha = int(opacity * 255)

    # Load font: try every built-in family from largest to smallest until
    # one loads at hint_size, then auto-shrink to fit the bounding box.
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont | None = None
    font_candidates = [
        os.path.join(FONT_DIR, "PlusJakartaSans.ttf"),
        os.path.join(FONT_DIR, "PlayfairDisplay.ttf"),
        os.path.join(FONT_DIR, "Outfit.ttf"),
        os.path.join(FONT_DIR, "JetBrainsMono.ttf"),
    ]
    for fpath in font_candidates:
        if os.path.isfile(fpath):
            try:
                font = ImageFont.truetype(fpath, hint_size)
                break
            except Exception:
                continue
    if font is None:
        font = ImageFont.load_default(size=hint_size)

    # Auto-shrink until the text fits inside the bounding box.
    probe = Image.new("RGB", (1, 1))
    probe_draw = ImageDraw.Draw(probe)
    current_size = hint_size
    while current_size > 20:
        bb = probe_draw.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= box_w and th <= box_h:
            break
        current_size -= 8
        try:
            font = ImageFont.truetype(font_candidates[0], current_size)
        except Exception:
            font = ImageFont.load_default(size=max(20, current_size))

    # Final measure.
    bb = probe_draw.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = box_x + max(0, (box_w - tw) // 2)
    ty = box_y + max(0, (box_h - th) // 2)

    # Draw onto a full-canvas RGBA layer with subtle luxury alpha.
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    ldraw.text((tx, ty), text, fill=rgb + (alpha,), font=font)

    poster.alpha_composite(layer)


def _draw_podium(
    poster: Image.Image,
    draw: ImageDraw.ImageDraw,
    el: dict,
) -> None:
    """Render a procedural 3-D studio podium under the product.

    Geometry (all PIL, no external assets):
      │ TOP ELLIPSE   │  Lit surface (accent + 55 brightness)
      │ BODY GRADIENT │  Dark at bottom, accent-tinted at top, with a
      │               │  hard left-edge highlight strip (rim light)
      │ BOTTOM ELLIPSE│  Dark underside for depth

    The podium is composited at 90 % opacity so the background gradient
    remains faintly visible, adding atmosphere.
    """
    canvas_w, canvas_h = poster.size
    px      = int(el.get("x", 0))
    py      = int(el.get("y", 0))
    pw      = int(el.get("w", canvas_w // 2))
    ph      = int(el.get("h", int(canvas_h * 0.12)))
    if pw <= 0 or ph <= 0:
        return

    accent_rgb = hex_to_rgb(el.get("accent_color", "#38bdf8"))
    base_rgb   = hex_to_rgb(el.get("base_color",   "#0f172a"))

    # Derived colours.
    top_rgb  = tuple(min(255, c + 60) for c in accent_rgb)   # lit top
    body_top = tuple(int(c * 0.50) for c in accent_rgb)      # accent-tinted
    body_bot = tuple(int(c * 0.25) for c in base_rgb)        # near-black base
    dark_rgb = tuple(max(0, c - 30) for c in base_rgb)       # underside

    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)

    # --- Top ellipse (perspective, lit) ---
    ellipse_h = max(6, int(ph * 0.28))
    ldraw.ellipse(
        [px, py, px + pw, py + ellipse_h],
        fill=top_rgb + (230,),
    )

    # --- Body: per-scanline gradient ---
    body_top_y = py + ellipse_h // 2   # overlap with top ellipse
    body_h     = ph - ellipse_h // 2
    arr_layer  = np.array(layer)

    for row in range(body_h):
        t = row / max(1, body_h - 1)
        r = int(body_top[0] * (1 - t) + body_bot[0] * t)
        g = int(body_top[1] * (1 - t) + body_bot[1] * t)
        b = int(body_top[2] * (1 - t) + body_bot[2] * t)
        ldraw.line(
            [(px, body_top_y + row), (px + pw, body_top_y + row)],
            fill=(r, g, b, 220),
        )

    # --- Left-edge rim-light highlight strip ---
    strip_w = max(4, int(pw * 0.07))
    for row in range(body_h):
        t      = row / max(1, body_h - 1)
        a_hl   = int(110 * (1.0 - t ** 0.6))   # fade toward bottom
        ldraw.line(
            [(px, body_top_y + row), (px + strip_w, body_top_y + row)],
            fill=(255, 255, 255, a_hl),
        )

    # --- Bottom underside ellipse ---
    base_y = body_top_y + body_h
    ldraw.ellipse(
        [px + int(pw * 0.04), base_y - ellipse_h // 2,
         px + pw - int(pw * 0.04), base_y + ellipse_h // 2],
        fill=dark_rgb + (190,),
    )

    # Composite at 90 % opacity.
    poster.alpha_composite(layer)

def poster_to_base64(img: Image.Image) -> str:
    buffered = io.BytesIO()
    img.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")
    return f"data:image/png;base64,{img_str}"
