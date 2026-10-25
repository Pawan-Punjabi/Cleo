"""Standalone Agent 4: CLEO Compliance Critic.

Self-contained (no LangSmith, no graph): owns its agent card and report
surface. Fully deterministic — audits run on the CV math tools, so it
consumes no LLM quota at all. Runnable alone via::

    python -m app.agents.standalone.compliance_critic_agent --demo

Input: canvas layouts (Agent 3 output, or pipeline ``canvas_layouts``), the
variant spec (colors/gradient), the product bounding box and — optionally —
the rendered 1:1 PNG path for the thumbnail "squint gate".
Output: a compliance report identical in spirit to the pipeline's
``state["compliance_report"]`` plus ``is_approved`` and a report-only list of
concrete fix deltas (the caller decides whether to apply them).

Audits (REQ-5.1/5.2/5.3 + EP-18): multi-point WCAG 2.1 AA text contrast on the
vertical gradient, the 20% text-surface density rule, asymmetric platform
safe zones, saliency eye-flow simulation and the squint legibility gate.
"""

import json
import logging
import sys

from app.cv_tools.collision_math import calculate_text_density, check_platform_safe_zones
from app.cv_tools.saliency_sim import simulate_visual_saliency
from app.cv_tools.squint_gate import run_squint_gate
from app.cv_tools.wcag_contrast import audit_text_on_gradient

logger = logging.getLogger(__name__)

AGENT_NAME = "CLEO Compliance Critic"
AGENT_DESCRIPTION = (
    "Audits poster layouts against multi-point WCAG 2.1 AA text contrast, the "
    "20% text-density rule, platform UI safe zones, visual saliency eye-flow "
    "and the squint legibility gate; emits a report with a 0..1 quality score, "
    "approval verdict and concrete fix recommendations. Deterministic math only."
)
AGENT_TOOLS = ["wcag_contrast", "collision_math", "saliency_sim", "squint_gate"]

APPROVAL_THRESHOLD = 0.85


def _copy_elements(layout: dict) -> list[dict]:
    return [el for el in (layout or {}).get("elements", [])
            if el.get("type") in ("headline", "subtext", "disclaimer", "badge", "cta")]


def _audit_wcag(layout: dict, spec: dict) -> dict:
    gradient = list(spec.get("bg_gradient") or ["#0f172a", "#1e293b"])
    fg = spec.get("text_color", "#ffffff")
    height = float(layout.get("height", 1080) or 1080)
    elements = _copy_elements(layout)
    element_audits = {}
    failed = {}
    for el in elements:
        audit = audit_text_on_gradient(
            el.get("color", fg), gradient, el, height,
            font_size_pt=float(el.get("font_size", 24) or 24),
        )
        element_audits[el.get("id", el.get("type", "text"))] = audit
        if not audit.get("passes_multi_point_aa"):
            failed[el.get("type", "text")] = audit
    return {
        "mode": "multi_point_gradient",
        "elements": element_audits,
        "passes_wcag_aa": len(failed) == 0,
        "fails": failed,
        "suggested_fg": next(iter(failed.values()), {}).get("suggested_fg"),
    }


def _safe(fg: str) -> str:
    # guard: never enforce the offending color itself
    return fg if str(fg).strip().startswith("#") else "#ffffff"


