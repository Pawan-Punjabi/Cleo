"""Shared plumbing for the ``app.agents.standalone`` self-contained agents.

The standalone agents are independent of the LangGraph pipeline: each module
in this package owns its metadata card (name / description / tools / model),
its own prompt construction and its own deterministic fallback, exactly like
the external "New agent" form cards — but wired in code.

Design constraints (docs/DESIGN-poster-templates-v1.md A-series spirit):
- ``app.llm.gemini`` stays the ONLY module that touches the Gemini SDK; these
  agents ride the same isolated client, retry chain and never raise a run.
- A Gemini failure here returns ``None`` from :func:`call_agent_llm` and the
  per-agent fallback dict is the guaranteed baseline (parity with the graph
  nodes — D-10: failures surface, never silently succeed).
- Default model ``gemini-3.5-flash-lite`` — the highest free-tier request-per-day
  allocation of the Flash-Lite family (500 RPD, ~25x the 20 RPD of the 3.5+
  Flash tiers as of October 2026). Limits are per project AND per model, so
  giving each agent its own model id via ``CLEO_AGENT_<KEY>_MODEL`` gives each
  one its own daily budget.

Threading note: a per-agent model override temporarily swaps the process-wide
``GEMINI_MODEL`` env while the call executes; a module lock serializes those
windows so concurrent FastAPI worker threads cannot interleave overrides.
"""

import logging
import os
import threading

logger = logging.getLogger(__name__)

# Highest generouse free-tier text model of the October 2026 lineup.
DEFAULT_AGENT_MODEL = "gemini-3.5-flash-lite"

_MODEL_LOCK = threading.Lock()


def get_agent_model(agent_key: str) -> str:
    """Per-agent model id: ``CLEO_AGENT_<KEY>_MODEL`` ...; else the shared default."""
    override = (os.getenv(f"CLEO_AGENT_{agent_key.upper()}_MODEL") or "").strip()
    return override or (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_AGENT_MODEL


def call_agent_llm(agent_key: str, prompt: str):
    """Run ``complete_json`` under this agent's model; ``None`` on any failure.

    The caller owns the deterministic fallback (same contract as the graph
    nodes: an LLM failure never fails the standalone agent run itself).
    """
    from app.llm.gemini import complete_json, is_live

    if not is_live():
        return None
    model_id = get_agent_model(agent_key)
    previous = os.environ.get("GEMINI_MODEL")
    with _MODEL_LOCK:
        try:
            if previous != model_id:
                os.environ["GEMINI_MODEL"] = model_id
            result = complete_json(f"standalone_{agent_key}", prompt)
        finally:
            if previous is None:
                os.environ.pop("GEMINI_MODEL", None)
            else:
                os.environ["GEMINI_MODEL"] = previous
    return result if isinstance(result, dict) else None
