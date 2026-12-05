"""Google Flow Web-Automation Engine for Cleo.

Automates photorealistic commercial ad poster generation via Google Flow
(https://flow.google.com/) using a persistent Chromium profile and multi-modal
reference image ingredients.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from PIL import Image

from app.llm.google_flow_dom import (
    _NEW_TILES_JS,
    _TOP_TILE_INFO_JS,
    collect_dom_fallback_candidate,
    collect_network_candidate,
    dismiss_overlays,
    fetch_tile_candidate,
    open_stealth_page,
    parse_aspect_ratio_float,
    prepare_flow_prompt,
    select_flow_aspect_ratio,
    snapshot_pre_generation,
)

logger = logging.getLogger(__name__)

DEFAULT_PROFILE_DIR = Path(__file__).resolve().parents[2] / "data" / "google_flow_profile"
TARGET_FLOW_URL = "https://flow.google.com/"
REAUTH_MARKER_FILENAME = ".flow_reauth_required"
_REAUTH_MSG = "Google Flow session expired — please click 'Connect Flow' in the header to sign in again."


class FlowAuthError(RuntimeError):
    """Raised when Google Flow redirects to sign-in or an unauthenticated landing page."""


def get_profile_dir() -> Path:
    """Returns the configured profile directory path."""
    custom = os.getenv("CLEO_GOOGLE_FLOW_PROFILE")
    p = Path(custom) if custom else DEFAULT_PROFILE_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


_login_in_progress = False
_login_lock = threading.Lock()
_generation_lock = threading.Lock()
_last_login_error: Optional[str] = None
_last_generation_error: Optional[str] = None

_preloaded_ref_path: Optional[str] = None
_preloaded_project_url: Optional[str] = None
_preload_lock = threading.Lock()
_preload_in_progress: bool = False


def get_preloaded_reference_path() -> Optional[str]:
    """Returns the absolute path of the product photo currently preloaded in Google Flow."""
    return _preloaded_ref_path


def get_last_login_error() -> Optional[str]:
    """Returns the most recent error message from a login attempt, if any."""
    if _last_login_error:
        return _last_login_error
    try:
        marker = get_profile_dir() / REAUTH_MARKER_FILENAME
        if marker.exists():
            txt = marker.read_text(encoding="utf-8").strip()
            return txt or "Google Flow session expired — please sign in again."
    except Exception:
        pass
    return None


def get_last_generation_error() -> Optional[str]:
    """Returns why the most recent Flow generation produced no image, if any."""
    return _last_generation_error


def _set_last_generation_error(message: Optional[str]) -> None:
    global _last_generation_error
    _last_generation_error = message


def is_login_in_progress() -> bool:
    """Returns True if the 1-click browser login window is currently running."""
    return _login_in_progress


def cancel_login() -> bool:
    """Cancels an in-progress login attempt; the login worker closes its browser cleanly on its own thread."""
    global _login_in_progress
    _login_in_progress = False
    logger.info("Google Flow interactive login cancel requested.")
    return True


def _mark_session_expired(
    reason: str = _REAUTH_MSG,
    profile_dir: Optional[Path] = None,
) -> None:
    """Persistently records that stored Flow cookies are no longer accepted by Google."""
    global _last_login_error, _preloaded_ref_path, _preloaded_project_url
    p = profile_dir or get_profile_dir()
    _last_login_error = reason
    _preloaded_ref_path = None
    _preloaded_project_url = None
    for fname, write in ((".flow_authenticated", False), (REAUTH_MARKER_FILENAME, True)):
        try:
            target = p / fname
            if write:
                target.write_text(reason, encoding="utf-8")
            else:
                target.unlink(missing_ok=True)
        except Exception:
            pass


def _clear_session_expired(profile_dir: Optional[Path] = None) -> None:
    """Clears the expired-session marker after a verified Google Flow sign-in."""
    global _last_login_error
    p = profile_dir or get_profile_dir()
    _last_login_error = None
    try:
        (p / REAUTH_MARKER_FILENAME).unlink(missing_ok=True)
    except Exception:
        pass


def is_flow_profile_initialized() -> bool:
    """Checks whether the persistent Google profile directory contains an active authenticated session."""
    p = get_profile_dir()
    if (p / REAUTH_MARKER_FILENAME).exists():
        return False

    cookie_paths = [
        p / "Default" / "Network" / "Cookies",
        p / "Default" / "Cookies",
    ]
    for cp in cookie_paths:
        if not cp.exists() or cp.stat().st_size < 1024:
            continue
        try:
            import sqlite3
            conn = sqlite3.connect(f"file:{cp}?mode=ro", uri=True)
            found = conn.execute(
                "SELECT 1 FROM cookies WHERE name IN ('SID', 'HSID', 'SSID', 'SAPISID', '__Secure-1PSID', '__Secure-3PSID') AND host_key LIKE ? LIMIT 1",
                ("%google%",),
            ).fetchone()
            conn.close()
            if found:
                return True
        except Exception:
            pass

    return (p / ".flow_authenticated").exists()


def _looks_profile_locked(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(k in msg for k in ("already in use", "user data directory", "processsingleton", "profile", "devtoolsactiveport"))


def _kill_stale_profile_chrome() -> int:
    """Kills orphaned Chrome processes still holding the Flow profile lock on Windows."""
    if sys.platform != "win32":
        return 0
    profile = str(get_profile_dir()).replace("'", "''")
    ps = (
        "$p = Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\""
        f" | Where-Object {{ $_.CommandLine -like '*{profile}*' }}"
        "; if ($p) { $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force };"
        " Write-Output @($p).Count } else { Write-Output 0 }"
    )
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=30)
        killed = int((out.stdout or "0").strip() or 0)
        if killed:
            logger.warning("Killed %d orphaned Flow Chrome process(es) holding the profile lock.", killed)
            time.sleep(1.5)
        return killed
    except Exception as e:
        logger.debug("Stale-Chrome cleanup skipped: %s", e)
        return 0


def _launch_flow_context(p, headless: bool = False, allow_recovery: bool = True):
    """Launches a persistent browser context configured for Google Flow interaction."""
    launch_kwargs = {
        "user_data_dir": str(get_profile_dir()),
        "headless": headless,
        "viewport": {"width": 1440, "height": 900},
        "ignore_default_args": ["--enable-automation"],
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-infobars",
        ],
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        ),
    }

    for channel_kwargs in ({"channel": "chrome"}, {}):
        try:
            ctx = p.chromium.launch_persistent_context(**channel_kwargs, **launch_kwargs)
            if channel_kwargs:
                logger.info("Launched persistent context using system Chrome channel.")
            return ctx
        except Exception as exc:
            if allow_recovery and _looks_profile_locked(exc) and _kill_stale_profile_chrome():
                try:
                    return p.chromium.launch_persistent_context(**channel_kwargs, **launch_kwargs)
                except Exception:
                    pass
            if not channel_kwargs:
                raise
            logger.info("Chrome channel unavailable (%s), falling back to bundled Chromium.", exc)


def _tab_authenticated(pg) -> tuple[bool, bool]:
    """Returns ``(saw_login_prompt, authenticated)`` for one open browser tab."""
    url = (pg.url or "").lower()
    if "accounts.google.com" in url or "/about" in url:
        return True, False
    if "flow.google.com" not in url and "labs.google" not in url:
        return False, False

    has_input = pg.locator("textarea, div[contenteditable='true'], [placeholder*='prompt' i]").first.is_visible(timeout=500)
    has_new_project = pg.locator(
        "button:has-text('New project'), a:has-text('New project'), [aria-label*='New project' i], button.new-project-button, button:has-text('Create project')"
    ).first.is_visible(timeout=400)
    has_avatar = pg.locator(
        "flow-header-user-icon, a[aria-label*='Google Account' i], button[aria-label*='Google Account' i]"
    ).first.is_visible(timeout=300)
    sign_in_visible = pg.locator("a[aria-label='Sign in'], a[href*='ServiceLogin'], button:has-text('Sign in')").first.is_visible(timeout=300)

    in_app = any(s in url for s in ("/studio", "/project", "/create"))
    authenticated = has_input or has_new_project or (not sign_in_visible and (has_avatar or in_app))
    return sign_in_visible, authenticated


def launch_interactive_login(timeout_seconds: int = 180) -> bool:
    """Launches a visible Chromium window pointing to Google Flow for 1-click login."""
    global _login_in_progress, _last_login_error
    with _login_lock:
        if _login_in_progress:
            return False
        _login_in_progress = True
        _last_login_error = None

    def _worker():
        global _login_in_progress, _last_login_error
        profile_dir = get_profile_dir()
        if not _generation_lock.acquire(timeout=10):
            _last_login_error = "Google Flow is currently busy; please wait a moment and try again."
            _login_in_progress = False
            return

        try:
            from playwright.sync_api import sync_playwright

            logger.info("Opening visible Chromium browser for 1-click Google Flow sign-in...")
            with sync_playwright() as p:
                context = _launch_flow_context(p, headless=False)
                page = open_stealth_page(context)
                try:
                    page.bring_to_front()
                    page.goto(TARGET_FLOW_URL, wait_until="domcontentloaded", timeout=25000)
                    page.wait_for_timeout(1500)
                    if "/about" in (page.url or "").lower():
                        create_btn = page.locator("button:has-text('Create with Google Flow'), a:has-text('Create with Google Flow')").first
                        if create_btn.is_visible(timeout=2000):
                            create_btn.click(force=True)
                    page.bring_to_front()
                except Exception as nav_e:
                    logger.debug("Initial login navigation note: %s", nav_e)

                logger.warning("Google Flow sign-in browser is open — complete login in Chrome (or click Cancel in header).")

                start_time = time.time()
                verified_in_browser = False
                saw_login_prompt = False

                while time.time() - start_time < timeout_seconds and _login_in_progress:
                    try:
                        open_pages = [pg for pg in list(context.pages) if not pg.is_closed()]
                        if not open_pages:
                            logger.info("Login browser window closed by user.")
                            break
                    except Exception:
                        break

                    for pg in open_pages:
                        if not _login_in_progress:
                            break
                        try:
                            saw_gate, authed = _tab_authenticated(pg)
                            saw_login_prompt = saw_login_prompt or saw_gate
                            if authed:
                                logger.info("Detected active Google Flow session! Waiting 2s to flush cookies...")
                                verified_in_browser = True
                                _clear_session_expired(profile_dir)
                                (profile_dir / ".flow_authenticated").touch()
                                time.sleep(2)
                                break
                        except Exception:
                            pass

                    if verified_in_browser:
                        break
                    for _ in range(3):
                        if not _login_in_progress:
                            break
                        time.sleep(0.5)

                try:
                    context.close()
                except Exception:
                    pass

                if verified_in_browser or is_flow_profile_initialized():
                    _clear_session_expired(profile_dir)
                    (profile_dir / ".flow_authenticated").touch()
                    logger.info("Google Flow sign-in verified and session saved.")
                elif saw_login_prompt:
                    _mark_session_expired(
                        "Google Flow sign-in was not completed — please click 'Connect Flow' to sign in.",
                        profile_dir=profile_dir,
                    )
                    logger.info("Google Flow login window closed before sign-in finished.")
                else:
                    logger.info("Google Flow browser closed without complete authentication.")
        except Exception as exc:
            _last_login_error = str(exc)
            logger.error("Error during 1-click Google Flow login: %s", exc)
        finally:
            _login_in_progress = False
            _generation_lock.release()

    threading.Thread(target=_worker, daemon=True, name="google-flow-login-worker").start()
    return True


def _debug_screenshot(page, name: str) -> None:
    """Saves a step screenshot when ``CLEO_FLOW_DEBUG=1`` (no-op otherwise)."""
    if os.getenv("CLEO_FLOW_DEBUG") != "1":
        return
    try:
        out_dir = get_profile_dir() / "flow_debug"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{name}.png"
        page.screenshot(path=str(path))
        logger.info("Flow debug screenshot saved: %s", path)
    except Exception as dbg_err:
        logger.debug("Flow debug screenshot failed: %s", dbg_err)


_INGREDIENT_STATE_JS = """() => {
    const chip = document.querySelector('flow-ingredient-chip, .reference-ingredient-chip, .prompt-ingredient-bar, flow-ingredient-bar');
    if (!chip) return { present: false, ready: false };
    const btn = chip.querySelector('button[aria-busy], .chip-container') || chip;
    const busy = btn.getAttribute && btn.getAttribute('aria-busy') === 'true';
    const loading = chip.querySelector('[class*="loading"], [class*="spinner"], [class*="progress"], [role="progressbar"]');
    return { present: true, ready: !busy && !loading };
}"""


def _wait_for_ingredient_ready(page, timeout_s: float = 20.0) -> bool:
    """Polls until the ingredient chip is present AND processed (250ms cadence)."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            state = page.evaluate(_INGREDIENT_STATE_JS)
            if state and state.get("present") and state.get("ready"):
                return True
        except Exception:
            pass
        page.wait_for_timeout(250)
    return False