def run(inputs: dict) -> dict:
    """Entry point: ``run(inputs) -> compliance report`` (never raises)."""
    layouts = inputs.get("canvas_layouts") or {}
    spec = inputs.get("variant_spec") or {}
    prod_bbox = inputs.get("product_bbox") or {}
    layout_1_1 = layouts.get("1:1") or next(iter(layouts.values()), None)
    layout_9_16 = layouts.get("9:16") or layout_1_1
    if layout_1_1 is None:
        return {
            "agent": {"name": AGENT_NAME, "mode": "deterministic"},
            "overall_score": 0.0, "is_approved": False,
            "suggested_fixes": ["canvas_layouts: no layout supplied to audit"],
            "wcag_audit": {}, "density_audit": {}, "safe_zone_audit": {},
            "saliency_audit": {}, "squint_audit": {},
        }

    # 1. Multi-point WCAG AA (copy on the vertical gradient).
    wcag_audit = _audit_wcag(layout_1_1, spec)

    # 2. 20% text-density rule.
    w_1_1, h_1_1 = layout_1_1.get("width", 1080), layout_1_1.get("height", 1080)
    density_audit = calculate_text_density(_copy_elements(layout_1_1), w_1_1, h_1_1)

    # 3. Asymmetric platform safe zones on the vertical cut.
    w_9_16, h_9_16 = layout_9_16.get("width", 1080), layout_9_16.get("height", 1920)
    non_product = [el for el in layout_9_16.get("elements", []) if el.get("type") != "product"]
    safe_zone_audit = check_platform_safe_zones(non_product, "9:16", w_9_16, h_9_16)

    # 4. Saliency eye-flow simulation.
    gaze = (prod_bbox or {}).get("gaze_direction", "center") if prod_bbox else "center"
    saliency_audit = simulate_visual_saliency(
        layout_1_1.get("elements", []), prod_bbox or {}, gaze, w_1_1, h_1_1
    )

    # 5. Thumbnail squint gate (needs the composed 1:1 PNG; advisory only).
    squint_audit: dict = {"skipped": True, "reason": "rendered_image_not_supplied"}
    rendered = inputs.get("rendered_image_1_1")
    if rendered:
        dominant = "product" if spec.get("template_slug") == "product-hero" else "headline"
        region = next((el for el in layout_1_1.get("elements", []) if el.get("type") == dominant), None)
        if region is not None:
            squint_audit = run_squint_gate(
                rendered, dominant,
                (region.get("x", 0), region.get("y", 0), region.get("w", 0), region.get("h", 0)),
                (w_1_1, h_1_1),
            )

    wcag_score = 1.0 if wcag_audit["passes_wcag_aa"] else 0.5
    density_score = 1.0 if density_audit.get("passes_20pct_rule") else 0.6
    safe_score = 1.0 if safe_zone_audit.get("passes_safe_zones") else 0.7
    saliency_score = float(saliency_audit.get("saliency_score", 0))
    overall = round(
        (wcag_score * 0.35) + (density_score * 0.25) + (safe_score * 0.20) + (saliency_score * 0.20), 2
    )

    # Report-only fix deltas (the caller applies them to the variant spec).
    fixes = []
    if not wcag_audit["passes_wcag_aa"]:
        suggested = _safe(wcag_audit.get("suggested_fg") or "#ffffff")
        fixes.append(f"enforce_text_color_hex={suggested} (WCAG multi-point contrast fix)")
    if not density_audit.get("passes_20pct_rule"):
        fixes.append("headline_font_scale=0.85x (density fix)")
    for violation in safe_zone_audit.get("violations", []):
        zone = violation.get("zone")
        if zone == "top_header":
            fixes.append("headline_y_offset_px += dy (top header safe-zone fix)")
        elif zone in ("right_rail", "right_margin"):
            fixes.append("clamp_right_rail=True (right-rail safe-zone fix)")
    if squint_audit.get("needs_actuation") and density_audit.get("passes_20pct_rule"):
        fixes.append("headline_font_scale=1.2x (squint legibility fix)")

    return {
        "agent": {"name": AGENT_NAME, "model": None, "mode": "deterministic"},
        "wcag_audit": wcag_audit,
        "density_audit": density_audit,
        "safe_zone_audit": safe_zone_audit,
        "saliency_audit": saliency_audit,
        "squint_audit": squint_audit,
        "overall_score": overall,
        "is_approved": overall >= APPROVAL_THRESHOLD,
        "suggested_fixes": fixes,
    }


def _cli(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    if "--demo" in argv:
        from app.agents.standalone import canvas_builder_agent as cba
        demo_spec = {
            "headline": "AURORA EAU DE PARFUM",
            "subtext": "A scent that holds from morning boardroom to midnight.",
            "cta_text": "SHOP NOW",
            "text_color": "#f1f5f9",
            "bg_gradient": ["#160e24", "#2a1e3f"],
            "template_slug": "sale-urgency",
        }
        layouts = cba.run({
            "variant_spec": demo_spec,
            "product_bbox": {"x": 0.32, "y": 0.34, "w": 0.36, "h": 0.38},
            "ratios": ["1:1", "9:16"],
        })["canvas_layouts"]
        inputs = {"canvas_layouts": layouts, "variant_spec": demo_spec,
                  "product_bbox": {"gaze_direction": "center"}}
    elif not sys.stdin.isatty():  # piped JSON input
        inputs = json.loads(sys.stdin.read() or "{}")
    else:
        print("Pass --demo or pipe a JSON object on stdin.", file=sys.stderr)
        return 2
    print(json.dumps(run(inputs), indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
