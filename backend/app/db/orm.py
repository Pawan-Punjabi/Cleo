"""ORM tables for the active generation path.

The former connection / publish tables are parked out of the active tree with
the external integration (Pawan, 2026-10-17); their pristine definitions
live in ``_parked/canva/backend/app/db/orm.py``. Timestamps are stored as
naive UTC for consistent SQLite behaviour.
"""

import datetime

from sqlalchemy import DateTime, String, Text
from typing import Optional
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime.datetime:
    """Current UTC time as a naive datetime (stored consistently in SQLite)."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class BrandKit(Base):
    """Brand Kit Vault row (REQ-9, ARCHITECTURE-v1 §8.1 ERD).

    ``id`` is the string PK ``"brand_" + uuid4().hex[:12]`` — not a UUID
    column. ``logo_path`` is the internal absolute filesystem path and is
    never serialized into a response (the API returns ``logo_url`` instead,
    assembled from the stored filename by ``routes_brand``).
    """

    __tablename__ = "brand_kits"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    brand_name: Mapped[str] = mapped_column(String(120))
    logo_path: Mapped[Optional[str]] = mapped_column(Text, default=None)
    primary_hex: Mapped[Optional[str]] = mapped_column(String(9), default=None)
    secondary_hex: Mapped[Optional[str]] = mapped_column(String(9), default=None)
    font_family_preference: Mapped[Optional[str]] = mapped_column(String(60), default=None)
    default_disclaimer: Mapped[Optional[str]] = mapped_column(Text, default=None)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class ChatSession(Base):
    """Studio-agent chat session row.

    ``session_id`` is the caller-supplied correlator from POST
    /api/agent/chat — one agent conversation per product context.
    ``product_context_json`` snapshots the newest product fields seen so a
    restart later today (or next week) resumes with the same creative
    ingredients. ``plan_json`` holds the last campaign plan the agent recorded
    (null until a turn plans one). Both JSON columns are stored as text.
    """

    __tablename__ = "chat_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    product_context_json: Mapped[Optional[str]] = mapped_column(Text, default=None)
    # Keep product identity queryable for debugging without JSON parsing.
    product_name: Mapped[Optional[str]] = mapped_column(String(160), default=None)
    plan_json: Mapped[Optional[str]] = mapped_column(Text, default=None)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class ChatMessage(Base):
    """One chat bubble.

    ``agent_key`` is null for user rows and the agent id for agent rows
    (currently "agent"). ``run_id`` links a bot reply to the run that produced
    it so artifacts can be re-read.
    """

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(8))  # "user" | "agent"
    agent_key: Mapped[Optional[str]] = mapped_column(String(40), default=None)
    text: Mapped[str] = mapped_column(Text)
    run_id: Mapped[Optional[str]] = mapped_column(String(24), default=None)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class AgentTurn(Base):
    """One resumable tool-calling agent turn (POST /api/agent/chat).

    ``status`` is running | paused | completed | error. ``state_json`` holds a
    sanitized snapshot of the pipeline state (no base64 renders), ``calls_json``
    the executed tool calls, and ``reply_json`` the thought/message trace.
    A paused turn is resumed by re-POSTing with ``resume_turn_id``; completed
    tool calls are never re-executed.
    """

    __tablename__ = "agent_turns"

    turn_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")
    message: Mapped[str] = mapped_column(Text)
    state_json: Mapped[Optional[str]] = mapped_column(Text, default=None)
    calls_json: Mapped[Optional[str]] = mapped_column(Text, default=None)
    reply_json: Mapped[Optional[str]] = mapped_column(Text, default=None)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class SessionDirective(Base):
    """One click-to-apply action from a generative-UI card (POST /api/agent/steer).

    Append-only queue per session: the next fresh turn pops all rows for its
    session into ``state["ui_directives"]`` so the agent honors card clicks
    (palette, variant switch, edit instructions). ``action_json`` is the
    validated card action (see app.agent.ui_cards.validate_action).
    """

    __tablename__ = "session_directives"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    action_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class PromptLearning(Base):
    """One learned concept outcome (design-reasoning loop, step 8).

    Append-only log: after the Vision Critic scores the active render, the
    selected concept's attribute combo + score land here. The concept stage
    later reads the TOP-SCORING combos for a category and biases the seeded
    generation toward them — advisory only (spec §4 step 8): a missing or
    broken store never fails a run.
    """

    __tablename__ = "prompt_learnings"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    category_slug: Mapped[str] = mapped_column(String(60), index=True)
    # The concept attribute combo: {"scene": ..., "camera": ..., "lighting":
    # ..., "mood": ..., "grade": ..., "zone": ...} as json text.
    attributes_json: Mapped[str] = mapped_column(Text)
    score: Mapped[float]
    run_id: Mapped[Optional[str]] = mapped_column(String(24), default=None)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
