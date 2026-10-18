"""Encrypted Canva token persistence + proactive refresh.

Fernet key comes from ``CLEO_CANVA_TOKEN_KEY`` (REQ-8.1 AC3: server-side only,
never logged, never in URLs). When that env var is absent a key is created once
at ``backend/data/.cleo_token_key`` (0600) so the app boots in local dev — this
is a documented facilitation, not a production path; the blueprint's security
model is env-based.
"""

from __future__ import annotations

import datetime
import os
import threading
import uuid
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.canva_engine.canva_client import CanvaAPIError, CanvaClient
from app.canva_engine.canva_models import CanvaTokenSet
from app.canva_engine.canva_oauth import refresh_access_token
from app.db.engine import DATA_DIR, get_session
from app.db.orm import CanvaConnection, utcnow

REFRESH_SKEW_SECONDS = 300  # refresh at T-5min

_DEV_KEY_PATH = os.path.join(DATA_DIR, ".cleo_token_key")
_key_lock = threading.Lock()

# In-process authorization outcome for the `status` endpoint (access_denied state).
_last_auth_error: Optional[str] = None
_last_refresh_error: Optional[str] = None


# -- Fernet key resolution --------------------------------------------------

def _load_or_create_dev_key() -> bytes:
    with _key_lock:
        if os.path.exists(_DEV_KEY_PATH):
            with open(_DEV_KEY_PATH, "rb") as handle:
                return handle.read().strip()
        key = Fernet.generate_key()
        with open(_DEV_KEY_PATH, "wb") as handle:
            handle.write(key)
        try:
            os.chmod(_DEV_KEY_PATH, 0o600)
        except OSError:
            pass
        return key


def _get_fernet() -> Fernet:
    key = os.getenv("CLEO_CANVA_TOKEN_KEY")
    if key:
        key_bytes = key.encode("utf-8") if isinstance(key, str) else key
    else:
        key_bytes = _load_or_create_dev_key()
    try:
        return Fernet(key_bytes)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "CLEO_CANVA_TOKEN_KEY is not a valid Fernet key. Generate one with "
            "`python -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\"`."
        ) from exc


def _encrypt(value: str) -> str:
    return _get_fernet().encrypt(value.encode("utf-8")).decode("ascii")


def _decrypt(value: str) -> str:
    return _get_fernet().decrypt(value.encode("ascii")).decode("utf-8")


# -- auth outcome markers (for the status endpoint) -------------------------

def mark_auth_error(code: Optional[str]) -> None:
    global _last_auth_error
    _last_auth_error = code


def _mark_refresh_error(message: Optional[str]) -> None:
    global _last_refresh_error
    _last_refresh_error = message


# -- CRUD -------------------------------------------------------------------

def _single_row(session) -> Optional[CanvaConnection]:
    return session.scalars(select(CanvaConnection).limit(1)).first()


def _to_token_set(row: CanvaConnection) -> CanvaTokenSet:
    return CanvaTokenSet(
        access_token=_decrypt(row.access_token_enc),
        refresh_token=_decrypt(row.refresh_token_enc),
        expires_at=row.expires_at or utcnow(),
        scopes=row.scopes.split() if row.scopes else [],
        canva_user_id=row.canva_user_id,
    )


def store_tokens(
    *,
    canva_user_id: str,
    access_token: str,
    refresh_token: str,
    expires_at: datetime.datetime,
    scopes: Optional[list[str]] = None,
) -> None:
    """Insert or update the single connection row with freshly encrypted tokens."""
    with get_session() as session:
        row = session.scalars(
            select(CanvaConnection).where(CanvaConnection.canva_user_id == canva_user_id)
        ).first()
        if row is None:
            row = session.scalars(select(CanvaConnection).limit(1)).first()
        if row is None:
            row = CanvaConnection(
                id=f"cnv_{uuid.uuid4().hex[:12]}",
                canva_user_id=canva_user_id,
                access_token_enc="",
                refresh_token_enc="",
            )
            session.add(row)
        row.canva_user_id = canva_user_id
        row.access_token_enc = _encrypt(access_token)
        row.refresh_token_enc = _encrypt(refresh_token)
        row.expires_at = expires_at
        row.scopes = " ".join(scopes or [])
        row.updated_at = utcnow()
    mark_auth_error(None)


