"""EP-14 / §6.2: async node instrumentation for the streaming chat route.

The four graph node ids are instrumented WITHOUT touching topology: the
LangGraph edges and the conditional rebuild router stay single-sourced in
``orchestrator.py``; this module only wraps the original sync node callables
per node id and emits the locked §5.3 vocabulary along the way.

Wrapper contract (spec-chat-pipeline-v1.md §6.2):
- ``agent`` resolved via the constant ``NODE_TO_AGENT`` (full agent name in
  events, never the graph node id); ``agent_label`` per §5.4;
- ``iteration``: MI/AD always 1; canvas_builder / compliance_critic read
  ``state["iteration_count"]`` at node entry (1..3);
- ``agent.started`` on entry;
- the existing sync node executed via ``asyncio.to_thread`` (D-3: sync nodes
  no longer block the event loop — Gemini calls and Pillow rendering for 4
  ratios run in a worker thread while the SSE keepalive stays alive);
- ``llm.delta`` during the call comes from the Gemini helper through
  ``current_emitter`` (live mode only; fallback emits none);
- ``agent.completed`` with the per-agent §5.4 ``summary`` and the mandatory
  A5 ``message`` computed from the RETURNED state;
- the critic wrapper additionally emits ``self.correction`` from the returned
  state (D-6: overrides/applied are read off the returned state, never from
  side effects) with ``will_rebuild: true`` (A6).

``build_ad_engine_graph`` called with ``instrumented_node_overrides()`` must
still be byte-equivalent in STATE OUTCOME to the uninstrumented graph: the
wrapped callables delegate to the same sync functions with the same state.
"""

import asyncio
import logging

from typing import Any, Callable

from app.agents.compliance_critic import run_compliance_critic_agent
from app.agents.art_director import run_art_director_agent
from app.agents.canvas_builder import run_canvas_builder_agent
from app.agents.market_intelligence import run_market_intelligence_agent
from app.agents.state import AdEngineState
from app.agent_runtime.emitter import RunEmitter, current_emitter

logger = logging.getLogger(__name__)

# §5.4: graph node id -> full agent name used in every event payload.
NODE_TO_AGENT: dict[str, str] = {
    "market_intel": "market_intelligence",
    "art_director": "art_director",
    "canvas_builder": "canvas_builder",
    "compliance_critic": "compliance_critic",
}

AGENT_LABELS: dict[str, str] = {
    "market_intelligence": "Market Intelligence",
    "art_director": "Art Direction",
    "canvas_builder": "Layout Synthesis",
    "compliance_critic": "Quality Critic",
}

LLM_AGENTS = frozenset({"market_intelligence", "art_director"})

_MBL_AGENT_KEYS = "market_intelligence", "art_director"


def _iteration_for(agent: str, state: dict[str, Any]) -> int:
    if agent in _MBL_AGENT_KEYS:
        return 1
    try:
        return max(1, int(state.get("iteration_count", 1) or 1))
    except (TypeError, ValueError):
        return 1


# --------------------------------------------------------------------------- #
# per-agent §5.4 summary + A5 message builders (exact keys)
# --------------------------------------------------------------------------- #

def _summary_market_intelligence(state: dict[str, Any]) -> tuple[dict[str, Any], str]:
    intel = state.get("market_intelligence") or {}
    summary = {
        key: intel.get(key)
        for key in (
            "target_audience",
            "core_usp",
            "tone_of_voice",
            "moodboard_keywords",
            "key_value_props",
            "brand_palette",
        )
    }
    return summary, "Audience & USP locked from the product brief."


def _summary_art_director(state: dict[str, Any]) -> tuple[dict[str, Any], str]:
    variants = state.get("variants") or {}
    variant_ids = {
        angle: adapter.get("variant_id") if isinstance(adapter, dict) else adapter
        for angle, adapter in variants.items()
        if isinstance(angle, str)
    }
    summary = {
        "variant_ids": variant_ids,
        "active_variant": state.get("active_variant", "A"),
    }
    return summary, f"{len(variant_ids)} campaign angles written."


def _summary_canvas_builder(state: dict[str, Any]) -> tuple[dict[str, Any], str]:
    urls = state.get("rendered_image_urls") or {}
    summary = {"rendered_image_urls": dict(urls)}
    return summary, f"Rendered {len(urls)} ratios."


