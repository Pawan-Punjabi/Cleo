"""Google Flow Web-Automation Engine for Cleo.

Automates photorealistic commercial ad poster generation via Google Flow (https://flow.google.com/)
using a persistent Chromium profile and multi-modal reference image ingredients.
"""

from __future__ import annotations

import io
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from PIL import Image

logger = logging.getLogger(__name__)

# Directory where authenticated Google browser session is stored
DEFAULT_PROFILE_DIR = Path(__file__).resolve().parents[2] / "data" / "google_flow_profile"
TARGET_FLOW_URL = "https://flow.google.com/"
IMAGE_FX_URL = "https://labs.google/fx/tools/image-fx"
WORKSPACE_NAME = "Cleo Workspace"
WORKSPACE_URL_FILENAME = "cleo_workspace_url.txt"


def get_profile_dir() -> Path:
    """Returns the configured profile directory path."""
    custom = os.getenv("CLEO_GOOGLE_FLOW_PROFILE")
    if custom:
        p = Path(custom)
    else:
        p = DEFAULT_PROFILE_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


_login_in_progress = False
_login_lock = threading.Lock()

# One Flow automation at a time: every generation drives the SAME persistent
# Chrome profile/workspace, and concurrent runs collide on the profile lock
# (a second browser can't open the profile while the first owns it), leaving
# runs stuck for minutes. Serialize instead.
_generation_lock = threading.Lock()
_waiting_lock = threading.Lock()
_waiting_count = 0
_last_login_error: Optional[str] = None
_active_browser_context = None

_preloaded_ref_path: Optional[str] = None
_preloaded_project_url: Optional[str] = None
_preload_lock = threading.Lock()
_preload_in_progress: bool = False


def get_preloaded_reference_path() -> Optional[str]:
    """Returns the absolute path of the product photo currently preloaded in Google Flow."""
    global _preloaded_ref_path
    return _preloaded_ref_path


def get_last_login_error() -> Optional[str]:
    """Returns the most recent error message from a login attempt, if any."""
    return _last_login_error


def is_login_in_progress() -> bool:
    """Returns True if the 1-click browser login window is currently running."""
    return _login_in_progress


def cancel_login() -> bool:
    """Cancels an in-progress login attempt and closes any open login browser."""
    global _login_in_progress, _active_browser_context
    _login_in_progress = False
    if _active_browser_context:
        try:
            _active_browser_context.close()
        except Exception:
            pass
        _active_browser_context = None
    return True


def is_flow_profile_initialized() -> bool:
    """Checks whether the persistent Google profile directory contains authenticated session artifacts."""
    p = get_profile_dir()
    cookie_paths = [
        p / "Default" / "Network" / "Cookies",
        p / "Default" / "Cookies",
    ]
    # Check if real Google authentication session cookies exist in SQLite
    for cp in cookie_paths:
        if not cp.exists() or cp.stat().st_size < 1024:
            continue
        try:
            import sqlite3
            conn = sqlite3.connect(f"file:{cp}?mode=ro", uri=True)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM cookies WHERE name IN ('SID', 'HSID', 'SSID', 'SAPISID', '__Secure-1PSID', '__Secure-3PSID') AND host_key LIKE ? LIMIT 1",
                ("%google%",),
            )
            found = cursor.fetchone()
            conn.close()
            if found:
                return True
        except Exception:
            pass

    marker = p / ".flow_authenticated"
    return marker.exists()


def _looks_profile_locked(exc: Exception) -> bool:
    """True when a launch failure smells like the persistent profile being held."""
    msg = str(exc).lower()
    return any(
        k in msg
        for k in (
            "already in use",
            "user data directory",
            "processsingleton",
            "profile",
            "devtoolsactiveport",
        )
    )


def _kill_stale_profile_chrome() -> int:
    """Kills orphaned headless Chrome processes still holding the Flow profile.

    Triggered when a uvicorn worker is reloaded/killed mid-generation: the
    Playwright browser survives as an orphan and the persistent user-data-dir
    can never be re-acquired, jamming every later generation into a
    multi-minute hang. Windows-only (this deployment is Windows); elsewhere
    this is a no-op. Returns the number of processes killed.
    """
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
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=30,
        )
        killed = int((out.stdout or "0").strip() or 0)
        if killed:
            logger.warning(
                "Killed %d orphaned Flow Chrome process(es) holding the profile lock; retrying launch.",
                killed,
            )
            time.sleep(1.5)
        return killed
    except Exception as e:
        logger.debug("Stale-Chrome cleanup skipped: %s", e)
        return 0


def _launch_flow_context(p, headless: bool = False, allow_recovery: bool = True):
    """Launches a persistent browser context configured for stealth Google Flow interaction."""
    profile_dir = get_profile_dir()
    launch_kwargs = {
        "user_data_dir": str(profile_dir),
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
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/128.0.0.0 Safari/537.36"
        ),
    }

    try:
        # Prefer system Google Chrome if present to prevent Google's "browser not secure" lock
        context = p.chromium.launch_persistent_context(channel="chrome", **launch_kwargs)
        logger.info("Launched persistent context using system Chrome channel.")
        return context
    except Exception as chrome_exc:
        if allow_recovery and _looks_profile_locked(chrome_exc) and _kill_stale_profile_chrome():
            try:
                context = p.chromium.launch_persistent_context(channel="chrome", **launch_kwargs)
                logger.info("Launched persistent context after profile-lock recovery.")
                return context
            except Exception:
                pass
        logger.info("Chrome channel unavailable (%s), falling back to Playwright bundled Chromium.", chrome_exc)

    try:
        context = p.chromium.launch_persistent_context(**launch_kwargs)
        return context
    except Exception as exc:
        if allow_recovery and _looks_profile_locked(exc) and _kill_stale_profile_chrome():
            return p.chromium.launch_persistent_context(**launch_kwargs)
        raise


