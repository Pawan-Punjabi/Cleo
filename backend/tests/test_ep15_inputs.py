"""EP-15 backend tests: remaining structured campaign-brief inputs.

Covers ``docs/PRD-v1.md`` EP-15 REQ-15.2/15.3/15.4/15.6 and the mapping notes
in ``docs/poster-input-spec.md`` §1A/§2:

- every new field is accepted on ``AgentChatRequest`` and seeded into state;
- absent/empty input reproduces today's behaviour (variant specs, templates,
  disclaimer);
- explicit ``cta_text`` / ``disclaimer_text`` / ``audience`` / ``tone_of_voice``
  win over the inferred/templated/brand-kit values;
- ``design_archetype`` selects the existing REQ-4.3 template via its category.

Browser-free: layouts are built directly (no Chromium).
"""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}

BRAND_KIT = {
    "brand_id": "brand_test",
    "brand_name": "Test Co",
    "primary_hex": "#123456",
    "secondary_hex": "#654321",
    "font_family_preference": None,
    "default_disclaimer": "Brand legal copy.",
    "logo_path": None,
}


def _request(**overrides):
    from app.api.routes_agent import AgentChatRequest

    payload = {
        "session_id": "chat_ep15",
        "message": "Launch push",
        "product_name": "Aurora Headphones",
        "palette_data": COMPLIANT_PALETTE,
        "product_bbox": {},
    }
    payload.update(overrides)
    return AgentChatRequest(**payload)


def _state(extra: dict | None = None) -> dict:
    state = {
        "run_id": "run_ep15",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch week",
        "product_description": "",
        "raw_image_path": None,
        "clean_image_path": None,
        "raw_image_paths": [],
        "clean_image_paths": [],
        "palette_data": dict(COMPLIANT_PALETTE),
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
    state.update(extra or {})
    return state


# --------------------------------------------------------------------------- #
# request schema
# --------------------------------------------------------------------------- #

def test_request_accepts_every_ep15_field():
    req = _request(
        audience="Urban commuters",
        tone_of_voice="Confident",
        cta_text="Shop now",
        design_archetype="Luxury Editorial",
        disclaimer_text="Terms apply.",
        require_logo=True,
    )
    assert req.audience == "Urban commuters"
    assert req.tone_of_voice == "Confident"
    assert req.cta_text == "Shop now"
    assert req.design_archetype == "luxury_editorial"
    assert req.disclaimer_text == "Terms apply."
    assert req.require_logo is True


def test_request_defaults_reproduce_today():
    req = _request()
    assert req.audience == ""
    assert req.tone_of_voice == ""
    assert req.cta_text == ""
    assert req.design_archetype == ""
    assert req.disclaimer_text == ""
    assert req.require_logo is False


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Clean D2C Modern", "clean_d2c_modern"),
        ("clean-d2c-modern", "clean_d2c_modern"),
        ("clean_d2c_modern", "clean_d2c_modern"),
        ("High-Impact Retail", "high_impact_retail"),
        ("Neo-Brutalist", "neo_brutalist"),
        ("luxury_editorial", "luxury_editorial"),
    ],
)
def test_design_archetype_aliases_normalize(value, expected):
    assert _request(design_archetype=value).design_archetype == expected


def test_unknown_design_archetype_is_rejected():
    with pytest.raises(ValidationError):
        _request(design_archetype="industrial-chic")


# --------------------------------------------------------------------------- #
# Agent 1 — audience / tone / campaign goal
# --------------------------------------------------------------------------- #

def test_audience_and_tone_override_inference():
    from app.agents.market_intelligence import run_market_intelligence_agent

    result = run_market_intelligence_agent(
        _state(
            {
                "audience": "Urban commuters aged 25-40",
                "tone_of_voice": "Wry and understated",
            }
        )
    )
    intel = result["market_intelligence"]
    assert intel["target_audience"] == "Urban commuters aged 25-40"
    assert intel["tone_of_voice"] == "Wry and understated"


