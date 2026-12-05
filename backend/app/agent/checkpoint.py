"""Turn checkpoints for cancel/resume.

A checkpoint is written after every tool step. The snapshot is sanitized:
base64 renders are stripped (they can be megabytes) and rehydrated from the
persisted ``/static/renders`` URL when a paused turn resumes.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any, Optional

from app.db.engine import get_session
from app.db.orm import AgentTurn

logger = logging.getLogger(__name__)

STATIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "static"))

_UNSERIALIZABLE = {"rendered_images", "ai_posters"}


def sanitize_state(state: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe copy of the pipeline state (no base64 image payloads)."""

    def walk(value: Any, depth: int = 0) -> Any:
        if depth > 8:
            return None
        if isinstance(value, dict):
            return {
                str(k): walk(v, depth + 1)
                for k, v in value.items()
                if str(k) not in _UNSERIALIZABLE
            }
        if isinstance(value, (list, tuple)):
            return [walk(v, depth + 1) for v in value]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return None

    return walk(dict(state or {}))


def _rehydrate_outputs(state: dict[str, Any]) -> None:
    """Reload render pixels from disk for a resumed audit."""
    rendered: dict[str, str] = {}
    for ratio, url in (state.get("rendered_image_urls") or {}).items():
        if not isinstance(url, str) or not url.startswith("/static/"):
            continue
        path = os.path.join(STATIC_DIR, url[len("/static/"):].replace("/", os.sep))
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as fh:
                rendered[ratio] = base64.b64encode(fh.read()).decode("ascii")
        except OSError:
            continue
    if rendered:
        state["rendered_images"] = rendered


def create_turn(
    turn_id: str,
    session_id: str,
    message: str,
    state: dict[str, Any],
) -> None:
    try:
        with get_session() as db:
            db.merge(
                AgentTurn(
                    turn_id=turn_id,
                    session_id=session_id,
                    status="running",
                    message=message,
                    state_json=json.dumps(sanitize_state(state), ensure_ascii=False),
                    calls_json="[]",
                    reply_json="{}",
                )
            )
    except Exception:
        logger.warning("agent turn checkpoint create failed", exc_info=True)


def save_turn(
    turn_id: str,
    *,
    status: str,
    state: dict[str, Any],
    calls: list[dict[str, Any]],
    reply: dict[str, Any],
) -> None:
    try:
        with get_session() as db:
            row = db.get(AgentTurn, turn_id)
            if row is None:
                return
            row.status = status
            row.state_json = json.dumps(sanitize_state(state), ensure_ascii=False)
            row.calls_json = json.dumps(calls or [], ensure_ascii=False)
            row.reply_json = json.dumps(reply or {}, ensure_ascii=False)
    except Exception:
        logger.warning("agent turn checkpoint save failed", exc_info=True)


def load_turn(turn_id: str) -> Optional[dict[str, Any]]:
    turn_id = (turn_id or "").strip()
    if not turn_id:
        return None
    with get_session() as db:
        row = db.get(AgentTurn, turn_id)
        if row is None:
            return None
        return {
            "turn_id": row.turn_id,
            "session_id": row.session_id,
            "status": row.status,
            "message": row.message,
            "state": _loads(row.state_json, {}),
            "calls": _loads(row.calls_json, []),
            "reply": _loads(row.reply_json, {}),
            "updated_at": row.updated_at,
        }


def latest_paused(session_id: str) -> Optional[dict[str, Any]]:
    with get_session() as db:
        row = (
            db.query(AgentTurn)
            .filter(AgentTurn.session_id == session_id, AgentTurn.status == "paused")
            .order_by(AgentTurn.updated_at.desc())
            .first()
        )
        if row is None:
            return None
        return {
            "turn_id": row.turn_id,
            "session_id": row.session_id,
            "status": row.status,
            "message": row.message,
            "state": _loads(row.state_json, {}),
            "calls": _loads(row.calls_json, []),
            "reply": _loads(row.reply_json, {}),
            "updated_at": row.updated_at,
        }


def rehydrate(turn: dict[str, Any]) -> dict[str, Any]:
    """Prepare a loaded checkpoint for the loop."""
    turn = dict(turn or {})
    state = dict(turn.get("state") or {})
    _rehydrate_outputs(state)
    turn["state"] = state
    return turn


def _loads(text: Optional[str], default: Any) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default
