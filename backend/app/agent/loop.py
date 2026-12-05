"""ReAct-style tool-calling loop for the studio agent.

One turn is a sequence of decisions. The model sees the tool catalog, a compact
snapshot of the pipeline state, the conversation and its own call history, and
returns exactly one JSON action: either call a tool or finish with a reply.

When no key is configured (offline dev, pytest) or a live decision is malformed,
``policy.fallback_action`` supplies the next deterministic step, so a turn still
plans, researches, directs, renders and audits.

The loop runs in a worker thread: the emitter is thread-safe and checkpoints are
plain SQLite writes. Cancellation is cooperative through ``stop_event`` — the
route sets it when the client disconnects, and the loop persists a paused turn
that can be resumed with its remaining calls.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from app.agent import policy
from app.agent.checkpoint import save_turn
from app.agent.events import AgentEmitter
from app.agent.tools import (
    MAX_AUDITS_PER_TURN,
    MAX_PLANS_PER_TURN,
    MAX_RENDERS_PER_TURN,
    MAX_SEARCHES_PER_TURN,
    TOOL_TITLES,
    AgentContext,
    execute_tool,
    mark_plan_running,
    snapshot_state,
    tool_catalog,
    validate_action,
)
from app.agent.ui_composer import compose_cards
from app.llm.gemini import complete_json, is_live

MAX_STEPS = 14
MAX_CONSECUTIVE_ERRORS = 2

_ARTIFACT_TOOLS = {"render_posters", "edit_artifact"}

_STUDIO_PROMPT = """You are the studio agent inside Cleo, a poster-advertising product.
You work in a short ReAct loop: think, call ONE tool, read the observation, repeat,
then write the final reply. The user's studio already holds the product photos,
brand kit and product context — never ask for them.

Available tools:
{catalog}

Pipeline state (read-only summary):
{state}

Conversation so far:
{history}

This turn's request:
{message}

Tool calls already made this turn:
{calls}

Rules:
- Return exactly ONE JSON object and no prose.
- To act: {{"thought": "...", "tool": "<tool name>", "args": {{...}}}}
- To finish: {{"thought": "...", "final": "..."}}
- Respect prerequisites: art direction needs market intelligence; rendering needs
  art direction; auditing needs renders; editing needs an existing artifact.
- If an audit rejects the posters, re-render so the auditor's fixes are applied
  (at most twice per turn).
- Never claim a poster exists unless it appears in the state or a tool result.
- If the pipeline state lists ui_directives, the user clicked a card action:
  honor them first — apply_palette steers the creative with those colors,
  use_variant switches the active variant, edit_artifact re-renders that ratio
  with the given instruction.
