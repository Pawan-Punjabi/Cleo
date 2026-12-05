"""Tests for Phase 1 of the reference-fidelity fix: fast + hardened ingredient injection.

Verifies that the Google Flow automation:
- waits for ingredient chips to be PROCESSED (not merely visible) before
  treating the reference as attached (wrong-product bug guard),
- replaces fixed multi-second sleeps with 250ms condition polling,
- gates debug screenshots behind CLEO_FLOW_DEBUG.
"""

import contextlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.llm import google_flow
from app.llm.google_flow import (
    _create_fresh_project,
    _debug_screenshot,
    _upload_ingredient_to_prompt,
    _wait_for_flow_dashboard,
    _wait_for_ingredient_ready,
    _wait_for_prompt_box,
)


class FakeClock:
    """Controllable clock so polling deadlines can be tested without real waits."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeTimeModule:
    """Stands in for the ``time`` module inside app.llm.google_flow."""

    def __init__(self, clock: FakeClock):
        self._clock = clock

    def time(self) -> float:
        return self._clock.now

    def strftime(self, fmt: str) -> str:  # used for project titles
        return "test-time"

    def sleep(self, seconds: float) -> None:
        self._clock.advance(seconds)


class FakeFileChooserInfo:
    def __init__(self):
        self.value = SimpleNamespace(set_files=lambda files: None)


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
    """Minimal Playwright-page stand-in keyed on selector substrings."""

    def __init__(self, visible=None, eval_results=None, url="https://flow.google.com/"):
        self.visible = visible or {}  # substring -> bool
        self.eval_results = list(eval_results or [])
        self.url = url
        self.clicks = []
        self.sleeps = []
        self.screenshots = []
        self.goto_calls = []
        self.evaluate_calls = []
        self.keyboard = SimpleNamespace(press=lambda key: self.clicks.append(f"<key:{key}>"))
        self.clock = FakeClock()

    # --- Playwright surface used by the helpers under test --------------- #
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
        if self.eval_results:
            item = self.eval_results.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return {"present": False, "ready": False}

    def expect_file_chooser(self, timeout: int = 0):
        return contextlib.nullcontext(FakeFileChooserInfo())

    def goto(self, url, **kwargs):
        self.goto_calls.append(url)

    def wait_for_url(self, pattern, timeout: int = 0):
        return None

    def screenshot(self, path=None):
        self.screenshots.append(path)


@pytest.fixture
def ref_photo(tmp_path) -> str:
    """A real on-disk product photo (the helpers stat it before touching Flow)."""
    p = tmp_path / "kerala_banana_chips.png"
    Image.new("RGB", (64, 64), color=(180, 120, 30)).save(p, format="PNG")
    return str(p)


@pytest.fixture
def fast_time(monkeypatch):
    """Patches google_flow.time so poll deadlines elapse instantly."""
    clock = FakeClock()
    monkeypatch.setattr(google_flow, "time", FakeTimeModule(clock))
    return clock


def test_upload_returns_true_when_ingredient_processed(ref_photo):
    """Chip present AND processed on the first poll -> attached."""
    page = FakePage(
        visible={"Add ingredients": True, "Upload media": True, "Add to prompt": True},
        eval_results=[{"present": True, "ready": True}],
    )
    ok = _upload_ingredient_to_prompt(page, ref_photo)
    assert ok is True
    # No multi-second fixed sleeps: ready immediately means no polls at all.
    assert all(s < 1000 for s in page.sleeps)


def test_upload_fails_when_chip_never_finishes_processing(ref_photo, fast_time):
    """Regression guard for the wrong-product bug: a chip that stays in
    'loading' state must NOT count as an attached reference."""
    page = FakePage(
        visible={"Add ingredients": True, "Upload media": True, "Add to prompt": True},
        eval_results=[{"present": True, "ready": False}],  # forever loading
    )
    ok = _upload_ingredient_to_prompt(page, ref_photo)
    assert ok is False
    # The poll loop ran to its deadline in 250ms steps (no giant sleeps).
    assert page.sleeps and all(s == 250 for s in page.sleeps)


def test_upload_fails_fast_when_add_ingredients_button_missing(ref_photo):
    page = FakePage(visible={})  # nothing visible
    ok = _upload_ingredient_to_prompt(page, ref_photo)
    assert ok is False
    assert any("<key:Escape>" in c for c in page.clicks), "cleanup Escape should fire"


def test_wait_for_ingredient_ready_polls_at_250ms(fast_time):
    page = FakePage(
        eval_results=[
            {"present": True, "ready": False},
            {"present": True, "ready": False},
            {"present": True, "ready": True},
        ]
    )
    assert _wait_for_ingredient_ready(page, timeout_s=20.0) is True
    assert page.sleeps == [250, 250]
    assert len(page.evaluate_calls) == 3


def test_wait_for_prompt_box_condition_poll(fast_time):
    page = FakePage(visible={"ProseMirror": False, "flow-prompt-box": True})
    assert _wait_for_prompt_box(page, timeout_s=10.0) is True
    # First poll missed (ProseMirror False), second matched flow-prompt-box.
    assert page.sleeps == [250]


def test_wait_for_flow_dashboard_returns_on_signin_redirect(fast_time):
    page = FakePage(visible={}, url="https://accounts.google.com/signin")
    _wait_for_flow_dashboard(page, timeout_s=12.0)
    assert page.sleeps == []  # returns immediately on the redirect


def test_create_fresh_project_uses_condition_waits(fast_time):
    page = FakePage(visible={"New project": True, "Editable text": False})
    page.visible["ProseMirror"] = True
    returned = _create_fresh_project(page, title="Cleo - chips")
    assert returned == page.url
    assert not any(s >= 1000 for s in page.sleeps), "no fixed multi-second sleeps allowed"
    assert any("New project" in c for c in page.clicks)


def test_debug_screenshot_only_when_env_flag(tmp_path, monkeypatch):
    page = FakePage()
    monkeypatch.delenv("CLEO_FLOW_DEBUG", raising=False)
    monkeypatch.setenv("CLEO_GOOGLE_FLOW_PROFILE", str(tmp_path / "prof"))

    _debug_screenshot(page, "01_test")
    assert page.screenshots == []

    monkeypatch.setenv("CLEO_FLOW_DEBUG", "1")
    _debug_screenshot(page, "01_test")
    assert len(page.screenshots) == 1
    assert str(Path(page.screenshots[0])).startswith(str(tmp_path / "prof"))
