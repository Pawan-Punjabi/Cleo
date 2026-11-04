"""Planner agent — router + co-planner for the plan-first chat pipeline.

Spec: docs/superpowers/specs/2026-10-26-plan-first-chat-router-design.md §3/§4/§6.

The planner owns exactly one of four intents per chat turn:

``plan_propose``  compose/update the plan → present it → stop (no agents run)
``amend``         apply requested plan edits → re-propose   → stop
``execute``       approve named/stepwise pending steps and run them
``chit``          conversational answer in the planner voice → stop

D-10: with no GEMINI_API_KEY (or on any LLM failure) every decision here
degrades to the deterministic keyword router and template plan — a chat turn
never hard-fails because the planner could not think. The LLM is a
quality upgrade, never load-bearing.

Classification precedence (deterministic path, the one tests pin):
1. execute tokens  → execute (+ step selection from the message)
2. amend tokens    → amend
3. question tokens → chit
4. otherwise       → plan_propose (new plan or re-propose after edits)
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

from app.llm.gemini import complete_json, is_live

logger = logging.getLogger(__name__)

AGENT_KEYS = ("market_intel", "art_director", "canvas_builder", "compliance_critic")

DISPLAY_NAMES = {
    "planner": "Planner",
    "market_intel": "Market Intelligence",
    "art_director": "Art Director",
    "canvas_builder": "Canvas Builder",
    "compliance_critic": "Compliance Critic",
}


# --------------------------------------------------------------------------- #
# Deterministic intent classification (the guaranteed baseline)
# --------------------------------------------------------------------------- #

_EXECUTE_RE = re.compile(
    r"\b(approved?|go(?:\s+ahead)?|do\s+it|do\s+the|do\s+steps?|start(?:\s+the)?|proceed|"
    r"begin|build\s+(?:it|the)|generate|render\s+(?:the|it|all|my)|run\s+(?:step|the)|"
    r"okay|ok\b|sounds\s+good|looks\s+good|thats\s+fine|that's\s+fine)\b",
    re.IGNORECASE,
)
_AMEND_RE = re.compile(
    r"\b(changed?|instead|different(?:ly)?|not\s+that|replace|swap|redo|"
    r"actually|switch|edit|adjust|revise|update\s+the\s+plan|no,\s*)\b",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"(\bwhat\b|\bwhy\b|\bhow\b|\bwhere\b|\bwhen\b|\bwho\b|\bstatus\b|\bwhich\b|\?\s*$)",
    re.IGNORECASE,
)
# "add|also|new product|want" only count as propose-signals when no plan exists
_KEYWORD_AGENT_MAP: dict[str, tuple[str, ...]] = {
    "market_intel": ("audience", "usp", "market", "strategy", "research", "positioning", "mood"),
    "art_director": ("visual", "copy", "design", "headline", "color", "colour", "typography", "style", "theme", "badge"),
    "canvas_builder": ("render", "poster", "image", "backdrop", "build", "generate", "draw", "ratio"),
    "compliance_critic": ("check", "audit", "compliance", "contrast", "fix", "safe"),
}

_STEP_LIST_RE = re.compile(
    r"\bsteps?\s*[-\s]?\s*(\d+(?:(?:\s*(?:,|and|&)\s*|\s+)\d+)*)",
    re.IGNORECASE,
)


def _plan_steps(plan: Optional[dict]) -> list[dict]:
    return list((plan or {}).get("steps") or [])


def _pending_steps(plan: Optional[dict]) -> list[dict]:
    return [s for s in _plan_steps(plan) if s.get("status") in ("pending", "failed")]


def _select_steps(message: str, plan: Optional[dict]) -> list[str]:
    """Deterministic step selection for an execute intent.

    Order of evidence:
    1. explicit step ids ("step 2", "steps 1 and 3")
    2. agent keywords ("just the visual part" → art_director's pending steps)
    3. no qualifier → all pending steps
    """
    ids: list[str] = []
    for m in _STEP_LIST_RE.finditer(message):
        for num in re.findall(r"\d+", m.group(1)):
            ids.append(f"step-{num}")
    known = {s.get("id") for s in _plan_steps(plan)}
    found = [i for i in ids if i in known]
    if found:
        return found
    # Named steps that don't exist fall through to keyword / all-pending selection.

    low = message.lower()
    hits = [key for key, words in _KEYWORD_AGENT_MAP.items() if any(w in low for w in words)]
    if hits and any(s.get("status") in ("pending", "failed") for s in _plan_steps(plan)):
        picked: list[str] = []
        for s in _plan_steps(plan):
            if s.get("agent") in hits and s.get("status") in ("pending", "failed"):
                picked.append(s["id"])
        if picked:
            return picked

    return [s["id"] for s in _pending_steps(plan)]


def classify_message_fallback(message: str, plan: Optional[dict]) -> dict:
    """Deterministic classifier — the D-10 baseline, asserted by tests."""
    text = (message or "").strip()
    intent_class = _classify_text(text)

    decision = {"intent": intent_class, "step_ids": [], "reason": "keyword"}
    if intent_class == "execute":
        decision["step_ids"] = _select_steps(text, plan)
        if not _plan_steps(plan):
            decision["intent"] = "plan_propose"  # nothing to approve yet
        elif not decision["step_ids"]:
            # execute with nothing pending → planner voice (spec §3 edge)
            decision["intent"] = "chit"
    elif intent_class == "amend" and not _plan_steps(plan):
        decision["intent"] = "plan_propose"  # edits need a plan to patch
    return decision


def _classify_text(text: str) -> str:
    if _EXECUTE_RE.search(text):
        return "execute"
    if _AMEND_RE.search(text):
        return "amend"
    if _QUESTION_RE.search(text):
        return "chit"
    return "plan_propose"


# --------------------------------------------------------------------------- #
# LLM upgrade path (never load-bearing)
# --------------------------------------------------------------------------- #

_PLANNER_SCHEMA_HINT = (
    'Return STRICT JSON: {"intent": "plan_propose|amend|execute|chit", '
    '"step_ids": ["step-2"], "reason": "short"}'
)


def classify_intent(message: str, plan: Optional[dict]) -> dict:
    """LLM classification with the deterministic router as the floor."""
    text = (message or "").strip()
    if not text:
        return {"intent": "plan_propose", "step_ids": [], "reason": "empty"}

    if is_live():
        steps_desc = "; ".join(
            f"{s.get('id')} [{s.get('agent')}] {s.get('instruction')} ({s.get('status')})"
            for s in _plan_steps(plan)
        )
        prompt = (
            "You are the planner of an ad-studio chat. Classify the user turn.\n"
            f"Current plan steps: {steps_desc or 'none yet'}\n"
            f"User message: {text}\n{_PLANNER_SCHEMA_HINT}"
        )
        parsed = complete_json("planner", prompt)
        if isinstance(parsed, dict) and parsed.get("intent") in (
            "plan_propose", "amend", "execute", "chit"
        ):
            decision = {
                "intent": parsed.get("intent"),
                "step_ids": [
                    s for s in (parsed.get("step_ids") or [])
                    if isinstance(s, str) and s
                ],
                "reason": str(parsed.get("reason") or "llm")[:200],
            }
            if decision["intent"] == "execute":
                if not _plan_steps(plan):
                    decision["intent"] = "plan_propose"
                else:
                    valid = {s["id"] for s in _pending_steps(plan)}
                    if not decision["step_ids"]:
                        decision["step_ids"] = [s["id"] for s in _pending_steps(plan)]
                    elif not any(i in valid for i in decision["step_ids"]):
                        decision["intent"] = "chit"  # named nothing pending
            elif decision["intent"] == "amend" and not _plan_steps(plan):
                decision["intent"] = "plan_propose"
            return decision

    return classify_message_fallback(text, plan)


# --------------------------------------------------------------------------- #
# Plan drafting / amendment
# --------------------------------------------------------------------------- #

DEFAULT_RATIOS = ["1:1", "9:16", "16:9", "A4"]

_STEP_BLUEPRINT = [
    ("market_intel", "Sharpen the audience persona, core USP and value props"),
    ("art_director", "Derive headline, subtext, badges and design direction"),
    ("canvas_builder", "Render the poster across the requested ratios"),
    ("compliance_critic", "Audit contrast, density, safe zones (auto after render)"),
]


def draft_plan_fallback(context: dict, ratios: Optional[list[str]] = None) -> dict:
    """Deterministic template plan — guaranteed baseline (D-10)."""
    name = (context.get("product_name") or "the product").strip()
    goal = (context.get("offer_objective") or "high-converting launch").strip()
    ratio_list = [r for r in (ratios or DEFAULT_RATIOS) if r]
    steps = []
    for idx, (agent, instruction) in enumerate(_STEP_BLUEPRINT, start=1):
        steps.append(
            {
                "id": f"step-{idx}",
                "agent": agent,
                "instruction": instruction,
                "status": "pending",
            }
        )
    return {
        "version": 1,
        "goal": goal,
        "product": name,
        "audience": (context.get("audience") or "Target buyers of " + name).strip(),
        "offer": goal,
        "copy_direction": "",
        "design_direction": "",
        "ratios": ratio_list or DEFAULT_RATIOS,
        "steps": steps,
        "awaits": "approval",
    }


def draft_plan(context: dict, ratios: Optional[list[str]] = None) -> dict:
    """LLM-drafted plan; template plan on any failure (D-10)."""
    if is_live():
        prompt = f"""
            Draft a structured campaign plan for a print-ready ad poster run.
            Product: {context.get('product_name', '')}
            Description: {context.get('product_description', '')}
            Goal/Offer: {context.get('offer_objective', '')}
            Audience: {context.get('audience', '')}
            Ratios: {", ".join(ratios or DEFAULT_RATIOS)}
            Return STRICT JSON:
            {{"version": 1, "goal": str, "audience": str, "offer": str,
              "copy_direction": str, "design_direction": str, "ratios": [str],
              "steps": [{{"id": "step-N", "agent": "market_intel|art_director|canvas_builder",
                          "instruction": str, "status": "pending"}}]}}
            Always set every step status to "pending".
        """
        parsed = complete_json("planner", prompt)
        if isinstance(parsed, dict) and parsed.get("steps"):
            cleaned = []
            for i, s in enumerate(parsed["steps"], start=1):
                if not isinstance(s, dict) or s.get("agent") not in AGENT_KEYS[0:3]:
                    continue
                cleaned.append(
                    {
                        "id": str(s.get("id") or f"step-{i}"),
                        "agent": s.get("agent"),
                        "instruction": str(s.get("instruction") or "")[:200],
                        "status": "pending",
                    }
                )
            if cleaned:
                for i, s in enumerate(cleaned, start=1):
                    s["id"] = f"step-{i}"
                parsed["steps"] = cleaned
                parsed.setdefault("version", 1)
                parsed.setdefault("ratios", effective_ratios(ratios, parsed))
                parsed["product"] = context.get("product_name", "")
                parsed["awaits"] = "approval"
                return parsed
    return draft_plan_fallback(context, ratios)


def effective_ratios(ratios: Optional[list[str]], plan: dict) -> list[str]:
    return [r for r in (ratios or plan.get("ratios") or []) if r] or DEFAULT_RATIOS


def amend_plan_fallback(plan: dict, message: str, context: dict) -> dict:
    """Amendment baseline: record the requested change in notes, bump version."""
    amended = dict(plan or {})
    amended["notes"] = (amended.get("notes") or []) + [
        (message or "").strip()[:200]
    ]
    amended["version"] = int(amended.get("version") or 1) + 1
    amended["awaits"] = "approval"
    for s in amended.get("steps") or []:
        s["status"] = "pending"
    return amended


def amend_plan(plan: dict, message: str, context: dict) -> dict:
    """LLM patch; fallback records the change and resets statuses (D-10)."""
    if is_live() and plan:
        prompt = (
            "Apply the user's requested edits to this campaign plan JSON.\n"
            f"Plan: {plan}\nUser request: {message}\n"
            'Return the FULL edited plan as STRICT JSON, all steps status "pending".'
        )
        parsed = complete_json("planner", prompt)
        if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list) and parsed["steps"]:
            parsed["version"] = int(plan.get("version", 1)) + 1
            parsed["product"] = plan.get("product", "")
            parsed["awaits"] = "approval"
            return parsed
    return amend_plan_fallback(plan, message, context)


# --------------------------------------------------------------------------- #
# Planner in-character replies
# --------------------------------------------------------------------------- #


def planner_reply_fallback(kind: str, plan: Optional[dict], extra: str = "") -> str:
    """Templated planner voice. ``kind``: propose | execute_empty | chit | amend."""
    plan = plan or {}
    steps = plan.get("steps") or []
    pending = [s for s in steps if s.get("status") == "pending"]
    done = [s for s in steps if s.get("status") == "done"]

    if kind == "propose":
        lines = [f"Here's the campaign plan for {plan.get('product') or 'your product'} — v{plan.get('version', 1)}."]
        for s in steps:
            lines.append(f"  • {s['id']} [{DISPLAY_NAMES.get(s.get('agent'), s.get('agent'))}] — {s['instruction']}")
        lines.append("Approve all steps, name specific ones, or tell me what to change.")
        return "\n".join(lines)

    if kind == "execute_empty":
        remaining = [s for s in steps if s.get("status") in ("pending", "failed")]
        if not steps:
            return "There's no active plan to build yet — describe the product and either" \
                   " edit this suggestion or say the word and we extend it."
        if not remaining:
            return "Every step is already done — no work left to approve. " \
                   "Tell me what to change in the plan and I'll draft a new version."
        return "There's still work in the plan: " + ", ".join(s["id"] for s in remaining) + ". " \
            "Name the steps to run, or say any other adjustment."

    if kind == "amend":
        return "Updated the plan with your changes — here's the revised version." if steps \
            else "Noted your changes; there's no plan on record yet, so here's a fresh proposal."

    # chit
    if extra:
        return extra
    if done or pending:
        return (
            "We are mid-campaign."
            + (f" {len(done)} step(s) done." if done else "")
            + (f" Pending: {', '.join(s['id'] for s in pending)}." if pending else "")
            + " Approve steps whenever you're ready."
        )
    return "Happy to steer — tell me about the product and I'll propose a plan."


def planner_reply(kind: str, plan: Optional[dict], extra: str = "") -> str:
    """LLM-polished reply; template on failure (D-10). Short-circuit kinds."""
    if kind == "execute_empty" and not is_live():
        return planner_reply_fallback(kind, plan, extra)
    if is_live():
        prompt = (
            f"You are CLEO's planner bot (kind={kind}). Plan:\n{plan}\nContext: {extra}\n"
            "Write 2-4 sentences of in-character planner reply. No JSON."
        )
        from app.llm.gemini import stream_completion

        text = stream_completion("planner", prompt)
        if text:
            return text.strip()[:800]
    return planner_reply_fallback(kind, plan, extra)


# --------------------------------------------------------------------------- #
# Choice prompts (amendment v1.1 §11.2): every turn closes with one concrete
# two-option next action, drawn from session state.
# --------------------------------------------------------------------------- #

def _choice_prompt(plan: Optional[dict]) -> str:
    plan = plan or {}
    steps = plan.get("steps") or []
    pending = [s for s in steps if s.get("status") in ("pending", "failed")]
    done = [s for s in steps if s.get("status") == "done"]
    if not steps:
        return "What should the campaign say first — check the audience, or go straight to the creative?"
    if not pending:
        return "All steps are done. Want another run at the same plan, or should we draft a fresh version?"
    first = pending[0]
    if done:
        return (
            f"Approve the remaining steps ({', '.join(s['id'] for s in pending)}), "
            "or tell me what to change first?"
        )
    return f"Approve all of it to start, or adjust something like {first['instruction'].lower()} first?"


def _clarify_prompt(context: dict) -> str:
    missing = []
    if not (context.get("product_name") or "").strip():
        missing.append("what the product is")
    if not (context.get("offer_objective") or "").strip() and not (
        context.get("product_description") or ""
    ).strip():
        missing.append("what the campaign should achieve")
    return (
        "I can draft the plan right away, but I'm missing "
        + " and ".join(missing)
        + " — tell me those and I'll propose steps."
    )


def _execute_ack(plan: Optional[dict], step_ids: list[str], assigned: list[str]) -> str:
    names = ", ".join(DISPLAY_NAMES.get(a, a) for a in assigned)
    return (
        f"On it — approving {', '.join(step_ids)} and routing to {names}."
        if step_ids and assigned
        else "On it — flowing the approved steps to the studio bots."
    )


# --------------------------------------------------------------------------- #
# Graph node #0 (pure — no emitter; chat_nodes.py wraps it with SSE frames)
# --------------------------------------------------------------------------- #

_CONTEXT_KEYS = ("product_name", "product_description", "offer_objective")


def run_planner_node(state: dict) -> dict:
    """Classify → co-plan / amend / select steps / converse. Returns updates."""
    message = (state.get("user_message") or "").strip()
    plan = state.get("plan")
    context = {key: state.get(key) or "" for key in _CONTEXT_KEYS}

    decision = classify_intent(message, plan)
    intent = decision["intent"]
    from app.agents.group_chat import extract_mentions, generate_multi_agent_dialogue

    mentions = extract_mentions(message)

    updates: dict[str, Any] = {
        "planner_intent": intent,
        "planner_messages": [],
        "agent_dialogue": [],
        "assigned_agents": [],
        "user_message": message,
    }

    # Mentions trigger direct multi-agent dialogue (Grok-style collaborative chat)
    if mentions and intent not in ("execute", "amend"):
        updates["planner_intent"] = "chit"
        dialogue = generate_multi_agent_dialogue(message, state)
        if dialogue:
            updates["agent_dialogue"] = dialogue
            return updates

    if intent == "execute":
        step_ids = decision.get("step_ids") or []
        working = dict(plan or {})
        for step in working.get("steps") or []:
            # named steps re-open even done ones (an explicit re-approval);
            # auto-selected "all pending" only ever picks pending/failed
            if step.get("id") in step_ids and step.get("status") in ("pending", "failed", "done"):
                step["status"] = "approved"
        working["awaits"] = None
        assigned = []
        for step in working.get("steps") or []:
            if step.get("id") in step_ids and step.get("agent") not in assigned:
                assigned.append(step.get("agent"))
        updates["plan"] = working
        updates["assigned_agents"] = [a for a in assigned if a]
        updates["approved_step_ids"] = [
            s["id"]
            for s in working.get("steps") or []
            if s.get("id") in step_ids and s.get("status") == "approved"
        ]
        updates["planner_messages"] = [_execute_ack(working, step_ids, updates["assigned_agents"])]
        return updates

    if intent == "amend":
        new_plan = amend_plan(plan, message, context)
        updates["plan"] = new_plan
        updates["planner_messages"] = [
            planner_reply("amend", new_plan),
            _choice_prompt(new_plan),
        ]
        return updates

    if intent == "chit":
        updates["planner_messages"] = [planner_reply("chit", plan, extra=message)]
        return updates



    # plan_propose (the default)
    if not (context.get("product_name") or "").strip() and not (
        context.get("product_description") or ""
    ).strip():
        # Amendment §11.1: clarify before fabricating — no plan card yet.
        updates["planner_messages"] = [_clarify_prompt(context)]
        return updates

    new_plan = draft_plan(context, state.get("ratios"))
    updates["plan"] = new_plan
    updates["planner_messages"] = [
        planner_reply("propose", new_plan),
        _choice_prompt(new_plan),
    ]
    return updates


# --------------------------------------------------------------------------- #
# Planner wrap-up (amendment §11.2): the closing voice after an execute turn.
# --------------------------------------------------------------------------- #

def planner_wrapup_reply(final_state: dict) -> str:
    """Status summary + two-option next move, in the planner's voice."""
    plan = final_state.get("plan") or {}
    steps = plan.get("steps") or []
    done_count = sum(1 for s in steps if s.get("status") == "done")
    pending = [s for s in steps if s.get("status") in ("pending", "failed")]
    report = final_state.get("compliance_report") or {}
    approved = bool(report.get("is_approved"))
    score = report.get("overall_score")
    renders = len(final_state.get("rendered_image_urls") or {})

    lines = [f"Round complete — {done_count} step(s) done."]
    if renders:
        lines.append(f"{renders} render(s) are live in the review panel.")
    if report:
        lines.append(
            f"Quality audit at {score} — {'ship-ready' if approved else 'flagged for fixes'}."
        )
    if report and not approved:
        lines.append(
            "Have Canvas rebuild with the flagged fixes, or revise the design direction first?"
        )
    elif pending:
        lines.append(
            f"Remaining: {', '.join(s['id'] for s in pending)}. "
            "Approve them now, or pause and adjust?"
        )
    else:
        lines.append("Want another pass at the same plan, or a fresh draft?")
    return " ".join(lines)