def _wait_for_prompt_box(page, timeout_s: float = 10.0) -> bool:
    """Polls until Flow's prompt editor is visible."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            pb = page.locator("div.ProseMirror, div[contenteditable='true'], flow-prompt-box").first
            if pb.is_visible(timeout=250):
                return True
        except Exception:
            pass
        page.wait_for_timeout(250)
    return False


def _wait_for_flow_dashboard(page, timeout_s: float = 12.0) -> None:
    """Waits until flow.google.com is interactive OR a sign-in/landing redirect landed."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            url = (page.url or "").lower()
            if "accounts.google.com" in url:
                return
            new_btn = page.locator(
                "button:has-text('New project'), a:has-text('New project'), [aria-label*='New project' i], button.new-project-button, button:has-text('Create project')"
            ).first
            if new_btn.is_visible(timeout=250):
                return
            if "/about" in url:
                landing = page.locator(
                    "a[aria-label='Sign in'], a[href*='ServiceLogin'], button:has-text('Sign in'), button:has-text('Create with Google Flow'), a:has-text('Create with Google Flow')"
                ).first
                if landing.is_visible(timeout=250):
                    return
        except Exception:
            pass
        page.wait_for_timeout(250)


def _upload_ingredient_to_prompt(page, abs_ref_path: str) -> bool:
    """Uploads an image file to the Google Flow prompt box as an ingredient chip."""
    if not abs_ref_path or not os.path.isfile(abs_ref_path):
        logger.warning("_upload_ingredient_to_prompt: file not found at '%s'", abs_ref_path)
        return False
    abs_ref_path = str(Path(abs_ref_path).resolve())
    logger.info("Attaching product reference ingredient to Google Flow: %s", abs_ref_path)

    add_btn_selectors = (
        "button[aria-label='Add ingredients to the prompt box']",
        "flow-prompt-box button:has-text('add')",
        "flow-prompt-box button[aria-label*='add' i]",
        "button:has-text('Add ingredients')",
        "button[aria-label*='ingredient' i]",
    )

    try:
        _debug_screenshot(page, "upload_01_before_add_btn")
        add_btn = next(
            (page.locator(s).first for s in add_btn_selectors if page.locator(s).first.is_visible(timeout=1500)),
            None,
        )
        if add_btn is None:
            logger.warning("'Add ingredients' button not found on prompt box.")
            _debug_screenshot(page, "upload_FAIL_no_add_btn")
            dismiss_overlays(page)
            return False

        add_btn.click(force=True)
        page.wait_for_timeout(800)
        _debug_screenshot(page, "upload_02_after_add_btn_click")

        upload_btn = page.locator("button.sidebar-upload-btn, button:has-text('Upload media')").first
        if not upload_btn.is_visible(timeout=4000):
            logger.warning("'Upload media' button not visible in panel.")
            _debug_screenshot(page, "upload_FAIL_no_upload_btn")
            dismiss_overlays(page)
            return False

        with page.expect_file_chooser(timeout=8000) as fc_info:
            upload_btn.click(force=True)
        fc_info.value.set_files(abs_ref_path)
        logger.info("Selected reference image file; waiting for upload to complete...")
        _debug_screenshot(page, "upload_03_after_file_set")

        # Wait for 'Add to prompt' button to transition out of Angular disabled state
        btn = page.locator("button:has-text('Add to prompt'), button.detail-add-to-prompt-btn").first
        btn_ready = False
        deadline = time.time() + 25.0
        while time.time() < deadline:
            try:
                if btn.is_visible(timeout=500):
                    dis = btn.is_disabled() if hasattr(btn, "is_disabled") else False
                    aria_dis = btn.get_attribute("aria-disabled") if hasattr(btn, "get_attribute") else None
                    cls = (btn.get_attribute("class") if hasattr(btn, "get_attribute") else None) or ""
                    if not dis and aria_dis != "true" and "disabled" not in cls:
                        btn_ready = True
                        break
            except Exception:
                pass
            page.wait_for_timeout(400)

        if not btn_ready:
            logger.warning("'Add to prompt' button did not become active within 25s.")
            _debug_screenshot(page, "upload_FAIL_btn_not_enabled")
            dismiss_overlays(page)
            return False

        _debug_screenshot(page, "upload_04_before_add_to_prompt_click")
        btn.click()
        logger.info("Clicked enabled 'Add to prompt' button.")
        page.wait_for_timeout(1000)

        if _wait_for_ingredient_ready(page, timeout_s=15.0):
            _debug_screenshot(page, "upload_05_chip_ready")
            logger.info("Product reference ingredient chip attached and ready on prompt box.")
            return True

        chip_loc = page.locator(".reference-ingredient-chip, flow-ingredient-chip, .prompt-ingredient-bar").first
        if chip_loc.is_visible(timeout=2000):
            _debug_screenshot(page, "upload_05_chip_visible_fallback")
            logger.info("Ingredient chip verified visible on prompt box.")
            return True

        logger.warning("Ingredient chip not found on prompt box after 'Add to prompt'.")
        _debug_screenshot(page, "upload_FAIL_chip_not_found")
    except Exception as upload_err:
        logger.warning("Could not attach reference ingredient: %s", upload_err, exc_info=True)
        _debug_screenshot(page, "upload_FAIL_exception")

    dismiss_overlays(page)
    return False


