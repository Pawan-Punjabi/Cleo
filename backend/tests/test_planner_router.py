"""Phase B: planner router + plan drafting (spec: plan-first-chat-router §3/§4/§6).

All tests run in D-10 fallback mode: conftest popped GEMINI_API_KEY before
any app import, so is_live() is False and classify_* takes the deterministic
keyword path — the exact behavior the router contract pins.
"""

import pytest

from app.agents import planner
from app.agents.planner import (
    amend_plan,
    amend_plan_fallback,
    classify_intent,
    classify_message_fallback,
    draft_plan,
    draft_plan_fallback,
    planner_reply,
    planner_reply_fallback,
)


def _plan_3() -> dict:
    plan = draft_plan_fallback({"product_name": "Bespoke Mug", "offer_objective": "Launch drop"}, ["1:1", "9:16"])
    # make step-1 done so step selection edge cases are observable
    plan["steps"][0]["status"] = "done"
    return plan


# --- classification table (deterministic) ------------------------------------


@pytest.mark.parametrize(
    "message,expected_intent",
    [
        ("go ahead", "execute"),
        ("approve", "execute"),
        ("Approved, let's go", "execute"),
        ("do it", "execute"),
        ("build it", "execute"),
        ("render the poster now", "execute"),
        ("change the color theme to warm", "amend"),
        ("instead make it minimal", "amend"),
        ("redo step 2", "amend"),  # 'redo' is an amend token; step parsing hits execute below
        ("what did you do?", "chit"),
        ("why this direction?", "chit"),
        ("status", "chit"),
        ("make a poster for my candle brand", "plan_propose"),
        ("", "plan_propose"),
    ],
)
def test_classification_fallback_table(message, expected_intent):
    decision = classify_message_fallback(message, _plan_3())
    assert decision["intent"] == expected_intent, decision


def test_execute_without_plan_upgrades_to_propose():
    decision = classify_message_fallback("approved, go", None)
    assert decision["intent"] == "plan_propose"


def test_amend_without_plan_upgrades_to_propose():
    decision = classify_message_fallback("change the headline instead", None)
    assert decision["intent"] == "plan_propose"


def test_execute_with_no_pending_steps_becomes_chit():
    plan = _plan_3()
    for s in plan["steps"]:
        s["status"] = "done"  # nothing pending
    decision = classify_message_fallback("go ahead", plan)
    assert decision["intent"] == "chit"


# --- step selection -----------------------------------------------------------


def test_execute_all_pending_by_default():
    plan = _plan_3()  # step-1 done → step-2..4 pending
    decision = classify_message_fallback("go ahead", plan)
    assert decision["step_ids"] == ["step-2", "step-3", "step-4"]


def test_execute_named_step_ids():
    plan = _plan_3()
    decision = classify_message_fallback("do step 3", plan)
    assert decision["step_ids"] == ["step-3"]

    decision = classify_message_fallback("approved steps 2 and 4", plan)
    assert decision["step_ids"] == ["step-2", "step-4"]


def test_execute_agent_keyword_pick():
    plan = _plan_3()
    decision = classify_message_fallback("just do the visual part", plan)
    assert decision["step_ids"] == ["step-2"]  # art_director's pending step

    decision = classify_message_fallback("run the render first", plan)
    assert decision["step_ids"] == ["step-3"]


def test_execute_unknown_step_named_falls_back_to_pending():
    plan = _plan_3()
    decision = classify_message_fallback("do step 99", plan)
    assert decision["step_ids"] == ["step-2", "step-3", "step-4"]


def test_classify_intent_llm_absent_matches_fallback():
    plan = _plan_3()
    message = "do step 3"
    assert classify_intent(message, plan) == classify_message_fallback(message, plan)


# --- plan drafting (fallback template) ----------------------------------------


def test_draft_plan_fallback_shape_and_statuses():
    plan = draft_plan_fallback({"product_name": "Mug", "offer_objective": "Clearance"}, ["1:1"])
    assert plan["version"] == 1
    assert plan["awaits"] == "approval"
    assert plan["ratios"] == ["1:1"]
    assert [s["agent"] for s in plan["steps"]] == [
        "market_intel", "art_director", "canvas_builder", "compliance_critic",
    ]
    for s in plan["steps"]:
        assert s["status"] == "pending"
        assert s["id"].startswith("step-")


def test_draft_plan_deterministic_without_key():
    plan1 = draft_plan({"product_name": "Mug"}, None)
    plan2 = draft_plan({"product_name": "Mug"}, None)
    assert plan1 == plan2  # no LLM under pytest → byte-stable


def test_amend_fallback_bumps_version_and_resets_status():
    plan = _plan_3()
    amended = amend_plan_fallback(plan, "make it retro", {})
    assert amended["version"] == plan["version"] + 1
    assert amended["awaits"] == "approval"
    assert amended["notes"][-1] == "make it retro"
    assert all(s["status"] == "pending" for s in amended["steps"])
    amend_plan(plan, "make it warm", {})  # must not raise, deterministic


# --- planner replies -----------------------------------------------------------


def test_planner_reply_propose_lists_steps():
    plan = _plan_3()
    reply = planner_reply_fallback("propose", plan)
    assert "step-2" in reply and "step-4" in reply
    assert "Approve" in reply
    planner_reply("propose", plan)  # no-LLM path must not raise


def test_planner_reply_execute_empty_guides_user():
    plan = _plan_3()
    for s in plan["steps"]:
        s["status"] = "done"
    reply = planner_reply_fallback("execute_empty", plan)
    assert "already" in reply.lower() or "no work left" in reply.lower()


def test_planner_reply_chit_status():
    plan = _plan_3()
    reply = planner_reply_fallback("chit", plan)
    assert "step-2" in reply  # pending ids surfaced
