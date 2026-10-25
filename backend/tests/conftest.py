"""Shared pytest configuration and fixtures for the CLEO backend suite.

Environment isolation happens at import time, *before* any ``app.*`` module is
imported, because several modules read configuration from the environment at
import (``app.db.engine`` -> CLEO_DATA_DIR / CLEO_DATABASE_URL).

The Canva Connect integration is parked out of the active tree (Pawan,
2026-10-17); its pristine conftest lives in ``_parked/canva/backend/tests/``.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# --- environment isolation (must precede app imports) ----------------------

_SESSION_TMP = tempfile.mkdtemp(prefix="cleo_tests_")

os.environ["CLEO_DATA_DIR"] = _SESSION_TMP
os.environ["CLEO_DATABASE_URL"] = (
    "sqlite:///" + os.path.join(_SESSION_TMP, "test.db").replace("\\", "/")
)
os.environ.pop("CLEO_API_KEY", None)
os.environ.pop("GEMINI_API_KEY", None)
os.environ["CLEO_MATTING_MODEL"] = "u2net"

# --- app imports (safe: environment is fixed above) ------------------------

from app.db.engine import init_db  # noqa: E402
from app.main import app  # noqa: E402


def pytest_configure(config):
    """Register the render-v2 markers (ARCHITECTURE-render-v2.md §9)."""
    config.addinivalue_line(
        "markers",
        "engine_seam: render-engine seam tests (browser-free unless CLEO_HTML_RENDER=1)",
    )
    config.addinivalue_line(
        "markers",
        "html_render: requires a real headless Chromium; set CLEO_HTML_RENDER=1 to run",
    )


@pytest.fixture(scope="session", autouse=True)
def _schema():
    init_db()
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def renders_dir(tmp_path, monkeypatch):
    """A fresh render directory, wired into every module that binds one."""
    import app.agents.canvas_builder as canvas_builder
    import app.api.routes as routes

    target = tmp_path / "renders"
    target.mkdir()
    monkeypatch.setattr(routes, "RENDER_DIR", str(target))
    monkeypatch.setattr(canvas_builder, "RENDER_DIR", str(target))
    return target