def preload_reference_image(image_path: str) -> bool:
    """Pre-creates a blank Google Flow project in the background (upload runs at gen-time)."""
    global _preloaded_ref_path, _preloaded_project_url, _preload_in_progress
    if not image_path or not os.path.isfile(image_path):
        return False
    abs_path = str(Path(image_path).resolve())

    with _preload_lock:
        if _preloaded_ref_path == abs_path and _preloaded_project_url:
            return True
        if _preload_in_progress:
            return False
        _preload_in_progress = True

    try:
        if not is_flow_profile_initialized():
            return False

        logger.info("Pre-creating blank Google Flow project for: %s", abs_path)
        with _generation_lock:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                context = _launch_flow_context(p, headless=True)
                try:
                    page = open_stealth_page(context)
                    proj_url = _create_fresh_project(page, title=f"Cleo - {Path(abs_path).stem}")
                    _preloaded_project_url = proj_url
                    _preloaded_ref_path = abs_path
                    logger.info("Pre-created blank Google Flow project at %s", proj_url)
                    return True
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
    except Exception as exc:
        logger.warning("Error during background Google Flow project pre-creation: %s", exc)
        return False
    finally:
        _preload_in_progress = False


def trigger_background_reference_preload(image_path: str) -> None:
    """Dispatches preload_reference_image immediately to a daemon background thread."""
    if not image_path or not os.path.isfile(image_path):
        return
    abs_path = str(Path(image_path).resolve())
    threading.Thread(target=preload_reference_image, args=(abs_path,), daemon=True, name="flow-ref-preload-worker").start()
    logger.info("Triggered immediate background Google Flow reference preload for: %s", abs_path)


