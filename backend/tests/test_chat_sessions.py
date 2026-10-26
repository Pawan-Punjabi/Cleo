"""Phase A: chat session store (spec: plan-first-chat-router §2/§5).

Thumbnails of the contract:
- product-context folding: newer non-empty wins, empties skipped, foreign keys dropped
- upsert/create + read-back round trip
- messages append oldest-first, unknown session rejected
- plan save/load round trip, unknown session raises
All offline (no LLM, no key) per suite mode.
"""

import pytest

from app.db import chat_store


# --- pure folding -----------------------------------------------------------


def test_fold_newer_non_empty_wins():
    existing = {
        "product_name": "Old Mug",
        "product_description": "old desc",
        "brand_id": "brand_old",
    }
    incoming = {
        "product_name": "New Mug",
        "brand_id": "",
        "product_description": None,
        "clean_image_paths": ["/static/uploads/clean.png"],
        "stray_key": "ignored",
    }
    folded = chat_store.fold_product_context(existing, incoming)
    assert folded["product_name"] == "New Mug"  # newer wins
    assert folded["brand_id"] == "brand_old"  # empty never overwrites
    assert folded["product_description"] == "old desc"  # None never overwrites
    assert folded["clean_image_paths"][0].endswith("clean.png")  # list accepted
    assert "stray_key" not in folded  # unknown keys dropped
    # Pure: inputs unmodified
    assert existing["product_name"] == "Old Mug"
    assert incoming["product_name"] == "New Mug"


def test_fold_empty_maps_into_defaults():
    folded = chat_store.fold_product_context({}, {"product_name": "Candle"})
    assert folded == {"product_name": "Candle"}


# --- session upsert / load ---------------------------------------------------


def test_upsert_creates_and_then_folds():
    first = chat_store.upsert_session(
        "sess_A",
        {"product_name": "Candle", "offer_objective": "Diwali drop"},
        product_name="Candle",
    )
    assert first["session_id"] == "sess_A"
    assert first["product_context"]["product_name"] == "Candle"
    assert first["plan"] is None  # nothing proposed yet

    second = chat_store.upsert_session("sess_A", {"product_name": "Aroma Candle"})
    assert second["product_context"]["product_name"] == "Aroma Candle"  # folded
    assert second["product_context"]["offer_objective"] == "Diwali drop"  # kept

    loaded = chat_store.load_session("sess_A")
    assert loaded is not None and loaded["product_context"]["product_name"] == "Aroma Candle"


def test_upsert_requires_session_id():
    with pytest.raises(ValueError):
        chat_store.upsert_session("   ")


def test_unknown_session_loads_none_and_require_raises():
    assert chat_store.load_session("nope") is None
    with pytest.raises(chat_store.SessionNotFound):
        chat_store.require_session("nope")


def test_session_survives_persistence_round_trip():
    """Row written, then a fresh read (same file-backed store) sees it."""
    chat_store.upsert_session("sess_persist", {"product_name": "Mug"})
    chat_store.save_plan("sess_persist", {"version": 1, "steps": []})

    again = chat_store.load_session("sess_persist")
    assert again["plan"]["version"] == 1
    assert again["product_context"]["product_name"] == "Mug"


# --- messages ----------------------------------------------------------------


def test_append_and_list_messages_order_preserved():
    chat_store.upsert_session("sess_B", {"product_name": "Candle"})
    assert chat_store.append_message("sess_B", "user", "make a poster") is True
    assert (
        chat_store.append_message(
            "sess_B", "agent", "Planner here — proposing a plan.", agent_key="planner", run_id="run_x1"
        )
        is True
    )
    chat_store.append_message("sess_B", "user", "")  # blank → rejected
    chat_store.append_message("ghost", "user", "hi")  # unknown → False

    msgs = chat_store.list_messages("sess_B")
    assert [m["role"] for m in msgs] == ["user", "agent"]
    assert msgs[0]["text"] == "make a poster"
    assert msgs[1]["agent_key"] == "planner"
    assert msgs[1]["run_id"] == "run_x1"
    # blank message must not be persisted
    assert len(msgs) == 2


# --- plan --------------------------------------------------------------------


def test_save_plan_round_trip_and_unknown_raises():
    chat_store.upsert_session("sess_C")
    plan = {
        "version": 1,
        "goal": "launch",
        "ratios": ["1:1", "9:16"],
        "steps": [
            {"id": "step-1", "agent": "market_intel", "instruction": "USP", "status": "pending"}
        ],
        "awaits": "approval",
    }
    chat_store.save_plan("sess_C", plan)
    loaded = chat_store.load_session("sess_C")
    assert loaded["plan"] == plan

    with pytest.raises(chat_store.SessionNotFound):
        chat_store.save_plan("ghost", plan)