def launch_interactive_login(timeout_seconds: int = 180) -> bool:
    """Launches a visible Chromium window pointing to Google Flow for 1-click login.

    Automatically monitors the login process in the background. Once the user signs in
    and reaches the Google Flow studio, the session is saved and the window closes itself.
    """
    global _login_in_progress, _last_login_error
    with _login_lock:
        if _login_in_progress:
            return False
        _login_in_progress = True
        _last_login_error = None

    def _worker():
        global _login_in_progress, _last_login_error, _active_browser_context
        profile_dir = get_profile_dir()
        try:
            from playwright.sync_api import sync_playwright

            logger.info("Opening visible Chromium browser for 1-click Google Flow sign-in...")
            with sync_playwright() as p:
                context = _launch_flow_context(p, headless=False)
                _active_browser_context = context

                page = context.pages[0] if context.pages else context.new_page()
                try:
                    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
                except Exception:
                    pass

                try:
                    page.goto(TARGET_FLOW_URL, wait_until="domcontentloaded", timeout=25000)
                except Exception as nav_e:
                    logger.debug("Initial login navigation note: %s", nav_e)

                # Wait for user to complete sign-in: auto-detect arrival at flow interface
                start_time = time.time()
                while time.time() - start_time < timeout_seconds and _login_in_progress:
                    # Check if user closed the window/browser
                    try:
                        if page.is_closed() or not context.pages:
                            logger.info("Login browser window closed by user.")
                            break
                    except Exception:
                        break

                    try:
                        url = page.url.lower()
                        # If page reached flow.google.com and passed Google account sign-in
                        # Ensure we are not on the marketing landing page (/about) or Google sign-in
                        if ("flow.google.com" in url or "labs.google" in url) and "accounts.google.com" not in url and "/about" not in url:
                            has_input = page.locator(
                                "textarea, div[contenteditable='true'], [placeholder*='prompt' i]"
                            ).first.is_visible(timeout=800)
                            is_sign_in_visible = page.get_by_text("Sign in", exact=True).first.is_visible(timeout=500)
                            if has_input or (not is_sign_in_visible and any(s in url for s in ["/studio", "/project", "/create"])):
                                logger.info("Detected active Google Flow session! Waiting 2s to flush cookies...")
                                (profile_dir / ".flow_authenticated").touch()
                                time.sleep(2)
                                break
                    except Exception:
                        pass
                    time.sleep(2)

                try:
                    context.close()
                except Exception:
                    pass
                _active_browser_context = None

                # After context closes, verify if real auth cookies were flushed
                if is_flow_profile_initialized():
                    (profile_dir / ".flow_authenticated").touch()
                    logger.info("Google Flow sign-in verified and session saved.")
                else:
                    logger.info("Google Flow browser closed without complete authentication.")
        except Exception as exc:
            _last_login_error = str(exc)
            logger.error("Error during 1-click Google Flow login: %s", exc)
        finally:
            _login_in_progress = False
            _active_browser_context = None

    t = threading.Thread(target=_worker, daemon=True, name="google-flow-login-worker")
    t.start()
    return True


def _upload_ingredient_to_prompt(page, abs_ref_path: str) -> bool:
    """Uploads an image file to the Google Flow prompt box as an ingredient chip."""
    if not abs_ref_path or not os.path.isfile(abs_ref_path):
        return False
    abs_ref_path = str(Path(abs_ref_path).resolve())
    logger.info("Attaching product reference ingredient to Google Flow: %s", abs_ref_path)
    try:
        add_btn = page.locator(
            "button[aria-label='Add ingredients to the prompt box'], button:has-text('add_circle'), button:has-text('Add ingredients')"
        ).first
        if not add_btn.is_visible(timeout=3000):
            add_btn = page.locator("flow-prompt-box button:has-text('add')").first

        if add_btn.is_visible(timeout=4000):
            add_btn.click(force=True)
            page.wait_for_timeout(1000)

            upload_btn = page.locator(
                "button.sidebar-upload-btn, button[mattooltip='Upload media'], button:has-text('Upload media')"
            ).first
            if upload_btn.is_visible(timeout=5000):
                with page.expect_file_chooser(timeout=8000) as fc_info:
                    upload_btn.click(force=True)
                fc_info.value.set_files(abs_ref_path)
                logger.info("Uploaded reference image via file chooser; waiting for preview...")

                add_to_prompt = page.locator("button:has-text('Add to prompt')").first
                if add_to_prompt.is_visible(timeout=14000):
                    add_to_prompt.click(force=True)
                    page.wait_for_timeout(1000)

                    # Verify ingredient chip is visible on prompt box
                    chip = page.locator(".prompt-ingredient-bar, .chip-container, flow-ingredient-bar").first
                    if chip.is_visible(timeout=6000):
                        logger.info("Attached and verified product reference ingredient chip on prompt box.")
                        return True
                    else:
                        logger.info("Clicked 'Add to prompt' for product reference ingredient.")
                        return True
                else:
                    logger.warning("'Add to prompt' button did not appear within 14s after uploading.")
            else:
                logger.warning("'Upload media' button not visible in Add ingredients panel.")
        else:
            logger.warning("'Add ingredients' button not found on prompt box.")
    except Exception as upload_err:
        logger.warning("Could not attach reference ingredient: %s", upload_err)

    try:
        page.keyboard.press("Escape")
        page.evaluate("document.querySelectorAll('.cdk-overlay-backdrop').forEach(e => e.style.pointerEvents = 'none')")
    except Exception:
        pass
    return False