def _run_locked_impl(**kwargs):
    logger.info("Acquiring Google Flow generation lock...")
    with _generation_lock:
        logger.info("Google Flow lock acquired; starting automation...")
        return _generate_image_google_flow_impl(**kwargs)


def generate_image_google_flow(
    prompt: str,
    aspect_ratio: str = "1:1",
    timeout: int = 240,
    headless: bool = True,
    reference_image_path: Optional[str] = None,
) -> Optional[Image.Image]:
    """Generates an image via Google Flow web automation (thread-safe across asyncio loops)."""
    _set_last_generation_error(None)

    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        logger.debug("Test environment detected; skipping live Google Flow automation.")
        return None

    if not prompt or not prompt.strip():
        _set_last_generation_error("The image prompt was empty.")
        return None

    try:
        import asyncio
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                _run_locked_impl,
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                timeout=timeout,
                headless=headless,
                reference_image_path=reference_image_path,
            )
            try:
                return future.result(timeout=timeout + 90)
            except concurrent.futures.TimeoutError:
                logger.warning("Google Flow generation worker timed out.")
                _set_last_generation_error(f"Google Flow did not answer within {timeout + 90}s.")
                return None
            except Exception as e:
                logger.error("Error in threaded Google Flow execution: %s", e)
                _set_last_generation_error(f"Google Flow crashed: {e}")
                return None

    return _run_locked_impl(
        prompt=prompt,
        aspect_ratio=aspect_ratio,
        timeout=timeout,
        headless=headless,
        reference_image_path=reference_image_path,
    )


