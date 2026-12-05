from langgraph.graph import StateGraph, END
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

    ``node_overrides`` optionally swaps one or more node callables (keyed by
    node id) for test doubles. With ``None`` — the default — edges, the
    conditional rebuild router and the node functions stay single-sourced
    here; there is no second graph definition.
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


# The chat pipeline is no longer a LangGraph graph. POST /api/agent/chat runs
# the tool-calling agent in app/agent/ (loop + tools + deterministic policy);
# the sync graph above remains the only LangGraph topology.