def preload_reference_image(image_path: str) -> bool:
    """Pre-uploads a product photo into Google Flow's workspace in advance of generation.
    
    Triggered immediately when the product photo enters the project, so Google Flow
    already has the ingredient attached to the prompt box before the user clicks Generate Ad.
    """
    global _preloaded_ref_path, _preload_in_progress
    if not image_path or not os.path.isfile(image_path):
        return False
    abs_path = str(Path(image_path).resolve())

    with _preload_lock:
        if _preloaded_ref_path == abs_path:
            logger.info("Reference image is already preloaded in Google Flow: %s", abs_path)
            return True
        if _preload_in_progress:
            logger.info("Another preload is already in progress for Google Flow.")
            return False
        _preload_in_progress = True

    try:
        if not is_flow_profile_initialized():
            logger.info("Google Flow profile not authenticated; skipping background preload.")
            return False

        logger.info("Acquiring lock for background reference image preload: %s", abs_path)
        with _generation_lock:
            from playwright.sync_api import sync_playwright
            profile_dir = get_profile_dir()
            with sync_playwright() as p:
                context = _launch_flow_context(p, headless=True)
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    try:
                        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
                    except Exception:
                        pass
                    global _preloaded_project_url
                    proj_url = _create_fresh_project(page, title=f"Cleo - {Path(abs_path).stem}")
                    ok = _upload_ingredient_to_prompt(page, abs_path)
                    if ok:
                        _preloaded_ref_path = abs_path
                        _preloaded_project_url = proj_url
                        logger.info("Successfully preloaded product reference ingredient into new Google Flow project: %s", proj_url)
                        return True
                    else:
                        logger.warning("Failed to attach reference ingredient during background preload.")
                        return False
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
    except Exception as exc:
        logger.warning("Error during background reference image preload: %s", exc)
        return False
    finally:
        _preload_in_progress = False


def trigger_background_reference_preload(image_path: str) -> None:
    """Dispatches preload_reference_image immediately to a daemon background thread."""
    if not image_path or not os.path.isfile(image_path):
        return
    abs_path = str(Path(image_path).resolve())
    t = threading.Thread(
        target=preload_reference_image,
        args=(abs_path,),
        daemon=True,
        name="flow-ref-preload-worker",
    )
    t.start()
    logger.info("Triggered immediate background Google Flow reference preload for: %s", abs_path)


def _run_locked_impl(**kwargs):
    """Serialize Flow automations across threads on the shared profile."""
    logger.info("Acquiring Google Flow generation lock...")
    with _generation_lock:
        logger.info("Google Flow lock acquired; starting automation...")
        return _generate_image_google_flow_impl(**kwargs)



def generate_image_google_flow(
    prompt: str,
    aspect_ratio: str = "1:1",
    timeout: int = 80,
    headless: bool = True,
    reference_image_path: Optional[str] = None,
) -> Optional[Image.Image]:
    """Generates an image via Google Flow web automation as a ghost user.

    Automatically dispatches to a dedicated background worker thread when
    invoked from an active asyncio event loop thread, preventing:
    playwright._impl._errors.Error: It looks like you are using Playwright Sync API inside the asyncio loop.
    """
    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        logger.debug("Test environment detected; skipping live Google Flow automation.")
        return None

    if not prompt or not prompt.strip():
        logger.warning("Empty prompt provided to Google Flow generator.")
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
                return future.result(timeout=timeout + 35)
            except concurrent.futures.TimeoutError:
                logger.warning("Google Flow generation worker timed out.")
                return None
            except Exception as e:
                logger.error("Error in threaded Google Flow execution: %s", e)
                return None

    return _run_locked_impl(
        prompt=prompt,
        aspect_ratio=aspect_ratio,
        timeout=timeout,
        headless=headless,
        reference_image_path=reference_image_path,
    )


