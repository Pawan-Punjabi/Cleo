"""EP-14 backend tests: emitter contract, wrapper byte-parity, chat route.

Covers spec-chat-pipeline-v1.md §8's suggested BackNode set:
- emitter: seq strictly increasing from 1, thread-safe concurrent emits,
  terminal exactly once, zero llm.delta in fallback mode;
- graph parity: node_overrides=None vs instrumented wrappers produce the
  same final state for the same initial state (golden behavior test);
- critic: iteration-3 exhaustion appends a log (D-5) and the returned state
  carries the mutated spec (D-6 shape);
- route: pre-stream 422/404/400 frames and a happy-path SSE stream parsed in
  order ending on run.completed (fallback mode — the suite runs keyless).
"""

from __future__ import annotations

import asyncio
import copy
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


# --------------------------------------------------------------------------- #
# emitter
# --------------------------------------------------------------------------- #

def _collect_events() -> tuple[list[tuple[str, dict]], bool]:
    results = {}

    async def main():
        from app.agent_runtime.emitter import RunEmitter

        emitter = RunEmitter("run_deadbeef")
        emitter.run_started(
            llm_mode="fallback", model=None, active_variant="A",
            product_name="X", brand_id="", ratios=["1:1"], session_id="chat_1",
        )
        # emitters also get called from asyncio.to_thread worker threads
        await asyncio.gather(
            *[asyncio.to_thread(emitter.log_line, "info", f"line-{i}") for i in range(20)]
        )
        emitter.run_completed(is_approved=True, overall_score=0.9, iteration_count=1, final={})
        emitter.finish()

        collected = []
        while True:
            item = await asyncio.wait_for(emitter.next_event(timeout=2), timeout=5)
            if item is None:
                break
            collected.append(item)
        results["events"] = collected

        import app.llm.gemini as gemini

        results["fallback"] = await asyncio.to_thread(
            gemini.stream_completion, "market_intelligence", "p"
        )

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(main())
        return results["events"], results["fallback"]
    finally:
        loop.close()


def test_emitter_seq_increasing_and_zero_fallback_deltas():
    events, fallback = _collect_events()
    assert fallback is None  # no delta stream without a configured live run

    seqs = [data["seq"] for _, data in events]
    assert seqs == list(range(1, len(seqs) + 1))  # 1-based, no gaps
    assert events[0][0] == "run.started"
    assert events[-1][0] == "run.completed"
    assert not any(name == "llm.delta" for name, _ in events)


# --------------------------------------------------------------------------- #
# graph parity + critic fixes
# --------------------------------------------------------------------------- #

_INITIAL = {
    "run_id": "run_aaaa1111",
    "product_name": "Aurora Headphones",
    "offer_objective": "Launch week",
    "product_description": "",
    "raw_image_path": None,
    "clean_image_path": None,
    "raw_image_paths": [],
    "clean_image_paths": [],
    "palette_data": COMPLIANT_PALETTE,
    "product_bbox": {},
    "market_intelligence": {},
    "variant_a_spec": {},
    "variant_b_spec": {},
    "variants": {},
    "active_variant": "A",
    "canvas_layouts": {},
    "rendered_images": {},
    "rendered_image_urls": {},
    "compliance_report": {},
    "overall_quality_score": 0.0,
    "iteration_count": 1,
    "is_approved": False,
    "self_correction_logs": [],
    "brand_kit": None,
}


async def _parity_states():
    from app.agents.orchestrator import build_ad_engine_graph
    from app.agent_runtime.emitter import RunEmitter
    from app.agent_runtime.nodes import instrumented_node_overrides

    initial = copy.deepcopy(_INITIAL)
    plain = build_ad_engine_graph().invoke(copy.deepcopy(initial))

    emitter = RunEmitter("run_bbbb2222")
    wrapped = build_ad_engine_graph(node_overrides=instrumented_node_overrides(emitter))
    start = copy.deepcopy(initial)
    final = dict(start)
    async for update in wrapped.astream(start, stream_mode=["updates"]):
        chunk = update[1] if isinstance(update, tuple) else update
        if isinstance(chunk, dict):
            for node_delta in chunk.values():
                if isinstance(node_delta, dict):
                    final.update(node_delta)
    return plain, final, emitter


