"""Tool registry, deterministic policy and ReAct-loop tests (offline)."""

from __future__ import annotations

import asyncio
import threading

import pytest

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}


@pytest.fixture
def renders(tmp_path, monkeypatch):
    """Point renders and checkpoint rehydration at the same temp tree."""
    import app.agents.canvas_builder as canvas_builder
    import app.agent.checkpoint as checkpoint

    static_root = tmp_path / "static"
    render_root = static_root / "renders"
    render_root.mkdir(parents=True)
    monkeypatch.setattr(canvas_builder, "RENDER_DIR", str(render_root))
    monkeypatch.setattr(checkpoint, "STATIC_DIR", str(static_root))
    return static_root


def _state() -> dict:
    return {
        "run_id": "run_tools01",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch week",
        "ratios": ["1:1"],
        "market_intelligence": {},
        "variant_a_spec": {},
        "variant_b_spec": {},
        "active_variant": "A",
        "rendered_images": {},
        "rendered_image_urls": {},
        "canvas_layouts": {},
        "agent_plan": None,
        "agent_artifacts": [],
        "compliance_report": {},
        "iteration_count": 1,
        "self_correction_applied": [],
    }


def _ctx(ratios=("1:1",), turn_id="turn_tools"):
    from app.agent.tools import AgentContext

    return AgentContext(
        session_id="sess_tools", run_id="run_tools01", turn_id=turn_id, ratios=list(ratios)
    )


def _seed_state(tmp_path, ratios=("1:1",)):
    from PIL import Image

    from app.agent.request import AgentChatRequest, build_initial_state

    image = tmp_path / "product.png"
    Image.new("RGB", (64, 64), (180, 40, 40)).save(image)
    req = AgentChatRequest(
        session_id="sess_loop",
        message="Bold launch push 25% off",
        product_name="Aurora Headphones",
        palette_data=COMPLIANT_PALETTE,
        clean_image_paths=[str(image)],
        ratios=list(ratios),
    )
    return build_initial_state(
        req,
        session_state=None,
        brand_kit=None,
        run_id="run_loop0001",
        turn_id="turn_loop0001",
        llm_mode="fallback",
    )


def _run_turn(state, ctx, *, calls=None, stop_event=None, llm_mode="fallback", message=""):
    from app.agent.events import AgentEmitter
    from app.agent.loop import run_agent_turn

    async def go():
        emitter = AgentEmitter(state["run_id"], ctx.session_id)
        stop = stop_event or threading.Event()
        task = asyncio.ensure_future(
            asyncio.to_thread(
                run_agent_turn,
                state=state,
                ctx=ctx,
                emitter=emitter,
                stop_event=stop,
                message=message or state.get("user_message") or "",
                history=[],
                llm_mode=llm_mode,
                resumed=bool(calls),
                calls=list(calls or []),
            )
        )
        events = []
        while True:
            try:
                item = await emitter.next_event(timeout=0.2)
            except asyncio.TimeoutError:
                if task.done():
                    break
                continue
            if item is None:
                break
            events.append(item)
        return await task, events

    return asyncio.run(go())


# --------------------------------------------------------------------------- #
# action protocol + prerequisites
# --------------------------------------------------------------------------- #

def test_validate_action_accepts_tool_and_final():
    from app.agent.tools import validate_action

    action, error = validate_action(
        {"thought": "plan", "tool": "plan_campaign", "args": {"goal": "launch"}}
    )
    assert error == "" and action["tool"] == "plan_campaign"

    action, error = validate_action({"thought": "done", "final": "All set."})
    assert error == "" and action["final"] == "All set."


@pytest.mark.parametrize(
    "raw",
    [
        {"tool": "delete_everything"},
        {"tool": "run_art_director", "args": "not-an-object"},
        "not-an-object",
    ],
)
def test_validate_action_rejects_bad_decisions(raw):
    from app.agent.tools import validate_action

    action, error = validate_action(raw)
    assert action is None and error


