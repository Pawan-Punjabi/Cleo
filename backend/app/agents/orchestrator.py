from langgraph.graph import StateGraph, END
from app.agents.planner import run_planner_node
from app.agents.state import AdEngineState
from app.agents.market_intelligence import run_market_intelligence_agent
from app.agents.art_director import run_art_director_agent
from app.agents.canvas_builder import run_canvas_builder_agent
from app.agents.compliance_critic import run_compliance_critic_agent

def should_continue_loop(state: AdEngineState) -> str:
    """Feedback Loop Router: Checks if critic approved draft or max iterations reached."""
    is_approved = state.get("is_approved", False)
    iter_cnt = state.get("iteration_count", 1)
    
    if is_approved or iter_cnt >= 3:
        return "end"
    return "rebuild"

def build_ad_engine_graph(node_overrides: dict | None = None):
    """Builds the 4-agent LangGraph workflow graph.

    EP-14: ``node_overrides`` optionally swaps one or more node callables
    (keyed by node id) for instrumented async wrappers in app/agent_runtime/
    nodes.py. With ``None`` — the default — behavior is byte-identical to
    the pre-EP-14 graph: edges, the conditional rebuild router and the node
    functions stay single-sourced here; there is no second graph definition.
    """
    workflow = StateGraph(AdEngineState)

    # Add Agent Nodes
    nodes = {
        "market_intel": run_market_intelligence_agent,
        "art_director": run_art_director_agent,
        "canvas_builder": run_canvas_builder_agent,
        "compliance_critic": run_compliance_critic_agent,
    }
    if node_overrides:
        nodes.update(node_overrides)
    for node_id, node_fn in nodes.items():
        workflow.add_node(node_id, node_fn)
    
    # Set Entry Point
    workflow.set_entry_point("market_intel")
    
    # Connect Sequential Edges
    workflow.add_edge("market_intel", "art_director")
    workflow.add_edge("art_director", "canvas_builder")
    workflow.add_edge("canvas_builder", "compliance_critic")
    
    # Conditional Self-Correction Feedback Loop
    workflow.add_conditional_edges(
        "compliance_critic",
        should_continue_loop,
        {
            "rebuild": "canvas_builder",
            "end": END
        }
    )
    
    return workflow.compile()


# --------------------------------------------------------------------------- #
# Plan-first chat graph (spec plan-first-chat-router §3, D-10 Amendment §11)
# --------------------------------------------------------------------------- #

PLANNER_NODE = "planner"

# Canonical execution order; the plan's steps map onto these agents and the
# skip-routers below walk this table, so "run only assigned agents" is a
# routing table in state — never a per-turn recompile (Approach 1).
CHAT_AGENT_ORDER = ("market_intel", "art_director", "canvas_builder", "compliance_critic")


def _effective_assignment(state: dict) -> tuple[str, ...]:
    """This turn's agents to run, in canonical order.

    Spec rule: the audit always follows a render executed this turn
    (canvas_builder assigned ⇒ compliance_critic runs), while a standalone
    audit turn runs the critic exactly once with no rebuild loop.
    """
    seen: list[str] = []
    for agent in state.get("assigned_agents") or []:
        if agent in CHAT_AGENT_ORDER and agent not in seen:
            seen.append(agent)
    if "canvas_builder" in seen and "compliance_critic" not in seen:
        seen.append("compliance_critic")
    return tuple(seen)


def _router_after(node_id: str):
    """Skip-router: from ``node_id`` walk the canonical order and route to the
    next ASSIGNED agent; END when the turn's assignment is exhausted."""

    def route(state: dict) -> str:
        # planner sits before index 0 — look at the whole table from the top
        start = 0 if node_id == PLANNER_NODE else CHAT_AGENT_ORDER.index(node_id) + 1
        assigned = _effective_assignment(state)
        for nxt in assigned:
            if CHAT_AGENT_ORDER.index(nxt) >= start:
                return nxt
        return END

    return route


def chat_loop_router(state: dict) -> str:
    """Rebuild loop only when canvas_builder executed this turn (spec §3)."""
    if "canvas_builder" in (state.get("assigned_agents") or []):
        return should_continue_loop(state)  # type: ignore[arg-type]
    return "end"


def build_chat_engine_graph(node_overrides: dict | None = None):
    """Builds the plan-first chat graph: planner node #0 + assigned agents.

    Shares exactly the same four agent callables and the same conditional
    rebuild router semantic as ``build_ad_engine_graph``; routing is the only
    difference: conditional edges after every node skip unassigned agents
    (``state["assigned_agents"]``). ``node_overrides`` swaps callables per node
    id exactly like the EP-14 sync graph (the streaming route passes
    instrumented wrappers from app/agent_runtime/chat_nodes.py, which also
    override the planner node).
    """
    workflow = StateGraph(AdEngineState)

    nodes = {
        PLANNER_NODE: run_planner_node,
        "market_intel": run_market_intelligence_agent,
        "art_director": run_art_director_agent,
        "canvas_builder": run_canvas_builder_agent,
        "compliance_critic": run_compliance_critic_agent,
    }
    if node_overrides:
        nodes.update(node_overrides)
    for node_id, node_fn in nodes.items():
        workflow.add_node(node_id, node_fn)

    workflow.set_entry_point(PLANNER_NODE)

    # planner → first assigned agent, else end (propose/amend/chit turns)
    workflow.add_conditional_edges(PLANNER_NODE, _router_after(PLANNER_NODE))
    # skip-routers between specialists; canvas always feeds the audit
    workflow.add_conditional_edges("market_intel", _router_after("market_intel"))
    workflow.add_conditional_edges("art_director", _router_after("art_director"))
    workflow.add_edge("canvas_builder", "compliance_critic")
    # rebuild loop conditional on canvas having run this turn
    workflow.add_conditional_edges(
        "compliance_critic",
        chat_loop_router,
        {"rebuild": "canvas_builder", "end": END},
    )

    return workflow.compile()
