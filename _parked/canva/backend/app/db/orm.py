"""ORM tables — exactly the two from ARCHITECTURE-v1 §5.

``canva_connections`` stores Fernet ciphertext (never plaintext tokens).
``publish_jobs`` stores a publish run's lifecycle + per-format results.
Timestamps are stored as naive UTC for consistent SQLite behaviour.
"""

import datetime
from typing import Optional

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime.datetime:
    """Current UTC time as a naive datetime (stored consistently in SQLite)."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class CanvaConnection(Base):
    __tablename__ = "canva_connections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Unique so the schema is multi-user-ready; v1 keeps a single row.
    canva_user_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    scopes: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class PublishJob(Base):
    __tablename__ = "publish_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")
    formats_json: Mapped[str] = mapped_column(Text, default="[]")
    variant: Mapped[str] = mapped_column(String(4), default="A")
    strategy: Mapped[str] = mapped_column(String(32), default="image")
    results_json: Mapped[str] = mapped_column(Text, default="[]")
    error_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )
