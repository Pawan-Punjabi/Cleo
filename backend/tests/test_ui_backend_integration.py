"""Frontend <-> backend integration surface.

The Vite dev server proxies ``/api/*`` to the backend, and ``App.tsx`` probes
``GET /api/`` as a health check. No such route exists, so the UI always reports
"offline" even when the backend is healthy. Pinned as a known defect.
"""

from __future__ import annotations

import pytest


@pytest.mark.xfail(
    strict=True,
    reason="DEFECT-01: frontend probes GET /api/ for health (App.tsx) but the "
    "backend exposes no /api/ route -> UI reports offline. Remove xfail once fixed.",
)
def test_api_root_health_probe_used_by_frontend(client):
    response = client.get("/api/")
    assert response.status_code == 200


def test_backend_root_reports_online(client):
    """The real health endpoint is GET / (main.py) - the UI just doesn't use it."""
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "online"
