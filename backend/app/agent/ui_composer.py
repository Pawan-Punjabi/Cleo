"""Dynamic UI composer (OpenUI-style generative UI, deterministic transport).

After the agent loop finishes its work for a turn, one live Gemini call decides
WHICH components best present the results, assembled from a small typed kit
(``app.agent.ui_cards``). The model never emits markup — only a JSON spec that
is strictly validated; anything invalid degrades to the plain text reply.

Strict guarantees, mirroring the critique loop (D-10):
- Offline (no key): zero calls, zero cards — pure no-op.
- Any Gemini/parse/validation failure: zero cards; the text reply ships alone.
- At most one composer call per turn (``MAX_COMPOSE_CALLS``).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from app.agent.ui_cards import cards_from_composer_output, kit_schema_doc
from app.llm.gemini import complete_json, is_live

logger = logging.getLogger(__name__)

MAX_COMPOSE_CALLS = 1

_COMPOSER_PROMPT = """You are the UI composer inside Cleo's studio chat. The
agent just finished a turn for the user's request. Decide which UI cards best
present the results in the chat. Cards are the visual answer; keep them tight.

{kit}

Data available for THIS turn (JSON):
{data}

Rules:
- Return {{"cards": [...]}} and nothing else. Zero to four cards.
- Only use URLs present in the data — never invent image or poster URLs.
- One card per idea; prefer 1-3 cards. Do not repeat the same data in cards.
- Give each card a short title and the right "agent" (market_intelligence,
  art_director, canvas_builder, compliance, or agent).
- Add "actions" only when they help: apply_palette for palette cards,
  use_variant for copy-variant cards, edit_artifact for audit fixes
  (payload ratio + concrete instruction), open_url for source links.
- Keep card text concise; the final text reply still carries the summary.
"""


def _clamp_json(value: Any, limit: int) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return ""
    return text[:limit]


def _recent_tool_data(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The structured extras the tools returned this turn (composer input)."""
    out: list[dict[str, Any]] = []
    for call in (calls or [])[-8:]:
        if not isinstance(call, dict):
            continue
        entry: dict[str, Any] = {
            "tool": call.get("name"),
            "status": call.get("status"),
        }
        if call.get("summary"):
            entry["summary"] = str(call.get("summary"))[:300]
        if call.get("error"):
            entry["error"] = str(call.get("error"))[:200]
        extra = call.get("extra")
        if isinstance(extra, dict) and extra:
            entry["extra"] = _clamp_json(extra, 1500)
        out.append(entry)
    return out


def build_composer_data(
    state: dict[str, Any],
    message: str,
    calls: list[dict[str, Any]],
) -> dict[str, Any]:
    """Everything the composer may reference, pre-clamped."""
    spec_a = state.get("variant_a_spec") or {}
    spec_b = state.get("variant_b_spec") or {}
    return {
        "user_request": str(message or "")[:600],
        "product": str(state.get("product_name") or "")[:120],
        "market_intelligence": _clamp_json(state.get("market_intelligence") or {}, 1200),
        "copy_variants": _clamp_json(
            {
                "A": {k: spec_a.get(k) for k in ("headline", "sub_headline", "cta_text", "badge_claim")},
                "B": {k: spec_b.get(k) for k in ("headline", "sub_headline", "cta_text", "badge_claim")},
                "active": state.get("active_variant") or "A",
            },
            1200,
        ),
        "audit": _clamp_json(state.get("compliance_report") or {}, 1200),
        "posters": [
            {
                "ratio": a.get("ratio"),
                "url": a.get("url"),
                "name": a.get("name"),
            }
            for a in (state.get("agent_artifacts") or [])
            if isinstance(a, dict) and a.get("url")
        ][:8],
        "tool_results": _recent_tool_data(calls),
        "ui_directives": _clamp_json(state.get("ui_directives") or [], 600),
    }


def compose_cards(
    state: dict[str, Any],
    message: str,
    calls: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Validated card specs for the turn; [] when offline or on any failure."""
    if not is_live():
        return []
    data = build_composer_data(state, message, calls)
    prompt = _COMPOSER_PROMPT.format(kit=kit_schema_doc(), data=json.dumps(data, ensure_ascii=False))
    try:
        parsed: Optional[dict[str, Any]] = complete_json("ui_composer", prompt)
    except Exception as exc:  # complete_json already returns None on failure
        logger.warning("UI composer failed: %s", type(exc).__name__)
        return []
    if not parsed:
        return []
    cards = cards_from_composer_output(parsed)
    if not cards:
        logger.info("UI composer produced no valid cards; text reply ships alone.")
    return cards
