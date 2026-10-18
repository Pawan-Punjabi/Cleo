"""Shared pytest configuration and fixtures for the CLEO backend suite.

Environment isolation happens at import time, *before* any ``app.*`` module is
imported, because several modules read configuration from the environment at
import:

* ``app.db.engine``        -> CLEO_DATA_DIR / CLEO_DATABASE_URL
* ``app.canva_engine.canva_client`` -> CLEO_CANVA_POLL_INTERVAL / JOB_TIMEOUT
* ``app.api.routes_canva`` -> CLEO_FRONTEND_URL (LOCAL_FRONTEND_URL)

The suite never talks to Canva: outbound HTTP is mocked with ``respx``.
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

from cryptography.fernet import Fernet  # noqa: E402

os.environ["CLEO_CANVA_TOKEN_KEY"] = Fernet.generate_key().decode()
os.environ["CANVA_CLIENT_ID"] = "test-client-id"
os.environ["CANVA_CLIENT_SECRET"] = "test-client-secret"
os.environ["CANVA_REDIRECT_URI"] = "http://localhost:8000/api/canva/oauth/callback"
os.environ["CLEO_FRONTEND_URL"] = "http://localhost:3000"
os.environ["CLEO_CANVA_POLL_INTERVAL"] = "0"
os.environ["CLEO_CANVA_JOB_TIMEOUT"] = "10"
os.environ.pop("CLEO_API_KEY", None)
os.environ.pop("GEMINI_API_KEY", None)

# --- app imports (safe: environment is fixed above) ------------------------

from sqlalchemy import delete  # noqa: E402

from app.canva_engine import canva_oauth, export_service, token_store  # noqa: E402
from app.db.engine import get_session, init_db  # noqa: E402
from app.db.orm import CanvaConnection, PublishJob  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    init_db()
    yield


def _clear_tables() -> None:
    with get_session() as session:
        session.execute(delete(PublishJob))
        session.execute(delete(CanvaConnection))


@pytest.fixture(autouse=True)
def isolated_state():
    """Reset DB rows and in-process module globals around every test."""
    _clear_tables()
    token_store._last_auth_error = None
    token_store._last_refresh_error = None
    canva_oauth._pending_auth.clear()
    export_service._EXPORT_JOBS.clear()
    yield
    _clear_tables()
    token_store._last_auth_error = None
    token_store._last_refresh_error = None
    canva_oauth._pending_auth.clear()
    export_service._EXPORT_JOBS.clear()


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
    import app.canva_engine.publish_pipeline as publish_pipeline

    target = tmp_path / "renders"
    target.mkdir()
    monkeypatch.setattr(routes, "RENDER_DIR", str(target))
    monkeypatch.setattr(canvas_builder, "RENDER_DIR", str(target))
    monkeypatch.setattr(publish_pipeline, "RENDER_DIR", str(target))
    return target


@pytest.fixture
def connect():
    """Store a valid (not-near-expiry) Canva connection."""
    import datetime

    def _connect(
        canva_user_id: str = "user-1",
        access_token: str = "access-1",
        refresh_token: str = "refresh-1",
        expires_in: int = 3600,
        scopes=None,
    ):
        expires_at = datetime.datetime.now(datetime.timezone.utc).replace(
            tzinfo=None
        ) + datetime.timedelta(seconds=expires_in)
        token_store.store_tokens(
            canva_user_id=canva_user_id,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            scopes=scopes or ["asset:read", "asset:write", "design:content:write"],
        )

    return _connect
