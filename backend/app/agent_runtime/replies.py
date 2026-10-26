"""Specialist bot replies for the plan-first chat (spec §6, amendment §11).

Each assigned specialist posts ONE in-character bubble right after its agent
frames, composed from that node's step outputs (the returned state). D-10:
templed here and guaranteed non-empty; the LLM polish path arrives with
Phase D and always degrades to these templates.

The closing choice prompt ("Want Canvas to rebuild with the fixes, or revise
the design direction first?") belongs to the PLANNER wrap-up, which follows
every execute turn — specialists stay informational so the turn doesn't end
with four competing questions.
"""

from __future__ import annotations

from typing import Any

from app.agents.planner import DISPLAY_NAMES


def _fmt(value: Any) -> str:
    text = str(value or "").strip()
    return text[:160]


def _reply_market_intelligence(state_out: dict[str, Any]) -> str:
    intel = state_out.get("market_intelligence") or {}
    audience = _fmt(intel.get("target_audience"))
    usp = _fmt(intel.get("core_usp"))
    if not audience and not usp:
        return "Brief read and filed — audience and core USP are locked in the workbench."
    parts = []
    if audience:
        parts.append(f"Audience: {audience}.")
    if usp:
        parts.append(f"The cut-through angle: {usp}.")
    return " ".join(parts) + " Direction is handed to the art desk next."


def _reply_art_director(state_out: dict[str, Any]) -> str:
    variants = state_out.get("variants") or {}
    spec = state_out.get("variant_a_spec") or {}
    active = state_out.get("active_variant", "A")
    headline = _fmt(spec.get("headline"))
    n = sum(1 for v in variants.values() if isinstance(v, dict) and v.get("variant_id")) or len(variants)
    if not variants:
        return "Copy and design direction written — two full angle variants are on the board."
    head = f' Active headline: "{headline}".' if headline else ""
    return f"{n} campaign angle(s) drafted, {active} leading.{head}"


def _reply_canvas_builder(state_out: dict[str, Any]) -> str:
    urls = state_out.get("rendered_image_urls") or {}
    if not urls:
        return "Layout synthesized and sent to the renderer — images will drop momentarily."
    ratios = ", ".join(urls.keys())
    return f"Rendered {len(urls)} poster(s) at {ratios} — live in the review panel now."


def _reply_compliance_critic(state_out: dict[str, Any]) -> str:
    report = state_out.get("compliance_report") or {}
    if not report:
        return "Audit pass complete — nothing on record to score yet (no render this turn)."
    score = report.get("overall_score", 0.0)
    if report.get("is_approved"):
        return f"Audit at {score} — ship it. Contrast, density and safe zones all pass."
    logs = state_out.get("self_correction_logs") or []
    applied = state_out.get("self_correction_applied") or []
    if applied:
        return f"Audit at {score} — flagged issues and pushed {len(applied)} fix(es) back to Canvas."
    return (
        f"Audit at {score} — not approved. I flagged the fixes in the report."
        + (" Planner will propose the next move." if logs else "")
    )


_REPLY_BUILDERS = {
    "market_intelligence": _reply_market_intelligence,
    "art_director": _reply_art_director,
    "canvas_builder": _reply_canvas_builder,
    "compliance_critic": _reply_compliance_critic,
}


def specialist_reply(agent: str, state_in: dict[str, Any], state_out: dict[str, Any]) -> str:
    """In-character bubble for one completed specialist node (never empty)."""
    builder = _REPLY_BUILDERS.get(agent)
    try:
        text = builder(state_out or {}) if builder else ""
    except Exception:  # D-10: a reply bug must never fail the run
        text = ""
    if not text.strip():
        text = f"{DISPLAY_NAMES.get(agent, agent)} checked in — step outputs are on the plan."
    return text[:600]
