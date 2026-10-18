"""Encrypted token persistence + proactive refresh (token_store.py)."""

from __future__ import annotations

import datetime

import httpx
import pytest
from sqlalchemy import select

from app.canva_engine import token_store
from app.canva_engine.canva_client import CanvaAPIError
from app.canva_engine.token_store import _decrypt
from app.db.engine import get_session
from app.db.orm import CanvaConnection
from canva_fakes import CANVA_BASE, canva_mock, token_response


def _seed(connect, **kwargs):
    kwargs.setdefault("access_token", "access-1")
    kwargs.setdefault("refresh_token", "refresh-1")
    connect(**kwargs)


def _row() -> CanvaConnection:
    with get_session() as session:
        return session.scalars(select(CanvaConnection).limit(1)).first()


def test_tokens_are_encrypted_at_rest(connect):
    _seed(connect)
    row = _row()
    assert row.access_token_enc != "access-1"
    assert row.refresh_token_enc != "refresh-1"
    assert _decrypt(row.access_token_enc) == "access-1"
    assert _decrypt(row.refresh_token_enc) == "refresh-1"


def test_store_tokens_from_response_requires_refresh_token():
    with pytest.raises(CanvaAPIError) as exc:
        token_store.store_tokens_from_response("u1", {"access_token": "a"})
    assert exc.value.code == "canva_api_error"


async def test_fresh_tokens_do_not_trigger_refresh(connect):
    _seed(connect, expires_in=3600)
    with canva_mock() as mock:
        refresh_route = mock.post(f"{CANVA_BASE}/oauth/token").mock(
            return_value=httpx.Response(200, json=token_response(access="should-not-be-used"))
        )
        tokens = await token_store.get_valid_tokens()

    assert tokens is not None
    assert tokens.access_token == "access-1"
    assert refresh_route.call_count == 0


async def test_expiring_tokens_refresh_and_rotate_refresh_token(connect):
    _seed(connect, expires_in=100)  # within the T-5min skew
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/oauth/token").mock(
            return_value=httpx.Response(
                200, json=token_response(access="access-2", refresh="refresh-2")
            )
        )
        tokens = await token_store.get_valid_tokens()

    assert tokens is not None
    assert tokens.access_token == "access-2"
    # The single-use refresh token must be persisted.
    assert _decrypt(_row().refresh_token_enc) == "refresh-2"


async def test_refresh_failure_marks_token_expired(connect):
    _seed(connect, expires_in=100)
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/oauth/token").mock(
            return_value=httpx.Response(401, json={"message": "expired"})
        )
        assert await token_store.get_valid_tokens() is None

    assert token_store._last_auth_error == "token_expired"
    status = await token_store.get_status()
    assert status["state"] == "token_expired"


async def test_corrupt_ciphertext_is_reported_as_token_expired(connect):
    _seed(connect)
    with get_session() as session:
        row = session.scalars(select(CanvaConnection).limit(1)).first()
        row.access_token_enc = "not-a-valid-fernet-token"

    assert await token_store.get_valid_tokens() is None
    assert token_store._last_auth_error == "token_expired"


async def test_status_is_not_connected_without_a_row():
    status = await token_store.get_status()
    assert status == {
        "connected": False,
        "state": "not_connected",
        "canva_user_id": None,
        "scopes": [],
        "expires_at": None,
    }


def test_delete_connection_returns_encrypted_refresh_and_clears_row(connect):
    _seed(connect)
    enc_refresh = token_store.delete_connection()
    assert enc_refresh is not None
    assert _decrypt(enc_refresh) == "refresh-1"
    assert token_store.get_connection() is None
    assert token_store.delete_connection() is None


def test_needs_refresh_boundary():
    assert token_store._needs_refresh(None) is True
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    # Exactly at the skew boundary counts as "needs refresh".
    assert token_store._needs_refresh(now + datetime.timedelta(seconds=300)) is True
    assert token_store._needs_refresh(now + datetime.timedelta(seconds=301)) is False
