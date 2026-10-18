"""Export job lifecycle (export_service + routes_canva export endpoints)."""

from __future__ import annotations

import httpx
import pytest

from canva_fakes import CANVA_BASE, canva_mock


def _start(client, **body):
    payload = {"design_id": "Dsg123", "format": "png"}
    payload.update(body)
    return client.post("/api/canva/export", json=payload)


def _mock_create(mock, job_id="export-job-1"):
    mock.post(f"{CANVA_BASE}/exports").mock(
        return_value=httpx.Response(
            200, json={"job": {"id": job_id, "status": "in_progress"}}
        )
    )


def test_export_requires_a_connection(client):
    response = _start(client)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "token_expired"


def test_export_start_returns_202_and_job_id(client, connect):
    connect()
    with canva_mock() as mock:
        _mock_create(mock)
        response = _start(client)
    assert response.status_code == 202
    assert response.json() == {"job_id": "export-job-1", "status": "running"}


def test_export_status_completed_with_download_urls(client, connect):
    connect()
    with canva_mock() as mock:
        _mock_create(mock)
        started = _start(client).json()
        mock.get(f"{CANVA_BASE}/exports/{started['job_id']}").mock(
            return_value=httpx.Response(
                200,
                json={
                    "job": {
                        "id": started["job_id"],
                        "status": "success",
                        # Canva returns an array of URL strings (docs example).
                        "urls": ["https://export-download.canva.com/x.png"],
                    }
                },
            )
        )
        response = client.get(f"/api/canva/export/{started['job_id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["download_urls"] == ["https://export-download.canva.com/x.png"]


def test_export_status_running(client, connect):
    connect()
    with canva_mock() as mock:
        _mock_create(mock)
        started = _start(client).json()
        mock.get(f"{CANVA_BASE}/exports/{started['job_id']}").mock(
            return_value=httpx.Response(200, json={"job": {"id": "x", "status": "in_progress"}})
        )
        response = client.get(f"/api/canva/export/{started['job_id']}")
    assert response.json()["status"] == "running"


def test_export_license_required_maps_to_plan_restricted(client, connect):
    connect()
    with canva_mock() as mock:
        _mock_create(mock)
        started = _start(client).json()
        mock.get(f"{CANVA_BASE}/exports/{started['job_id']}").mock(
            return_value=httpx.Response(
                200,
                json={
                    "job": {
                        "id": "x",
                        "status": "failed",
                        "error": {"code": "license_required", "message": "upgrade"},
                    }
                },
            )
        )
        response = client.get(f"/api/canva/export/{started['job_id']}")
    body = response.json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "plan_restricted"


@pytest.mark.parametrize(
    "status,expected", [(401, 401), (403, 403), (422, 422), (429, 429), (500, 502)]
)
def test_export_create_error_maps_to_http_status(client, connect, status, expected):
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/exports").mock(
            return_value=httpx.Response(status, json={"message": "nope"})
        )
        response = _start(client)
    assert response.status_code == expected


def test_export_create_network_error_is_502(client, connect):
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/exports").mock(side_effect=httpx.ConnectError("boom"))
        response = _start(client)
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "canva_unreachable"


def test_export_rejects_unknown_format(client, connect):
    connect()
    response = _start(client, format="gif")
    assert response.status_code == 422
