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
