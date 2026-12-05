"""Tests for Google Flow session-expiry detection and fast auth failure handling."""

from __future__ import annotations

import contextlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.llm import google_flow
from app.llm.google_flow import (
    FlowAuthError,
    REAUTH_MARKER_FILENAME,
    _clear_session_expired,
    _create_fresh_project,
    _generate_image_google_flow_impl,
    _mark_session_expired,
    _wait_for_flow_dashboard,
    get_last_generation_error,
    get_last_login_error,
    is_flow_profile_initialized,
)


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeTimeModule:
    def __init__(self, clock: FakeClock):
        self._clock = clock

    def time(self) -> float:
        return self._clock.now

    def strftime(self, fmt: str) -> str:
        return "test-time"

    def sleep(self, seconds: float) -> None:
        self._clock.advance(seconds)


class FakeLocator:
    def __init__(self, page: "FakePage", selector: str):
        self.page = page
        self.selector = selector

    @property
    def first(self) -> "FakeLocator":
        return self

    def is_visible(self, timeout: int = 0) -> bool:
        return self.page.is_visible_for(self.selector)

    def click(self, force: bool = False) -> None:
        self.page.clicks.append(self.selector)


class FakePage:
    def __init__(self, visible=None, url: str = "https://flow.google.com/", clock: FakeClock | None = None):
        self.visible = visible or {}
        self.url = url
        self.clicks: list[str] = []
        self.sleeps: list[int] = []
        self.goto_calls: list[str] = []
        self.evaluate_calls: list[str] = []
        self.keyboard = SimpleNamespace(
            press=lambda key: self.clicks.append(f"<key:{key}>"),
            type=lambda text, delay=0: None,
        )
        self.clock = clock or FakeClock()

    def locator(self, selector: str) -> FakeLocator:
        return FakeLocator(self, selector)

    def is_visible_for(self, selector: str) -> bool:
        for key, val in self.visible.items():
            if key in selector:
                return val
        return False

    def wait_for_timeout(self, ms: int) -> None:
        self.sleeps.append(ms)
        self.clock.advance(ms / 1000.0)

    def evaluate(self, js, *args):
        self.evaluate_calls.append(js)
        return None

    def goto(self, url: str, **kwargs) -> None:
        self.goto_calls.append(url)

    def wait_for_url(self, pattern, timeout: int = 0) -> None:
        return None


@pytest.fixture
def isolated_profile(tmp_path, monkeypatch):
    prof = tmp_path / "flow_profile"
    prof.mkdir()
    monkeypatch.setenv("CLEO_GOOGLE_FLOW_PROFILE", str(prof))
    monkeypatch.setattr(google_flow, "_last_login_error", None)
    monkeypatch.setattr(google_flow, "_preloaded_ref_path", None)
    monkeypatch.setattr(google_flow, "_preloaded_project_url", None)
    return prof


