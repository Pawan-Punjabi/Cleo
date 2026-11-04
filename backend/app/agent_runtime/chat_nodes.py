"""Plan-first chat instrumentation (spec plan-first-chat-router §7/§11).

Wraps the EP-14 instrumented node wrappers for the chat graph:

- the PLANNER override runs the pure planner node (``app/agents/planner.py``)
  off-loop, then emits ``plan.updated`` (propose/amend turns) or
  ``step.updated(approved)`` (execute turns) and one ``agent.message`` per
  planner bubble;
- each SPECIALIST override wraps the existing ``instrumented_node_overrides``
  wrapper (agent.started/completed/llm.delta/self.correction untouched) and
  adds the plan-step lifecycle: ``step.updated(running)`` on entry, the
  node's in-character ``agent.message`` after completion, and
  ``step.updated(done)`` (or ``failed``) folded back into the plan.

Same state-outcome contract as the sync graph: every wrapper delegates to the
same node callables; the plan mutations ride along in the returned delta.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from app.agent_runtime.emitter import RunEmitter, current_emitter
from app.agent_runtime.nodes import NODE_TO_AGENT, instrumented_node_overrides
from app.agent_runtime.replies import compose_specialist_reply, specialist_recipient
from app.agents.planner import DISPLAY_NAMES, run_planner_node

logger = logging.getLogger(__name__)

PLANNER = "planner"  # single-sourced with orchestrator.PLANNER_NODE


def _steps_for_agent(plan: dict[str, Any], node_id: str, statuses: tuple[str, ...]) -> list[dict]:
    """Plan steps owned by this node. Plan step ``agent`` keys are the GRAPH
    node ids ("market_intel", ...) per spec §4 — not the full SSE names."""
    steps = []
    for step in (plan or {}).get("steps") or []:
        if step.get("agent") == node_id and step.get("status") in statuses:
            steps.append(step)
    return steps


def make_planner_override(emitter: RunEmitter) -> Callable[[dict], Any]:
    """Planner node that speaks: plan.updated / step.updated(approved) + bubbles."""

    async def wrapped(state: dict) -> dict:
        # Figure the planner's emitter binding so its live-mode LLM bubbles
        # stream llm.delta frames like every other Gemini call in the run.
        current_emitter.set(emitter)
        try:
            result = dict(await asyncio.to_thread(run_planner_node, state) or {})
        finally:
            current_emitter.set(None)
        intent = result.get("planner_intent")
        plan = result.get("plan")
        if intent in ("plan_propose", "amend") and plan:
            emitter.plan_updated(plan, plan.get("awaits"))
        elif intent == "execute" and plan:
            # approval is visible as step chips, not a new plan card
            approved = set(result.get("approved_step_ids") or [])
            for step in plan.get("steps") or []:
                if step.get("id") in approved:
                    emitter.step_updated(step.get("id"), step.get("agent"), "approved")

        for msg in result.get("agent_dialogue") or []:
            ag = msg.get("agent", "planner")
            emitter.agent_message(
                ag,
                msg.get("display_name") or DISPLAY_NAMES.get(ag, ag.replace("_", " ").title()),
                msg.get("text", ""),
                recipient=msg.get("recipient"),
            )

        for text in result.get("planner_messages") or []:
            emitter.agent_message("planner", DISPLAY_NAMES["planner"], text, recipient="user")

        return result

    return wrapped


def _specialist_override(node_id: str, instrumented: Callable[[dict], Any], emitter: RunEmitter):
    agent = NODE_TO_AGENT[node_id]
    display = DISPLAY_NAMES.get(agent) or agent.replace("_", " ").title()

    async def wrapped(state: dict) -> dict:
        plan = dict(state.get("plan") or {})
        touched = _steps_for_agent(plan, node_id, ("pending", "approved", "failed"))
        for step in touched:
            step["status"] = "running"
            emitter.step_updated(step.get("id"), step.get("agent"), "running")

        effective = dict(state)
        if touched:
            effective["plan"] = plan

        try:
            returned = await instrumented(effective)
        except Exception:
            for step in touched:
                step["status"] = "failed"
                emitter.step_updated(step.get("id"), step.get("agent"), "failed")
            raise

        merged = dict(returned) if isinstance(returned, dict) else dict(effective)
        merged_plan = dict(merged.get("plan") or plan or {})
        for step in touched:
            step["status"] = "done"
            emitter.step_updated(step.get("id"), step.get("agent"), "done")
        if touched:
            merged["plan"] = merged_plan

        # Phase D: template floor first, then the live polish (llm.delta rides)
        current_emitter.set(emitter)
        try:
            reply = await asyncio.to_thread(compose_specialist_reply, agent, merged)
        finally:
            current_emitter.set(None)
        recipient = specialist_recipient(agent, merged)
        emitter.agent_message(agent, display, reply, recipient=recipient)
        merged["bot_reply"] = {"agent": agent, "text": reply, "recipient": recipient}
        return merged

    return wrapped



def chat_node_overrides(emitter: RunEmitter) -> dict[str, Callable[[dict], Any]]:
    """node_overrides map for build_chat_engine_graph (planner + 4 agents)."""
    base = instrumented_node_overrides(emitter)
    overrides = {PLANNER: make_planner_override(emitter)}
    for node_id in ("market_intel", "art_director", "canvas_builder", "compliance_critic"):
        overrides[node_id] = _specialist_override(node_id, base[node_id], emitter)
    return overrides
