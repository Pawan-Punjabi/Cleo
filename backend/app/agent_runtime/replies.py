"""Specialist bot replies for the plan-first chat (spec §6, amendment §11).

Each assigned specialist posts ONE in-character bubble right after its agent
frames, composed from that node's step outputs (the returned state). D-10:
templated here and guaranteed non-empty; live mode (Phase D) polishes the
same voice over the same facts and always degrades to these templates.

The closing choice prompt ("Want Canvas to rebuild with the fixes, or revise
the design direction first?") belongs to the PLANNER wrap-up, which follows
every execute turn — specialists stay informational so the turn doesn't end
with four competing questions.
"""

from __future__ import annotations

import json
from typing import Any

from app.agents.planner import DISPLAY_NAMES
from app.llm.gemini import is_live, stream_completion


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

# Amendment §11 (in-character voices, D-10-degradable). The template builders
# above are the guaranteed baseline; live mode asks for a polished version of
# the same brief — same register, same facts, never new facts.
_REPLY_VOICES = {
    "market_intelligence": (
        "You are the studio's Market Intelligence bot speaking to the client in chat. "
        "2-3 sentences, strategist voice: what the brief reads as, the audience and the "
        "cut-through angle. Plain words, no JSON, no bullet lists."
    ),
    "art_director": (
        "You are the studio's Art Director bot speaking to the client in chat. "
        "2-3 sentences, creative lead voice: the campaign angle(s) you wrote and the "
        "headline you bet on. Plain words, no JSON."
    ),
    "canvas_builder": (
        "You are the studio's production engineer bot speaking to the client in chat. "
        "2-3 sentences: what you rendered and where it landed (the review panel). "
        "Plain words, no JSON."
    ),
    "compliance_critic": (
        "You are the studio's QA director bot speaking to the client in chat. "
        "2-3 sentences: the audit verdict and score, and what (if anything) needs a fix. "
        "Plain words, no JSON."
    ),
}


def _context_brief(agent: str, state_out: dict[str, Any]) -> str:
    """The step outputs the reply may reference (facts only, trimmed)."""
    briefs: dict[str, dict[str, Any]] = {
        "market_intelligence": {
            "target_audience": (state_out.get("market_intelligence") or {}).get("target_audience"),
            "core_usp": (state_out.get("market_intelligence") or {}).get("core_usp"),
        },
        "art_director": {
            "active_variant": state_out.get("active_variant"),
            "headline": (state_out.get("variant_a_spec") or {}).get("headline"),
            "angles": list((state_out.get("variants") or {}).keys()),
        },
        "canvas_builder": {
            "rendered_ratios": list((state_out.get("rendered_image_urls") or {}).keys()),
        },
        "compliance_critic": {
            "overall_score": (state_out.get("compliance_report") or {}).get("overall_score"),
            "is_approved": (state_out.get("compliance_report") or {}).get("is_approved"),
        },
    }
    try:
        return json.dumps(briefs.get(agent) or {}, ensure_ascii=False, default=str)[:1200]
    except Exception:
        return "{}"


def compose_specialist_reply(agent: str, state_out: dict[str, Any]) -> str:
    """Template baseline; live mode polishes the same voice over the deltas.

    Runs inside ``asyncio.to_thread`` with the run's emitter bound as
    ``current_emitter``, so ``llm.delta`` frames ride the stream exactly like
    the node work itself (spec §6: replies ride the stream as agent.message).
    """
    template = specialist_reply(agent, {}, state_out or {})  # D-10 floor first
    if not is_live() or agent not in _REPLY_VOICES:
        return template
    prompt = (
        _REPLY_VOICES[agent]
        + "\nStep outputs (facts you may reference):\n"
        + _context_brief(agent, state_out or {})
    )
    text = stream_completion(agent, prompt)
    if not text or not text.strip():
        return template
    return text.strip()[:600]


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
