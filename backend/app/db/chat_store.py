"""Chat session persistence for the studio agent (POST /api/agent/chat).

All functions are engine-backed and small on purpose. JSON columns are
``json.dumps`` text — safe parse helper ``_loads`` treats any decode failure
as missing data so a corrupt row can never 500 a chat turn.

Product-context folding rule (newer non-empty wins): a later message that
supplies ``product_name`` / ``product_description`` / ``offer_objective`` /
image refs / ``brand_id`` overwrites those keys; older keys not supplied again
survive. This keeps one session pinned to one product context while allowing
the studio's existing request fields to evolve it turn by turn.
"""

import json
import logging
import os
from typing import Any, Optional

from app.db.engine import get_session
from app.db.orm import ChatMessage, ChatSession, SessionDirective

logger = logging.getLogger(__name__)

PRODUCT_CONTEXT_KEYS = (
    "product_name",
    "product_description",
    "offer_objective",
    "raw_image_path",
    "clean_image_path",
    "raw_image_paths",
    "clean_image_paths",
    "brand_id",
)


class SessionNotFound(Exception):
    """Raised by require_session when the session_id is unknown."""


def _loads(text: Optional[str], default: Any) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _dumps(data: Any) -> Optional[str]:
    if data is None:
        return None
    return json.dumps(data, ensure_ascii=False)


def fold_product_context(existing: dict, incoming: dict) -> dict:
    """Merge newer non-empty values over the stored product context.

    Pure: two dicts in, one dict out — the talking/client schema may shrink or
    grow; only the documented PRODUCT_CONTEXT_KEYS are considered.
    """
    folded = dict(existing or {})
    for key in PRODUCT_CONTEXT_KEYS:
        value = incoming.get(key)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, list) and not value:
            continue
        folded[key] = value
    return folded


def load_session(session_id: str) -> Optional[dict]:
    """Session shape for the pipeline: id, product context, plan, null if absent."""
    session_id = (session_id or "").strip()
    if not session_id:
        return None
    with get_session() as db:
        row = db.get(ChatSession, session_id)
        if row is None:
            return None
        return {
            "session_id": row.session_id,
            "product_context": _loads(row.product_context_json, {}),
            "plan": _loads(row.plan_json, None),
        }


def require_session(session_id: str) -> dict:
    """load_session that raises SessionNotFound for a chat-turn 404."""
    state = load_session(session_id)
    if state is None:
        raise SessionNotFound("Session not found. Send a first message to start one.")
    return state


def upsert_session(
    session_id: str,
    product_context_in: Optional[dict] = None,
    product_name: str = "",
) -> dict:
    """Create-or-fold the session row; returns the same shape as load_session."""
    session_id = (session_id or "").strip()
    if not session_id:
        raise ValueError("session_id must not be blank.")
    with get_session() as db:
        row = db.get(ChatSession, session_id)
        if row is None:
            context = fold_product_context({}, product_context_in or {})
            row = ChatSession(
                session_id=session_id,
                product_context_json=_dumps(context),
                product_name=(product_name or context.get("product_name") or "").strip() or None,
            )
            db.add(row)
        else:
            existing = _loads(row.product_context_json, {})
            context = fold_product_context(existing, product_context_in or {})
            row.product_context_json = _dumps(context)
            new_name = (product_name or context.get("product_name") or "").strip()
            if new_name:
                row.product_name = new_name
        plan = _loads(row.plan_json, None)
        return {
            "session_id": session_id,
            "product_context": context,
            "plan": plan,
        }


def append_message(
    session_id: str,
    role: str,
    text: str,
    agent_key: Optional[str] = None,
    run_id: Optional[str] = None,
) -> bool:
    """Append one bubble. Silent False for unknown sessions — callers decide."""
    if not (session_id or "").strip() or not (text or "").strip():
        return False
    with get_session() as db:
        if db.get(ChatSession, session_id) is None:
            return False
        db.add(
            ChatMessage(
                session_id=session_id,
                role=role,
                agent_key=agent_key,
                text=text,
                run_id=run_id,
            )
        )
    return True


def save_plan(session_id: str, plan: Optional[dict]) -> None:
    """Replace the stored plan (None clears after auto-generation only)."""
    with get_session() as db:
        row = db.get(ChatSession, session_id)
        if row is None:
            raise SessionNotFound(f"Session {session_id} not found.")
        row.plan_json = _dumps(plan)


def append_directive(session_id: str, action: dict) -> bool:
    """Queue one card action for the session's next fresh turn."""
    if not (session_id or "").strip() or not isinstance(action, dict):
        return False
    with get_session() as db:
        if db.get(ChatSession, session_id) is None:
            return False
        db.add(
            SessionDirective(
                session_id=session_id,
                action_json=_dumps(action) or "{}",
            )
        )
    return True


def pop_directives(session_id: str, limit: int = 6) -> list[dict[str, Any]]:
    """Read-and-clear the queued card actions (oldest first) for a new turn."""
    if not (session_id or "").strip():
        return []
    with get_session() as db:
        rows = (
            db.query(SessionDirective)
            .filter(SessionDirective.session_id == session_id)
            .order_by(SessionDirective.id.asc())
            .limit(max(1, int(limit)))
            .all()
        )
        actions = [_loads(row.action_json, {}) for row in rows]
        for row in rows:
            db.delete(row)
    return [a for a in actions if isinstance(a, dict) and a]


def list_messages(session_id: str, limit: int = 100) -> list[dict]:
    """Newest-age ordered bubbles (oldest first) for UI replay / agent prompt."""
    with get_session() as db:
        rows = (
            db.query(ChatMessage)
            .filter(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.id.asc())
            .limit(max(0, int(limit)))
            .all()
        )
        return [
            {
                "role": row.role,
                "agent_key": row.agent_key,
                "text": row.text,
                "run_id": row.run_id,
                "created_at": row.created_at.isoformat(timespec="seconds"),
            }
            for row in rows
        ]
