"""2026-10-27 design: creative variation packs — deterministic dealing.

Pins the deck contract: deterministic per seed, no-replacement within a
run while pools allow, cycling beyond pool size, hands shaped for direct
slotting into the master prompt template.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.filterwarnings(
    "ignore::DeprecationWarning", "ignore::FutureWarning"
)


def test_deal_hands_deterministic_per_seed():
    from app.agents.style_packs import deal_hands

    first = deal_hands("run_abc", 2)
    second = deal_hands("run_abc", 2)
    assert first == second
    assert deal_hands("run_abc", 2) != deal_hands("run_xyz", 2)


def test_deal_hands_distinct_within_a_run():
    from app.agents.style_packs import deal_hands

    hands = deal_hands("run_xyz", 2)
    assert hands[0]["style_pack"]["id"] != hands[1]["style_pack"]["id"]
    assert hands[0]["color"]["id"] != hands[1]["color"]["id"]
    assert hands[0]["lighting"]["id"] != hands[1]["lighting"]["id"]
    assert hands[0]["composition"]["id"] != hands[1]["composition"]["id"]


def test_deal_hands_every_slot_has_a_usable_phrase():
    from app.agents.style_packs import deal_hands

    for hand in deal_hands("run_shape", 2):
        assert hand["style_pack"]["phrase"].strip()
        assert hand["color"]["phrase"].strip()
        assert hand["lighting"]["phrase"].strip()
        assert hand["composition"]["phrase"].strip()
        assert len(hand["moods"]) == 3
        assert all(m.strip() for m in hand["moods"])
        # phrases slot readably — no trailing periods
        for slot in ("style_pack", "color", "lighting", "composition"):
            assert not hand[slot]["phrase"].rstrip().endswith(".")


def test_deal_hands_cycles_when_pool_smaller_than_count():
    from app.agents.style_packs import deal_hands

    hands = deal_hands("run_big", 40)
    assert len(hands) == 40
    assert all(h["style_pack"].get("phrase") for h in hands)


def test_empty_seed_still_deals_safely():
    from app.agents.style_packs import deal_hands

    hands = deal_hands("", 2)
    assert len(hands) == 2
    assert deal_hands("", 2) == deal_hands("", 2)  # deterministic fallback seed