def _expire_and_raise(message: str = _REAUTH_MSG) -> None:
    logger.error(message)
    _mark_session_expired(message)
    raise FlowAuthError(message)


def _create_fresh_project(page, title: Optional[str] = None) -> str:
    """Navigates to Google Flow and creates a brand-new, isolated project for each generation."""
    logger.info("Navigating to Google Flow dashboard to create a brand-new project...")
    page.goto(TARGET_FLOW_URL, wait_until="domcontentloaded", timeout=30000)
    _wait_for_flow_dashboard(page)

    url_low = (page.url or "").lower()
    if "accounts.google.com" in url_low:
        _expire_and_raise("Session redirected to Google sign-in; authentication required.")

    dismiss_overlays(page)
    new_btn = page.locator(
        "button:has-text('New project'), a:has-text('New project'), [aria-label*='New project' i], button.new-project-button, button:has-text('Create project')"
    ).first

    if "/about" in url_low and not new_btn.is_visible(timeout=500):
        sign_in_btn = page.locator("a[aria-label='Sign in'], a[href*='ServiceLogin'], button:has-text('Sign in')").first
        if sign_in_btn.is_visible(timeout=500):
            _expire_and_raise()
        create_btn = page.locator("button:has-text('Create with Google Flow'), a:has-text('Create with Google Flow')").first
        if create_btn.is_visible(timeout=500):
            create_btn.click(force=True)
            _wait_for_flow_dashboard(page, timeout_s=8.0)
            url_low = (page.url or "").lower()
            if "accounts.google.com" in url_low or ("/about" in url_low and not new_btn.is_visible(timeout=500)):
                _expire_and_raise()

    if not new_btn.is_visible(timeout=5000):
        url_now = (page.url or "").lower()
        if "accounts.google.com" in url_now or "/about" in url_now:
            _expire_and_raise()
        raise RuntimeError(f"Could not find 'New project' button on Google Flow page ({page.url}).")

    new_btn.click(force=True)
    page.wait_for_url("**/project/**", timeout=20000)
    _wait_for_prompt_box(page, timeout_s=10)
    try:
        if (get_profile_dir() / REAUTH_MARKER_FILENAME).exists():
            _clear_session_expired()
    except Exception:
        pass

    project_name = title or f"Cleo Ad - {time.strftime('%b %d %H:%M')}"
    try:
        title_inp = page.locator("input.editable-text-input, input[aria-label='Editable text'], [aria-label*='project name' i]").first
        if title_inp.is_visible(timeout=4000):
            title_inp.click(force=True)
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.keyboard.type(project_name, delay=10)
            page.keyboard.press("Enter")
            page.wait_for_timeout(400)
            logger.info("Named new Google Flow project: '%s'", project_name)
    except Exception as ren_err:
        logger.debug("Project renaming note: %s", ren_err)

    return page.url


