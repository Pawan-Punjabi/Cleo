"""EP-16 backend tests: rule-driven badge engine & price block (BackNode).

Covers the binding ruling in ``docs/DECISIONS-ep16-18-design.md`` (OQ-1/OQ-3)
and ``docs/PRD-v1.md`` EP-16:

- taxonomy + priority resolver for **every** tie (all subsets),
- saving calculator ``round_down`` (never rounds up, never overstates),
- clamp (not reject) at 25 chars,
- offline deterministic path with zero empty badges,
- injection of ``--price-now`` / ``--price-was`` / ``--price-claim`` through the
  existing custom-property channel.

Browser-free: the injection test composes HTML only (no Chromium).
"""

from __future__ import annotations

import itertools

import pytest


# --------------------------------------------------------------------------- #
# taxonomy + priority resolver
# --------------------------------------------------------------------------- #

def test_taxonomy_is_exactly_the_seven_kinds():
    from app.agents.badge_engine import BADGE_KINDS

    assert BADGE_KINDS == (
        "sale", "new", "pre-order", "sold-out", "bestseller", "limited", "custom",
    )


def test_priority_resolver_single_kinds():
    from app.agents.badge_engine import resolve_badge

    for kind in ("sale", "new", "pre-order", "sold-out", "bestseller", "limited", "custom"):
        assert resolve_badge([kind]) == kind


def test_priority_resolver_empty_is_custom_not_empty():
    from app.agents.badge_engine import resolve_badge

    assert resolve_badge([]) == "custom"
    assert resolve_badge(set()) == "custom"


def test_priority_resolver_every_tie_first_match_wins():
    """Exhaustive: for all 2^7 subsets the winner is the highest-priority member."""
    from app.agents.badge_engine import BADGE_PRIORITY, resolve_badge

    for size in range(2, len(BADGE_PRIORITY) + 1):
        for combo in itertools.combinations(BADGE_PRIORITY, size):
            expected = next(k for k in BADGE_PRIORITY if k in combo)
            assert resolve_badge(combo) == expected, combo


def test_priority_resolver_ignores_unknown_tokens():
    from app.agents.badge_engine import resolve_badge

    assert resolve_badge(["bogus", "limited"]) == "limited"
    assert resolve_badge(["bogus"]) == "custom"


def test_fixed_order_is_exactly_the_product_decision():
    from app.agents.badge_engine import BADGE_PRIORITY

    assert BADGE_PRIORITY == (
        "sold-out", "pre-order", "sale", "new", "bestseller", "limited", "custom",
    )


# --------------------------------------------------------------------------- #
# saving calculator
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "now,was,expected",
    [
        (66.7, 100, 33),      # 33.3 -> 33 (never up)
        (70.01, 100, 29),     # 29.99 -> 29
        (70, 100, 30),        # exact
        (50, 100, 50),
        (66.1, 100, 33),      # 33.9 -> 33
        (0, 100, 100),
    ],
)
def test_round_down_percent_never_rounds_up(now, was, expected):
    from app.agents.badge_engine import round_down_percent

    assert round_down_percent(now, was) == expected


@pytest.mark.parametrize(
    "now,was",
    [
        (None, 100),
        (100, None),
        (100, 0),
        (100, -5),
        (-1, 100),
        (120, 100),   # now above was: would overstate -> None
        (100, 100),   # zero saving -> None (meaningless offer)
        ("abc", 100),
    ],
)
def test_round_down_percent_invalid_returns_none(now, was):
    from app.agents.badge_engine import round_down_percent

    assert round_down_percent(now, was) is None


def test_saving_claim_forms():
    from app.agents.badge_engine import saving_claim

    assert saving_claim(30) == "Save 30%"
    assert saving_claim(30, style="save") == "Save 30%"
    assert saving_claim(30, style="upto") == "Up to 30% off"
    assert saving_claim(None) is None