def test_turn_stop_observes_event_and_cancel_registry():
    from app.agent import cancellation
    from app.api.routes_agent import _TurnStop

    event = threading.Event()
    stop = _TurnStop(event, "turn_stop_probe")
    assert not stop.is_set()

    try:
        cancellation.request_cancel("turn_stop_probe")
        assert stop.is_set()
    finally:
        cancellation.clear("turn_stop_probe")
    assert not stop.is_set()

    event.set()
    assert stop.is_set()


def test_tool_prerequisites_fail_fast():
    from app.agent.tools import execute_tool

    ctx = _ctx()
    art = execute_tool("run_art_director", {}, _state(), ctx)
    audit = execute_tool("audit_posters", {}, _state(), ctx)
    edit = execute_tool(
        "edit_artifact", {"ratio": "1:1", "instruction": "bigger headline"}, _state(), ctx
    )
    unknown = execute_tool("nope", {}, _state(), ctx)

    assert not art.ok and "market intelligence" in art.error.lower()
    assert not audit.ok and "render" in audit.error.lower()
    assert not edit.ok and "no 1:1 poster" in edit.error.lower()
    assert not unknown.ok and unknown.retryable is False


def test_plan_campaign_records_four_steps():
    from app.agent.tools import execute_tool

    state = _state()
    result = execute_tool("plan_campaign", {"goal": "launch"}, state, _ctx())

    assert result.ok
    steps = state["agent_plan"]["steps"]
    assert [step["tool"] for step in steps] == [
        "run_market_intelligence",
        "run_art_director",
        "render_posters",
        "audit_posters",
    ]


# --------------------------------------------------------------------------- #
# deterministic policy
# --------------------------------------------------------------------------- #

def test_classify_intents():
    from app.agent.policy import classify

    assert classify("Bold launch push 25% off") == "render"
    assert classify("make this brighter") == "edit"
    assert classify("audit the posters") == "audit"
    assert classify("what's the plan?") == "plan"
    assert classify("Which ratio should I use?") == "question"
    assert classify("thanks!") == "chit"


def test_fallback_follows_pipeline_order():
    from app.agent.policy import fallback_action

    state = _state()
    ctx = _ctx()
    message = "Bold launch push"

    first = fallback_action(state, ctx, [], message)
    assert first["tool"] == "plan_campaign"

    state["agent_plan"] = {"steps": []}
    calls = [{"name": "plan_campaign", "status": "ok"}]
    assert fallback_action(state, ctx, calls, message)["tool"] == "run_market_intelligence"

    state["market_intelligence"] = {"target_audience": "commuters"}
    calls.append({"name": "run_market_intelligence", "status": "ok"})
    assert fallback_action(state, ctx, calls, message)["tool"] == "run_art_director"

    state["variant_a_spec"] = {"headline": "H"}
    calls.append({"name": "run_art_director", "status": "ok"})
    assert fallback_action(state, ctx, calls, message)["tool"] == "render_posters"


def test_fallback_reports_a_failed_step_instead_of_looping():
    from app.agent.policy import fallback_action

    calls = [
        {"name": "plan_campaign", "status": "ok"},
        {"name": "run_market_intelligence", "status": "failed", "error": "boom"},
    ]
    action = fallback_action(_state(), _ctx(), calls, "Bold launch push")
    assert "boom" in action["final"]


# --------------------------------------------------------------------------- #
# loop
# --------------------------------------------------------------------------- #

def test_offline_turn_runs_the_whole_pipeline(renders, tmp_path, monkeypatch):
    from app.agent.checkpoint import create_turn

    state = _seed_state(tmp_path, ratios=("1:1", "16:9"))
    ctx = _ctx(ratios=("1:1", "16:9"), turn_id=state["turn_id"])
    create_turn(state["turn_id"], ctx.session_id, state["user_message"], state)

    outcome, events = _run_turn(state, ctx)

    names = [call["name"] for call in outcome.calls]
    assert names[:5] == [
        "plan_campaign",
        "run_market_intelligence",
        "run_art_director",
        "render_posters",
        "audit_posters",
    ]
    assert outcome.status == "completed"
    assert {artifact["ratio"] for artifact in outcome.artifacts} == {"1:1", "16:9"}
    assert "poster(s)" in outcome.message

    event_names = [name for name, _ in events]
    assert event_names.count("tool.started") == len(outcome.calls)
    assert "artifact" in event_names
    assert event_names[-1] == "assistant.message"


