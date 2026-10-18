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
    """
    canvas_w = layout["width"]
    canvas_h = layout["height"]
    
    poster = Image.new("RGBA", (canvas_w, canvas_h), (15, 23, 42, 255))
    
    # Draw Background Gradient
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

    prod_img = all_imgs[0] if all_imgs else None
    secondary_imgs = all_imgs[1:] if len(all_imgs) > 1 else []

    # Render Layout Elements
    for el in layout.get("elements", []):
        el_type = el.get("type")
        x, y = el["x"], el["y"]
        w, h = el["w"], el["h"]
        
        if el_type == "product":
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

                # Render secondary companion images if multiple images were provided
                if secondary_imgs:
                    num_sec = len(secondary_imgs)
                    if num_sec == 1:
                        # 2-image composition: render secondary angle at companion scale
                        sec_raw = secondary_imgs[0]
                        sec_w = int(w * 0.48)
                        sec_h = int(h * 0.48)
                        sec_thumb = sec_raw.copy()
                        sec_thumb.thumbnail((sec_w, sec_h), Image.Resampling.LANCZOS)

                        # Circular/pill backdrop card for secondary shot
                        card_pad = 12
                        card_w = sec_thumb.width + card_pad * 2
                        card_h = sec_thumb.height + card_pad * 2
                        sec_x = px - int(sec_w * 0.35) if px > canvas_w * 0.3 else px + res_prod.width - int(sec_w * 0.6)
                        sec_y = py + res_prod.height - int(sec_h * 0.8)

                        # Drop shadow for secondary card
                        sec_card = Image.new("RGBA", (card_w, card_h), (255, 255, 255, 25))
                        sec_draw = ImageDraw.Draw(sec_card)
                        sec_draw.rounded_rectangle([0, 0, card_w, card_h], radius=16, fill=(255, 255, 255, 25), outline=(255, 255, 255, 90), width=2)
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
                # Draw placeholder product box
                draw.rectangle([x, y, x + w, y + h], fill=(255, 255, 255, 30), outline=(255, 255, 255, 100), width=2)
                draw.text((x + 20, y + h // 2), "[Product Image]", fill=(255, 255, 255, 200))
                
        elif el_type == "headline":
            # REQ-4.2: greedy word-wrap + dynamic 2pt relaxation via the
            # typographic engine (bundled Google Fonts). The element's color
            # already carries any `enforce_text_color_hex` actuator override.
            draw_block(draw, el, family=el.get("font_family", "plus_jakarta_sans"), weight=800, line_height=1.15, color=el.get("color", "#ffffff"))

        elif el_type == "subtext":
            draw_block(draw, el, family=el.get("font_family", "plus_jakarta_sans"), weight=500, line_height=1.25, color=el.get("color", "#38bdf8"))

        elif el_type == "badge":
            bg_col = el.get("bg_color", "#ef4444")
            txt_col = el.get("color", "#ffffff")
            text = el.get("text", "")
            # Draw pill badge shape
            draw.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=bg_col)
            font = _badge_font(h / 2)
            if text:
                text_w = draw.textbbox((0, 0), text, font=font)[2]
                draw.text(
                    (x + max(8, (w - text_w) // 2), y + (h // 4)),
                    text, fill=txt_col, font=font,
                )

        elif el_type == "cta":
            bg_col = el.get("bg_color", "#38bdf8")
            txt_col = el.get("color", "#0f172a")
            text = el.get("text", "")
            # Draw CTA button rectangle
            draw.rounded_rectangle([x, y, x + w, y + h], radius=8, fill=bg_col)
            font = _badge_font(h / 2)
            if text:
                text_w = draw.textbbox((0, 0), text, font=font)[2]
                draw.text(
                    (x + max(8, (w - text_w) // 2), y + (h // 3)),
                    text, fill=txt_col, font=font,
                )

        elif el_type == "disclaimer":
            text = el.get("text", "")
            color = el.get("color", "#94a3b8")
            draw_block(draw, el, family=el.get("font_family", "plus_jakarta_sans"), weight=400, line_height=1.1, color=color, min_size=8)

        elif el_type == "logo":
            # REQ-9.2 watermark: geometry comes from the layout element; the
            # file bytes come from the kit. The element carries no
            # text/font_size. Missing file → logged and skipped, never raises.
            _draw_logo(poster, el, logo_path)

    return poster

def poster_to_base64(img: Image.Image) -> str:
    buffered = io.BytesIO()
    img.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")
    return f"data:image/png;base64,{img_str}"