def test_parse_price_variants():
    from app.agents.badge_engine import parse_price

    assert parse_price("$29.99") == pytest.approx(29.99)
    assert parse_price("1,299.00") == pytest.approx(1299.0)
    assert parse_price("29,99 \u20ac") == pytest.approx(29.99)
    assert parse_price(42) == pytest.approx(42.0)
    assert parse_price("") is None
    assert parse_price("n/a") is None
    assert parse_price(None) is None
    assert parse_price(-3) is None


def test_format_price_seeded_by_region_else_plain():
    from app.agents.badge_engine import format_price

    assert format_price(29.99, region="US") == "$29.99"
    assert format_price(1299, region="GB") == "\u00a31,299"
    assert format_price(29.99) == "29.99"           # no region → today's plain
    assert format_price(1299, locale="de_DE", region="DE") == "\u20ac1,299"
    assert format_price(None) == ""


# --------------------------------------------------------------------------- #
# build_badge: binding, clamp, fallback, never-empty
# --------------------------------------------------------------------------- #

def test_build_badge_sale_from_explicit_percent():
    from app.agents.badge_engine import build_badge

    result = build_badge(discount_percent=30, fallback_tag="Flagship Edition")
    assert result["badge_kind"] == "sale"
    assert result["discount_tag"] == "Save 30%"


def test_build_badge_sale_from_price_pair_rounds_down():
    from app.agents.badge_engine import build_badge

    result = build_badge(price_now=70.01, price_was=100.0, fallback_tag="Save Today")
    assert result["badge_kind"] == "sale"
    assert result["discount_tag"] == "Save 29%"
    assert result["price_now"] == "70.01"
    assert result["price_was"] == "100"


def test_build_badge_launch_is_new_and_clearance_is_sale():
    from app.agents.badge_engine import build_badge

    assert build_badge(campaign_goal="launch", fallback_tag="x")["badge_kind"] == "new"
    assert build_badge(campaign_goal="clearance", fallback_tag="x")["discount_tag"] == "SALE"


def test_build_badge_no_signal_falls_back_to_angle_tag():
    from app.agents.badge_engine import build_badge

    result = build_badge(fallback_tag="Top Rated 2026")
    assert result["badge_kind"] == "custom"
    assert result["discount_tag"] == "Top Rated 2026"
    assert "price_now" not in result and "price_was" not in result


def test_build_badge_never_empty():
    from app.agents.badge_engine import build_badge

    assert build_badge()["discount_tag"]
    assert build_badge(fallback_tag="")["discount_tag"]


def test_build_badge_clamps_not_rejects_at_25():
    from app.agents.badge_engine import CLAIM_LIMIT, build_badge

    long_tag = "A" * 40
    result = build_badge(fallback_tag=long_tag)
    assert len(result["discount_tag"]) == CLAIM_LIMIT
    assert result["discount_tag"] == "A" * 25

    # An explicit custom claim is clamped too, never dropped.
    custom = build_badge(explicit_badge="B" * 60)
    assert custom["badge_kind"] == "custom"
    assert len(custom["discount_tag"]) == CLAIM_LIMIT


def test_derive_applicable_maps_documented_inputs():
    from app.agents.badge_engine import derive_applicable

    assert derive_applicable(campaign_goal="clearance") == {"sale"}
    assert derive_applicable(campaign_goal="launch") == {"new"}
    assert derive_applicable(discount_percent=10) == {"sale"}
    assert derive_applicable(campaign_goal="conversion", price_was=100, price_now=80) == {"sale"}
    assert derive_applicable(sold_out=True, is_bestseller=True) == {"sold-out", "bestseller"}


# --------------------------------------------------------------------------- #
# art-director integration + offline determinism
# --------------------------------------------------------------------------- #