def test_live_decisions_drive_the_loop(monkeypatch):
    import app.agent.loop as loop

    script = [
        {"thought": "Lay out the steps.", "tool": "plan_campaign", "args": {}},
        {"thought": "No work needed yet.", "final": "Everything is set."},
    ]

    monkeypatch.setattr(loop, "is_live", lambda: True)
    monkeypatch.setattr(loop, "complete_json", lambda agent, prompt: script.pop(0))

    state = _state()
    outcome, events = _run_turn(state, _ctx(), llm_mode="live")

    assert outcome.message == "Everything is set."
    assert [call["name"] for call in outcome.calls] == ["plan_campaign"]
    thoughts = [data["text"] for name, data in events if name == "thought"]
    assert thoughts == ["Lay out the steps.", "No work needed yet."]


def test_malformed_live_decision_falls_back(monkeypatch):
    import app.agent.loop as loop

    responses = [
        {"tool": "wipe_the_database"},
        {"thought": "Recovered.", "final": "Back on track."},
    ]
    monkeypatch.setattr(loop, "is_live", lambda: True)
    monkeypatch.setattr(loop, "complete_json", lambda agent, prompt: responses.pop(0))

    state = _state()
    outcome, events = _run_turn(state, _ctx(), llm_mode="live")

    assert outcome.message == "Back on track."
    assert [call["name"] for call in outcome.calls] == ["plan_campaign"]
    warnings = [data["message"] for name, data in events if name == "log.line"]
    assert any("rejected" in message for message in warnings)


def test_cancel_pauses_and_resume_does_not_rerun_tools(renders, tmp_path, monkeypatch):
    import app.agent.loop as loop
    from app.agent.checkpoint import create_turn, load_turn, rehydrate
    from app.agent.tools import execute_tool as real_execute

    state = _seed_state(tmp_path, ratios=("1:1",))
    ctx = _ctx(ratios=("1:1",), turn_id=state["turn_id"])
    create_turn(state["turn_id"], ctx.session_id, state["user_message"], state)

    stop = threading.Event()

    def _execute(name, args, shared_state, tool_ctx):
        result = real_execute(name, args, shared_state, tool_ctx)
        if name == "render_posters":
            stop.set()  # simulate the client disconnecting mid-turn
        return result

    monkeypatch.setattr(loop, "execute_tool", _execute)

    paused, _ = _run_turn(state, ctx, stop_event=stop)
    assert paused.status == "paused"
    assert [call["name"] for call in paused.calls][-1] == "render_posters"

    turn = rehydrate(load_turn(state["turn_id"]))
    assert turn["status"] == "paused"
    resumed_calls = list(turn["calls"])

    resumed, events = _run_turn(
        turn["state"], ctx, calls=resumed_calls, message=turn["message"]
    )

    names = [call["name"] for call in resumed.calls]
    assert names.count("run_market_intelligence") == 1
    assert names.count("run_art_director") == 1
    assert names.count("render_posters") == 1
    assert names[-1] == "audit_posters"
    assert resumed.status == "completed"
    assert resumed.artifacts


def test_step_budget_stops_a_turn():
    state = _state()
    calls = [{"call_id": f"c{i}", "step": i, "name": "list_artifacts", "status": "ok"} for i in range(14)]

    outcome, _ = _run_turn(state, _ctx(), calls=calls)

    assert outcome.status == "completed"
    assert "step budget" in outcome.message
    assert outcome.reason == "budget"