- Finish with 1-3 sentences: what was produced, the audit verdict, and one next action.
"""


@dataclass
class TurnOutcome:
    status: str  # "completed" | "paused"
    message: str
    calls: list[dict[str, Any]]
    artifacts: list[dict[str, Any]]
    reason: str = ""


# --------------------------------------------------------------------------- #
# model-facing prompt
# --------------------------------------------------------------------------- #

def _history_block(history: Optional[list[dict[str, str]]], limit: int = 8) -> str:
    rows: list[str] = []
    for item in (history or [])[-limit:]:
        if not isinstance(item, dict):
            continue
        role = "User" if str(item.get("role")) == "user" else "Agent"
        text = " ".join(str(item.get("text") or "").split())[:300]
        if text:
            rows.append(f"{role}: {text}")
    return "\n".join(rows) or "(new session)"


def _calls_block(calls: list[dict[str, Any]]) -> str:
    if not calls:
        return "(none)"
    rows: list[str] = []
    for index, call in enumerate(calls[-10:], 1):
        line = f"{index}. {call.get('name')} → {call.get('status')}"
        note = call.get("summary") or call.get("error") or ""
        if note:
            line += f": {str(note)[:200]}"
        rows.append(line)
    return "\n".join(rows)


def _build_prompt(
    state: dict[str, Any],
    calls: list[dict[str, Any]],
    message: str,
    history: Optional[list[dict[str, str]]],
) -> str:
    state_json = json.dumps(snapshot_state(state), ensure_ascii=False, default=str)[:3000]
    return _STUDIO_PROMPT.format(
        catalog=tool_catalog(),
        state=state_json,
        history=_history_block(history),
        message=str(message or "").strip()[:1200] or "(none)",
        calls=_calls_block(calls),
    )


def _decide(
    state: dict[str, Any],
    ctx: AgentContext,
    calls: list[dict[str, Any]],
    message: str,
    history: Optional[list[dict[str, str]]],
    *,
    live: bool,
    emitter: AgentEmitter,
) -> dict[str, Any]:
    if live:
        raw = complete_json("agent", _build_prompt(state, calls, message, history))
        action, error = validate_action(raw)
        if action is not None:
            return action
        emitter.log("warn", f"Model decision rejected ({error}); using the deterministic policy.")
    return policy.fallback_action(state, ctx, calls, message)


# --------------------------------------------------------------------------- #
# budgets
# --------------------------------------------------------------------------- #

def _attempts(calls: list[dict[str, Any]], name: str) -> int:
    return sum(1 for call in calls if call.get("name") == name)


def _budget_error(name: str, calls: list[dict[str, Any]]) -> Optional[str]:
    if name == "render_posters" and _attempts(calls, name) >= MAX_RENDERS_PER_TURN:
        return f"Render budget for this turn is used up ({MAX_RENDERS_PER_TURN})."
    if name == "audit_posters" and _attempts(calls, name) >= MAX_AUDITS_PER_TURN:
        return f"Audit budget for this turn is used up ({MAX_AUDITS_PER_TURN})."
    if name == "plan_campaign" and _attempts(calls, name) >= MAX_PLANS_PER_TURN:
        return "The plan is already set for this turn."
    if name in ("web_image_search", "web_search"):
        searches = sum(_attempts(calls, n) for n in ("web_image_search", "web_search"))
        if searches >= MAX_SEARCHES_PER_TURN:
            return f"Search budget for this turn is used up ({MAX_SEARCHES_PER_TURN})."
    return None


# --------------------------------------------------------------------------- #
# loop
# --------------------------------------------------------------------------- #

def run_agent_turn(
    *,
    state: dict[str, Any],
    ctx: AgentContext,
    emitter: AgentEmitter,
    stop_event: threading.Event,
    message: str,
    history: Optional[list[dict[str, str]]] = None,
    llm_mode: str = "fallback",
    resumed: bool = False,
    calls: Optional[list[dict[str, Any]]] = None,
) -> TurnOutcome:
    calls = [dict(call) for call in (calls or [])]
    live = llm_mode == "live" and is_live()
    consecutive_errors = 0

    def artifacts_now() -> list[dict[str, Any]]:
        return [a for a in (state.get("agent_artifacts") or []) if isinstance(a, dict)]

    def pause(reason: str = "cancelled") -> TurnOutcome:
        current = artifacts_now()
        text = (
            f"Stopped after {len(calls)} step(s). Send “resume” and I'll continue "
            "from the saved checkpoint."
        )
        save_turn(
            ctx.turn_id,
            status="paused",
            state=state,
            calls=calls,
            reply={"message": text, "reason": reason},
        )
        emitter.run_paused(
            reason=reason,
            turn_id=ctx.turn_id,
            step=len(calls),
            calls=calls,
            artifacts=current,
            message=text,
        )
        return TurnOutcome("paused", text, calls, current, reason)

    save_turn(ctx.turn_id, status="running", state=state, calls=calls, reply={})

    remaining = max(0, MAX_STEPS - len(calls))
    if remaining == 0:
        text = "I reached this turn's step budget. Send a follow-up to continue."
        emitter.assistant_message(len(calls), text)
        return TurnOutcome("completed", text, calls, artifacts_now(), "budget")

    for _ in range(remaining):
        if stop_event.is_set():
            return pause()

        action = _decide(state, ctx, calls, message, history, live=live, emitter=emitter)
        step = len(calls) + 1
        thought = str(action.get("thought") or "").strip()
        if thought:
            emitter.thought(step, thought)

        if action.get("final"):
            text = str(action["final"])
            # Generative UI: the composer decides which cards present this
            # turn's results (no-op offline / on failure — text ships alone).
            for card in compose_cards(state, message, calls):
                emitter.ui_card(card)
            emitter.assistant_message(step, text)
            return TurnOutcome("completed", text, calls, artifacts_now(), "final")

        # A live decision can take seconds; don't start new work after a cancel.
        if stop_event.is_set():
            return pause()

        name = str(action.get("tool") or "")
        args = action.get("args") or {}
        call_id = uuid.uuid4().hex[:12]
        title = TOOL_TITLES.get(name) or name.replace("_", " ").title()
        emitter.tool_started(step, call_id, name, title, args)

        budget_error = _budget_error(name, calls)
        if budget_error:
            emitter.tool_failed(
                step=step,
                call_id=call_id,
                name=name,
                error=budget_error,
                duration_ms=0,
                retryable=False,
            )
            calls.append(
                {
                    "call_id": call_id,
                    "step": step,
                    "name": name,
                    "args": args,
                    "status": "failed",
                    "error": budget_error,
                    "retryable": False,
                    "duration_ms": 0,
                }
            )
            consecutive_errors += 1
        else:
            planned = mark_plan_running(state, name)
            if planned is not None:
                emitter.plan(planned)

            started = time.perf_counter()
            result = execute_tool(name, args, state, ctx)
            duration_ms = int((time.perf_counter() - started) * 1000)

            record: dict[str, Any] = {
                "call_id": call_id,
                "step": step,
                "name": name,
                "args": args,
                "status": "ok" if result.ok else "failed",
                "duration_ms": duration_ms,
            }
            if result.ok:
                record["summary"] = result.summary
                if result.extra:
                    record["extra"] = result.extra
            else:
                record["error"] = result.error
                record["retryable"] = bool(result.retryable)
            calls.append(record)

            if result.ok:
                consecutive_errors = 0
                produced = [a for a in result.artifacts if isinstance(a, dict)]
                emitter.tool_completed(
                    step=step,
                    call_id=call_id,
                    name=name,
                    summary=result.summary,
                    duration_ms=duration_ms,
                    artifacts=produced or None,
                    extra=result.extra,
                )
                if name in _ARTIFACT_TOOLS:
                    for artifact in produced:
                        emitter.artifact(artifact)
                plan = (result.extra or {}).get("plan")
                if isinstance(plan, dict):
                    emitter.plan(plan)
            else:
                consecutive_errors += 1
                emitter.tool_failed(
                    step=step,
                    call_id=call_id,
                    name=name,
                    error=result.error,
                    duration_ms=duration_ms,
                    retryable=bool(result.retryable),
                )

        save_turn(ctx.turn_id, status="running", state=state, calls=calls, reply={})

        if stop_event.is_set():
            return pause()

        if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
            last_error = str(calls[-1].get("error") or "The last step failed.")
            text = (
                f"I stopped after repeated failures — {last_error} "
                "Retry the step or adjust the request."
            )
            emitter.assistant_message(step, text)
            return TurnOutcome("completed", text, calls, artifacts_now(), "errors")

    text = policy.final_message(state, calls)
    emitter.assistant_message(len(calls), text)
    return TurnOutcome("completed", text, calls, artifacts_now(), "budget")
