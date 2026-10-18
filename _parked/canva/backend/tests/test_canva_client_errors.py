"""ARCHITECTURE-v1 §4.3 error taxonomy + CanvaClient HTTP error mapping."""

from __future__ import annotations

import base64

import httpx
import pytest

from app.canva_engine.canva_client import (
    CANVA_API_BASE,
    ERROR_HTTP_STATUS,
    CanvaAPIError,
    CanvaClient,
    _map_http_error,
    http_status_for_code,
)
from canva_fakes import canva_mock

EXPECTED_TABLE = {
    "token_expired": 401,
    "insufficient_scope": 403,
    "plan_restricted": 422,
    "rate_limited": 429,
    "canva_job_failed": 200,
    "access_denied": 403,
    "canva_unreachable": 502,
    "canva_api_error": 502,
}


def test_error_http_status_is_the_architecture_contract():
    assert ERROR_HTTP_STATUS == EXPECTED_TABLE


@pytest.mark.parametrize("code,expected", [*EXPECTED_TABLE.items(), ("unknown_code", 502)])
def test_http_status_for_code(code, expected):
    assert http_status_for_code(code) == expected


@pytest.mark.parametrize(
    "status,expected",
    [
        (401, "token_expired"),
        (403, "insufficient_scope"),
        (422, "plan_restricted"),
        (429, "rate_limited"),
        (500, "canva_unreachable"),
        (503, "canva_unreachable"),
        (400, "canva_api_error"),
        (409, "canva_api_error"),
    ],
)
def test_map_http_error(status, expected):
    assert _map_http_error(status) == expected


def test_canva_api_error_defaults_status_from_code():
    err = CanvaAPIError("rate_limited", "slow down")
    assert err.http_status == 429
    assert err.to_dict() == {"code": "rate_limited", "message": "slow down"}


def test_canva_api_error_explicit_status_wins():
    assert CanvaAPIError("canva_job_failed", "x", http_status=200).http_status == 200


def test_basic_auth_header_requires_credentials(monkeypatch):
    monkeypatch.delenv("CANVA_CLIENT_ID", raising=False)
    monkeypatch.delenv("CANVA_CLIENT_SECRET", raising=False)
    with pytest.raises(CanvaAPIError) as exc:
        CanvaClient(client_id="", client_secret="")._basic_auth_header()
    assert exc.value.code == "canva_api_error"


def test_basic_auth_header_encodes_id_and_secret():
    client = CanvaClient(client_id="cid", client_secret="sec")
    expected = "Basic " + base64.b64encode(b"cid:sec").decode("ascii")
    assert client._basic_auth_header() == expected


@pytest.mark.parametrize(
    "status,code",
    [
        (401, "token_expired"),
        (403, "insufficient_scope"),
        (422, "plan_restricted"),
        (429, "rate_limited"),
        (500, "canva_unreachable"),
        (400, "canva_api_error"),
    ],
)
async def test_http_status_maps_to_canonical_code(status, code):
    with canva_mock() as mock:
        mock.get(f"{CANVA_API_BASE}/users/me").mock(
            return_value=httpx.Response(status, json={"message": "m"})
        )
        with pytest.raises(CanvaAPIError) as exc:
            await CanvaClient(access_token="t").get_current_user()
    assert exc.value.code == code
    assert exc.value.http_status == status
    assert exc.value.message == "m"


async def test_network_error_maps_to_canva_unreachable():
    with canva_mock() as mock:
        mock.get(f"{CANVA_API_BASE}/users/me").mock(
            side_effect=httpx.ConnectError("boom")
        )
        with pytest.raises(CanvaAPIError) as exc:
            await CanvaClient(access_token="t").get_current_user()
    assert exc.value.code == "canva_unreachable"
    assert exc.value.http_status == 502


async def test_get_current_user_unwraps_team_user_envelope():
    with canva_mock() as mock:
        mock.get(f"{CANVA_API_BASE}/users/me").mock(
            return_value=httpx.Response(200, json={"team_user": {"user_id": "u1"}})
        )
        user = await CanvaClient(access_token="t").get_current_user()
    assert user == {"user_id": "u1"}


async def test_upload_asset_without_token_is_token_expired():
    with pytest.raises(CanvaAPIError) as exc:
        await CanvaClient().upload_asset("does-not-need-to-exist.png")
    assert exc.value.code == "token_expired"
