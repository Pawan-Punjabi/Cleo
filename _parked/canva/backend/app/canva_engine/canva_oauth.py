"""Canva OAuth 2.0 Authorization Code flow with PKCE (SHA-256).

* ``build_authorize_url`` — the URL the browser is redirected to.
* ``exchange_code`` — code + verifier -> tokens (via ``CanvaClient``).
* ``refresh_access_token`` — refresh_token -> new tokens.

Pending authorization ``state`` records are held in-process with a 10 minute
TTL (ARCHITECTURE-v1 §8). v1 is single-user/local; this is deliberately not a
third DB table (§5 fixes the schema at two tables).
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from typing import Optional
from urllib.parse import urlencode

from app.canva_engine.canva_client import CANVA_AUTHORIZE_URL, CanvaClient

# Minimum scopes for model (b). brandtemplate:* are intentionally omitted (§0).
DEFAULT_SCOPES = [
    "design:content:write",
    "design:content:read",
    "asset:write",
    "asset:read",
]

PENDING_AUTH_TTL_SECONDS = 600  # 10 minutes

# state -> {"verifier": str, "created": float}
_pending_auth: dict[str, dict] = {}


def generate_code_verifier() -> str:
    """RFC 7636 verifier: 43–128 chars from the unreserved set."""
    return secrets.token_urlsafe(64)[:128]


def code_challenge_s256(code_verifier: str) -> str:
    """S256 challenge: base64url(sha256(verifier)) with padding removed."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def get_client_id() -> Optional[str]:
    return os.getenv("CANVA_CLIENT_ID")


def get_redirect_uri() -> str:
    return os.getenv("CANVA_REDIRECT_URI", "http://localhost:8000/api/canva/oauth/callback")


def get_scopes() -> list[str]:
    raw = os.getenv("CANVA_SCOPES")
    if raw:
        return [s for s in raw.split() if s]
    return list(DEFAULT_SCOPES)


def build_authorize_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: Optional[list[str]] = None,
) -> str:
    params = {
        "code_challenge": code_challenge,
        "code_challenge_method": "s256",
        "scope": " ".join(scopes or get_scopes()),
        "response_type": "code",
        "client_id": client_id,
        "state": state,
        "redirect_uri": redirect_uri,
    }
    return f"{CANVA_AUTHORIZE_URL}?{urlencode(params)}"


def begin_authorization(
    client_id: Optional[str] = None,
    redirect_uri: Optional[str] = None,
) -> tuple[str, str]:
    """Register a pending auth and return ``(authorize_url, state)``."""
    _purge_expired()
    client_id = client_id or get_client_id()
    redirect_uri = redirect_uri or get_redirect_uri()
    verifier = generate_code_verifier()
    challenge = code_challenge_s256(verifier)
    state = secrets.token_urlsafe(32)
    _pending_auth[state] = {"verifier": verifier, "created": time.monotonic()}
    url = build_authorize_url(client_id, redirect_uri, state, challenge)
    return url, state


def consume_pending_auth(state: str) -> Optional[str]:
    """Return the stored verifier for ``state`` (once), or ``None`` if unknown/expired."""
    _purge_expired()
    record = _pending_auth.pop(state, None)
    if record is None:
        return None
    return record["verifier"]


def _purge_expired() -> None:
    cutoff = time.monotonic() - PENDING_AUTH_TTL_SECONDS
    for state in [s for s, rec in _pending_auth.items() if rec["created"] < cutoff]:
        _pending_auth.pop(state, None)


async def exchange_code(
    code: str,
    code_verifier: str,
    redirect_uri: Optional[str] = None,
    client: Optional[CanvaClient] = None,
) -> dict:
    client = client or CanvaClient()
    return await client.post_oauth_token(
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri or get_redirect_uri(),
        }
    )


async def refresh_access_token(
    refresh_token: str,
    client: Optional[CanvaClient] = None,
) -> dict:
    client = client or CanvaClient()
    return await client.post_oauth_token(
        {"grant_type": "refresh_token", "refresh_token": refresh_token}
    )
