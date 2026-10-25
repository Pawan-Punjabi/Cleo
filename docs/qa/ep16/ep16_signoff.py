"""EP-16 visual sign-off harness (CLEO).

Renders every archetype x ratio through the real headless-Chromium HTML path
with a realistic EP-16 payload (25-char discount_tag + was/now price pair +
product cutout) and checks, for the injected [data-price] layer:

  * was/now pair is non-empty, the "was" value is struck through, and the
    "now" value reads heavier (heavier weight, or a clearly larger size);
  * the price glyphs stay inside the ratio's copy-safe box (DESIGN §3.2);
  * the price glyphs do not sit on the product cutout's opaque pixels
    (pixel-accurate: render with/without the price layer and diff), and the
    price box does not overlap any other copy slot's box.

Writes PNGs, contact sheets and a JSON report next to this file. QA only;
nothing here is committed.

Run from the repo root's backend environment:

    CLEO_RENDER_ENGINE=html CLEO_HTML_RENDER=1 python docs/qa/ep16/ep16_signoff.py

Requires the repo's backend package importable (this script adds it to
sys.path from the repo root derived relative to its own location).
"""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BACKEND = REPO / "backend"
TEMPLATES = REPO / "templates"
PRODUCT = BACKEND / "static" / "uploads" / "clean_c6d8abb8_1.png"

sys.path.insert(0, str(BACKEND))
os.environ.setdefault("CLEO_RENDER_ENGINE", "html")
os.environ.setdefault("CLEO_HTML_RENDER", "1")

from playwright.sync_api import sync_playwright  # noqa: E402

from app.render.chromium import _FILL_JS, _LAUNCH_ARGS, _READY_JS, compose_html  # noqa: E402
from app.render.template_binder import build_layout  # noqa: E402
from app.render.templates import TemplateResolver  # noqa: E402

RATIOS = ["1:1", "9:16", "16:9", "A4"]
RATIO_DIMS = {"1:1": (1080, 1080), "9:16": (1080, 1920),
              "16:9": (1920, 1080), "A4": (1240, 1754)}
# Contact-sheet tile size per ratio.
SHEET_DIMS = {"1:1": (520, 520), "9:16": (360, 640),
              "16:9": (560, 315), "A4": (400, 566)}
SLUGS = ["bold-editorial", "minimal-premium", "product-hero",
         "split-diagonal", "sale-urgency", "neo-brutalist"]
COPY = {
    "bold-editorial": {"headline": "Reclaimed Oak,\nReimagined", "subtext": "Hand-finished solid oak for a workspace built to outlast the trend cycle.", "cta_text": "Shop the Collection"},
    "minimal-premium": {"headline": "Quiet Luxury,\nEngineered", "subtext": "Precision-milled aluminium with a soft-touch finish.", "cta_text": "Discover the Range"},
    "product-hero": {"headline": "Meet the Aurora Watch", "subtext": "Titanium body, sapphire glass, 7-day battery.", "cta_text": "Buy Now"},
    "split-diagonal": {"headline": "Two Halves.\nOne Statement.", "subtext": "A silhouette cut clean down the middle.", "cta_text": "See the Drop"},
    "sale-urgency": {"headline": "FLASH SALE\nENDS TONIGHT", "subtext": "Up to 30% off the full autumn range.", "cta_text": "GRAB THE DEAL"},
    "neo-brutalist": {"headline": "RAW. LOUD.\nUNAPOLOGETIC.", "subtext": "No frills. Just the hardware you asked for.", "cta_text": "SHOP RAW"},
}
# DESIGN-poster-templates-v1.md §3.2 (fractions). `rail` = rectangular exclusion.
SAFE = {
    "1:1": {"top": 0.06, "bottom": 0.06, "left": 0.06, "right": 0.06, "rail": None},
    "9:16": {"top": 0.15, "bottom": 0.20, "left": 0.08, "right": 0.08,
             "rail": (0.82, 0.40, 0.18, 0.40)},
    "16:9": {"top": 0.06, "bottom": 0.08, "left": 0.05, "right": 0.05, "rail": None},
    "A4": {"top": 0.07, "bottom": 0.07, "left": 0.07, "right": 0.07, "rail": None},
}
DISCOUNT_TAG = "UP TO 30% OFF ENDS TODAY!"  # exactly 25 chars
PRICE_WAS, PRICE_NOW = "$129.99", "$89.99"
HIDE_PRICE = "<style>[data-price]{display:none!important}</style>"

