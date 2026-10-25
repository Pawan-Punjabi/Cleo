"""Standalone Agent 3: CLEO Canvas Builder — declarative layout generator.

Self-contained (no LangSmith, no graph): owns its agent card and layout
math. Deterministic only — zero LLM usage, so it never consumes Gemini
quota. Runnable alone via::

    python -m app.agents.standalone.canvas_builder_agent --demo

Input: one variant design spec (Agent 2 output shape), the product bounding
box (fractional, from the CV engine: x/y/w/h normalized 0..1) and the aspect
ratios to lay the poster out for.
Output: ``{canvas_layouts: {ratio: {width, height, elements: [...]}}}``
where every element is a positioned, sized, colored rectangle spec — the
same declarative shape the pipeline's ``canvas_layouts`` state key carries.

Render hand-off (no duplicate render engine): pass ``canvas_layouts`` to the
existing pipeline via ``POST /api/generate-ad`` (backend/app/api/routes.py),
or feed a layout JSON into the HTML templates under ``templates/`` through
``app.render.template_binder`` — the standalone agent stays engine-agnostic.
"""

import json
import logging
import sys

logger = logging.getLogger(__name__)

AGENT_NAME = "CLEO Canvas Builder"
AGENT_DESCRIPTION = (
    "Translates a variant design spec into responsive, ratio-aware poster layouts "
    "(1:1, 9:16, 16:9, A4 and more) as positioned element JSON. Deterministic — "
    "consumes no LLM quota. Render via the existing pipeline endpoints."
)
AGENT_TOOLS = ["layout_math", "templates"]

CANVAS_SIZES = {
    "1:1": (1080, 1080),
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "4:3": (1440, 1080),
    "3:4": (1080, 1440),
    "4:5": (1080, 1350),
    "2:3": (1080, 1620),
    "11:17": (1320, 2040),
    "A4": (1240, 1754),
}
DEFAULT_RATIOS = ["1:1", "9:16", "16:9", "A4"]
SUPPORTED_RATIOS = list(CANVAS_SIZES)

# Fractional placement bands (safe ranges, resolved per-ratio below).
_MARGIN = 0.06          # 6% outer margin
_HEADLINE_BAND = (0.08, 0.30)   # vertical band for the headline block
_CTA_BAND = (0.82, 0.92)        # vertical band for the CTA pill
_DISCLAIMER_BAND = (0.94, 0.98)


def _resolve_ratios(ratios) -> list[str]:
    requested = [str(r).strip() for r in (ratios or []) if str(r).strip()]
    resolved = [r for r in requested if r in CANVAS_SIZES]
    return resolved or list(DEFAULT_RATIOS)