def _create_fresh_project(page, title: Optional[str] = None) -> str:
    """Navigates to Google Flow and creates a brand-new, isolated project for each generation.

    Prevents cross-contamination of tiles, ingredients, and prompt chips from prior runs.
    """
    logger.info("Navigating to Google Flow dashboard to create a brand-new project...")
    page.goto(TARGET_FLOW_URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(3500)

    if "accounts.google.com" in page.url:
        logger.error("Session redirected to Google sign-in; authentication required.")
        raise RuntimeError("Google session unauthenticated.")

    # Dismiss any transparent CDK overlays or popups
    try:
        page.keyboard.press("Escape")
        page.evaluate("document.querySelectorAll('.cdk-overlay-backdrop').forEach(e => e.style.pointerEvents = 'none')")
    except Exception:
        pass

    # Click New project button
    new_btn = page.locator(
        "button:has-text('New project'), a:has-text('New project'), [aria-label*='New project' i], button.new-project-button, button:has-text('Create project')"
    ).first

    if new_btn.is_visible(timeout=5000):
        new_btn.click(force=True)
    else:
        new_btn.click()

    page.wait_for_url("**/project/**", timeout=20000)
    page.wait_for_timeout(3000)

    # Rename new project with timestamp/title for clear identification in Flow account
    project_name = title or f"Cleo Ad - {time.strftime('%b %d %H:%M')}"
    try:
        title_inp = page.locator(
            "input.editable-text-input, input[aria-label='Editable text'], [aria-label*='project name' i]"
        ).first
        if title_inp.is_visible(timeout=4000):
            title_inp.click(force=True)
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.keyboard.type(project_name, delay=10)
            page.keyboard.press("Enter")
            page.wait_for_timeout(400)
            logger.info("Successfully named new Google Flow project: '%s'", project_name)
    except Exception as ren_err:
        logger.debug("Project renaming note: %s", ren_err)

    logger.info("Fresh Google Flow project initialized at: %s", page.url)
    return page.url


def _clear_stale_prompt_chips(page, max_rounds: int = 5) -> int:
    """Removes ingredient/media chips left in the persistent prompt box.

    Google Flow's workspace prompt box survives between runs; an ingredient
    uploaded in a previous session (or an old generated poster chip) stays
    attached. Because a fresh run always uploads its own reference, any
    leftover chip poisons the generation (the model uses the OLD product).
    Returns the number of chips removed.
    """
    removed_total = 0
    for _ in range(max_rounds):
        removed = 0
        try:
            removed = page.evaluate(
                """() => {
                    let n = 0;
                    // Target explicit chip removal buttons in Flow's modern ingredient bar & prompt box
                    const chipBtns = document.querySelectorAll(
                        'flow-ingredient-bar button, .chip-container button, .chip-container, button[aria-label*="cancel" i], button[aria-label*="close" i], button[aria-label*="remove" i]'
                    );
                    chipBtns.forEach(b => {
                        try {
                            const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                            const txt = (b.textContent || '').toLowerCase();
                            if (b.closest('flow-ingredient-bar, .prompt-top-row, .chip-container') ||
                                aria.includes('remove') || aria.includes('delete') || aria.includes('chip') ||
                                txt.includes('cancel') || txt.includes('close')) {
                                b.click();
                                n++;
                            }
                        } catch (e) {}
                    });
                    return n;
                }"""
            )
        except Exception:
            break
        if removed <= 0:
            break
        removed_total += removed
        page.wait_for_timeout(350)  # let the chips animate out / re-render
    if removed_total:
        logger.info("Cleared %d stale prompt-box chip(s) from previous sessions.", removed_total)
    else:
        logger.info("No stale prompt-box chips present.")
    return removed_total



# Ratios Flow's settings popover offers (16:9 / 4:3 / 1:1 / 3:4 / 9:16).
_FLOW_RATIOS = ("16:9", "4:3", "1:1", "3:4", "9:16")


def _normalize_flow_ratio(aspect_ratio: str) -> str:
    """Maps the app's ratio vocabulary onto Flow's five settings tabs (16:9, 4:3, 1:1, 3:4, 9:16)."""
    ar = (aspect_ratio or "1:1").strip().upper()
    if ar in ("A4", "A4 PORTRAIT", "A4P", "3:4", "4:5", "2:3", "11:17"):
        return "3:4"
    if ar in ("9:16", "STORY", "REELS", "VERTICAL"):
        return "9:16"
    if ar in ("1:1", "SQUARE"):
        return "1:1"
    if ar in ("16:9", "LANDSCAPE", "WIDE", "BANNER"):
        return "16:9"
    if ar in ("4:3",):
        return "4:3"
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)$", ar)
    if m:
        cand = f"{int(float(m.group(1)))}:{int(float(m.group(2)))}"
        if cand in _FLOW_RATIOS:
            return cand
        try:
            w, h = float(m.group(1)), float(m.group(2))
            ratio = w / h
            flow_targets = {
                "16:9": 16.0 / 9.0,
                "4:3": 4.0 / 3.0,
                "1:1": 1.0,
                "3:4": 3.0 / 4.0,
                "9:16": 9.0 / 16.0,
            }
            return min(flow_targets.keys(), key=lambda k: abs(flow_targets[k] - ratio))
        except Exception:
            pass
    return "1:1"


def _select_flow_aspect_ratio(page, aspect_ratio: str) -> bool:
    """Selects the requested output ratio in Flow's settings UI.

    Flow provides 5 ratio tabs: 16:9, 4:3, 1:1, 3:4, 9:16.
    The ratio is selected by opening the Settings trigger popover and
    clicking the target mat-button-toggle, verified on the trigger button.
    """
    wanted = _normalize_flow_ratio(aspect_ratio)
    logger.info("Applying requested Flow aspect ratio: %s (normalized: %s)", aspect_ratio, wanted)

    icon_map = {
        "16:9": "crop_16_9",
        "4:3": "crop_landscape",
        "1:1": "crop_square",
        "3:4": "crop_portrait",
        "9:16": "crop_9_16",
    }
    expected_icon = icon_map.get(wanted)

    try:
        # Check if the trigger button already displays the requested ratio
        trigger = page.locator(
            "button.settings-trigger-button, button[aria-label='Settings trigger'], button:has-text('crop_')"
        ).first

        if trigger.is_visible(timeout=3000):
            trigger_text = trigger.inner_text() or ""
            if (expected_icon and expected_icon in trigger_text) or (wanted in trigger_text):
                logger.info("Flow output ratio %s is already active on trigger button.", wanted)
                return True

        # Open settings popover if not visible
        popover = page.locator("flow-prompt-box-settings, flow-toggles, mat-button-toggle-group").first
        if not popover.is_visible(timeout=1000):
            logger.info("Clicking settings trigger button to open ratio popover...")
            if trigger.is_visible():
                trigger.click(force=True)
                page.wait_for_timeout(800)
            else:
                any_settings = page.locator("button[aria-label*='Settings' i], button[aria-label*='options' i]").first
                if any_settings.is_visible(timeout=2000):
                    any_settings.click(force=True)
                    page.wait_for_timeout(800)

        # Locate target ratio toggle within the settings popover
        toggle_loc = page.locator(
            f"mat-button-toggle:has-text('{wanted}'), button.mat-button-toggle-button:has-text('{wanted}')"
        ).first

        if not toggle_loc.is_visible(timeout=2000) and expected_icon:
            toggle_loc = page.locator(
                f"mat-button-toggle:has-text('{expected_icon}'), button:has-text('{expected_icon}')"
            ).first

        if toggle_loc.is_visible(timeout=2000):
            logger.info("Clicking ratio toggle for %s...", wanted)
            toggle_loc.click(force=True)
            page.wait_for_timeout(800)

            # Close popover via Escape so prompt box is unobstructed
            try:
                page.keyboard.press("Escape")
                page.wait_for_timeout(400)
            except Exception:
                pass

            # Verify on the trigger button
            if trigger.is_visible():
                after_text = trigger.inner_text() or ""
                if (expected_icon and expected_icon in after_text) or (wanted in after_text):
                    logger.info("Successfully confirmed Flow ratio %s on trigger button.", wanted)
                    return True

            logger.info("Ratio toggle %s clicked successfully.", wanted)
            return True

        logger.warning("Could not find Flow ratio toggle for %s in popover.", wanted)
        return False
    except Exception as e:
        logger.warning("Error while selecting Flow ratio %s: %s", wanted, e)
        return False


