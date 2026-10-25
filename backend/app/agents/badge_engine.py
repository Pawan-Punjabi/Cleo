"""EP-16: Rule-Driven Badge Engine & Price Block (Agent 2 Art Director).

Deterministic compute for ``docs/PRD-v1.md`` EP-16 (REQ-16.1/16.2/16.3), binding
the ruling in ``docs/DECISIONS-ep16-18-design.md`` (OQ-1/OQ-3):

- **Taxonomy** (REQ-16.1 AC1): exactly one badge from
  ``{sale, new, pre-order, sold-out, bestseller, limited, custom}``.
- **Priority resolver** (REQ-16.1 AC2): fixed order, first match wins —
  ``sold-out > pre-order > sale > new > bestseller > limited > custom``.
- **Saving calculator** (REQ-16.2): ``round_down((1 - now/was) * 100)`` — it
  never rounds up and never overstates; a percentage is never computed from a
  guessed/unknown original price. Absent/invalid original → falls back cleanly
  to the per-angle ``discount_tag`` (AC3).
- **Binding** (REQ-16.1 AC3, OQ-3): the resolved claim is written to the
  EXISTING ``variant_spec.discount_tag`` and **clamped** (not rejected) to
  ≤ 25 chars. ``badge_kind`` / ``price_was`` / ``price_now`` are optional,
  additive keys (R6) — never required to render.
- **Offline** (REQ-16.1 AC5): pure integer/float arithmetic, no LLM call, zero
  crashes, zero empty badges.

The engine never adds a ``manifest.json`` key, a ``slot.type`` value or a
``canvas_layouts`` element kind. The was/now pair reaches the template only
through the existing injected custom-property channel
(``--price-now`` / ``--price-was`` / ``--price-claim``; the ``--disclaimer-text``
precedent) written by ``app.render.chromium.compose_html``.
"""

from __future__ import annotations

import logging
import math
import re

logger = logging.getLogger(__name__)

# REQ-16.1 AC1 — the bounded taxonomy.
BADGE_KINDS = (
    "sale",
    "new",
    "pre-order",
    "sold-out",
    "bestseller",
    "limited",
    "custom",
)

# REQ-16.1 AC2 — fixed priority order, first match wins. Exact product decision.
BADGE_PRIORITY = (
    "sold-out",
    "pre-order",
    "sale",
    "new",
    "bestseller",
    "limited",
    "custom",
)

# REQ-16.1 AC3 / REQ-3.1 AC3 — the discount_tag authoring bound (clamped).
CLAIM_LIMIT = 25

# Fixed one-word claims for the taxonomy kinds that carry no numeric offer.
_FIXED_CLAIMS = {
    "new": "NEW",
    "pre-order": "PRE-ORDER",
    "sold-out": "SOLD OUT",
    "bestseller": "BESTSELLER",
    "limited": "LIMITED",
}

# Final non-empty guard for the custom/no-signal path (never an empty badge).
_DEFAULT_CLAIM = "OFFER"

# campaign_goal → badge signal (REQ-15.1 enum: awareness|conversion|launch|clearance).
_GOAL_SIGNALS = {
    "clearance": ("sale",),
    "launch": ("new",),
}

# Region (ISO 3166-1 alpha-2) → currency symbol. Optional; absent → plain number.
_REGION_SYMBOLS = {
    "US": "$", "GB": "£", "IN": "₹", "DE": "€", "FR": "€", "ES": "€", "IT": "€",
    "NL": "€", "JP": "¥", "CN": "¥", "AU": "A$", "CA": "C$", "BR": "R$",
}


def clamp_claim(value: str, limit: int = CLAIM_LIMIT) -> str:
    """REQ-16.1 AC3: bounded copy is clamped, never rejected."""
    return str(value or "").strip()[:limit].rstrip()


def resolve_badge(applicable) -> str:
    """REQ-16.1 AC2: deterministic priority resolver, first match wins.

    ``applicable`` is the set of badges whose conditions hold. The fixed
    :data:`BADGE_PRIORITY` order breaks every tie; an empty set resolves to
    ``custom`` (today's per-angle ``discount_tag`` template) so the badge is
    never empty (AC5).
    """
    present = {str(kind) for kind in applicable}
    for kind in BADGE_PRIORITY:
        if kind in present:
            return kind
    return "custom"