def _open_project_for_run(page, abs_target_ref: Optional[str]) -> None:
    """Opens the pre-created blank project when available, or creates a fresh one."""
    proj_title = f"Cleo - {Path(abs_target_ref).stem}" if abs_target_ref else f"Cleo Ad - {time.strftime('%b %d %H:%M')}"
    if _preloaded_project_url and (_preloaded_ref_path == abs_target_ref or abs_target_ref is None):
        logger.info("Navigating to pre-created blank project: %s", _preloaded_project_url)
        try:
            page.goto(_preloaded_project_url, wait_until="domcontentloaded", timeout=25000)
            url_low = (page.url or "").lower()
            if "accounts.google.com" in url_low or "/about" in url_low:
                _expire_and_raise()
            _wait_for_prompt_box(page, timeout_s=10)
            return
        except FlowAuthError:
            raise
        except Exception as open_err:
            logger.warning("Could not open pre-created project (%s); creating fresh project instead.", open_err)

    project_url = _create_fresh_project(page, title=proj_title)
    logger.info("Created brand-new Google Flow project at: %s", project_url)


def _submit_flow_prompt(page, final_prompt: str) -> None:
    """Types the final prompt into Flow's editor and triggers generation."""
    prompt_element = page.locator(
        "div.ProseMirror, div[contenteditable='true'], [aria-label*='What do you want to create' i], textarea"
    ).first
    prompt_element.focus()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(100)
    try:
        page.keyboard.insert_text(final_prompt)
    except Exception:
        page.keyboard.type(final_prompt, delay=2)
    page.wait_for_timeout(400)

    _debug_screenshot(page, "02_before_start_generation")
    gen_btn = page.locator("button[aria-label='Start generation'], button.generate-icon-button, button[type='submit']").first
    if gen_btn.is_visible(timeout=3000):
        gen_btn.click(force=True)
        logger.info("Clicked 'Start generation' button.")
    else:
        page.keyboard.press("Enter")
        logger.info("Sent Enter key to prompt box.")