MEASURE_JS = r"""
() => {
  const r = e => { const b = e.getBoundingClientRect();
    return {x:b.x, y:b.y, w:b.width, h:b.height}; };
  const out = {canvas:{w:innerWidth,h:innerHeight}, slots:{}, imgs:[], price:null,
               was_style:null, now_style:null};
  document.querySelectorAll('[data-slot]').forEach(e => {
    out.slots[e.getAttribute('data-slot')] = r(e); });
  document.querySelectorAll('[data-slot="product"] img').forEach(e => out.imgs.push(r(e)));
  const p = document.querySelector('[data-price]');
  if (p) {
    out.price = r(p);
    const was = p.querySelector('.price-was'), now = p.querySelector('.price-now');
    if (was) { const c = getComputedStyle(was,'::before');
      out.was_style = {content:c.content, weight:c.fontWeight, size:c.fontSize,
                       decoration:c.textDecorationLine}; }
    if (now) { const c = getComputedStyle(now,'::before');
      out.now_style = {content:c.content, weight:c.fontWeight, size:c.fontSize}; }
  }
  return out;
}
"""


def _n(rect, w, h):
    return {"x": rect["x"] / w, "y": rect["y"] / h,
            "w": rect["w"] / w, "h": rect["h"] / h}


def _inter(a, b):
    ix = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    iy = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return ix * iy


def _product_mask(boxes, W, H, src):
    """Union opaque-pixel mask of the product cutout(s), object-fit:contain."""
    sw, sh = src.size
    out = np.zeros((H, W), bool)
    for box in boxes:
        if box["w"] < 1 or box["h"] < 1:
            continue
        scale = min(box["w"] / sw, box["h"] / sh)
        dw, dh = max(1, round(sw * scale)), max(1, round(sh * scale))
        ox, oy = round(box["x"] + (box["w"] - dw) / 2), round(box["y"] + (box["h"] - dh) / 2)
        m = Image.new("L", (W, H), 0)
        m.paste(src.split()[-1].resize((dw, dh)), (ox, oy))
        out |= np.asarray(m) > 128
    return out


def _safe_violations(g, ratio):
    s = SAFE[ratio]
    bad, eps = [], 0.004
    l, t = s["left"], s["top"]
    r, b = 1 - s["right"], 1 - s["bottom"]
    if g["x"] < l - eps: bad.append(("left", round(l - g["x"], 4)))
    if g["y"] < t - eps: bad.append(("top", round(t - g["y"], 4)))
    if g["x"] + g["w"] > r + eps: bad.append(("right", round(g["x"] + g["w"] - r, 4)))
    if g["y"] + g["h"] > b + eps: bad.append(("bottom", round(g["y"] + g["h"] - b, 4)))
    if s["rail"]:
        rx, ry, rw, rh = s["rail"]
        area = _inter(g, {"x": rx, "y": ry, "w": rw, "h": rh})
        if area > 0.0005:
            bad.append(("right_rail", round(area, 5)))
    return bad