def build_layout(spec: dict, ratio: str, product_bbox: dict | None) -> dict:
    """Deterministic ratio-aware layout for one variant spec."""
    width, height = CANVAS_SIZES[ratio]
    landscape = width > height
    bbox = {k: float((product_bbox or {}).get(k, 0) or 0) for k in ("x", "y", "w", "h")}
    if bbox["w"] <= 0 or bbox["h"] <= 0:
        bbox = {"x": 0.30, "y": 0.32, "w": 0.40, "h": 0.40}
    margin_x = width * _MARGIN
    gradient = spec.get("bg_gradient") or ["#0f172a", "#1e293b"]
    text_color = spec.get("text_color", "#ffffff")
    accent = spec.get("accent_hex", "#38bdf8")
    scale = float((spec.get("layout_overrides") or {}).get("headline_font_scale", 1.0) or 1.0)

    # Product image slot: mapped from the CV bounding box, capped so copy never collides.
    px = bbox["x"] * width
    pw = min(bbox["w"] * width, width * 0.62)
    py = bbox["y"] * height if not landscape else height * (bbox["y"] / 1.68)
    ph = min(bbox["h"] * (height if not landscape else width) / (height / width if landscape else 1), height * 0.52)

    head_y = height * _HEADLINE_BAND[0]
    head_size = round(64 * scale * (0.85 if landscape else 1.0))
    sub_size = round(head_size * 0.38)
    cta_h = round(height * 0.052)
    cta_y = height * _CTA_BAND[0]

    elements = [
        {
            "type": "product",
            "x": round(px), "y": round(py), "w": round(pw), "h": round(ph),
            "z": 1, "role": "hero",
        },
        {
            "type": "headline",
            "x": round(margin_x), "y": round(head_y),
            "w": round(width - 2 * margin_x), "h": round(height * (_HEADLINE_BAND[1] - _HEADLINE_BAND[0])),
            "z": 2, "role": "copy",
            "text": str(spec.get("headline", "")),
            "font": spec.get("headline_font", "Outfit"),
            "font_size": head_size,
            "color": text_color,
            "align": "left" if landscape else "center",
        },
        {
            "type": "subtext",
            "x": round(margin_x), "y": round(head_y + head_size * 1.55),
            "w": round(width - 2 * margin_x), "h": round(height * 0.10),
            "z": 2, "role": "copy",
            "text": str(spec.get("subtext", "")),
            "font": spec.get("body_font", "Plus Jakarta Sans"),
            "font_size": sub_size,
            "color": text_color,
            "align": "left" if landscape else "center",
        },
        {
            "type": "cta",
            "x": round(width * (0.08 if landscape else 0.30)),
            "y": round(cta_y),
            "w": round(width * (0.34 if landscape else 0.40)),
            "h": round(cta_h),
            "z": 3, "role": "convert",
            "text": str(spec.get("cta_text", "SHOP NOW")),
            "font": spec.get("body_font", "Plus Jakarta Sans"),
            "font_size": round(cta_h * 0.42),
            "color": "#0f172a",
            "bg": accent,
            "radius": round(cta_h / 2),
        },
    ]
    discount = str(spec.get("discount_tag") or "").strip()
    if discount:
        elements.append({
            "type": "badge",
            "x": round(width - margin_x - width * 0.16), "y": round(height * _MARGIN),
            "w": round(width * 0.16), "h": round(height * 0.045),
            "z": 4, "role": "copy", "text": discount,
            "font": spec.get("body_font", "Plus Jakarta Sans"),
            "font_size": round(height * 0.022), "color": "#ffffff", "bg": "#e11d48",
            "radius": round(height * 0.012),
        })
    return {"width": width, "height": height, "elements": elements,
            "bg_gradient": gradient, "template_slug": spec.get("template_slug", "product-hero")}


def run(inputs: dict) -> dict:
    """Entry point: ``run(inputs) -> {canvas_layouts, ...}`` (never raises)."""
    spec = inputs.get("variant_spec") or inputs.get("variant_a_spec") or {}
    ratios = _resolve_ratios(inputs.get("ratios"))
    product_bbox = inputs.get("product_bbox") or {}
    canvas_layouts = {ratio: build_layout(spec, ratio, product_bbox) for ratio in ratios}
    return {
        "canvas_layouts": canvas_layouts,
        "run_id": inputs.get("run_id") or "",
        "agent": {"name": AGENT_NAME, "model": None, "mode": "deterministic"},
    }


def _cli(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    if "--demo" in argv:
        inputs = {
            "variant_spec": {
                "headline": "AURORA EAU DE PARFUM",
                "subtext": "A scent that holds from morning boardroom to midnight.",
                "cta_text": "SHOP NOW",
                "discount_tag": "LIMITED TIME",
                "accent_hex": "#e0b64f",
                "text_color": "#ffffff",
            },
            "product_bbox": {"x": 0.32, "y": 0.34, "w": 0.36, "h": 0.38},
            "ratios": ["1:1", "9:16"],
        }
    elif not sys.stdin.isatty():  # piped JSON input
        inputs = json.loads(sys.stdin.read() or "{}")
    else:
        print("Pass --demo or pipe a JSON object on stdin.", file=sys.stderr)
        return 2
    print(json.dumps(run(inputs), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