def round_down_percent(now, was) -> int | None:
    """REQ-16.2 AC1: ``round_down((1 - now/was) * 100)``.

    Never rounds up, never overstates. Returns ``None`` when the saving cannot
    be stated truthfully: a missing/zero/negative original, a non-finite value,
    a sale price above the original, or a non-positive saving (REQ-16.2 AC2 —
    never computed from an unknown/guessed original price).
    """
    try:
        now_f = float(now)
        was_f = float(was)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(now_f) or not math.isfinite(was_f):
        return None
    if was_f <= 0 or now_f < 0 or now_f > was_f:
        return None
    percent = int(math.floor((1.0 - now_f / was_f) * 100.0))
    return percent if percent > 0 else None


def parse_price(value) -> float | None:
    """Best-effort numeric price from a number or a display string (AC4 seed).

    Handles ``"$29.99"``, ``"1,299.00"`` and ``"29,99 €"``. Returns ``None`` for
    anything that is not a finite, non-negative number.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) and number >= 0 else None

    cleaned = re.sub(r"[^0-9.,]", "", str(value)).strip()
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        head, _, tail = cleaned.partition(",")
        cleaned = f"{head}.{tail}" if len(tail) in (1, 2) else cleaned.replace(",", "")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def format_price(value, *, region: str | None = None, locale: str | None = None) -> str:
    """REQ-16.2 AC4: currency/number formatting seeded by region/locale.

    Absent a region/locale it falls back to today's plain number formatting (no
    currency symbol), so a run with no locale is unchanged.
    """
    number = parse_price(value)
    if number is None:
        return ""
    symbol = None
    if region:
        symbol = _REGION_SYMBOLS.get(str(region).strip().upper())
    text = f"{int(round(number)):,}" if abs(number - round(number)) < 1e-9 else f"{number:,.2f}"
    return f"{symbol}{text}" if symbol else text


def saving_claim(percent: int | None, *, style: str | None = None) -> str | None:
    """REQ-16.2 AC2: ``"Save 30%"`` or ``"Up to 30% off"``."""
    if percent is None:
        return None
    if (style or "").strip().lower() in ("upto", "up-to", "up_to"):
        return f"Up to {int(percent)}% off"
    return f"Save {int(percent)}%"


def derive_applicable(
    *,
    campaign_goal: str | None = None,
    discount_percent=None,
    price_was=None,
    price_now=None,
    explicit_badge: str | None = None,
    sold_out: bool = False,
    pre_order: bool = False,
    is_new: bool = False,
    is_bestseller: bool = False,
    is_limited: bool = False,
) -> set[str]:
    """Map the EP-16 signals to the applicable badge set.

    The documented inputs are ``campaign_goal`` (REQ-15.1) plus the offer
    fields ``discount_percent`` / ``price_text`` (REQ-15.4); the availability
    flags are optional additive signals and default to ``False``.
    """
    applicable: set[str] = set()
    goal = str(campaign_goal or "").strip().lower()
    applicable.update(_GOAL_SIGNALS.get(goal, ()))

    if discount_percent is not None:
        applicable.add("sale")
    if goal == "conversion" and (discount_percent is not None or price_was is not None):
        applicable.add("sale")
    if price_was is not None and price_now is not None:
        if round_down_percent(price_now, price_was) is not None:
            applicable.add("sale")

    if sold_out:
        applicable.add("sold-out")
    if pre_order:
        applicable.add("pre-order")
    if is_new:
        applicable.add("new")
    if is_bestseller:
        applicable.add("bestseller")
    if is_limited:
        applicable.add("limited")
    if explicit_badge:
        applicable.add("custom")
    return applicable


def build_badge(
    *,
    fallback_tag: str = "",
    campaign_goal: str | None = None,
    discount_percent=None,
    price_was=None,
    price_now=None,
    explicit_badge: str | None = None,
    claim_style: str | None = None,
    region: str | None = None,
    locale: str | None = None,
    sold_out: bool = False,
    pre_order: bool = False,
    is_new: bool = False,
    is_bestseller: bool = False,
    is_limited: bool = False,
) -> dict:
    """Resolve one badge + claim + optional formatted was/now pair.

    Returns ``{"badge_kind", "discount_tag"}`` plus ``price_was`` / ``price_now``
    only when the respective price is present and parseable. The claim is always
    non-empty and ≤ :data:`CLAIM_LIMIT` chars (REQ-16.1 AC3/AC5).
    """
    applicable = derive_applicable(
        campaign_goal=campaign_goal,
        discount_percent=discount_percent,
        price_was=price_was,
        price_now=price_now,
        explicit_badge=explicit_badge,
        sold_out=sold_out,
        pre_order=pre_order,
        is_new=is_new,
        is_bestseller=is_bestseller,
        is_limited=is_limited,
    )
    kind = resolve_badge(applicable)

    now_num = parse_price(price_now)
    was_num = parse_price(price_was)

    percent: int | None = None
    if isinstance(discount_percent, (int, float)) and not isinstance(discount_percent, bool):
        value = float(discount_percent)
        if math.isfinite(value) and 0 < value <= 100:
            percent = int(math.floor(value))
    if percent is None and now_num is not None and was_num is not None:
        percent = round_down_percent(now_num, was_num)

    if kind == "sale":
        claim = saving_claim(percent, style=claim_style) or "SALE"
    elif kind in _FIXED_CLAIMS:
        claim = _FIXED_CLAIMS[kind]
    elif kind == "custom" and explicit_badge:
        claim = str(explicit_badge)
    else:
        # No signal → today's per-angle discount_tag template (REQ-16.2 AC3).
        claim = str(fallback_tag or "")

    claim = clamp_claim(claim) or clamp_claim(fallback_tag) or _DEFAULT_CLAIM

    result: dict = {"badge_kind": kind, "discount_tag": claim}
    if was_num is not None:
        result["price_was"] = format_price(was_num, region=region, locale=locale)
    if now_num is not None:
        result["price_now"] = format_price(now_num, region=region, locale=locale)
    return result


def _write_badge(spec: dict, result: dict) -> None:
    """Bind the claim to the existing ``discount_tag`` + additive keys (OQ-3)."""
    spec["discount_tag"] = result["discount_tag"]
    spec["badge_kind"] = result["badge_kind"]
    spec.pop("price_was", None)
    spec.pop("price_now", None)
    if result.get("price_was"):
        spec["price_was"] = result["price_was"]
    if result.get("price_now"):
        spec["price_now"] = result["price_now"]


def apply_badge_engine(state: dict) -> dict:
    """Resolve the badge for the active variant specs + the 6-angle matrix.

    A pure function of the state's EP-16 inputs: with none present every spec
    keeps its own per-angle ``discount_tag`` (today's behavior) and gains only
    the additive ``badge_kind: "custom"``. Never raises (REQ-16.1 AC5).
    """
    kwargs = {
        "campaign_goal": state.get("campaign_goal"),
        "discount_percent": state.get("discount_percent"),
        "price_was": state.get("price_was"),
        "price_now": state.get("price_now") or state.get("price_text"),
        "explicit_badge": state.get("badge_text") or state.get("badge"),
        "claim_style": state.get("price_claim_style"),
        "region": state.get("region"),
        "locale": state.get("locale"),
        "sold_out": bool(state.get("sold_out")),
        "pre_order": bool(state.get("pre_order")),
        "is_new": bool(state.get("is_new")),
        "is_bestseller": bool(state.get("is_bestseller")),
        "is_limited": bool(state.get("is_limited")),
    }

    def _resolve(spec) -> None:
        if not isinstance(spec, dict):
            return
        try:
            result = build_badge(fallback_tag=spec.get("discount_tag", ""), **kwargs)
        except Exception as exc:  # never fails a run (AC5)
            logger.warning("Badge engine skipped for a spec: %s", exc)
            return
        _write_badge(spec, result)

    _resolve(state.get("variant_a_spec"))
    _resolve(state.get("variant_b_spec"))
    variants = state.get("variants")
    if isinstance(variants, dict):
        for spec in variants.values():
            _resolve(spec)
    return state