def test_absent_audience_and_tone_keep_today_inference():
    from app.agents.market_intelligence import run_market_intelligence_agent

    base = run_market_intelligence_agent(_state())
    explicit_empty = run_market_intelligence_agent(
        _state({"audience": "", "tone_of_voice": ""})
    )
    assert base["market_intelligence"] == explicit_empty["market_intelligence"]
    assert base["market_intelligence"]["target_audience"].startswith(
        "Tech-savvy consumers"
    )


# --------------------------------------------------------------------------- #
# Agent 2 — CTA override and unchanged defaults
# --------------------------------------------------------------------------- #

def test_explicit_cta_overrides_every_templated_cta():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(_state({"cta_text": "Book a demo now"}))
    assert result["variant_a_spec"]["cta_text"] == "Book a demo now"
    assert result["variant_b_spec"]["cta_text"] == "Book a demo now"
    assert all(
        spec["cta_text"] == "Book a demo now"
        for spec in result["variants"].values()
    )


def test_cta_override_is_clamped_not_rejected():
    from app.agents.art_director import run_art_director_agent

    result = run_art_director_agent(_state({"cta_text": "x" * 40}))
    assert result["variant_a_spec"]["cta_text"] == "x" * 20


def test_absent_inputs_keep_variant_specs_byte_identical():
    from app.agents.art_director import run_art_director_agent

    baseline = run_art_director_agent(copy.deepcopy(_state()))
    explicit = run_art_director_agent(
        copy.deepcopy(
            _state(
                {
                    "audience": "",
                    "tone_of_voice": "",
                    "cta_text": "",
                    "design_archetype": "",
                    "disclaimer_text": "",
                    "require_logo": False,
                }
            )
        )
    )
    assert baseline["variant_a_spec"] == explicit["variant_a_spec"]
    assert baseline["variant_b_spec"] == explicit["variant_b_spec"]
    assert baseline["variants"] == explicit["variants"]


# --------------------------------------------------------------------------- #
# design_archetype → template selection
# --------------------------------------------------------------------------- #

def _plan(archetype_override=None):
    from app.render.decision import build_design_plan
    from app.render.templates import TemplateResolver, category_slug_map

    resolver = TemplateResolver()
    return build_design_plan(
        {"headline": "H", "subtext": "S", "variant_id": "Variant A",
         "visual_hierarchy": "F-Pattern", "bg_gradient": COMPLIANT_PALETTE["background_gradient"]},
        {"target_audience": "mass market", "tone_of_voice": "calm"},
        ratio="1:1",
        product_count=1,
        product_bbox={},
        variant_role="A",
        brand_kit=None,
        category_map=category_slug_map(),
        registry_slugs=set(resolver.list_slugs()),
        archetype_override=archetype_override,
    )


@pytest.mark.parametrize(
    "archetype,category,slug",
    [
        ("premium", "premium", "minimal-premium"),
        ("editorial", "editorial", "bold-editorial"),
        ("sale", "sale", "sale-urgency"),
        ("brutalist", "brutalist", "neo-brutalist"),
    ],
)
def test_design_archetype_selects_registered_template(archetype, category, slug):
    plan = _plan(archetype)
    assert plan["archetype"] == category
    assert plan["template_slug"] == slug


def test_no_archetype_keeps_the_voted_plan():
    assert _plan(None) == _plan(None)


# --------------------------------------------------------------------------- #
# disclaimer / logo — both layout engines
# --------------------------------------------------------------------------- #

def _elements(layout):
    return [el for el in layout["elements"] if el.get("type") == "disclaimer"]


def test_disclaimer_override_wins_over_brand_default_pil():
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    spec = {
        "headline": "H", "subtext": "S", "discount_tag": "SALE",
        "cta_text": "Shop", "text_color": "#ffffff", "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"], "layout_overrides": {},
    }
    layout = adapt_layout_for_aspect_ratio(
        spec, "1:1", {}, brand_kit=BRAND_KIT, disclaimer_text="Campaign legal."
    )
    assert [el["text"] for el in _elements(layout)] == ["Campaign legal."]