def _parse_aspect_ratio_float(aspect_ratio: Optional[str]) -> Optional[float]:
    """``"3:4"`` -> 0.75; ``"A4"`` -> 210/297; unknown -> None."""
    if not aspect_ratio:
        return None
    ar = aspect_ratio.strip().upper()
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)$", ar)
    if m:
        h = float(m.group(2))
        return (float(m.group(1)) / h) if h else None
    if ar in ("A4", "A4 PORTRAIT", "A4P"):
        return 210.0 / 297.0
    if ar in ("A4 LANDSCAPE", "A4L"):
        return 297.0 / 210.0
    return None


def _too_similar_to_reference(generated: Image.Image, reference: Optional[Image.Image], max_mean_diff: float = 0.10) -> bool:
    """True when an image is essentially the raw uploaded reference photo.

    Downsampling both to 32x32 grayscale is intentionally crude: the point is
    to reject "_flow returned my own product photo again_", not stylistic
    near-misses of two different products.
    """
    if reference is None:
        return False
    try:
        a = generated.convert("L").resize((32, 32))
        b = reference.convert("L").resize((32, 32))
        da = list(a.getdata())
        db = list(b.getdata())
        diff = sum(abs(x - y) for x, y in zip(da, db)) / (len(da) * 255.0)
        return diff < max_mean_diff
    except Exception:
        return False