def store_tokens_from_response(canva_user_id: str, token_response: dict) -> CanvaTokenSet:
    """Persist a Canva token-endpoint response (code exchange or refresh)."""
    access_token = token_response["access_token"]
    refresh_token = token_response.get("refresh_token")
    if not refresh_token:
        raise CanvaAPIError(
            "canva_api_error", "Canva did not return a refresh token; cannot connect."
        )
    expires_in = int(token_response.get("expires_in", 14400) or 14400)
    expires_at = utcnow() + datetime.timedelta(seconds=expires_in)
    scope_str = token_response.get("scope", "")
    scopes = scope_str.split() if isinstance(scope_str, str) else list(scope_str or [])
    store_tokens(
        canva_user_id=canva_user_id,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        scopes=scopes,
    )
    return CanvaTokenSet(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        scopes=scopes,
        canva_user_id=canva_user_id,
    )


def delete_connection() -> Optional[str]:
    """Delete the stored connection; return the encrypted refresh token if any."""
    with get_session() as session:
        row = _single_row(session)
        if row is None:
            return None
        enc_refresh = row.refresh_token_enc
        session.delete(row)
    mark_auth_error(None)
    return enc_refresh


def get_connection() -> Optional[CanvaConnection]:
    with get_session() as session:
        row = _single_row(session)
        if row is None:
            return None
        # Detach a plain copy of the scalar fields we need.
        return CanvaConnection(
            id=row.id,
            canva_user_id=row.canva_user_id,
            access_token_enc=row.access_token_enc,
            refresh_token_enc=row.refresh_token_enc,
            expires_at=row.expires_at,
            scopes=row.scopes,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


# -- validity + refresh -----------------------------------------------------

def _needs_refresh(expires_at: Optional[datetime.datetime]) -> bool:
    if expires_at is None:
        return True
    return expires_at - utcnow() <= datetime.timedelta(seconds=REFRESH_SKEW_SECONDS)


async def get_valid_tokens(client: Optional[CanvaClient] = None) -> Optional[CanvaTokenSet]:
    """Return usable tokens, refreshing proactively. ``None`` if disconnected/expired."""
    row = get_connection()
    if row is None:
        return None

    try:
        tokens = _to_token_set(row)
    except (InvalidToken, ValueError):
        mark_auth_error("token_expired")
        return None

    if not _needs_refresh(tokens.expires_at):
        return tokens

    # Proactive refresh at T-5min. Refresh tokens are single-use: persist the new one.
    try:
        response = await refresh_access_token(tokens.refresh_token, client=client)
    except CanvaAPIError as exc:
        _mark_refresh_error(exc.message)
        mark_auth_error("token_expired")
        return None

    refreshed = store_tokens_from_response(tokens.canva_user_id, response)
    _mark_refresh_error(None)
    return refreshed


# -- status -----------------------------------------------------------------

async def get_status(client: Optional[CanvaClient] = None) -> dict:
    row = get_connection()
    if row is None:
        state = _last_auth_error or "not_connected"
        return {
            "connected": False,
            "state": state,
            "canva_user_id": None,
            "scopes": [],
            "expires_at": None,
        }

    tokens = await get_valid_tokens(client=client)
    if tokens is None:
        return {
            "connected": False,
            "state": "token_expired",
            "canva_user_id": row.canva_user_id,
            "scopes": row.scopes.split() if row.scopes else [],
            "expires_at": _iso_z(row.expires_at),
        }
    return {
        "connected": True,
        "state": "connected",
        "canva_user_id": tokens.canva_user_id,
        "scopes": tokens.scopes,
        "expires_at": _iso_z(tokens.expires_at),
    }


def _iso_z(value: Optional[datetime.datetime]) -> Optional[str]:
    if value is None:
        return None
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")