def _summary_compliance_critic(state: dict[str, Any]) -> tuple[dict[str, Any], str]:
    report = state.get("compliance_report") or {}
    wcag = report.get("wcag_21_audit") or {}
    density = report.get("text_density_audit") or {}
    safe_zones = report.get("safe_zone_audit") or {}
    saliency = report.get("saliency_eye_tracking") or {}
    approved = bool(report.get("is_approved"))
    score = report.get("overall_score", 0.0)
    summary = {
        "overall_score": score,
        "is_approved": approved,
        "wcag_pass": bool(wcag.get("passes_wcag_aa")),
        "density_pass": bool(density.get("passes_20pct_rule")),
        "safe_zone_pass": bool(safe_zones.get("passes_safe_zones")),
        "saliency_score": saliency.get("saliency_score"),
    }
    message = (
        f"Approved at {score}." if approved else f"Rejected at {score}."
    )
    return summary, message


_SUMMARY_BUILDERS: dict[str, Callable[[dict[str, Any]], tuple[dict[str, Any], str]]] = {
    "market_intelligence": _summary_market_intelligence,
    "art_director": _summary_art_director,
    "canvas_builder": _summary_canvas_builder,
    "compliance_critic": _summary_compliance_critic,
}


def instrumented_node_overrides(emitter: RunEmitter) -> dict[str, Callable[[dict[str, Any]], Any]]:
    """Build the ``node_overrides`` map for ``build_ad_engine_graph``.

    Keys are graph node ids; values are the async wrappers. ``None``
    ``node_overrides`` keeps the graph byte-identical to today.
    """
    return {
        node_id: wrap_node(node_id, inner, emitter)
        for node_id, inner in _ORIGINAL_NODES.items()
    }


_ORIGINAL_NODES: dict[str, Callable[[dict[str, Any]], Any]] = {
    "market_intel": run_market_intelligence_agent,
    "art_director": run_art_director_agent,
    "canvas_builder": run_canvas_builder_agent,
    "compliance_critic": run_compliance_critic_agent,
}


def wrap_node(
    node_id: str, inner: Callable[[dict[str, Any]], Any], emitter: RunEmitter
) -> Callable[[dict[str, Any]], Any]:
    agent = NODE_TO_AGENT[node_id]
    label = AGENT_LABELS[agent]
    summary_builder = _SUMMARY_BUILDERS[agent]

    async def wrapped(state: AdEngineState) -> AdEngineState:
        iteration = _iteration_for(agent, state)
        emitter.agent_started(agent, iteration, label)

        current_emitter.set(emitter)
        try:
            result = await asyncio.to_thread(inner, state)
        finally:
            current_emitter.set(None)

        returned = result if isinstance(result, dict) and result else dict(state)

        summary, message = summary_builder(returned)
        emitter.agent_completed(agent, iteration, summary, message)

        if agent == "compliance_critic":
            _emit_correction_from_returned_state(emitter, returned, iteration)

        return returned if isinstance(result, dict) else result

    return wrapped


def _emit_correction_from_returned_state(
    emitter: RunEmitter, returned: dict[str, Any], iteration: int
) -> None:
    """A6 / §6.2.3: self.correction, read from the RETURNED state only.

    Fires exactly when the critic rejected and the loop budget still allows a
    rebuild (``current_iter < 3`` at critic entry): the router is about to
    route ``rebuild``. ``applied`` / ``layout_overrides`` now exist in state
    (D-6), so the event never depends on shared references or side effects.
    """
    if iteration >= 3:
        return
    approved = bool(returned.get("is_approved"))
    if approved:
        return

    report = returned.get("compliance_report") or {}
    applied = returned.get("self_correction_applied") or []
    overrides = report.get("layout_overrides_applied") or {}

    emitter.self_correction(
        iteration=iteration,
        score=float(report.get("overall_score", 0.0)),
        applied=list(applied),
        layout_overrides=overrides,
        will_rebuild=True,
    )

    logs = returned.get("self_correction_logs") or []
    if logs:
        emitter.log_line("info", str(logs[-1]))