def render_all():
    os.makedirs(HERE, exist_ok=True)
    resolver = TemplateResolver(str(TEMPLATES))
    src = Image.open(PRODUCT).convert("RGBA")
    report, tiles = [], {r: [] for r in RATIOS}

    pw = sync_playwright().start()
    browser = pw.chromium.launch(args=_LAUNCH_ARGS)
    try:
        for slug in SLUGS:
            template = resolver.load(slug)
            copy = COPY[slug]
            spec = {"variant_id": f"EP16 {slug}", "headline": copy["headline"],
                    "subtext": copy["subtext"], "cta_text": copy["cta_text"],
                    "discount_tag": DISCOUNT_TAG, "bg_gradient": ["#0f172a", "#1e293b"],
                    "text_color": "#ffffff", "accent_color": "#38bdf8",
                    "price_was": PRICE_WAS, "price_now": PRICE_NOW}
            for ratio in RATIOS:
                w, h = RATIO_DIMS[ratio]
                layout = build_layout(template, ratio, spec)
                html, payload = compose_html(template, layout, variant_spec=spec,
                                             product_images=[str(PRODUCT)], hide_missing=True)
                ctx = browser.new_context(viewport={"width": w, "height": h},
                                          device_scale_factor=1)
                try:
                    def shoot(page):
                        page.set_default_timeout(8000)
                        page.route("**", lambda r: (r.abort() if not r.request.url.startswith(
                            ("data:", "file:", "about:")) else r.continue_()))
                        page.set_content(html, wait_until="load")
                        page.evaluate(_FILL_JS, payload)
                        page.evaluate(_READY_JS)
                        return page

                    pg = shoot(ctx.new_page())
                    m = pg.evaluate(MEASURE_JS)
                    png = pg.screenshot(type="png", animations="disabled",
                                        caret="hide", omit_background=False)
                    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(int)
                    pg2 = shoot(ctx.new_page())
                    pg2.set_content(html.replace("</head>", HIDE_PRICE + "</head>", 1),
                                    wait_until="load")
                    pg2.evaluate(_FILL_JS, payload)
                    pg2.evaluate(_READY_JS)
                    b = np.asarray(Image.open(io.BytesIO(
                        pg2.screenshot(type="png", animations="disabled", caret="hide",
                                       omit_background=False))).convert("RGB")).astype(int)
                finally:
                    ctx.close()

                stem = f"{slug}__{ratio.replace(':', '-')}"
                (HERE / f"{stem}.png").write_bytes(png)

                glyph = np.abs(a - b).sum(axis=2) > 18
                gpx = int(glyph.sum())
                if gpx:
                    ys, xs = np.where(glyph)
                    gb = _n({"x": xs.min(), "y": ys.min(), "w": xs.max() - xs.min(),
                             "h": ys.max() - ys.min()}, w, h)
                else:
                    gb = None
                mask = _product_mask(m["imgs"], w, h, src)
                ov = int((glyph & mask).sum())

                price = _n(m["price"], w, h) if m["price"] else None
                viol = _safe_violations(gb, ratio) if gb else [("no_glyphs", 0)]
                slot_coll = {}
                if price:
                    for sid, sr in m["slots"].items():
                        if sid == "product":
                            continue
                        area = _inter(price, _n(sr, w, h))
                        if area > 0.0005:
                            slot_coll[sid] = round(area, 5)

                empty = (gpx == 0 or m["was_style"]["content"] in ('""', "none", "")
                         or m["now_style"]["content"] in ('""', "none", ""))
                struck = "line-through" in (m["was_style"]["decoration"] or "")
                wt_h = float(m["now_style"]["weight"]) > float(m["was_style"]["weight"])
                heavier = wt_h or (float(m["now_style"]["size"][:-2])
                                   >= 1.25 * float(m["was_style"]["size"][:-2]))

                safe_ok = not viol and not slot_coll
                ok = safe_ok and ov == 0 and not empty and struck and heavier
                report.append({
                    "slug": slug, "ratio": ratio, "file": stem + ".png",
                    "price_box_norm": {k: round(v, 4) for k, v in price.items()} if price else None,
                    "price_glyph_bbox_norm": {k: round(v, 4) for k, v in gb.items()} if gb else None,
                    "price_glyph_px": gpx,
                    "product_silhouette_overlap_px": ov,
                    "product_overlap_frac_of_glyph": round(ov / max(1, gpx), 4),
                    "safe_violations": viol, "slot_box_collisions": slot_coll,
                    "price_text_empty": empty, "struck_through": struck,
                    "heavier_by_weight": wt_h, "heavier_now": heavier,
                    "was_style": m["was_style"], "now_style": m["now_style"],
                    "verdict": "PASS" if ok else "CHECK",
                })
                print(f"{'PASS' if ok else 'CHECK':5} {slug:16}{ratio:5} "
                      f"glyph={gpx:6} prod_ov={ov:5} safe={viol} slots={slot_coll} "
                      f"struck={struck} heavier={heavier}")
                tiles[ratio].append((str(HERE / f"{stem}.png"), slug))
    finally:
        browser.close()
        pw.stop()

    (HERE / "ep16_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    for ratio, (sw, sh) in SHEET_DIMS.items():
        cols, rows, pad, lab = 3, 2, 14, 26
        sheet = Image.new("RGB", (cols * sw + (cols + 1) * pad,
                                  rows * (sh + lab) + (rows + 1) * pad), (24, 24, 28))
        d = ImageDraw.Draw(sheet)
        for i, (p, slug) in enumerate(tiles[ratio]):
            r, c0 = divmod(i, cols)
            x, y = pad + c0 * (sw + pad), pad + r * (sh + lab + pad)
            sheet.paste(Image.open(p).convert("RGB").resize((sw, sh)), (x, y + lab))
            d.text((x + 2, y + 6), f"{slug}  {ratio}", fill=(230, 230, 235))
        sheet.save(HERE / f"contact_{ratio.replace(':', '-')}.png")

    passed = sum(1 for e in report if e["verdict"] == "PASS")
    print(f"\n{passed}/{len(report)} PASS  ->  {HERE}")


if __name__ == "__main__":
    render_all()