def test_graph_parity_wrapped_vs_plain(renders_dir):
    """node_overrides=None and instrumented wrappers share the final state."""

    plain, final, emitter = asyncio.new_event_loop().run_until_complete(_parity_states())

    core_keys = (
        "market_intelligence", "variant_a_spec", "variant_b_spec", "variants",
        "active_variant", "canvas_layouts", "rendered_image_urls",
        "compliance_report", "overall_quality_score", "iteration_count",
        "is_approved", "self_correction_logs",
    )
    for key in core_keys:
        assert plain[key] == final[key], key

    # wrapper emitted the locked §5.3 vocabulary, paired per (agent, iter)
    started = [e for n, e in emitter.events if n == "agent.started"]
    completed = [e for n, e in emitter.events if n == "agent.completed"]
    assert [s["agent"] for s in started] == [
        "market_intelligence", "art_director", "canvas_builder", "compliance_critic",
    ]
    assert len(started) == len(completed)
    for started_ev, completed_ev in zip(started, completed):
        assert started_ev["agent"] == completed_ev["agent"]
        assert started_ev["iteration"] == completed_ev["iteration"]
    assert all(c["message"] for c in completed)
    assert not any(n == "llm.delta" for n, _ in emitter.events)  # keyless run
    assert not any(n == "run.completed" for n, _ in emitter.events)  # route owns it


def test_critic_exhaustion_logs_and_returns_state():
    """D-5: terminal failure appends a log line."""
    from app.agents.compliance_critic import run_compliance_critic_agent

    # A genuinely failing audit: dark headline text on the dark gradient
    # drops the weighted score below the 0.85 approval gate.
    failing_palette = {
        "background_gradient": ["#0f172a", "#1e293b"],
        "recommended_text_color": "#0f172a",
        "accent_hex": "#38bdf8",
    }
    headline = {
        "id": "h1", "type": "headline", "text": "hi",
        "x": 40, "y": 40, "w": 400, "h": 60, "color": "#0f172a", "font_size": 24,
    }
    state = {
        "product_name": "X",
        "palette_data": failing_palette,
        "product_bbox": {},
        "active_variant": "A",
        "variant_a_spec": {
            "variant_id": "V", "headline": "h", "subtext": "s",
            "bg_gradient": ["#0f172a", "#1e293b"], "text_color": "#0f172a",
            "visual_hierarchy": "", "layout_overrides": {},
        },
        "variant_b_spec": {"layout_overrides": {}},
        "canvas_layouts": {
            "1:1": {"width": 1080, "height": 1080, "elements": [headline]},
            "9:16": {"width": 1080, "height": 1920, "elements": [headline]},
        },
        "iteration_count": 3,
        "is_approved": False,
        "self_correction_logs": [],
        "self_correction_applied": [],
    }
    result = run_compliance_critic_agent(state)
    assert any("not approved" in log.lower() for log in result["self_correction_logs"])
    assert result["self_correction_applied"] == []
    assert result["compliance_report"]["is_approved"] is False


# --------------------------------------------------------------------------- #
# chat route
# --------------------------------------------------------------------------- #

def test_chat_unknown_brand_is_404_pre_stream(client, tmp_path):
    product = tmp_path / "clean.png"
    product.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    from PIL import Image

    Image.new("RGB", (16, 16), (10, 20, 30)).save(product, format="PNG")

    body = dict(
        CHAT_PAYLOAD_BASE,
        session_id="chat_1a2b3c4d",
        message="hi",
        clean_image_paths=[str(product)],
        brand_id="brand_000000000000",
    )
    resp = client.post("/api/agent/chat", json=body)
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "brand_not_found"


def test_chat_blank_message_is_422_pre_stream(client, tmp_path):
    product = tmp_path / "clean.png"
    product.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    body = dict(
        CHAT_PAYLOAD_BASE,
        session_id="chat_1a2b3c4d",
        message="   ",
        clean_image_paths=[str(product)],
    )
    resp = client.post("/api/agent/chat", json=body)
    assert resp.status_code == 422


def test_chat_without_product_is_400_product_required(client):
    body = dict(CHAT_PAYLOAD_BASE, session_id="chat_1a2b3c4d", message="hi here")
    resp = client.post("/api/agent/chat", json=body)
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "product_required"