@pytest.fixture
def fast_time(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(google_flow, "time", FakeTimeModule(clock))
    return clock


def test_wait_for_flow_dashboard_returns_fast_on_about_landing(fast_time):
    page = FakePage(
        visible={"Create with Google Flow": True},
        url="https://flow.google.com/about",
        clock=fast_time,
    )
    _wait_for_flow_dashboard(page, timeout_s=12.0)
    assert page.sleeps == []


def test_create_fresh_project_marks_expired_on_about_signin(isolated_profile, fast_time):
    (isolated_profile / ".flow_authenticated").touch()
    assert is_flow_profile_initialized() is True

    page = FakePage(
        visible={"Sign in": True, "Create with Google Flow": True},
        url="https://flow.google.com/about",
        clock=fast_time,
    )
    with pytest.raises(FlowAuthError, match="expired"):
        _create_fresh_project(page, title="Cleo - test")

    assert is_flow_profile_initialized() is False
    assert (isolated_profile / REAUTH_MARKER_FILENAME).exists()
    assert not (isolated_profile / ".flow_authenticated").exists()
    assert "Connect Flow" in (get_last_login_error() or "")


def test_create_fresh_project_marks_expired_after_about_create_redirects_to_signin(isolated_profile, fast_time):
    (isolated_profile / ".flow_authenticated").touch()

    class RedirectingAboutPage(FakePage):
        def __init__(self):
            super().__init__(
                visible={"Create with Google Flow": True},
                url="https://flow.google.com/about",
                clock=fast_time,
            )

        def is_visible_for(self, selector: str) -> bool:
            if "accounts.google.com" in self.url:
                return False
            return super().is_visible_for(selector)

        def locator(self, selector: str):
            loc = super().locator(selector)
            orig_click = loc.click

            def _click(force: bool = False):
                orig_click(force=force)
                if "Create with Google Flow" in selector:
                    self.url = "https://accounts.google.com/v3/signin/confirmidentifier"

            loc.click = _click
            return loc

    page = RedirectingAboutPage()
    with pytest.raises(FlowAuthError):
        _create_fresh_project(page, title="Cleo - test")

    assert is_flow_profile_initialized() is False
    assert (isolated_profile / REAUTH_MARKER_FILENAME).exists()


def test_create_fresh_project_marks_expired_on_direct_accounts_redirect(isolated_profile, fast_time):
    (isolated_profile / ".flow_authenticated").touch()
    page = FakePage(
        visible={},
        url="https://accounts.google.com/v3/signin/confirmidentifier",
        clock=fast_time,
    )
    with pytest.raises(FlowAuthError):
        _create_fresh_project(page, title="Cleo - test")

    assert is_flow_profile_initialized() is False
    assert (isolated_profile / REAUTH_MARKER_FILENAME).exists()


def test_create_fresh_project_raises_without_hanging_when_new_project_missing(isolated_profile, fast_time):
    page = FakePage(visible={}, url="https://flow.google.com/tools/flow", clock=fast_time)
    with pytest.raises(RuntimeError, match="New project"):
        _create_fresh_project(page, title="Cleo - test")
    # Never falls through to an unguarded .click()
    assert not any("New project" in c for c in page.clicks)


def test_reauth_marker_persists_across_restarts_and_clears_on_login(isolated_profile, monkeypatch):
    # Even if .flow_authenticated exists, reauth marker forces uninitialized
    (isolated_profile / ".flow_authenticated").touch()
    assert is_flow_profile_initialized() is True

    _mark_session_expired("Session expired", profile_dir=isolated_profile)
    assert is_flow_profile_initialized() is False
    # Simulate server restart wiping in-memory _last_login_error
    monkeypatch.setattr(google_flow, "_last_login_error", None)
    assert get_last_login_error() == "Session expired"

    _clear_session_expired(isolated_profile)
    (isolated_profile / ".flow_authenticated").touch()
    assert is_flow_profile_initialized() is True
    assert get_last_login_error() is None


def test_generate_impl_fails_fast_without_playwright_when_reauth_required(isolated_profile, monkeypatch):
    import sys

    _mark_session_expired("Google Flow session expired — reconnect", profile_dir=isolated_profile)
    # Guard against launching playwright if unauthenticated
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    img = _generate_image_google_flow_impl(prompt="test poster")
    assert img is None
    assert "expired" in (get_last_generation_error() or "").lower()


def test_google_flow_status_endpoint_surfaces_reauth_error(client, isolated_profile):
    _mark_session_expired("Google Flow session expired — reconnect", profile_dir=isolated_profile)
    resp = client.get("/api/google-flow/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["initialized"] is False
    assert "expired" in data["error"].lower()
    assert "expired" in data["message"].lower()

    _clear_session_expired(isolated_profile)
    (isolated_profile / ".flow_authenticated").touch()
    resp2 = client.get("/api/google-flow/status")
    assert resp2.status_code == 200
    assert resp2.json()["initialized"] is True
    assert resp2.json()["error"] is None
