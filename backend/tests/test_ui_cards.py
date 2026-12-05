"""Generative UI: card protocol validation, composer guarantees, steer flow.

Covers the OpenUI-style card layer end to end at the unit level:
- ``ui_cards`` validators are pure and silently drop malformed specs.
- ``ui_composer.compose_cards`` is a no-op offline and on any LLM failure.
- ``image_search`` never raises and degrades to [] on provider failure.
- ``POST /api/agent/steer`` validates actions and queues them; the next fresh
  chat turn pops them into ``state["ui_directives"]`` (chat_store level).
"""

from __future__ import annotations

import pytest

from app.agent import ui_cards, ui_composer
from app.db import chat_store


# --------------------------------------------------------------------------- #
# ui_cards — pure validation
# --------------------------------------------------------------------------- #

def test_validate_card_accepts_minimal_gallery():
    card = ui_cards.validate_card(
        {
            "type": "image_gallery",
            "agent": "market_intelligence",
            "title": "Competitor posters",
            "data": {
                "images": [
                    {"url": "https://example.com/a.jpg", "caption": "Brand A"},
                    {"url": "not-a-url"},  # dropped
                    {"caption": "no url"},  # dropped
                ],
                "note": "Reference styles",
            },
        }
    )
    assert card is not None
    assert card["type"] == "image_gallery"
    assert card["status"] == "done"
    assert len(card["data"]["images"]) == 1
    assert card["data"]["images"][0]["url"] == "https://example.com/a.jpg"


def test_validate_card_rejects_unknown_type_and_bad_data():
    assert ui_cards.validate_card({"type": "video_player", "data": {}}) is None
    assert ui_cards.validate_card({"type": "text", "data": {"text": ""}}) is None
    assert ui_cards.validate_card({"type": "poster_card", "data": {"url": "ftp://x"}}) is None
    assert ui_cards.validate_card({"type": "palette", "data": {"swatches": ["red", "#zzzzzz"]}}) is None
    assert ui_cards.validate_card({"type": "table", "data": {"columns": [], "rows": []}}) is None


def test_validate_card_sanitizes_actions():
    card = ui_cards.validate_card(
        {
            "type": "palette",
            "agent": "art_director",
            "title": "Palette",
            "data": {"swatches": [{"hex": "#FF6B6B", "label": "Accent"}]},
            "actions": [
                {"type": "apply_palette", "payload": {"hex": ["#FF6B6B", "bogus", "#4ECDC4"]}},
                {"type": "use_variant", "payload": {"variant": "B"}},
                {"type": "use_variant", "payload": {"variant": "C"}},  # falls back to A
                {"type": "open_url", "payload": {"url": "javascript:alert(1)"}},  # blanked
                {"type": "hack_the_mainframe"},  # dropped
            ],
        }
    )
    assert card is not None
    actions = card["actions"]
    assert [a["type"] for a in actions] == [
        "apply_palette",
        "use_variant",
        "use_variant",
        "open_url",
    ]
    assert actions[0]["payload"]["hex"] == ["#ff6b6b", "#4ecdc4"]
    assert actions[2]["payload"]["variant"] == "A"
    assert actions[3]["payload"]["url"] == ""


def test_validate_action_rejects_non_dict_and_unknown_type():
    assert ui_cards.validate_action("apply_palette") is None
    assert ui_cards.validate_action({"type": ""}) is None
    assert ui_cards.validate_action(None) is None


def test_cards_from_composer_output_caps_and_dedupes():
    parsed = {
        "cards": [
            {"id": f"dup{i}", "type": "text", "data": {"text": f"one {i}"}}
            for i in range(8)
        ]
    }
    cards = ui_cards.cards_from_composer_output(parsed)
    assert len(cards) == ui_cards.MAX_CARDS_PER_COMPOSE
    assert len({c["id"] for c in cards}) == len(cards)


