"""Phase C/F: plan-first chat flow tests (spec plan-first-chat-router §3/§7/§10).

Offline (no GEMINI key under pytest → the deterministic router IS the
contract). Each test drives real POST /api/agent/chat turns over the shared
TestClient with unique session ids (sessions persist in the per-suite test DB).

Pinned here:
- a propose turn runs ZERO agents (suppression),
- amend/chit turns are planner-only and never touch agents,
- partial execution ("do step 3") runs only the assigned agents,
- a standalone audit turn runs the critic ONCE with no rebuild loop,
- execute with nothing pending degrades to a planner chit,
- the session store accumulates user + bot bubbles and the live plan.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.filterwarnings(
    "ignore::DeprecationWarning", "ignore::FutureWarning"
)

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}

CHAT_PAYLOAD_BASE = {
    "product_name": "Aurora Headphones",
    "offer_objective": "Launch week 25% off",
    "product_description": "Noise-cancelling over-ear headphones.",
    "palette_data": COMPLIANT_PALETTE,
    "product_bbox": {},
}

CANONICAL_AGENTS = ["market_intel", "art_director", "canvas_builder", "compliance_critic"]


# --- helpers -----------------------------------------------------------------


def _product(tmp_path):
    from PIL import Image

    path = tmp_path / "flow_product.png"
    if not path.exists():
        Image.new("RGB", (32, 32), (160, 40, 40)).save(path, format="PNG")
    return str(path)


def _payload(session_id: str, message: str, tmp_path, **extra) -> dict:
    return dict(
        CHAT_PAYLOAD_BASE,
        session_id=session_id,
        message=message,
        clean_image_paths=[_product(tmp_path)],
        ratios=["1:1"],  # keep every render cheap
        **extra,
    )


def _frames(client, payload) -> list[tuple[str, dict]]:
    frames = []
    with client.stream("POST", "/api/agent/chat", json=payload) as resp:
        assert resp.status_code == 200
        event = None
        for raw_line in resp.iter_lines():
            line = raw_line.strip()
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: ") and event is not None:
                frames.append((event, json.loads(line[len("data: "):])))
                event = None
    return frames


def _names(frames) -> list[str]:
    return [name for name, _ in frames]


def _propose(client, tmp_path, session_id: str) -> dict:
    """Turn 1: propose a plan and return it."""
    frames = _frames(client, _payload(session_id, "Launch the bundle hard", tmp_path))
    assert _names(frames)[1] == "plan.updated"
    return frames[1][1]["plan"]


# --- propose suppression + shapes --------------------------------------------


def test_propose_turn_runs_no_agents(client, tmp_path):
    plan = _propose(client, tmp_path, "chat_flow_a")
    assert [s["agent"] for s in plan["steps"]] == CANONICAL_AGENTS
    assert plan["awaits"] == "approval"


def test_amend_turn_is_planner_only(client, tmp_path):
    _propose(client, tmp_path, "chat_flow_b")
    frames = _frames(
        client, _payload("chat_flow_b", "change the headline to something warmer", tmp_path)
    )
    names = _names(frames)
    assert names == ["run.started", "plan.updated", "agent.message", "agent.message", "run.completed"]
    plan = frames[1][1]["plan"]
    assert plan["version"] == 2  # bumped by the amendment
    assert plan["notes"][-1] == "change the headline to something warmer"
    assert all(s["status"] == "pending" for s in plan["steps"])


def test_chit_turn_is_planner_only_and_keeps_plan(client, tmp_path):
    plan = _propose(client, tmp_path, "chat_flow_c")
    frames = _frames(
        client, _payload("chat_flow_c", "what did you do so far?", tmp_path)
    )
    names = _names(frames)
    assert names == ["run.started", "agent.message", "run.completed"]
    assert frames[-1][1]["final"]["plan"] == plan  # untouched


def test_execute_with_nothing_pending_is_a_planner_chit(client, tmp_path):
    _propose(client, tmp_path, "chat_flow_d")

    def _approve(sid="chat_flow_d"):
        return _frames(client, _payload(sid, "approved, go ahead", tmp_path))

    # NOTE: this session has only "1:1" — approve runs every step once.
    first = _approve()
    assert _names(first)[-1] == "run.completed"
    plan = first[-1][1]["final"]["plan"]
    assert {s["status"] for s in plan["steps"]} == {"done"}

    second = _approve()
    names = _names(second)
    assert names == ["run.started", "agent.message", "run.completed"]
    assert not any(n == "agent.started" for n in names)


# --- selective execution ------------------------------------------------------


def test_named_step_runs_its_agent_only(client, tmp_path):
    """'do step 3' → canvas_builder (then the automatic audit), nothing else."""
    _propose(client, tmp_path, "chat_flow_e")
    turn = _frames(client, _payload("chat_flow_e", "do step 3", tmp_path))

    started = [d["agent"] for n, d in turn if n == "agent.started"]
    assert started[0] == "canvas_builder"
    # the audit follows the render, and the rebuild loop is scoped to these two
    assert set(started) == {"canvas_builder", "compliance_critic"}

    speakers = [d["agent"] for n, d in turn if n == "agent.message"]
    assert "art_director" not in speakers and "market_intelligence" not in speakers

    done = [d["step_id"] for n, d in turn if n == "step.updated" and d["status"] == "done"]
    assert done == ["step-3", "step-4"]  # lifecycle fires once per step

    final_plan = turn[-1][1]["final"]["plan"]
    by_id = {s["id"]: s["status"] for s in final_plan["steps"]}
    assert by_id["step-1"] == "pending"  # untouched
    assert by_id["step-2"] == "pending"
    assert by_id["step-3"] == "done"
    assert by_id["step-4"] == "done"  # audit folded with the render step


def test_standalone_audit_no_rebuild_loop(client, tmp_path):
    """Critic-only assignment: exactly one critic pass, even if rejected."""
    _propose(client, tmp_path, "chat_flow_f")
    turn = _frames(client, _payload("chat_flow_f", "do step 3", tmp_path))
    assert _names(turn)[-1] == "run.completed"

    # re-approve the audit step alone: no canvas this turn → no rebuild loop
    audit = _frames(client, _payload("chat_flow_f", "do step 4", tmp_path))
    critic_starts = [
        d for n, d in audit if n == "agent.started" and d["agent"] == "compliance_critic"
    ]
    assert len(critic_starts) == 1  # canvas not assigned → no rebuild loop
    done = [d["step_id"] for n, d in audit if n == "step.updated" and d["status"] == "done"]
    assert done == ["step-4"]


# --- fresh-prompt per turn (user decision 2026-10-27) -------------------------


def test_reference_note_stripped_from_brief_fields():
    """The EP-18 [Reference: ...] UI note is planner metadata, not prompt
    material: offer/description folds must drop it while the planner keeps
    the full message."""
    from app.api.routes_agent import AgentChatRequest, _fold_brief

    req = AgentChatRequest(
        session_id="s",
        message=(
            'make it warmer\n\n[Reference: re-rendering poster "Square Poster 1:1" '
            "(ratio 9:16). Write a brand-new poster prompt from the request above.]"
        ),
        product_name="p",
        palette_data={},
        product_bbox={},
    )
    offer, desc = _fold_brief(req)
    assert "warmer" in offer
    assert "[Reference:" not in offer and "[Reference:" not in desc
    assert "re-rendering" not in offer and "re-rendering" not in desc


def test_chat_turn_never_reuses_a_seeded_first_iteration_prompt(client, renders_dir, tmp_path):
    """A stale assembled master prompt sent in the request is IGNORED: the
    turn's prompt is synthesized fresh from the brief + the user's ask."""
    plan = _propose(client, tmp_path, "chat_flow_prompt")
    assert plan["awaits"] == "approval"

    stale = (
        "PREVIOUS_ITERATION_MARKER unique-teapot • Primary Subject & Composition: "
        "stale inherited prompt from iteration 1"
    )
    turn = _frames(
        client,
        _payload(
            "chat_flow_prompt",
            "approved, go ahead",
            tmp_path,
            image_prompt=stale,
        ),
    )
    assert _names(turn)[-1] == "run.completed"

    final = turn[-1][1]["final"]
    fresh = str((final.get("variant_a_spec") or {}).get("image_prompt") or "")
    assert fresh, "the run must synthesize a prompt"
    # the seed never short-circuits the synthesis
    assert "PREVIOUS_ITERATION_MARKER" not in fresh
    assert "stale inherited prompt" not in fresh
    # Phase B (design-reasoning loop): the banned filler ("ultra-high
    # resolution") is stripped by the Prompt Linter; the complete prompt is
    # instead identified by its single-author typography block.
    assert "integrated poster typography" in fresh
    # the chat ask is the refinement input: the message reaches the new prompt
    assert "go ahead" in fresh.lower()


# --- memory -------------------------------------------------------------------


def test_session_accumulates_messages_and_plan(client, tmp_path):
    from app.db import chat_store

    _propose(client, tmp_path, "chat_flow_g")
    _frames(client, _payload("chat_flow_g", "what did you do so far?", tmp_path))

    stored = chat_store.load_session("chat_flow_g")
    assert stored is not None
    assert stored["plan"] is not None  # the proposed plan persisted

    msgs = chat_store.list_messages("chat_flow_g")
    roles = [m["role"] for m in msgs]
    planner_rows = [m for m in msgs if m["agent_key"] == "planner"]
    assert roles.count("user") == 2
    assert len(planner_rows) >= 2  # propose reply (+choice) + chit answer