def _poll_for_generated_image(
    page,
    context,
    *,
    timeout: int,
    aspect_ratio: str,
    reference_image_path: Optional[str],
    existing_tile_srcs: set[str],
    first_tile_src_before: Optional[str],
    dom_before: set[str],
    captured_image_bytes: list[bytes],
    profile_dir: Path,
) -> Optional[Image.Image]:
    """Polls Flow's tiles, DOM fallback, and network response stream until an image lands."""
    target_aspect = parse_aspect_ratio_float(aspect_ratio)
    ref_img: Optional[Image.Image] = None
    if reference_image_path and os.path.isfile(reference_image_path):
        try:
            ref_img = Image.open(reference_image_path).convert("RGB")
        except Exception:
            ref_img = None

    wait_start = time.time()
    late_rescue_deadline = timeout * 0.75
    fallback_off_aspect: Optional[Image.Image] = None

    while time.time() - wait_start < timeout:
        elapsed = time.time() - wait_start
        allow_off = elapsed >= late_rescue_deadline

        # 1. Inspect the newest top-most tile
        try:
            tile_info = page.evaluate(_TOP_TILE_INFO_JS)
            if tile_info and tile_info.get("prog"):
                logger.info("Google Flow generation progress: %s", tile_info["prog"])
            if tile_info and tile_info.get("src") and tile_info.get("naturalWidth", 0) > 0:
                cand_url = tile_info["src"]
                if cand_url != first_tile_src_before and cand_url not in existing_tile_srcs:
                    img, fallback_off_aspect = fetch_tile_candidate(
                        context, cand_url, ref_img, target_aspect, fallback_off_aspect, allow_off_aspect=allow_off
                    )
                    if img is not None:
                        return img
        except Exception as tile_err:
            logger.debug("Tile inspection note: %s", tile_err)

        # 2. Scan all newly appeared canvas tiles
        try:
            new_tiles = page.evaluate(_NEW_TILES_JS, list(existing_tile_srcs)) or []
            for item in new_tiles:
                img, fallback_off_aspect = fetch_tile_candidate(
                    context, item["src"], ref_img, target_aspect, fallback_off_aspect, allow_off_aspect=allow_off
                )
                if img is not None:
                    return img
        except Exception as scan_err:
            logger.debug("Canvas scan note: %s", scan_err)

        # 3. Generic DOM screenshot fallback (resilient to Flow tile markup changes)
        if elapsed >= 6:
            img, fallback_off_aspect = collect_dom_fallback_candidate(
                page, dom_before, ref_img, target_aspect, fallback_off_aspect
            )
            if img is not None:
                return img

        # 4. Network stream fallback
        img, fallback_off_aspect = collect_network_candidate(
            captured_image_bytes, ref_img, target_aspect, fallback_off_aspect
        )
        if img is not None:
            return img

        if fallback_off_aspect is not None and allow_off:
            logger.warning("Using best fresh AI image (%dx%d) as late rescue.", fallback_off_aspect.width, fallback_off_aspect.height)
            return fallback_off_aspect

        page.wait_for_timeout(1500)

    try:
        debug_path = str(profile_dir / "debug_timeout.png")
        page.screenshot(path=debug_path)
        logger.warning("Timed out. Debug screenshot saved: %s", debug_path)
    except Exception:
        pass
    logger.warning("Timed out waiting for Google Flow generated image after %ds.", timeout)
    _set_last_generation_error(f"Google Flow did not finish generating within {timeout}s.")
    return None


