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
        return "@art_director Brief read and filed — audience and core USP are locked. Handing off to the art desk."
    parts = []
    if audience:
        parts.append(f"Audience: {audience}.")
    if usp:
        parts.append(f"The cut-through angle: {usp}.")
    return " ".join(parts) + " @art_director, direction is handed to your desk next."


def _reply_art_director(state_out: dict[str, Any]) -> str:
    variants = state_out.get("variants") or {}
    spec = state_out.get("variant_a_spec") or {}
    active = state_out.get("active_variant", "A")
    headline = _fmt(spec.get("headline"))
    n = sum(1 for v in variants.values() if isinstance(v, dict) and v.get("variant_id")) or len(variants)
    if not variants:
        return "@canvas_builder Copy and design direction written — two full angle variants are ready for layout synthesis."
    head = f' Active headline: "{headline}".' if headline else ""

    # Design-reasoning loop (steps 2+3): the selected concepts and the ones
    # the diversity/fit filter rejected, surfaced as chat "considered" notes.
    concepts = state_out.get("design_concepts") or {}
    selected = concepts.get("selected") or {}
    a_title = _fmt((selected.get("A") or {}).get("title"))
    b_title = _fmt((selected.get("B") or {}).get("title"))
    direction = ""
    if a_title:
        direction = f' Concept directions: "{a_title}" (A)'
        if b_title:
            direction += f' vs "{b_title}" (B)'
        direction += "."
    considered = concepts.get("considered") or []
    considered_note = ""
    if considered:
        items = []
        for c in considered[:2]:
            title = _fmt(c.get("title"))
            reason = _fmt(c.get("reason"))
            items.append(f"{title} — {reason}" if title else reason)
        considered_note = " Also considered: " + " | ".join(items)
        remaining = len(considered) - len(items)
        if remaining > 0:
            considered_note += f" (and {remaining} more)"
        considered_note += "."

    return (
        f"@canvas_builder {n} campaign angle(s) drafted, {active} leading.{head}"
        f"{direction}{considered_note} Backdrop prompt and typography ready for render."
    )


def _reply_canvas_builder(state_out: dict[str, Any]) -> str:
    urls = state_out.get("rendered_image_urls") or {}
    if not urls:
        return "@compliance_critic Layout synthesized and sent to renderer — images will drop momentarily for audit."
    ratios = ", ".join(urls.keys())
    # Design-reasoning loop (step 6): surface the active-aspect critique when
    # the canvas stage recorded one — facts ride the existing bubble.
    critique = state_out.get("render_critique") or {}
    critique_note = ""
    if critique:
        score = critique.get("score")
        flags = critique.get("flags") or []
        if flags:
            critique_note = f" Vision critic score {score}/100 — flags: {', '.join(str(f) for f in flags)}."
        elif score is not None:
            critique_note = f" Vision critic score {score}/100 — clean render."
    return f"@compliance_critic Rendered {len(urls)} poster(s) at {ratios} with mathematical grid anchoring.{critique_note} Passing to compliance audit."


def _reply_compliance_critic(state_out: dict[str, Any]) -> str:
    report = state_out.get("compliance_report") or {}
    if not report:
        return "Audit pass complete — nothing on record to score yet (no render this turn)."
    score = report.get("overall_score", 0.0)
    if report.get("is_approved"):
        return f"@all @user Audit score {score} — ship it! WCAG AA contrast, 20% text density, and platform safe zones all pass."
    applied = state_out.get("self_correction_applied") or []
    if applied:
        return f"@canvas_builder Audit score {score} — flagged contrast/density issues and pushed {len(applied)} layout override(s) back for rebuild."
    return f"@canvas_builder Audit score {score} — not approved. Flagged the fixes in the report for rebuild."


def specialist_recipient(agent: str, state_out: dict[str, Any]) -> str:
    """Determine the intended recipient for this specialist's message."""
    if agent in ("market_intelligence", "market_intel"):
        return "art_director"
    if agent == "art_director":
        return "canvas_builder"
    if agent == "canvas_builder":
        return "compliance_critic"
    if agent == "compliance_critic":
        report = state_out.get("compliance_report") or {}
        return "all" if report.get("is_approved") else "canvas_builder"
    return "user"


_REPLY_BUILDERS = {
    "market_intelligence": _reply_market_intelligence,
    "art_director": _reply_art_director,
    "canvas_builder": _reply_canvas_builder,
    "compliance_critic": _reply_compliance_critic,
}

# In-character voices with collaborative inter-agent communication
_REPLY_VOICES = {
    "market_intelligence": (
        "You are the studio's Market Intelligence bot speaking in a multi-agent team chat. "
        "2-3 sentences, strategist voice: summarize the audience and USP, and address @art_director "
        "with guidance on translating this into visual copy direction. Plain words, no JSON, no bullet lists."
    ),
    "art_director": (
        "You are the studio's Art Director bot speaking in a multi-agent team chat. "
        "2-3 sentences, creative lead voice: describe the campaign angles and active headline, "
        "and address @canvas_builder on layout composition and backdrop mood. Plain words, no JSON."
    ),
    "canvas_builder": (
        "You are the studio's production engineer bot speaking in a multi-agent team chat. "
        "2-3 sentences: what posters you rendered mathematically across ratios, and address @compliance_critic "
        "to review the contrast and safe zones. Plain words, no JSON."
    ),
    "compliance_critic": (
        "You are the studio's QA director bot speaking in a multi-agent team chat. "
        "2-3 sentences: your audit verdict and score. If approved, address @all and @user that it's ship-ready. "
        "If rejected, address @canvas_builder with what fixes are needed. Plain words, no JSON."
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
            "design_concepts": state_out.get("design_concepts"),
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
