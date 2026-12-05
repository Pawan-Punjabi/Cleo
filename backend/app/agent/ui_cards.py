"""Generative UI card protocol (OpenUI-style, deterministic transport).

The UI composer (Gemini) proposes cards and this module validates them
strictly against a small primitive kit. Unknown or malformed specs are
dropped silently, so the chat degrades to plain text — the card layer can
never fail a turn. All validators are pure: raw dict in, sanitized dict or
``None`` out, no network, no LLM, safe offline.

The composer (``app.agent.ui_composer``) is the only producer of model
authored cards; the schemas below double as its prompt contract.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Optional

CARD_TYPES = frozenset(
    {
        "text",
        "image_gallery",
        "poster_card",
        "stat_row",
        "progress_list",
        "palette",
        "table",
        "score_checklist",
        "persona",
        "notice",
    }
)

ACTION_TYPES = frozenset(
    {
        "apply_palette",
        "use_variant",
        "edit_artifact",
        "open_url",
        "send_message",
    }
)

MAX_CARDS_PER_COMPOSE = 4
MAX_ACTIONS_PER_CARD = 4
MAX_IMAGES_PER_GALLERY = 12
MAX_ROWS_PER_TABLE = 12
MAX_ITEMS_PER_LIST = 12
MAX_SWATCHES = 12
MAX_CHECKS = 12
MAX_STATS = 6

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def _clamp_str(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _is_url(value: Any) -> bool:
    return isinstance(value, str) and bool(_URL_RE.match(value.strip()))


# --------------------------------------------------------------------------- #
# actions
# --------------------------------------------------------------------------- #

def validate_action(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    atype = str(raw.get("type") or "").strip()
    if atype not in ACTION_TYPES:
        return None
    action: dict[str, Any] = {"type": atype}
    label = _clamp_str(raw.get("label"), 80)
    if label:
        action["label"] = label
    payload = raw.get("payload")
    if isinstance(payload, dict):
        action["payload"] = _sanitize_action_payload(atype, payload)
    return action


def _sanitize_action_payload(atype: str, payload: dict[str, Any]) -> dict[str, Any]:
    if atype == "apply_palette":
        hexes = payload.get("hex") or payload.get("hexes") or []
        if isinstance(hexes, str):
            hexes = [hexes]
        clean = [h.strip().lower() for h in hexes if isinstance(h, str) and _HEX_RE.match(h.strip())]
        return {"hex": clean[:MAX_SWATCHES]}
    if atype == "use_variant":
        variant = str(payload.get("variant") or "").strip().upper()
        return {"variant": variant if variant in ("A", "B") else "A"}
    if atype == "edit_artifact":
        return {
            "ratio": _clamp_str(payload.get("ratio"), 12),
            "instruction": _clamp_str(payload.get("instruction"), 400),
        }
    if atype == "open_url":
        return {"url": payload.get("url") if _is_url(payload.get("url")) else ""}
    if atype == "send_message":
        return {"text": _clamp_str(payload.get("text"), 400)}
    return {}


def _validate_actions(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw[:MAX_ACTIONS_PER_CARD]:
        action = validate_action(item)
        if action:
            out.append(action)
    return out


# --------------------------------------------------------------------------- #
# per-type data validators
# --------------------------------------------------------------------------- #

def _validate_text(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    text = _clamp_str(data.get("text"), 2000)
    return {"text": text} if text else None


def _validate_image_gallery(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    images = data.get("images")
    if not isinstance(images, list):
        return None
    clean: list[dict[str, Any]] = []
    for item in images[:MAX_IMAGES_PER_GALLERY]:
        if not isinstance(item, dict) or not _is_url(item.get("url")):
            continue
        entry: dict[str, Any] = {"url": item["url"].strip()}
        caption = _clamp_str(item.get("caption"), 120)
        if caption:
            entry["caption"] = caption
        if _is_url(item.get("source_url")):
            entry["source_url"] = item["source_url"].strip()
        clean.append(entry)
    if not clean:
        return None
    out: dict[str, Any] = {"images": clean}
    note = _clamp_str(data.get("note"), 200)
    if note:
        out["note"] = note
    return out


def _validate_poster_card(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    if not _is_url(data.get("url")):
        return None
    out: dict[str, Any] = {"url": data["url"].strip()}
    for key, limit in (("ratio", 12), ("name", 80), ("caption", 200)):
        value = _clamp_str(data.get(key), limit)
        if value:
            out[key] = value
    return out


def _validate_stat_row(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    stats = data.get("stats")
    if not isinstance(stats, list):
        return None
    clean: list[dict[str, Any]] = []
    for item in stats[:MAX_STATS]:
        if not isinstance(item, dict):
            continue
        label = _clamp_str(item.get("label"), 60)
        value = _clamp_str(item.get("value"), 60)
        if not label or not value:
            continue
        entry: dict[str, Any] = {"label": label, "value": value}
        hint = _clamp_str(item.get("hint"), 120)
        if hint:
            entry["hint"] = hint
        clean.append(entry)
    return {"stats": clean} if clean else None


def _validate_progress_list(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    items = data.get("items")
    if not isinstance(items, list):
        return None
    clean: list[dict[str, Any]] = []
    for item in items[:MAX_ITEMS_PER_LIST]:
        if not isinstance(item, dict):
            continue
        label = _clamp_str(item.get("label"), 80)
        status = str(item.get("status") or "").strip()
        if status not in ("pending", "running", "done", "failed"):
            status = "pending"
        if not label:
            continue
        entry: dict[str, Any] = {"label": label, "status": status}
        hint = _clamp_str(item.get("hint"), 120)
        if hint:
            entry["hint"] = hint
        clean.append(entry)
    return {"items": clean} if clean else None


def _validate_palette(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    swatches = data.get("swatches")
    if not isinstance(swatches, list):
        return None
    clean: list[dict[str, Any]] = []
    for item in swatches[:MAX_SWATCHES]:
        if isinstance(item, str):
            hex_value, label = item, ""
        elif isinstance(item, dict):
            hex_value, label = item.get("hex"), item.get("label")
        else:
            continue
        hex_value = str(hex_value or "").strip().lower()
        if not _HEX_RE.match(hex_value):
            continue
        entry: dict[str, Any] = {"hex": hex_value}
        label = _clamp_str(label, 40)
        if label:
            entry["label"] = label
        clean.append(entry)
    if not clean:
        return None
    out: dict[str, Any] = {"swatches": clean}
    note = _clamp_str(data.get("note"), 200)
    if note:
        out["note"] = note
    return out


def _validate_table(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    columns = data.get("columns")
    rows = data.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        return None
    clean_columns = [_clamp_str(c, 40) for c in columns[:8]]
    clean_columns = [c for c in clean_columns if c]
    if not clean_columns:
        return None
    clean_rows: list[list[str]] = []
    for row in rows[:MAX_ROWS_PER_TABLE]:
        if not isinstance(row, list):
            continue
        clean_rows.append([_clamp_str(cell, 80) for cell in row[: len(clean_columns)]])
    return {"columns": clean_columns, "rows": clean_rows}


def _validate_score_checklist(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    checks = data.get("checks")
    if not isinstance(checks, list):
        return None
    clean: list[dict[str, Any]] = []
    for item in checks[:MAX_CHECKS]:
        if not isinstance(item, dict):
            continue
        label = _clamp_str(item.get("label"), 80)
        if not label:
            continue
        entry: dict[str, Any] = {"label": label, "pass": bool(item.get("pass"))}
        detail = _clamp_str(item.get("detail"), 160)
        if detail:
            entry["detail"] = detail
        clean.append(entry)
    if not clean:
        return None
    out: dict[str, Any] = {"checks": clean}
    try:
        score = float(data.get("score"))
    except (TypeError, ValueError):
        score = None
    if score is not None:
        out["score"] = max(0.0, min(100.0, round(score, 1)))
    verdict = _clamp_str(data.get("verdict"), 200)
    if verdict:
        out["verdict"] = verdict
    return out


def _validate_persona(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    name = _clamp_str(data.get("name"), 60)
    if not name:
        return None
    out: dict[str, Any] = {"name": name}
    subtitle = _clamp_str(data.get("subtitle"), 120)
    if subtitle:
        out["subtitle"] = subtitle
    traits = data.get("traits")
    if isinstance(traits, list):
        clean_traits = [_clamp_str(t, 80) for t in traits[:8]]
        out["traits"] = [t for t in clean_traits if t]
    quote = _clamp_str(data.get("quote"), 200)
    if quote:
        out["quote"] = quote
    return out


def _validate_notice(data: dict[str, Any]) -> Optional[dict[str, Any]]:
    text = _clamp_str(data.get("text"), 300)
    if not text:
        return None
    level = str(data.get("level") or "info").strip()
    if level not in ("info", "warn", "error"):
        level = "info"
    return {"level": level, "text": text}


_DATA_VALIDATORS = {
    "text": _validate_text,
    "image_gallery": _validate_image_gallery,
    "poster_card": _validate_poster_card,
    "stat_row": _validate_stat_row,
    "progress_list": _validate_progress_list,
    "palette": _validate_palette,
    "table": _validate_table,
    "score_checklist": _validate_score_checklist,
    "persona": _validate_persona,
    "notice": _validate_notice,
}


# --------------------------------------------------------------------------- #
# card envelope
# --------------------------------------------------------------------------- #

def new_card_id() -> str:
    return f"card_{uuid.uuid4().hex[:10]}"


def validate_card(raw: Any) -> Optional[dict[str, Any]]:
    """Sanitize one composer card; ``None`` when it cannot be shown."""
    if not isinstance(raw, dict):
        return None
    ctype = str(raw.get("type") or "").strip()
    if ctype not in CARD_TYPES:
        return None
    data = raw.get("data")
    if not isinstance(data, dict):
        return None
    clean_data = _DATA_VALIDATORS[ctype](data)
    if clean_data is None:
        return None
    card: dict[str, Any] = {
        "id": _clamp_str(raw.get("id"), 64) or new_card_id(),
        "type": ctype,
        "agent": _clamp_str(raw.get("agent"), 40) or "agent",
        "title": _clamp_str(raw.get("title"), 120),
        "status": "done",
        "data": clean_data,
    }
    actions = _validate_actions(raw.get("actions"))
    if actions:
        card["actions"] = actions
    return card


def cards_from_composer_output(parsed: Any) -> list[dict[str, Any]]:
    """Validate the composer's JSON: ``{"cards": [...]}`` → sanitized cards."""
    if not isinstance(parsed, dict):
        return []
    raw_cards = parsed.get("cards")
    if not isinstance(raw_cards, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_cards[:MAX_CARDS_PER_COMPOSE]:
        card = validate_card(raw)
        if card is None or card["id"] in seen:
            continue
        seen.add(card["id"])
        out.append(card)
    return out


# --------------------------------------------------------------------------- #
# composer prompt contract
# --------------------------------------------------------------------------- #

def kit_schema_doc() -> str:
    """Compact schema reference injected into the composer prompt."""
    return """Component kit (type → data schema):
- text: {"text": string} — markdown allowed, max ~600 chars.
- image_gallery: {"images": [{"url": https url, "caption"?, "source_url"?}], "note"?} — 1-12 images.
- poster_card: {"url": https url, "ratio"?, "name"?, "caption"?} — one rendered poster.
- stat_row: {"stats": [{"label", "value", "hint"?}]} — up to 6 key metrics.
- progress_list: {"items": [{"label", "status": pending|running|done|failed, "hint"?}]}.
- palette: {"swatches": [{"hex": "#rrggbb", "label"?}], "note"?} — 2-12 swatches.
- table: {"columns": [string], "rows": [[string]]} — max 8 columns, 12 rows.
- score_checklist: {"score"?: 0-100, "verdict"?: string, "checks": [{"label", "pass": bool, "detail"?}]}.
- persona: {"name", "subtitle"?, "traits"?: [string], "quote"?} — the target audience.
- notice: {"level": info|warn|error, "text"}.

Card envelope: {"id"?: string, "type", "agent"?: string, "title"?: string, "data": {...}, "actions"?: [...]}.
Actions: {"type": "apply_palette", "payload": {"hex": ["#rrggbb"]}} |
{"type": "use_variant", "payload": {"variant": "A"|"B"}} |
{"type": "edit_artifact", "payload": {"ratio": "1:1", "instruction": "..."}} |
{"type": "open_url", "payload": {"url": "https://..."}} |
{"type": "send_message", "payload": {"text": "..."}}."""