def _generate_image_google_flow_impl(
    prompt: str,
    aspect_ratio: str = "1:1",
    timeout: int = 80,
    headless: bool = True,
    reference_image_path: Optional[str] = None,
) -> Optional[Image.Image]:
    """Internal implementation of Google Flow automation executed on a non-asyncio thread."""
    global _preloaded_ref_path, _preloaded_project_url
    _set_last_generation_error(None)
    profile_dir = get_profile_dir()
    if not is_flow_profile_initialized():
        msg = get_last_login_error() or _REAUTH_MSG
        logger.warning("Google Flow authentication required before launch: %s", msg)
        _set_last_generation_error(msg)
        return None

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.error("Playwright is not installed. Cannot run Google Flow automation.")
        _set_last_generation_error("Playwright is not installed on the backend.")
        return None

    captured_image_bytes: list[bytes] = []
    seen_before: set[str] = set()
    gen_state = {"started": False}

    def _on_response(response):
        try:
            if response.status != 200:
                return
            url = response.url
            low = url.lower()
            if not gen_state["started"]:
                seen_before.add(url)
                return
            if low.split("?")[0] in seen_before or "lh3.googleusercontent.com" in low:
                return
            ct = (response.headers.get("content-type") or "").lower()
            if any(t in ct for t in ("image/jpeg", "image/png", "image/webp")):
                if not any(x in low for x in ("icon", "avatar", "ring", "gstatic", "favicon", "perlin")):
                    body = response.body()
                    if len(body) > 30_000:
                        captured_image_bytes.append(body)
        except Exception:
            pass

    try:
        with sync_playwright() as p:
            context = _launch_flow_context(p, headless=headless)
            try:
                page = open_stealth_page(context)
                page.on("response", _on_response)

                abs_target_ref = (
                    str(Path(reference_image_path).resolve())
                    if reference_image_path and os.path.isfile(reference_image_path)
                    else None
                )
                _open_project_for_run(page, abs_target_ref)

                has_uploaded_ref = False
                if abs_target_ref:
                    _debug_screenshot(page, "00_before_ingredient_upload")
                    has_uploaded_ref = _upload_ingredient_to_prompt(page, abs_target_ref)
                    if not has_uploaded_ref:
                        logger.error("GENERATION BLOCKED: could not attach product reference image '%s'.", abs_target_ref)
                        _set_last_generation_error("Google Flow could not attach the product reference image.")
                        return None

                dismiss_overlays(page)
                ratio_selected = select_flow_aspect_ratio(page, aspect_ratio)
                final_prompt = prepare_flow_prompt(
                    prompt,
                    has_uploaded_ref=has_uploaded_ref,
                    has_ref_file=bool(abs_target_ref),
                    aspect_ratio=aspect_ratio,
                    ratio_selected=ratio_selected,
                )

                _debug_screenshot(page, "01_ingredient_state_before_prompt")
                existing_tile_srcs, first_tile_src_before, dom_before = snapshot_pre_generation(page)
                _submit_flow_prompt(page, final_prompt)

                gen_state["started"] = True
                captured_image_bytes.clear()
                page.wait_for_timeout(2000)

                logger.info("Waiting for generated image from Google Flow (timeout=%ds)...", timeout)
                return _poll_for_generated_image(
                    page,
                    context,
                    timeout=timeout,
                    aspect_ratio=aspect_ratio,
                    reference_image_path=reference_image_path,
                    existing_tile_srcs=existing_tile_srcs,
                    first_tile_src_before=first_tile_src_before,
                    dom_before=dom_before,
                    captured_image_bytes=captured_image_bytes,
                    profile_dir=profile_dir,
                )
            finally:
                _preloaded_ref_path = None
                _preloaded_project_url = None
                try:
                    context.close()
                except Exception:
                    pass
    except FlowAuthError as auth_exc:
        logger.warning("Google Flow authentication required: %s", auth_exc)
        _set_last_generation_error(str(auth_exc))
        return None
    except Exception as exc:
        logger.error("Google Flow ghost user automation encountered an error: %s", exc, exc_info=True)
        _set_last_generation_error(f"Google Flow automation failed: {exc}")
        return None
