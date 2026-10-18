"""Publish pipeline: validation gates + job lifecycle (routes_canva + pipeline)."""

from __future__ import annotations

import httpx
import pytest

from canva_fakes import CANVA_BASE, canva_mock, design_response, make_run, mock_full_publish


def _publish(client, **body):
    payload = {"run_id": "run_test_1", "formats": ["1:1"]}
    payload.update(body)
    return client.post("/api/canva/publish", json=payload)


def _job(client, job_id):
    return client.get(f"/api/canva/publish/{job_id}")


def test_publish_rejects_unsupported_format(client, renders_dir):
    make_run(renders_dir)
    response = _publish(client, formats=["2:3"])
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_format"


def test_publish_rejects_unsupported_strategy(client, renders_dir):
    make_run(renders_dir)
    response = _publish(client, strategy="autofill")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_strategy"


def test_publish_404_when_run_has_no_renders(client, renders_dir):
    response = _publish(client, run_id="does-not-exist")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "run_not_found"


def test_publish_409_when_run_not_approved(client, renders_dir):
    make_run(renders_dir, approved=False)
    response = _publish(client)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "not_approved"


def test_publish_allow_unapproved_overrides_gate(client, renders_dir, connect):
    make_run(renders_dir, approved=False)
    connect()
    with canva_mock() as mock:
        mock_full_publish(mock)
        response = _publish(client, allow_unapproved=True)
        assert response.status_code == 202
        job = _job(client, response.json()["job_id"]).json()
    assert job["status"] == "completed"


def test_publish_happy_path_completes(client, renders_dir, connect):
    make_run(renders_dir)
    connect()
    with canva_mock() as mock:
        mock_full_publish(mock, design_id="DsgABC")
        response = _publish(client)
        assert response.status_code == 202
        assert response.json()["status"] == "running"
        job = _job(client, response.json()["job_id"]).json()

    assert job["status"] == "completed"
    assert job["run_id"] == "run_test_1"
    assert len(job["results"]) == 1
    result = job["results"][0]
    assert result["status"] == "success"
    assert result["format"] == "1:1"
    assert result["design_id"] == "DsgABC"
    assert result["design_url"] == "https://www.canva.com/design/DsgABC/edit"


def test_publish_is_partial_when_a_requested_format_has_no_render(client, renders_dir, connect):
    make_run(renders_dir, present=("1:1",))
    connect()
    with canva_mock() as mock:
        mock_full_publish(mock)
        response = _publish(client, formats=["1:1", "9:16"])
        job = _job(client, response.json()["job_id"]).json()

    assert job["status"] == "partial"
    by_format = {r["format"]: r["status"] for r in job["results"]}
    assert by_format == {"1:1": "success", "9:16": "failed"}


def test_publish_defaults_to_all_formats_when_omitted(client, renders_dir, connect):
    make_run(renders_dir)
    connect()
    with canva_mock() as mock:
        mock_full_publish(mock)
        # ``formats`` omitted -> PublishRequest default (all four); modification NOTE:
        # routes use ``req.formats or list(PUBLISH_FORMATS)``.
        response = client.post("/api/canva/publish", json={"run_id": "run_test_1"})
        job = _job(client, response.json()["job_id"]).json()

    assert job["status"] == "completed"
    assert {r["format"] for r in job["results"]} == {"1:1", "9:16", "16:9", "A4"}


def test_publish_fails_with_token_expired_without_connection(client, renders_dir):
    make_run(renders_dir)
    response = _publish(client)
    assert response.status_code == 202
    job = _job(client, response.json()["job_id"]).json()
    assert job["status"] == "failed"
    assert job["error"]["code"] == "token_expired"


def test_publish_fails_when_canva_upload_errors(client, renders_dir, connect):
    make_run(renders_dir)
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/asset-uploads").mock(
            return_value=httpx.Response(500, json={"message": "kaboom"})
        )
        response = _publish(client)
        job = _job(client, response.json()["job_id"]).json()

    assert job["status"] == "failed"
    assert job["error"]["code"] == "canva_unreachable"


def test_publish_tolerates_clean_product_upload_failure(client, renders_dir, connect):
    """REQ-8.3: the clean-image upload is best-effort; the render still publishes."""
    make_run(renders_dir, clean=True)
    connect()
    with canva_mock() as mock:
        mock.post(f"{CANVA_BASE}/asset-uploads").mock(
            side_effect=[
                httpx.Response(500, json={"message": "clean upload failed"}),
                httpx.Response(
                    200, json={"job": {"id": "upload-job-1", "status": "in_progress"}}
                ),
            ]
        )
        mock.get(f"{CANVA_BASE}/asset-uploads/upload-job-1").mock(
            return_value=httpx.Response(
                200,
                json={"job": {"id": "upload-job-1", "status": "success", "asset": {"id": "a1"}}},
            )
        )
        mock.post(f"{CANVA_BASE}/designs").mock(
            return_value=httpx.Response(200, json=design_response())
        )
        response = _publish(client)
        job = _job(client, response.json()["job_id"]).json()

    assert job["status"] == "completed"
    assert job["results"][0]["status"] == "success"
    assert job["results"][0]["clean_product_asset_id"] is None


def test_unknown_publish_job_is_404(client):
    response = client.get("/api/canva/publish/nope")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "job_not_found"
