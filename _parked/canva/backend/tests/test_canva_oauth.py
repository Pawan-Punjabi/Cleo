"""OAuth 2.0 + PKCE (canva_oauth.py) and the authorize/callback routes."""

from __future__ import annotations

import httpx
import pytest

from app.canva_engine import canva_oauth, token_store
from app.canva_engine.canva_client import CANVA_AUTHORIZE_URL
from canva_fakes import CANVA_BASE, canva_mock, token_response

# RFC 7636 Appendix B vector.
RFC_VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
RFC_CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_code_challenge_s256_matches_rfc7636_vector():
    assert canva_oauth.code_challenge_s256(RFC_VERIFIER) == RFC_CHALLENGE


def test_generate_code_verifier_is_within_rfc_bounds():
    verifier = canva_oauth.generate_code_verifier()
    assert 43 <= len(verifier) <= 128


def test_default_scopes_are_the_model_b_minimum():
    assert canva_oauth.DEFAULT_SCOPES == [
        "design:content:write",
        "design:content:read",
        "asset:write",
        "asset:read",
    ]


def test_begin_authorization_registers_state_and_builds_url():
    url, state = canva_oauth.begin_authorization(client_id="cid", redirect_uri="http://cb")
    assert state in canva_oauth._pending_auth
    assert url.startswith(CANVA_AUTHORIZE_URL)
    assert "code_challenge_method=s256" in url
    assert "response_type=code" in url
    assert "client_id=cid" in url


def test_consume_pending_auth_is_single_use():
    _, state = canva_oauth.begin_authorization(client_id="cid", redirect_uri="http://cb")
    assert canva_oauth.consume_pending_auth(state) is not None
    assert canva_oauth.consume_pending_auth(state) is None


def test_consume_pending_auth_expires_after_ttl():
    _, state = canva_oauth.begin_authorization(client_id="cid", redirect_uri="http://cb")
    canva_oauth._pending_auth[state]["created"] -= canva_oauth.PENDING_AUTH_TTL_SECONDS + 1
    assert canva_oauth.consume_pending_auth(state) is None


def test_authorize_redirects_to_canva(client):
    response = client.get("/api/canva/oauth/authorize", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"].startswith(CANVA_AUTHORIZE_URL)


def test_authorize_is_503_when_client_id_missing(client, monkeypatch):
    monkeypatch.delenv("CANVA_CLIENT_ID", raising=False)
    response = client.get("/api/canva/oauth/authorize", follow_redirects=False)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "canva_api_error"


def test_callback_access_denied_marks_state_and_redirects(client):
    response = client.get(
        "/api/canva/oauth/callback?error=access_denied", follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:3000/?canva=access_denied"
    assert token_store._last_auth_error == "access_denied"


def test_callback_missing_params_redirects_error(client):
    response = client.get("/api/canva/oauth/callback", follow_redirects=False)
    assert response.headers["location"] == "http://localhost:3000/?canva=error"


def test_callback_unknown_state_redirects_error(client):
    response = client.get(
        "/api/canva/oauth/callback?code=abc&state=unknown", follow_redirects=False
    )
    assert response.headers["location"] == "http://localhost:3000/?canva=error"


def test_callback_happy_path_connects_the_account(client):
    _url, state = canva_oauth.begin_authorization(
        client_id="cid", redirect_uri="http://cb"
    )
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/oauth/token").mock(
            return_value=httpx.Response(200, json=token_response())
        )
        mock.get(f"{CANVA_BASE}/users/me").mock(
            return_value=httpx.Response(200, json={"team_user": {"user_id": "u1"}})
        )
        response = client.get(
            f"/api/canva/oauth/callback?code=abc&state={state}", follow_redirects=False
        )

    assert response.headers["location"] == "http://localhost:3000/?canva=connected"
    status = client.get("/api/canva/status").json()
    assert status["connected"] is True
    assert status["canva_user_id"] == "u1"


def test_callback_token_exchange_failure_redirects_error(client):
    _url, state = canva_oauth.begin_authorization(
        client_id="cid", redirect_uri="http://cb"
    )
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/oauth/token").mock(
            return_value=httpx.Response(401, json={"message": "bad code"})
        )
        response = client.get(
            f"/api/canva/oauth/callback?code=abc&state={state}", follow_redirects=False
        )
    assert response.headers["location"] == "http://localhost:3000/?canva=error"