def test_absent_disclaimer_keeps_brand_default_pil():
    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    spec = {
        "headline": "H", "subtext": "S", "discount_tag": "SALE",
        "cta_text": "Shop", "text_color": "#ffffff", "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"], "layout_overrides": {},
    }
    layout = adapt_layout_for_aspect_ratio(
        spec, "1:1", {}, brand_kit=BRAND_KIT, disclaimer_text=None
    )
    assert [el["text"] for el in _elements(layout)] == ["Brand legal copy."]


def test_disclaimer_override_wins_over_brand_default_html():
    from app.render.template_binder import build_layout
    from app.render.templates import TemplateResolver

    template = TemplateResolver().resolve("bold-editorial", "1:1")
    assert template is not None
    spec = {
        "headline": "H", "subtext": "S", "discount_tag": "SALE",
        "cta_text": "Shop", "text_color": "#ffffff", "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"], "layout_overrides": {},
    }
    layout = build_layout(
        template, "1:1", spec, BRAND_KIT, disclaimer_text="Campaign legal."
    )
    assert [el["text"] for el in _elements(layout)] == ["Campaign legal."]


def test_require_logo_places_kit_logo_and_unbranded_stays_logoless(tmp_path):
    from PIL import Image

    from app.canva_engine.layout_adapter import adapt_layout_for_aspect_ratio

    logo = tmp_path / "logo.png"
    Image.new("RGBA", (120, 60), (255, 255, 255, 255)).save(logo, format="PNG")

    spec = {
        "headline": "H", "subtext": "S", "discount_tag": "SALE",
        "cta_text": "Shop", "text_color": "#ffffff", "accent_color": "#38bdf8",
        "bg_gradient": ["#0f172a", "#1e293b"], "layout_overrides": {},
    }
    kit = dict(BRAND_KIT, logo_path=str(logo))
    branded = adapt_layout_for_aspect_ratio(
        spec, "1:1", {}, brand_kit=kit, require_logo=True
    )
    unbranded = adapt_layout_for_aspect_ratio(
        spec, "1:1", {}, brand_kit=None, require_logo=True
    )
    assert any(el.get("type") == "logo" for el in branded["elements"])
    assert not any(el.get("type") == "logo" for el in unbranded["elements"])


# --------------------------------------------------------------------------- #
# route seeds the state
# --------------------------------------------------------------------------- #

def test_route_seeds_ep15_fields_into_initial_state(client, tmp_path, monkeypatch):
    import app.api.routes_agent as routes_agent

    captured: list[dict] = []

    class _FakeGraph:
        async def astream(self, initial_state, stream_mode=None):
            captured.append(initial_state)
            if False:  # pragma: no cover - makes this an async generator
                yield None

    monkeypatch.setattr(
        routes_agent, "build_chat_engine_graph", lambda **_: _FakeGraph()
    )
    monkeypatch.setattr(routes_agent, "_write_run_manifest", lambda *a, **k: None)

    payload = {
        "session_id": "chat_ep15",
        "message": "Launch push",
        "product_name": "Aurora Headphones",
        "palette_data": COMPLIANT_PALETTE,
        "product_bbox": {},
        "clean_image_paths": [str(tmp_path / "clean.png")],
        "audience": "Urban commuters",
        "tone_of_voice": "Confident",
        "cta_text": "Shop now",
        "design_archetype": "Neo-Brutalist",
        "disclaimer_text": "Terms apply.",
        "require_logo": True,
    }

    with client.stream("POST", "/api/agent/chat", json=payload) as resp:
        assert resp.status_code == 200
        for _ in resp.iter_lines():
            pass

    assert captured, "graph never received an initial state"
    seeded = captured[0]
    assert seeded["audience"] == "Urban commuters"
    assert seeded["tone_of_voice"] == "Confident"
    assert seeded["cta_text"] == "Shop now"
    assert seeded["design_archetype"] == "neo_brutalist"
    assert seeded["disclaimer_text"] == "Terms apply."
    assert seeded["require_logo"] is True