def _base_state(**over):
    state = {
        "product_name": "Aurora Headphones",
        "offer_objective": "Clearance sale",
        "market_intelligence": {
            "core_usp": "Noise-cancelling over-ear headphones",
            "target_audience": "shoppers looking for the best",
            "key_value_props": ["ANC silences the world", "40h battery", "Memory foam"],
        },
        "palette_data": {},
        "product_bbox": {},
    }
    state.update(over)
    return state


def _all_copies(state):
    specs = [state["variant_a_spec"], state["variant_b_spec"], *state["variants"].values()]
    return [spec.get("discount_tag", "") for spec in specs]


def test_art_director_binds_badge_to_discount_tag():
    from app.agents.art_director import run_art_director_agent

    state = run_art_director_agent(
        _base_state(campaign_goal="clearance", discount_percent=30)
    )
    assert state["variant_a_spec"]["discount_tag"] == "Save 30%"
    assert state["variant_a_spec"]["badge_kind"] == "sale"
    assert state["variant_b_spec"]["badge_kind"] == "sale"
    for spec in state["variants"].values():
        assert spec["discount_tag"] == "Save 30%"


def test_art_director_offline_is_deterministic_and_never_empty():
    """No GEMINI_API_KEY (conftest pops it) → deterministic, no crash, no empties."""
    from app.agents.art_director import run_art_director_agent

    first = run_art_director_agent(_base_state())
    second = run_art_director_agent(_base_state())

    copies = _all_copies(first)
    assert all(copies), "badge claim must never be empty"
    assert all(len(c) <= 25 for c in copies), "claim must stay within the bound"
    assert copies == _all_copies(second)
    # With no EP-16 inputs the per-angle templates stand (no regression).
    assert first["variant_a_spec"]["discount_tag"] == "Flagship Edition"
    assert first["variant_a_spec"]["badge_kind"] == "custom"


def test_art_director_price_pair_from_state():
    from app.agents.art_director import run_art_director_agent

    state = run_art_director_agent(
        _base_state(price_was="100", price_now="70.01", region="US")
    )
    spec = state["variant_a_spec"]
    assert spec["discount_tag"] == "Save 29%"
    assert spec["price_now"] == "$70.01"
    assert spec["price_was"] == "$100"


# --------------------------------------------------------------------------- #
# injection through the existing custom-property channel (OQ-3)
# --------------------------------------------------------------------------- #

def _compose(variant_spec):
    from app.render.chromium import compose_html
    from app.render.template_binder import build_layout
    from app.render.templates import TemplateResolver

    template = TemplateResolver().resolve("bold-editorial", "1:1")
    assert template is not None
    layout = build_layout(template, "1:1", variant_spec)
    html, _payload = compose_html(template, layout, variant_spec=variant_spec)
    return html


def test_compose_html_injects_price_vars():
    html = _compose({
        "headline": "Sale", "subtext": "Now", "discount_tag": "Save 30%",
        "cta_text": "Shop", "bg_gradient": ["#0f172a", "#1e293b"],
        "text_color": "#ffffff", "accent_color": "#38bdf8",
        "price_now": "$70.01", "price_was": "$100",
    })
    assert '--price-now:"$70.01"' in html
    assert '--price-was:"$100"' in html
    assert '--price-claim:"Save 30%"' in html


def test_compose_html_omits_price_vars_when_absent():
    html = _compose({
        "headline": "Sale", "subtext": "Now", "discount_tag": "Sale",
        "cta_text": "Shop", "bg_gradient": ["#0f172a", "#1e293b"],
        "text_color": "#ffffff", "accent_color": "#38bdf8",
    })
    # No injection declaration is emitted (the template's own comment mentions
    # the var names, so assert on the declaration form `--price-now:"`).
    assert '--price-now:"' not in html
    assert '--price-was:"' not in html
    # The claim var tracks discount_tag and is always present when a claim exists.
    assert '--price-claim:"Sale"' in html


def test_css_string_escapes_quotes_and_backslashes():
    from app.render.chromium import _css_string

    assert _css_string('a"b\\c') == 'a\\"b\\\\c'