def test_cards_from_composer_output_dedupes_repeated_ids():
    parsed = {
        "cards": [
            {"id": "same", "type": "text", "data": {"text": f"one {i}"}}
            for i in range(4)
        ]
    }
    assert len(ui_cards.cards_from_composer_output(parsed)) == 1


def test_cards_from_composer_output_rejects_non_dict():
    assert ui_cards.cards_from_composer_output(None) == []
    assert ui_cards.cards_from_composer_output({"cards": "nope"}) == []
    assert ui_cards.cards_from_composer_output({"nope": []}) == []


# --------------------------------------------------------------------------- #
# ui_composer — strict guarantees
# --------------------------------------------------------------------------- #

def test_compose_cards_is_noop_offline(monkeypatch):
    monkeypatch.setattr(ui_composer, "is_live", lambda: False)
    called = False

    def _boom(*_a, **_k):
        nonlocal called
        called = True
        raise AssertionError("complete_json must not be called offline")

    monkeypatch.setattr(ui_composer, "complete_json", _boom)
    assert ui_composer.compose_cards({"product_name": "X"}, "show competitors", []) == []
    assert not called


def test_compose_cards_empty_when_llm_returns_none(monkeypatch):
    monkeypatch.setattr(ui_composer, "is_live", lambda: True)
    monkeypatch.setattr(ui_composer, "complete_json", lambda *_a, **_k: None)
    assert ui_composer.compose_cards({}, "anything", []) == []


def test_compose_cards_validates_llm_output(monkeypatch):
    monkeypatch.setattr(ui_composer, "is_live", lambda: True)
    monkeypatch.setattr(
        ui_composer,
        "complete_json",
        lambda *_a, **_k: {
            "cards": [
                {"type": "text", "data": {"text": "hello"}},
                {"type": "fake_type", "data": {}},
            ]
        },
    )
    cards = ui_composer.compose_cards({}, "hi", [])
    assert len(cards) == 1
    assert cards[0]["type"] == "text"


def test_compose_cards_survives_llm_exception(monkeypatch):
    monkeypatch.setattr(ui_composer, "is_live", lambda: True)

    def _raise(*_a, **_k):
        raise RuntimeError("gemini down")

    monkeypatch.setattr(ui_composer, "complete_json", _raise)
    assert ui_composer.compose_cards({}, "hi", []) == []


def test_build_composer_data_clamps_and_includes_directives():
    state = {
        "product_name": "Aurora",
        "market_intelligence": {"competitors": ["x" * 5000]},
        "variant_a_spec": {"headline": "A", "sub_headline": "", "cta_text": "Buy", "badge_claim": "25%"},
        "variant_b_spec": {"headline": "B"},
        "compliance_report": {"score": 88},
        "agent_artifacts": [{"ratio": "1:1", "url": "https://cdn.example/p.png", "name": "P"}],
        "active_variant": "A",
        "ui_directives": [{"type": "apply_palette", "payload": {"hex": ["#fff"]}}],
    }
    data = ui_composer.build_composer_data(state, "show me", [{"name": "web_image_search", "status": "ok", "extra": {"q": "x" * 9000}}])
    assert data["product"] == "Aurora"
    assert len(data["market_intelligence"]) <= 1200
    assert data["posters"][0]["ratio"] == "1:1"
    assert data["ui_directives"]
    assert len(data["tool_results"][0]["extra"]) <= 1500


# --------------------------------------------------------------------------- #
# image_search — never raises
# --------------------------------------------------------------------------- #