def test_chat_stream_order_and_terminal(client, renders_dir, tmp_path):
    """Happy path (fallback mode): frames in order, one terminal run.completed."""
    product = tmp_path / "clean.png"
    from PIL import Image

    Image.new("RGB", (32, 32), (160, 40, 40)).save(product, format="PNG")

    payload = dict(
        CHAT_PAYLOAD_BASE,
        session_id="chat_1a2b3c4d",
        message="Bold launch push for the launch week bundle",
        clean_image_paths=[str(product)],
    )
    frames = []

    with client.stream("POST", "/api/agent/chat", json=payload) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        event = None
        for raw_line in resp.iter_lines():
            line = raw_line.strip()
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: ") and event is not None:
                frames.append((event, json.loads(line[len("data: "):])))
                event = None
            elif line.startswith(":"):
                continue  # ping comment line, never parsed as an event

    names = [name for name, _ in frames]
    assert names[0] == "run.started"
    assert names[-1] == "run.completed"
    assert names.count("run.error") == 0
    assert names.count("run.completed") == 1
    assert not any(n.startswith("run.") and n not in ("run.started", "run.completed") for n in names)

    seqs = [d["seq"] for _, d in frames]
    assert seqs == list(range(1, len(seqs) + 1))

    started = [d for n, d in frames if n == "agent.started"]
    completed = [d for n, d in frames if n == "agent.completed"]
    assert [s["agent"] for s in started] == [
        "market_intelligence", "art_director", "canvas_builder", "compliance_critic",
    ]
    assert len(started) == len(completed)
    assert all(d["message"] for d in completed)

    # base64 policy: no rendered_images anywhere on the wire
    assert '"rendered_images"' not in json.dumps(frames)

    # run.started carries every A1-A3 field; fallback declared up front
    assert frames[0][1]["llm_mode"] == "fallback"
    assert frames[0][1]["session_id"] == "chat_1a2b3c4d"
    assert frames[0][1]["ratios"] == ["1:1", "9:16", "16:9", "A4"]
    assert frames[0][1]["brand_id"] == ""
    assert frames[0][1]["active_variant"] == "A"

    rc = frames[-1][1]
    assert isinstance(rc["final"], dict)
    assert "rendered_images" not in rc["final"]
    assert set(rc["final"]["rendered_image_urls"]) == {"1:1", "9:16", "16:9", "A4"}
    assert rc["is_approved"] is rc["final"]["is_approved"]


def _stream_frames(client, payload):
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


def test_chat_honors_requested_ratios(client, renders_dir, tmp_path):
    """Input spec #20: a narrowed ratio selection must reach the renderer."""
    from PIL import Image

    product = tmp_path / "clean.png"
    Image.new("RGB", (32, 32), (160, 40, 40)).save(product, format="PNG")

    payload = dict(
        CHAT_PAYLOAD_BASE,
        session_id="chat_ratio1",
        message="Bold launch push for the launch week bundle",
        clean_image_paths=[str(product)],
        ratios=["1:1", "9:16"],
    )
    frames = _stream_frames(client, payload)

    assert frames[0][1]["ratios"] == ["1:1", "9:16"]
    assert set(frames[-1][1]["final"]["rendered_image_urls"]) == {"1:1", "9:16"}


def test_chat_accepts_optional_scene_without_failing(client, renders_dir, tmp_path):
    """EP-17 AC1/AC5: the scene factor is additive and never fails the run."""
    from PIL import Image

    product = tmp_path / "clean.png"
    Image.new("RGB", (32, 32), (160, 40, 40)).save(product, format="PNG")

    payload = dict(
        CHAT_PAYLOAD_BASE,
        session_id="chat_scene1",
        message="Bold launch push for the launch week bundle",
        clean_image_paths=[str(product)],
        scene={"family": "Studio", "framing": "flat-lay"},
        ratios=["1:1"],
    )
    frames = _stream_frames(client, payload)

    names = [name for name, _ in frames]
    assert names[0] == "run.started"
    assert names[-1] == "run.completed"
    assert "run.error" not in names
    assert set(frames[-1][1]["final"]["rendered_image_urls"]) == {"1:1"}


def test_unresolvable_scene_family_is_accepted_then_degrades():
    """AC5: an unknown family is a no-op, not a 422 and not a failure."""
    from app.api.routes_agent import AgentChatRequest
    from app.render.decision import resolve_scene

    req = AgentChatRequest(
        session_id="s",
        message="m",
        product_name="p",
        palette_data={},
        product_bbox={},
        scene={"family": "Moon", "framing": "straight-on"},
    )
    assert req.scene == {"family": "Moon", "framing": "straight-on"}
    assert resolve_scene(req.scene, "calm") is None
