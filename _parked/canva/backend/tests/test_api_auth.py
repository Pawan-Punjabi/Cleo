"""require_api_key gate (routes_canva.py) — no-op until CLEO_API_KEY is set."""

from __future__ import annotations


def test_root_reports_online(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "online"


def test_canva_status_is_open_when_no_api_key_configured(client):
    response = client.get("/api/canva/status")
    assert response.status_code == 200
    body = response.json()
    assert body["connected"] is False
    assert body["state"] == "not_connected"


def test_canva_status_requires_key_when_configured(client, monkeypatch):
    monkeypatch.setenv("CLEO_API_KEY", "secret")
    response = client.get("/api/canva/status")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "unauthorized"


def test_canva_status_rejects_wrong_key(client, monkeypatch):
    monkeypatch.setenv("CLEO_API_KEY", "secret")
    response = client.get("/api/canva/status", headers={"X-API-Key": "nope"})
    assert response.status_code == 401


def test_canva_status_accepts_correct_key(client, monkeypatch):
    monkeypatch.setenv("CLEO_API_KEY", "secret")
    response = client.get("/api/canva/status", headers={"X-API-Key": "secret"})
    assert response.status_code == 200


def test_every_canva_route_is_gated_when_key_is_set(client, monkeypatch):
    monkeypatch.setenv("CLEO_API_KEY", "secret")

    assert client.get("/api/canva/status").status_code == 401
    assert client.get("/api/canva/publish/any-job").status_code == 401
    assert client.get("/api/canva/export/any-job").status_code == 401
    assert client.post("/api/canva/disconnect").status_code == 401
    assert (
        client.post("/api/canva/publish", json={"run_id": "r", "formats": ["1:1"]}).status_code
        == 401
    )
    assert (
        client.post("/api/canva/export", json={"design_id": "d", "format": "png"}).status_code
        == 401
    )