def test_image_search_never_raises_on_network_failure(monkeypatch):
    import httpx

    from app.llm import image_search

    def _boom(*_a, **_k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(image_search.httpx, "Client", _boom)
    assert image_search.search_images("competitor posters", 4) == []
    assert image_search.search_text("market size", 3) == []


def test_image_search_honors_provider_env(monkeypatch):
    from app.llm import image_search

    monkeypatch.setenv("CLEO_IMAGE_SEARCH_PROVIDER", "bing")
    assert image_search._provider() == "bing"
    monkeypatch.setenv("CLEO_IMAGE_SEARCH_PROVIDER", "duckduckgo")
    assert image_search._provider() == "duckduckgo"
    monkeypatch.setenv("CLEO_IMAGE_SEARCH_PROVIDER", "nonsense")
    assert image_search._provider() == "duckduckgo"
    monkeypatch.delenv("CLEO_IMAGE_SEARCH_PROVIDER", raising=False)
    assert image_search._provider() == "duckduckgo"


def test_image_search_chain_falls_through_empty_providers(monkeypatch):
    from app.llm import image_search

    calls: list[str] = []

    def _ddg(_q, _c):
        calls.append("duckduckgo")
        return []

    def _openverse(_q, _c):
        calls.append("openverse")
        return [{"url": "https://example.com/x.jpg"}]

    def _scrape(_q, _c):
        calls.append("bing-scrape")
        return []

    monkeypatch.setattr(image_search, "_ddg_images", _ddg)
    monkeypatch.setattr(image_search, "_openverse_images", _openverse)
    monkeypatch.setattr(image_search, "_bing_scrape_images", _scrape)
    monkeypatch.delenv("CLEO_BING_API_KEY", raising=False)
    assert image_search.search_images("anything", 4) == [{"url": "https://example.com/x.jpg"}]
    assert calls == ["duckduckgo", "openverse"]


# --------------------------------------------------------------------------- #
# steer → directive queue (chat_store level; the route is covered below)
# --------------------------------------------------------------------------- #

def test_directive_roundtrip_via_chat_store():
    session_id = "sess_steer_roundtrip"
    chat_store.upsert_session(session_id, {"product_name": "Aurora"})
    action = {"type": "use_variant", "payload": {"variant": "B"}}
    assert chat_store.append_directive(session_id, action) is True
    popped = chat_store.pop_directives(session_id)
    assert popped == [action]
    # Read-and-delete: a second pop is empty.
    assert chat_store.pop_directives(session_id) == []


def test_append_directive_unknown_session_is_false():
    assert chat_store.append_directive("sess_does_not_exist", {"type": "use_variant"}) is False


# --------------------------------------------------------------------------- #
# POST /api/agent/steer
# --------------------------------------------------------------------------- #

def test_steer_requires_known_action_shape(client):
    resp = client.post(
        "/api/agent/steer",
        json={"session_id": "sess_steer_1", "action": {"type": "bogus"}},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "unsupported_action"


def test_steer_rejects_blank_session_id(client):
    resp = client.post(
        "/api/agent/steer",
        json={"session_id": "   ", "action": {"type": "use_variant"}},
    )
    assert resp.status_code == 422


def test_steer_queues_and_normalizes_action(client):
    resp = client.post(
        "/api/agent/steer",
        json={
            "session_id": "sess_steer_2",
            "action": {
                "type": "apply_palette",
                "label": "Use these colors",
                "payload": {"hex": ["#FF6B6B", "not-a-hex"]},
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["action"]["payload"]["hex"] == ["#ff6b6b"]
    # The directive is queued for the next fresh turn.
    assert chat_store.pop_directives("sess_steer_2") == [body["action"]]


# --------------------------------------------------------------------------- #
# emitter carries ui.card frames
# --------------------------------------------------------------------------- #

def test_emitter_ui_card_frame():
    import asyncio

    from app.agent.events import AgentEmitter

    card = {
        "id": "card_x",
        "type": "text",
        "agent": "agent",
        "title": "",
        "status": "done",
        "data": {"text": "hi"},
    }

    async def _run():
        emitter = AgentEmitter("run_x", "sess_x")
        emitter.ui_card(card)
        return await emitter.next_event(timeout=1)

    event, payload = asyncio.run(_run())
    assert event == "ui.card"
    assert payload["card"]["id"] == "card_x"
    assert payload["seq"] == 1
