"""Deterministic floor for the tool loop.

With no GEMINI_API_KEY (or after a malformed model decision) the agent still
behaves like a competent studio operator: it plans, researches, directs,
renders, audits, and re-renders once when the audit rejects. The policy is a
pure function of the state plus the tools already executed this turn, so it is
fully testable offline.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from app.agent.tools import AgentContext, MAX_RENDERS_PER_TURN, SUPPORTED_RATIOS

_EDIT_RE = re.compile(
    r"\b(edit|change|redo|re-?render|regenerate|revise|adjust|tweak|swap|replace|"
    r"make\s+(it|this|that|the|them)|update\s+the|different|another\s+version)\b",
    re.IGNORECASE,
)
_AUDIT_RE = re.compile(
    r"\b(audit|review|check|score|compliance|critique|quality|validate)\b", re.IGNORECASE
)
_PLAN_RE = re.compile(
    r"\b(plan|steps|strategy|approach|outline|what\s+will\s+you\s+do)\b", re.IGNORECASE
)
_CHIT_RE = re.compile(
    r"^\s*(hi|hello|hey|yo|sup|thanks|thank\s+you|ok|okay|cool|nice|great|awesome|"
    r"got\s+it|sounds\s+good)\b",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"^\s*(what|how|why|which|who|when|where|can|could|should|is|are|do|does)\b",
    re.IGNORECASE,
)

_KIND_ORDER = ("edit", "audit", "plan", "question", "render", "chit")


def classify(message: str) -> str:
    """Intent of the turn. A non-question message is a campaign brief."""
    text = str(message or "")
    stripped = text.strip()
    if _EDIT_RE.search(text):
        return "edit"
    if _AUDIT_RE.search(text):
        return "audit"
    if _PLAN_RE.search(text):
        return "plan"
    if stripped.endswith("?") or _QUESTION_RE.search(text):
        return "question"
    if _CHIT_RE.search(text) and len(stripped.split()) <= 4:
        return "chit"
    return "render"


def _ok_names(calls: list[dict[str, Any]]) -> set[str]:
    return {str(c.get("name")) for c in calls if c.get("status") == "ok"}


def _attempted(calls: list[dict[str, Any]]) -> set[str]:
    return {str(c.get("name")) for c in calls}


def _count(calls: list[dict[str, Any]], name: str) -> int:
    return sum(1 for c in calls if c.get("name") == name and c.get("status") == "ok")


def _thought(tool: str) -> str:
    return {
        "plan_campaign": "I'll lay out the steps first, then execute them.",
        "run_market_intelligence": "Grounding the creative in the buyer and product facts first.",
        "run_art_director": "Turning the research into copy and a concrete image prompt.",
        "render_posters": "Rendering the requested ratios now.",
        "audit_posters": "Checking contrast, density and safe zones before shipping.",
        "list_artifacts": "Looking at what has been rendered so far.",
        "edit_artifact": "Applying the requested change to the existing poster.",
    }.get(tool, "")


def _action(tool: str, args: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    return {"thought": _thought(tool), "tool": tool, "args": args or {}}


def final_message(state: dict[str, Any], calls: list[dict[str, Any]]) -> str:
    artifacts = [a for a in (state.get("agent_artifacts") or []) if isinstance(a, dict)]
    report = state.get("compliance_report") or {}
    score = float(report.get("overall_score", state.get("overall_quality_score", 0.0)) or 0.0)
    approved = bool(report.get("is_approved") or state.get("is_approved"))

    if not artifacts:
        return (
            "I can research the audience, direct the creative, render posters, audit "
            "quality, and edit a specific poster. What should we make?"
        )

    ratios = ", ".join(str(a.get("ratio")) for a in artifacts)
    parts = [f"I rendered {len(artifacts)} poster(s): {ratios}."]
    if report:
        parts.append(f"Audit: {'approved' if approved else 'not approved'} at {score:.2f}.")
        applied = list(state.get("self_correction_applied") or [])
        if applied:
            parts.append("Fixes applied: " + ", ".join(applied[:3]) + ".")
    parts.append("Ask me to edit a poster, change the copy, or re-audit.")
    return " ".join(parts)


def fallback_action(
    state: dict[str, Any],
    ctx: AgentContext,
    calls: list[dict[str, Any]],
    message: str,
) -> dict[str, Any]:
    """Next deterministic decision for this turn."""
    last = calls[-1] if calls else None
    if last and last.get("status") == "failed":
        error = str(last.get("error") or "The last step failed.")
        return {
            "thought": "That step failed; I'll report it instead of looping.",
            "final": f"I couldn't finish that step — {error} Try again or adjust the request.",
        }

    intent = classify(message)
    done = _ok_names(calls)
    attempts = _attempted(calls)
    rendered = bool(state.get("rendered_image_urls"))
    artifacts = [a for a in (state.get("agent_artifacts") or []) if isinstance(a, dict)]
    audit = state.get("compliance_report") or {}
    approved = bool(audit.get("is_approved") or state.get("is_approved"))
    iteration = max(1, int(state.get("iteration_count") or 1))
    renders = _count(calls, "render_posters")
    audits = _count(calls, "audit_posters")
    reference_ratio = str(state.get("reference_ratio") or ctx.reference_ratio or "")

    # --- editing an existing poster -------------------------------------- #
    wants_edit = intent == "edit" or (
        intent == "render" and rendered and _EDIT_RE.search(message or "")
    )
    if wants_edit and artifacts:
        ratio = reference_ratio if reference_ratio in SUPPORTED_RATIOS else str(artifacts[-1].get("ratio"))
        if "edit_artifact" not in attempts or (not approved and "audit_posters" not in done and renders < MAX_RENDERS_PER_TURN):
            if "edit_artifact" not in attempts:
                return _action("edit_artifact", {"ratio": ratio, "instruction": message[:400]})
            return _action("audit_posters")

    # --- standard render chain ------------------------------------------- #
    if intent in ("render", "edit"):
        if not state.get("agent_plan") and not calls and not artifacts:
            return _action("plan_campaign")
        if not state.get("market_intelligence"):
            return _action("run_market_intelligence")
        if not (state.get("variant_a_spec") or state.get("variant_b_spec")):
            return _action("run_art_director")
        if not rendered or any(
            ratio not in (state.get("rendered_image_urls") or {}) for ratio in ctx.ratios
        ):
            return _action("render_posters", {"ratios": list(ctx.ratios)})
        if "audit_posters" not in done and audits < 2:
            return _action("audit_posters")
        if not approved and iteration < 3 and renders < MAX_RENDERS_PER_TURN and audits < 2:
            return _action("render_posters", {"ratios": list(ctx.ratios)})
        return {"thought": "The work is complete.", "final": final_message(state, calls)}

    # --- audit-only ------------------------------------------------------- #
    if intent == "audit":
        if not rendered:
            return {
                "thought": "There is nothing rendered yet.",
                "final": "There are no posters to audit yet. Ask me to render one first.",
            }
        if "audit_posters" not in done:
            return _action("audit_posters")
        if not approved and iteration < 3 and renders < MAX_RENDERS_PER_TURN and audits < 2:
            return _action("render_posters", {"ratios": list(ctx.ratios)})
        return {"thought": "The audit is settled.", "final": final_message(state, calls)}

    # --- planning --------------------------------------------------------- #
    if intent == "plan":
        if not state.get("agent_plan"):
            return _action("plan_campaign")
        plan = state.get("agent_plan") or {}
        steps = plan.get("steps") or []
        listing = "; ".join(f"{s.get('id')}. {s.get('title')}" for s in steps)
        return {
            "thought": "The plan is ready.",
            "final": f"Plan: {listing}. Say “go” and I’ll run it.",
        }

    # --- questions / chit -------------------------------------------------- #
    if not state.get("market_intelligence") and not artifacts and intent == "question":
        return _action("run_market_intelligence")
    return {"thought": "Answering from the current studio context.", "final": final_message(state, calls)}
