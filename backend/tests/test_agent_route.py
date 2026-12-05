"""POST /api/agent/chat — pre-stream errors, SSE stream, checkpoint resume."""

from __future__ import annotations

import json

from PIL import Image

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}


def _product(tmp_path):
    image = tmp_path / "clean.png"
    Image.new("RGB", (48, 48), (160, 40, 40)).save(image, format="PNG")
    return str(image)


def _payload(tmp_path, **overrides):
    body = {
        "session_id": "sess_agent_route",
        "message": "Bold launch push 25% off",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch week",
        "palette_data": COMPLIANT_PALETTE,
        "product_bbox": {},
        "clean_image_paths": [_product(tmp_path)],
        "ratios": ["1:1"],
    }
    body.update(overrides)
    return body


def _stream_frames(client, body):
    frames = []
    event = None
    with client.stream("POST", "/api/agent/chat", json=body) as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("event: "):
                event = line[len("event: ") :]
            elif line.startswith("data: "):
                frames.append((event, json.loads(line[len("data: ") :])))
    return frames


# --------------------------------------------------------------------------- #
# pre-stream validation (no event frame may be emitted)
# --------------------------------------------------------------------------- #

def test_chat_without_product_is_400(client):
    resp = client.post("/api/agent/chat", json=_payload_for_validation())
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "product_required"


def test_chat_blank_message_is_422(client, tmp_path):
    resp = client.post("/api/agent/chat", json=_payload(tmp_path, message="   "))
    assert resp.status_code == 422


def test_chat_unknown_brand_is_404(client, tmp_path):
    resp = client.post(
        "/api/agent/chat", json=_payload(tmp_path, brand_id="brand_missing_0000")
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "brand_not_found"


def test_unknown_resume_turn_is_404(client, tmp_path):
    resp = client.post(
        "/api/agent/chat", json=_payload(tmp_path, resume_turn_id="turn_missing")
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "turn_not_found"


def test_cancel_turn_signal_is_scoped_to_the_session(client):
    from app.agent import cancellation
    from app.agent.checkpoint import create_turn

    turn_id = "turn_cancel_route"
    create_turn(turn_id, "sess_cancel_owner", "Bold launch push", {"turn_id": turn_id})

    def _cancel(session_id: str):
        return client.post(
            "/api/agent/chat",
            json={
                "session_id": session_id,
                "message": "",
                "cancel_turn_id": turn_id,
            },
        )

    try:
        # Another session learns nothing and cannot cancel the turn.
        assert _cancel("sess_other").status_code == 204
        assert not cancellation.is_cancelled(turn_id)

        assert _cancel("sess_cancel_owner").status_code == 204
        assert cancellation.is_cancelled(turn_id)
    finally:
        cancellation.clear(turn_id)


def _payload_for_validation():
    return {
        "session_id": "sess_agent_route",
        "message": "Bold launch push",
        "product_name": "Aurora Headphones",
        "palette_data": COMPLIANT_PALETTE,
        "product_bbox": {},
    }


# --------------------------------------------------------------------------- #
# streams
# --------------------------------------------------------------------------- #

def test_agent_chat_streams_a_full_fallback_turn(client, renders_dir, tmp_path):
    frames = _stream_frames(client, _payload(tmp_path))
    names = [name for name, _ in frames]

    assert names[0] == "run.started"
    assert names[-1] == "run.completed"
    assert "run.error" not in names
    assert "run.paused" not in names

    started = frames[0][1]
    assert started["llm_mode"] == "fallback"
    assert started["resumed"] is False
    assert started["session_id"] == "sess_agent_route"
    assert started["ratios"] == ["1:1"]

    completed = frames[-1][1]
    final = completed["final"]
    assert "1:1" in final["rendered_image_urls"]
    assert final["artifacts"]
    assert completed["turn_id"] == final["turn_id"]
    assert completed["summary"]

    assert "plan" in names
    completed_tools = {data["name"] for name, data in frames if name == "tool.completed"}
    assert {
        "run_market_intelligence",
        "run_art_director",
        "render_posters",
        "audit_posters",
    } <= completed_tools


def test_resume_restores_the_paused_checkpoint(client, tmp_path, monkeypatch):
    import app.api.routes_agent as routes_agent
    from app.agent.checkpoint import create_turn, save_turn
    from app.agent.loop import TurnOutcome
    from app.db.chat_store import upsert_session

    session_id = "sess_resume_route"
    turn_id = "turn_resume_route"
    upsert_session(session_id, {"product_name": "Aurora Headphones"}, "Aurora Headphones")

    state = {
        "run_id": "run_resume_route",
        "turn_id": turn_id,
        "product_name": "Aurora Headphones",
        "ratios": ["1:1"],
        "agent_artifacts": [],
        "agent_plan": {"goal": "launch", "version": 1, "steps": []},
        "rendered_image_urls": {},
    }
    calls = [
        {
            "call_id": "c1",
            "step": 1,
            "name": "plan_campaign",
            "args": {},
            "status": "ok",
            "summary": "Plan ready with 4 steps.",
        }
    ]
    create_turn(turn_id, session_id, "Bold launch push", state)
    save_turn(turn_id, status="paused", state=state, calls=calls, reply={})

    captured: dict = {}

    def _fake_turn(**kwargs):
        captured.update(kwargs)
        return TurnOutcome("completed", "Resumed fine.", kwargs["calls"], [], "final")

    monkeypatch.setattr(routes_agent, "run_agent_turn", _fake_turn)
    monkeypatch.setattr(routes_agent, "_write_run_manifest", lambda *a, **k: None)

    body = _payload(
        tmp_path,
        session_id=session_id,
        message="",
        resume_turn_id=turn_id,
    )
    frames = _stream_frames(client, body)
    names = [name for name, _ in frames]

    assert names[:2] == ["run.started", "session.restored"]
    assert names[-1] == "run.completed"
    assert frames[0][1]["resumed"] is True
    assert frames[0][1]["turn_id"] == turn_id
    assert frames[1][1]["calls"][0]["name"] == "plan_campaign"

    assert captured["resumed"] is True
    assert [call["name"] for call in captured["calls"]] == ["plan_campaign"]
    assert captured["state"]["run_id"] == "run_resume_route"
    assert captured["message"] == "Bold launch push"