def _generate_image_google_flow_impl(
    prompt: str,
    aspect_ratio: str = "1:1",
    timeout: int = 80,
    headless: bool = True,
    reference_image_path: Optional[str] = None,
) -> Optional[Image.Image]:
    """Internal implementation of Google Flow automation executed on a non-asyncio thread."""
    global _preloaded_ref_path, _preloaded_project_url
    profile_dir = get_profile_dir()
    logger.info(
        "Starting Google Flow ghost user automation (profile=%s, ref_image=%s)...",
        profile_dir,
        reference_image_path,
    )

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.error("Playwright is not installed. Cannot run Google Flow automation.")
        return None

    captured_image_bytes: list[bytes] = []
    seen_before: set[str] = set()
    gen_state = {"started": False}

    def _on_response(response):
        """Intercepts image payloads generated by Google Flow.

        Two-phase capture:
        - Before "Start generation" is clicked the handler only RECORDS URLs
          (seen_before). This lets us fingerprint every image the persistent
          Cleo Workspace loads by itself: old posters, ingredient previews,
          gallery thumbs.
        - After clicking Start, only responses from URLs never seen before
          count as potential fresh generation payloads. This blocks the bug
          where Flow lazily re-fetches the workspace's OLD assets right after
          generation begins and the old Air-Jordan ingredient photo (or an
          old poster) was captured as the "new" image.
        """
        try:
            if response.status != 200:
                return
            url = response.url
            low = url.lower()
            if not gen_state["started"]:
                seen_before.add(url)
                return
            # Never accept already-seen workspace assets or gallery/thumbnail
            # CDNs (lh3/gstatic host the old gallery + ingredient previews).
            if low.split("?")[0] in seen_before:
                return
            if "lh3.googleusercontent.com" in low:
                return
            ct = (response.headers.get("content-type") or "").lower()
            if any(t in ct for t in ["image/jpeg", "image/png", "image/webp"]):
                if not any(x in low for x in ["icon", "avatar", "ring", "gstatic", "favicon", "perlin"]):
                    body = response.body()
                    if len(body) > 30_000:
                        logger.info("Intercepted generated image (%d bytes) from %s", len(body), url[:80])
                        captured_image_bytes.append(body)
        except Exception:
            pass

    try:
        with sync_playwright() as p:
            context = _launch_flow_context(p, headless=headless)

            try:
                page = context.pages[0] if context.pages else context.new_page()
                try:
                    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
                except Exception:
                    pass

                # Two-phase interception: record URLs from the very first
                # workspace load so post-Start re-fetches of OLD assets can be
                # ignored (see _on_response docstring).
                page.on("response", _on_response)

                # Fresh isolated project for every generation (no cross-contamination)
                abs_target_ref = str(Path(reference_image_path).resolve()) if reference_image_path and os.path.isfile(reference_image_path) else None
                has_uploaded_ref = False

                # 1. Use preloaded project if already created for this exact reference photo
                if abs_target_ref and _preloaded_ref_path == abs_target_ref and _preloaded_project_url:
                    logger.info("Opening freshly preloaded project directly at: %s", _preloaded_project_url)
                    try:
                        page.goto(_preloaded_project_url, wait_until="domcontentloaded", timeout=25000)
                        page.wait_for_timeout(2500)
                        chip = page.locator(".prompt-ingredient-bar, .chip-container, flow-ingredient-bar").first
                        if chip.is_visible(timeout=3000):
                            has_uploaded_ref = True
                            logger.info("Verified preloaded ingredient chip in new project!")
                    except Exception as open_err:
                        logger.warning("Could not open preloaded project %s: %s", _preloaded_project_url, open_err)

                # 2. Otherwise create a brand-new project right now for this generation
                if not has_uploaded_ref:
                    proj_title = f"Cleo - {Path(abs_target_ref).stem}" if abs_target_ref else f"Cleo Ad - {time.strftime('%b %d %H:%M')}"
                    project_url = _create_fresh_project(page, title=proj_title)
                    logger.info("Created brand-new Google Flow project at: %s", project_url)
                    if abs_target_ref:
                        has_uploaded_ref = _upload_ingredient_to_prompt(page, abs_target_ref)

                # Dismiss any dialogs that may have remained open after upload
                try:
                    page.keyboard.press("Escape")
                    page.evaluate("document.querySelectorAll('.cdk-overlay-backdrop').forEach(e => e.style.pointerEvents = 'none')")
                except Exception:
                    pass

                # Pick the requested output ratio in Flow's settings UI BEFORE
                # typing/starting — Flow otherwise hard-defaults every run to
                # 16:9, ignoring the poster orientation in the prompt.
                ratio_selected = False
                try:
                    ratio_selected = _select_flow_aspect_ratio(page, aspect_ratio)
                except Exception as ratio_err:
                    logger.warning("Aspect-ratio selection crashed: %s", ratio_err)
                    ratio_selected = False

                # Clean prompt
                cleaned_prompt = prompt.strip()
                strip_phrases = [
                    "Do NOT draw any product on the pedestal. No watches, no shoes, no devices, no bottles.",
                    "Do NOT draw any product on the pedestal.",
                    "Empty central platform with clean negative space for product placement.",
                    "empty central podium with pristine negative space ready for product placement",
                    "clean quiet central stage area with negative space for product placement",
                    "clean central focal zone ready for product placement",
                    "empty center stage",
                    "No text, no letters, no words, no typography, no watermarks.",
                ]
                for phrase in strip_phrases:
                    cleaned_prompt = cleaned_prompt.replace(phrase, "")
                cleaned_prompt = re.sub(r"[ \t]+", " ", cleaned_prompt)
                cleaned_prompt = re.sub(r"\n{3,}", "\n\n", cleaned_prompt).strip()

                final_prompt = cleaned_prompt
                if has_uploaded_ref:
                    ref_prefix = (
                        "Keep the exact product from the attached reference photo 100% authentic and identical: "
                        "preserve its exact form factor, shape, proportions, labels, typography, logos, and colors without altering or re-imagining the product. "
                        "Seamlessly integrate this exact product into the scene: "
                    )
                    if not any(k in final_prompt.lower() for k in ["keep the exact product", "preserve its exact form factor"]):
                        final_prompt = f"{ref_prefix}{final_prompt}"
                elif reference_image_path and os.path.isfile(reference_image_path):
                    if not any(k in final_prompt.lower() for k in ["commercial advertising", "commercial product", "commercial poster"]):
                        final_prompt = f"Full commercial product advertising poster: {final_prompt}"


                # When the ratio tab could not be driven, nudge the model with
                # an explicit orientation instruction — better than silently
                # letting Flow's 16:9 default through.
                if not ratio_selected:
                    wanted = _normalize_flow_ratio(aspect_ratio)
                    orientation = {
                        "9:16": "portrait vertical 9:16",
                        "3:4": "portrait 3:4",
                        "1:1": "square 1:1",
                        "4:3": "landscape 4:3",
                        "16:9": "widescreen 16:9",
                    }.get(wanted)
                    if orientation:
                        final_prompt = (
                            f"[Output format: a {orientation} image. Compose the entire poster "
                            "in this exact orientation; do not letterbox or add side panels.] "
                            + final_prompt
                        )

                logger.info("Focusing prompt box and typing prompt (%d chars)...", len(final_prompt))

                # Snapshot all existing tile images and the initial first tile on the canvas
                # so the generated image can be detected immediately upon completion.
                existing_tile_srcs: set[str] = set()
                first_tile_src_before: Optional[str] = None
                try:
                    tile_snapshot = page.evaluate("""() => {
                        const imgs = Array.from(document.querySelectorAll(
                            'flow-grid-tile-container img, flow-image-tile img, img.image, flow-tile-container img'
                        )).map(i => i.src || '').filter(Boolean);
                        const firstTile = document.querySelector('flow-grid-tile-container, flow-tile-container');
                        const firstImg = firstTile ? firstTile.querySelector('img') : null;
                        return {
                            all: imgs,
                            firstSrc: firstImg ? (firstImg.src || null) : null
                        };
                    }""")
                    existing_tile_srcs = set(tile_snapshot.get("all") or [])
                    first_tile_src_before = tile_snapshot.get("firstSrc")
                except Exception as snap_err:
                    logger.debug("Tile pre-snapshot note: %s", snap_err)
                logger.info("Pre-generation canvas snapshot: %d tile image(s).", len(existing_tile_srcs))

                # Broad pre-generation snapshot of EVERY <img> src on the page
                # (workspace gallery, ingredient previews, header art), with the
                # query string stripped. The generic DOM fallback in the wait
                # loop refuses any candidate whose base src appears here, so a
                # lazy-re-encoded OLD gallery thumbnail can never pose as the
                # freshly generated poster.
                dom_before: set[str] = set()
                try:
                    dom_before = set(
                        page.evaluate(
                            "() => Array.from(document.images)"
                            ".map(i => (i.src || '').split('?')[0])"
                            ".filter(Boolean)"
                        )
                        or []
                    )
                except Exception as snap_err:
                    logger.debug("Full-DOM pre-snapshot note: %s", snap_err)
                logger.info("Pre-generation full-DOM snapshot: %d image src(s).", len(dom_before))

                # Locate prompt editor in workspace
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

                # Click Start generation
                gen_btn = page.locator(
                    "button[aria-label='Start generation'], button.generate-icon-button, button[type='submit']"
                ).first
                if gen_btn.is_visible(timeout=3000):
                    gen_btn.click(force=True)
                    logger.info("Clicked 'Start generation' button.")
                else:
                    page.keyboard.press("Enter")
                    logger.info("Sent Enter key to prompt box.")

                # Wrong-image fix: the interceptor is already attached, but in
                # URL-recording mode. Flipping to "started" here (a) switches
                # it to fresh-URLs-only capture — post-Start re-fetches of the
                # workspace's OLD posters/ingredients can no longer win — and
                # (b) guarantees only payloads arriving after the click get
                # collected.
                gen_state["started"] = True
                captured_image_bytes.clear()
                page.wait_for_timeout(2000)

                # Wait for generated image
                logger.info("Waiting for generated image from Google Flow (timeout=%ds)...", timeout)
                wait_start = time.time()
                target_aspect = _parse_aspect_ratio_float(aspect_ratio)
                ref_img: Optional[Image.Image] = None
                if reference_image_path and os.path.isfile(reference_image_path):
                    try:
                        ref_img = Image.open(reference_image_path).convert("RGB")
                    except Exception:
                        ref_img = None

                fallback_off_aspect: Optional[Image.Image] = None

                while time.time() - wait_start < timeout:
                    elapsed = time.time() - wait_start
                    late_rescue_deadline = timeout * 0.75

                    # 1. Primary retrieval: Inspect the top-most tile on the Google Flow canvas
                    try:
                        tile_info = page.evaluate("""() => {
                            const tile = document.querySelector('flow-grid-tile-container, flow-tile-container');
                            if (!tile) return null;
                            const img = tile.querySelector('img.image, img[src*="/asb/"], img[src*="flow-content"], img');
                            const prog = tile.querySelector('[class*="progress"], [class*="percentage"], [class*="loading"]');
                            return {
                                hasImg: !!img,
                                src: img ? (img.src || null) : null,
                                naturalWidth: img ? img.naturalWidth : 0,
                                naturalHeight: img ? img.naturalHeight : 0,
                                prog: prog ? prog.textContent.trim() : null
                            };
                        }""")

                        if tile_info and tile_info.get("prog"):
                            logger.info("Google Flow generation progress: %s", tile_info["prog"])

                        if tile_info and tile_info.get("src") and tile_info.get("naturalWidth", 0) > 0:
                            cand_url = tile_info["src"]
                            if cand_url != first_tile_src_before and cand_url not in existing_tile_srcs:
                                high_res_url = re.sub(r"=s\d+(-[a-z]+)?$", "=s1600-rw", cand_url) if "=s" in cand_url else cand_url
                                resp = context.request.get(high_res_url)
                                if resp.status != 200 and high_res_url != cand_url:
                                    resp = context.request.get(cand_url)
                                if resp.status == 200:
                                    img = Image.open(io.BytesIO(resp.body())).convert("RGBA")
                                    if not _too_similar_to_reference(img, ref_img):
                                        gen_aspect = img.width / float(img.height)
                                        aspect_ok = target_aspect is None or (
                                            abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.20
                                        )
                                        if aspect_ok or elapsed >= late_rescue_deadline:
                                            logger.info(
                                                "Successfully retrieved generated image from Google Flow tile (%dx%d, %d bytes)",
                                                img.width,
                                                img.height,
                                                len(resp.body()),
                                            )
                                            return img
                                        elif fallback_off_aspect is None:
                                            fallback_off_aspect = img
                    except Exception as tile_err:
                        logger.debug("Tile inspection note: %s", tile_err)

                    # 2. Secondary retrieval: Scan all newly appeared tiles on the canvas
                    try:
                        new_tiles = page.evaluate("""(seenList) => {
                            const seen = new Set(seenList);
                            const imgs = Array.from(document.querySelectorAll(
                                'flow-grid-tile-container img, flow-image-tile img, img.image'
                            ));
                            return imgs.map(i => ({
                                src: i.src || '',
                                w: i.naturalWidth || 0,
                                h: i.naturalHeight || 0
                            })).filter(x => x.src && !seen.has(x.src) && x.w > 100);
                        }""", list(existing_tile_srcs))

                        for tile_item in new_tiles:
                            cand_url = tile_item["src"]
                            high_res_url = re.sub(r"=s\d+(-[a-z]+)?$", "=s1600-rw", cand_url) if "=s" in cand_url else cand_url
                            resp = context.request.get(high_res_url)
                            if resp.status != 200 and high_res_url != cand_url:
                                resp = context.request.get(cand_url)
                            if resp.status == 200:
                                img = Image.open(io.BytesIO(resp.body())).convert("RGBA")
                                if not _too_similar_to_reference(img, ref_img):
                                    gen_aspect = img.width / float(img.height)
                                    aspect_ok = target_aspect is None or (
                                        abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.20
                                    )
                                    if aspect_ok or elapsed >= late_rescue_deadline:
                                        logger.info(
                                            "Successfully retrieved generated image from new canvas tile (%dx%d, %d bytes)",
                                            img.width,
                                            img.height,
                                            len(resp.body()),
                                        )
                                        return img
                                    elif fallback_off_aspect is None:
                                        fallback_off_aspect = img
                    except Exception as scan_err:
                        logger.debug("Canvas scan note: %s", scan_err)

                    # 3. Generic DOM fallback — independent of Flow's internal
                    #    tile markup (regression-safe): ANY large (>=200x200)
                    #    <img> whose src is NEW vs the pre-generation snapshot,
                    #    and which does NOT live inside the prompt box (the
                    #    freshly-uploaded ingredient preview re-renders under a
                    #    NEW src after Start), is a poster candidate. Captured
                    #    by element screenshot, so the CDN host / src scheme
                    #    (lh3, flow-content, blob, /asb, …) is irrelevant —
                    #    this is the net that used to make extraction work.
                    if elapsed >= 6:
                        try:
                            marked = page.evaluate(
                                """(seenList) => {
                                    const seen = new Set(seenList);
                                    document.querySelectorAll(
                                        'img[data-cleo-cand]'
                                    ).forEach(e => e.removeAttribute('data-cleo-cand'));
                                    const pb = document.querySelector(
                                        "div.ProseMirror, div[contenteditable='true']");
                                    let promptBox = null;
                                    if (pb) {
                                        promptBox = pb.closest('form') || pb.parentElement;
                                        for (let i = 0; i < 3 && promptBox; i++) {
                                            promptBox = promptBox.parentElement;
                                        }
                                    }
                                    const marked = [];
                                    for (const el of document.images) {
                                        const src = (el.src || '').split('?')[0];
                                        if (!src || seen.has(src)) continue;
                                        if (promptBox) {
                                            let n = el;
                                            let inside = false;
                                            while (n) {
                                                if (n === promptBox) { inside = true; break; }
                                                n = n.parentElement;
                                            }
                                            if (inside) continue;
                                        }
                                        const r = el.getBoundingClientRect();
                                        if (r.width < 200 || r.height < 200) continue;
                                        el.setAttribute('data-cleo-cand', 'y');
                                        marked.push({ w: r.width, h: r.height });
                                    }
                                    return marked;
                                }""",
                                list(dom_before),
                            )
                        except Exception as mark_err:
                            logger.debug("DOM candidate marking note: %s", mark_err)
                            marked = []
                        if marked:
                            cands = page.locator("img[data-cleo-cand='y']").all()
                            # Rank by rendered aspect vs the requested ratio so
                            # an aspect-matching tile always beats a big blob;
                            # ties resolved newest-last-in-DOM first (reversed).
                            def _aspect_rank(i: int):
                                w, h = marked[i].get("w", 0), marked[i].get("h", 0)
                                el_aspect = (w / h) if h else 0.0
                                dist = (
                                    abs(el_aspect - target_aspect) / max(target_aspect, 1e-6)
                                    if target_aspect else 0.0
                                )
                                return (dist, -(w * h), -i)

                            order = sorted(range(len(cands)), key=_aspect_rank)
                            for idx in order:
                                if idx >= len(cands):
                                    continue  # page re-rendered; retry next cycle
                                try:
                                    screenshot_bytes = cands[idx].screenshot()
                                except Exception:
                                    continue
                                if len(screenshot_bytes) <= 30_000:
                                    continue
                                try:
                                    img = Image.open(io.BytesIO(screenshot_bytes)).convert("RGBA")
                                except Exception:
                                    continue
                                if _too_similar_to_reference(img, ref_img):
                                    continue
                                gen_aspect = img.width / float(img.height)
                                aspect_ok = target_aspect is None or (
                                    abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.20
                                )
                                if aspect_ok:
                                    logger.info(
                                        "Scraped fresh rendered image from DOM (%d bytes, %dx%d)",
                                        len(screenshot_bytes),
                                        img.width,
                                        img.height,
                                    )
                                    return img
                                if fallback_off_aspect is None:
                                    fallback_off_aspect = img

                    # 4. Parallel Network Interceptor Fallback
                    if captured_image_bytes:
                        captured_image_bytes.sort(key=lambda b: len(b), reverse=True)
                        for raw_data in list(captured_image_bytes):
                            try:
                                img = Image.open(io.BytesIO(raw_data)).convert("RGBA")
                            except Exception as img_err:
                                captured_image_bytes.remove(raw_data)
                                continue
                            if _too_similar_to_reference(img, ref_img):
                                captured_image_bytes.remove(raw_data)
                                continue
                            gen_aspect = img.width / float(img.height)
                            aspect_ok = target_aspect is None or (
                                abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.20
                            )
                            if aspect_ok:
                                logger.info(
                                    "Successfully received generated image from network stream (%d bytes, %dx%d)",
                                    len(raw_data),
                                    img.width,
                                    img.height,
                                )
                                return img
                            if fallback_off_aspect is None:
                                fallback_off_aspect = img

                    # Late rescue fallback
                    if fallback_off_aspect is not None and elapsed >= late_rescue_deadline:
                        logger.warning(
                            "Using best fresh AI image (%dx%d) as late rescue.",
                            fallback_off_aspect.width,
                            fallback_off_aspect.height,
                        )
                        return fallback_off_aspect

                    page.wait_for_timeout(1500)

                # Save debug screenshot on timeout
                try:
                    debug_path = str(profile_dir / "debug_timeout.png")
                    page.screenshot(path=debug_path)
                    logger.warning("Timed out. Debug screenshot saved: %s", debug_path)
                except Exception:
                    pass
                logger.warning("Timed out waiting for Google Flow generated image after %ds.", timeout)
                return None

            finally:
                _preloaded_ref_path = None
                _preloaded_project_url = None
                try:
                    context.close()
                except Exception:
                    pass

    except Exception as exc:
        logger.error("Google Flow ghost user automation encountered an error: %s", exc, exc_info=True)
        return None


