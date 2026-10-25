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


def _run_locked_impl(**kwargs):
    """Serialize Flow automations across threads on the shared profile."""
    global _waiting_count
    if not _generation_lock.acquire(blocking=False):
        with _waiting_lock:
            _waiting_count += 1
            pos = _waiting_count
        logger.info("Google Flow busy — queued behind another generation (position %d).", pos)
        try:
            entered = time.monotonic()
            with _generation_lock:
                logger.info("Flow queue unblocked after %.0fs.", time.monotonic() - entered)
        finally:
            with _waiting_lock:
                _waiting_count -= 1
    else:
        pass
    try:
        return _generate_image_google_flow_impl(**kwargs)
    finally:
        _generation_lock.release()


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


def _ensure_cleo_workspace(page, profile_dir: Path) -> str:
    """Ensures navigation to the single, persistent 'Cleo Workspace' project.

    Requirements:
    - First generation: connect to Google Flow, create a new project, name it 'Cleo Workspace',
      and persist its URL.
    - Subsequent generations: navigate directly to that same 'Cleo Workspace' project without
      creating any new projects.
    """
    workspace_file = profile_dir / WORKSPACE_URL_FILENAME
    stored_url: Optional[str] = None
    if workspace_file.exists():
        try:
            val = workspace_file.read_text(encoding="utf-8").strip()
            if "/project/" in val:
                stored_url = val
        except Exception:
            pass

    # 1. Direct navigation if workspace URL is already stored
    if stored_url:
        logger.info("Opening stored Cleo Workspace directly at: %s", stored_url)
        try:
            page.goto(stored_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3500)
            if "/project/" in page.url and "accounts.google.com" not in page.url:
                prompt_box = page.locator("div.ProseMirror, div[contenteditable='true']").first
                if prompt_box.is_visible(timeout=6000):
                    logger.info("Successfully opened stored Cleo Workspace!")
                    return page.url
        except Exception as err:
            logger.warning(
                "Stored Cleo Workspace direct load failed (%s): %s; falling back to dashboard.",
                stored_url,
                err,
            )

    # 2. Go to Google Flow dashboard
    logger.info("Navigating to Google Flow dashboard to find or create '%s'...", WORKSPACE_NAME)
    page.goto(TARGET_FLOW_URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)

    if "accounts.google.com" in page.url:
        logger.error("Session redirected to Google sign-in; authentication required.")
        raise RuntimeError("Google session unauthenticated.")

    # Dismiss any transparent CDK overlays or popups
    try:
        page.keyboard.press("Escape")
        page.evaluate("document.querySelectorAll('.cdk-overlay-backdrop').forEach(e => e.style.pointerEvents = 'none')")
    except Exception:
        pass

    # 3. Search dashboard for an existing 'Cleo Workspace' project
    cleo_found = False
    try:
        labels = page.locator(".project-title-label, .project-card, a[href*='/project/']").all()
        for el in labels:
            try:
                txt = el.inner_text().strip().lower()
                if "cleo workspace" in txt:
                    logger.info("Found existing 'Cleo Workspace' on dashboard; opening...")
                    el.click(force=True)
                    cleo_found = True
                    break
            except Exception:
                pass
    except Exception as search_err:
        logger.debug("Dashboard search note: %s", search_err)

    if cleo_found:
        try:
            page.wait_for_url("**/project/**", timeout=12000)
            page.wait_for_timeout(3000)
        except Exception:
            pass

    # 4. If not found, create a NEW project and rename it to 'Cleo Workspace'
    if "/project/" not in page.url:
        logger.info("No 'Cleo Workspace' project found. Creating a new project...")
        new_btn = page.locator(
            "button:has-text('New project'), a:has-text('New project'), [aria-label*='New project' i]"
        ).first
        if new_btn.is_visible(timeout=3000):
            new_btn.click(force=True)
        else:
            new_btn.click()

        page.wait_for_url("**/project/**", timeout=15000)
        page.wait_for_timeout(3500)

        logger.info("Renaming newly created project to '%s'...", WORKSPACE_NAME)
        try:
            title_inp = page.locator(
                "input.editable-text-input, input[aria-label='Editable text'], [aria-label*='project name' i]"
            ).first
            if title_inp.is_visible(timeout=5000):
                title_inp.click(force=True)
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                page.keyboard.type(WORKSPACE_NAME, delay=10)
                page.keyboard.press("Enter")
                page.wait_for_timeout(500)
                logger.info("Successfully renamed project to '%s'", WORKSPACE_NAME)
        except Exception as ren_err:
            logger.warning("Could not set project title to '%s': %s", WORKSPACE_NAME, ren_err)

    # 5. Persist the project URL so all future generations go straight to it
    current_url = page.url
    if "/project/" in current_url:
        logger.info("Saving persistent Cleo Workspace URL: %s", current_url)
        try:
            workspace_file.write_text(current_url, encoding="utf-8")
        except Exception as we:
            logger.warning("Could not persist workspace URL file: %s", we)

    return current_url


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
                    const labels = ['remove', 'clear', 'delete chip', 'remove ingredient',
                                    'remove media', 'remove image', 'x'];
                    const isRemoval = (el) => {
                        const aria = (el.getAttribute('aria-label') || '').toLowerCase();
                        const title = (el.title || '').toLowerCase();
                        return labels.some(l => aria.includes(l) || title.includes(l));
                    };
                    // Scope chips to the prompt editor's container — clicking
                    // a generic "close" elsewhere could dismiss UI dialogs.
                    const editors = document.querySelectorAll(
                        "div.ProseMirror, div[contenteditable='true']"
                    );
                    const boxes = new Set();
                    for (const ed of editors) {
                        let box = ed.closest('form') || ed.parentElement;
                        for (let i = 0; i < 4 && box; i++) { box = box.parentElement; }
                        if (box) boxes.add(box);
                    }
                    let n = 0;
                    const seen = new Set();
                    for (const box of boxes) {
                        const btns = box.querySelectorAll(
                            "button[aria-label], button[title], [role='button'][aria-label]"
                        );
                        for (const b of btns) {
                            if (seen.has(b)) continue;
                            seen.add(b);
                            if (isRemoval(b)) {
                                try { b.click(); n++; } catch (e) {}
                            }
                        }
                    }
                    return n;
                }"""
            )
        except Exception:
            break
        if removed <= 0:
            break
        removed_total += removed
        page.wait_for_timeout(350)  # let the chip chips animate out / re-render
    if removed_total:
        logger.info("Cleared %d stale prompt-box chip(s) from previous sessions.", removed_total)
    else:
        logger.info("No stale prompt-box chips present.")
    return removed_total


# Ratios Flow's settings popover offers (16:9 / 4:3 / 1:1 / 3:4 / 9:16).
_FLOW_RATIOS = ("16:9", "4:3", "1:1", "3:4", "9:16")


def _normalize_flow_ratio(aspect_ratio: str) -> str:
    """Maps the app's ratio vocabulary onto Flow's five settings tabs."""
    ar = (aspect_ratio or "1:1").strip().upper()
    if ar == "A4":
        return "3:4"  # A4 portrait ≈ 3:4 — closest Flow tab
    m = re.match(r"^(\d+)\s*[:/x]\s*(\d+)$", ar)
    if m:
        cand = f"{m.group(1)}:{m.group(2)}"
        if cand in _FLOW_RATIOS:
            return cand
        # Orientation fallback for unsupported combos (e.g. 2:3 → 3:4,
        # 21:9 → 16:9).
        try:
            portrait = int(m.group(1)) < int(m.group(2))
        except ValueError:
            portrait = False
        return "3:4" if portrait else "16:9"
    return "1:1"


def _select_flow_aspect_ratio(page, aspect_ratio: str) -> bool:
    """Selects the requested output ratio in Flow's settings UI.

    Flow defaults EVERY generation to the ratio currently set in its settings
    row regardless of what the prompt describes. The user's pick must be
    applied on the settings row — 16:9 / 4:3 / 1:1 / 3:4 / 9:16 — before
    "Start generation" is clicked.

    Drive strategy (real input events only):
      1. Scan for visible ratio tabs. If one is already checked for the
         wanted ratio → done.
      2. Click the wanted tab at its viewport position with `page.mouse`
         (TRUSTED events — Google's UI ignores synthetic `el.click()`).
      3. Re-scan: success only when the tab reports checked/selected. If the
         popover closed right after the click, that is its commit behaviour
         → success. Otherwise retry (popover re-open, re-click) a few times.
    Returns True only on verified/committed selection; the prompt hint +
    ±15% capture filter remain as fallbacks otherwise.
    """
    wanted = _normalize_flow_ratio(aspect_ratio)

    SCAN_TABS = """() => {
        const RATIO_RE = /\\b(16:9|4:3|1:1|3:4|9:16)\\b/;
        const isVisible = (el) => {
            const r = el.getBoundingClientRect();
            if (r.width < 4 || r.height < 4) return false;
            const s = getComputedStyle(el);
            return s.visibility !== 'hidden' && s.display !== 'none';
        };
        const tabs = [];
        const els = document.querySelectorAll(
            'button, [role="menuitem"], [role="menuitemradio"], [role="radio"], [role="option"], [role="tab"], [role="button"]'
        );
        for (const el of els) {
            if (!isVisible(el)) continue;
            const label = (
                (el.getAttribute('aria-label') || '') + ' ' + (el.textContent || '')
            ).trim();
            const m = label.match(RATIO_RE);
            if (!m) continue;
            const cls = String(el.className || '');
            const r = el.getBoundingClientRect();
            tabs.push({
                ratio: m[1],
                x: r.x,
                y: r.y,
                w: r.width,
                h: r.height,
                checked:
                    el.getAttribute('aria-checked') === 'true' ||
                    el.getAttribute('aria-pressed') === 'true' ||
                    el.getAttribute('aria-selected') === 'true' ||
                    /(^|\\s)(selected|active|checked|mat-mdc-radio-checked)(\\s|$)/.test(cls) ||
                    /(^|\\s)(selected|active|checked)(\\s|$)/.test(String(el.firstElementChild ? el.firstElementChild.className : '')),
            });
        }
        return tabs;
    }"""

    OPEN_TOGGLE = """() => {
        const isVisible = (el) => {
            const r = el.getBoundingClientRect();
            if (r.width < 4 || r.height < 4) return false;
            const s = getComputedStyle(el);
            return s.visibility !== 'hidden' && s.display !== 'none';
        };
        const rectOf = (b, kind, label) => {
            const r = b.getBoundingClientRect();
            return { x: r.x, y: r.y, w: r.width, h: r.height, kind, label };
        };
        const isToggleMeta = (b) => {
            const meta = (
                (b.getAttribute('aria-label') || '') + ' ' + (b.title || '')
            ).toLowerCase();
            if (!meta) return null;
            if (/start|generate|send|submit|close|upload|add|remove|attach|help|login|sign/.test(meta)) return null;
            if (/aspect|ratio|output|settings|option/.test(meta)) return meta;
            return null;
        };
        // Prefer toggles scoped to the prompt bar, then any in-page match.
        const editors = document.querySelectorAll("div.ProseMirror, div[contenteditable='true']");
        const scopes = [];
        for (const ed of editors) {
            let box = ed.closest('form') || ed.parentElement;
            for (let i = 0; i < 5 && box; i++) { box = box.parentElement; }
            if (box) scopes.push(box);
        }
        const gear = (scope) => {
            const toggles = (scope || document).querySelectorAll('button, [role="button"]');
            for (const b of toggles) {
                if (!isVisible(b)) continue;
                const meta = isToggleMeta(b);
                if (meta) return rectOf(b, 'toggle', meta.slice(0, 60));
            }
            return null;
        };
        for (const sc of scopes) { const hit = gear(sc); if (hit) return hit; }
        const wide = gear(document);
        if (wide) return wide;
        // Fall back: the chip naming the current model opens the same popover
        // (settings row + model dropdown live together).
        const all = document.querySelectorAll('button, [role="button"]');
        for (const b of all) {
            if (!isVisible(b)) continue;
            const txt = (b.textContent || '').trim();
            if (/nano banana|veo|imagen|model/i.test(txt) && txt.length < 80) {
                return rectOf(b, 'model-chip', txt.slice(0, 60));
            }
        }
        return null;
    }"""

    def _tabs():
        try:
            return page.evaluate(SCAN_TABS) or []
        except Exception:
            return []

    def _click_rect(rect):
        # Real, trusted OS-level click at the element's viewport centre.
        page.mouse.click(
            rect["x"] + rect["w"] / 2.0,
            rect["y"] + rect["h"] / 2.0,
        )

    try:
        for attempt in range(4):
            tabs = _tabs()
            matches = [t for t in tabs if t["ratio"] == wanted]
            if matches:
                if matches[0]["checked"]:
                    logger.info(
                        "Flow output ratio verified as %s (%s).",
                        wanted,
                        "already selected" if attempt == 0 else "confirmed after click",
                    )
                    return True
                logger.info(
                    "Clicking Flow ratio tab %s with a real mouse click (attempt %d; visible: %s).",
                    wanted,
                    attempt + 1,
                    " ".join(t["ratio"] + ("*" if t["checked"] else "") for t in tabs[:8]),
                )
                _click_rect(matches[0])
                page.wait_for_timeout(900)
                after = _tabs()
                after_matches = [t for t in after if t["ratio"] == wanted]
                if after_matches and after_matches[0]["checked"]:
                    logger.info("Flow output ratio selected: %s.", wanted)
                    return True
                if not after:
                    # The popover closed right after the click — that is Flow's
                    # behaviour when an explicit selection commits.
                    logger.info(
                        "Ratio popover closed after clicking %s — selection committed.", wanted
                    )
                    return True
                # Tab still visible but unchecked → loop and click again.
                continue

            # Wanted tab not visible → open the settings popover with a real click.
            toggle = page.evaluate(OPEN_TOGGLE)
            if not toggle:
                logger.warning(
                    "Could not locate Flow's settings toggle (attempt %d); staying with current ratio.",
                    attempt + 1,
                )
                break
            logger.info(
                "Opening Flow settings popover (real click) via %s.",
                toggle.get("kind"),
            )
            _click_rect(toggle)
            page.wait_for_timeout(1000)

        logger.warning(
            "Could not confirm Flow ratio %s after retries; prompt hint + capture filter remain active.",
            wanted,
        )
        return False
    except Exception as sel_err:
        logger.warning("Flow ratio selection error: %s", sel_err)
        return False
    finally:
        # Close any leftover popover so typing the prompt is not blocked.
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
        except Exception:
            pass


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

                # Ensure we are inside the persistent "Cleo Workspace"
                workspace_url = _ensure_cleo_workspace(page, profile_dir)
                logger.info("Inside Cleo Workspace at: %s", workspace_url)

                # The persistent workspace keeps the PREVIOUS session's
                # ingredient chips attached to the prompt box (e.g. an old Air
                # Jordan product shot). A prompt-box clear does not remove
                # those chips, so generation would use the stale product
                # instead of the uploaded reference. Remove every removable
                # chip before doing anything else.
                try:
                    _clear_stale_prompt_chips(page)
                except Exception as chip_err:
                    logger.warning("Stale-chip cleanup note: %s", chip_err)

                # Dismiss any overlay backdrops or dialogs
                try:
                    page.keyboard.press("Escape")
                    page.evaluate("document.querySelectorAll('.cdk-overlay-backdrop').forEach(e => e.style.pointerEvents = 'none')")
                except Exception:
                    pass

                # Upload reference image if provided
                has_uploaded_ref = False
                if reference_image_path and os.path.isfile(reference_image_path):
                    abs_ref_path = str(Path(reference_image_path).resolve())
                    logger.info("Attaching product reference ingredient: %s", abs_ref_path)
                    try:
                        add_btn = page.locator("button[aria-label='Add ingredients to the prompt box']").first
                        if add_btn.is_visible(timeout=3000):
                            add_btn.click(force=True)
                            page.wait_for_timeout(1000)
                            upload_btn = page.locator("button:has-text('Upload media')").first
                            if upload_btn.is_visible(timeout=3000):
                                with page.expect_file_chooser(timeout=7000) as fc_info:
                                    upload_btn.click(force=True)
                                fc_info.value.set_files(abs_ref_path)
                                logger.info("Uploaded reference image via file chooser; waiting for preview...")
                                page.wait_for_timeout(2500)
                                add_to_prompt = page.locator("button:has-text('Add to prompt')").first
                                if add_to_prompt.is_visible(timeout=4000):
                                    add_to_prompt.click(force=True)
                                    has_uploaded_ref = True
                                    logger.info("Attached reference ingredient to prompt box.")
                                    page.wait_for_timeout(1000)
                    except Exception as upload_err:
                        logger.warning("Could not attach reference ingredient: %s", upload_err)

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
                    if not any(k in final_prompt.lower() for k in ["using the uploaded reference", "reference product", "hero centerpiece", "hero subject"]):
                        final_prompt = f"Using the uploaded reference product image as the central hero subject: {final_prompt}"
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

                # Snapshot every <img> src currently on the page (workspace
                # gallery, ingredient previews, header art). The DOM fallback
                # below will refuse to return any of these as the "generated"
                # image. Taken AFTER the reference upload so the ingredient
                # preview itself is on the pretext list too.
                try:
                    dom_before: set[str] = set(
                        page.evaluate(
                            "() => Array.from(document.images).map(i => i.src || '').filter(Boolean)"
                        )
                    )
                except Exception:
                    dom_before = set()
                logger.info("Pre-generation DOM image snapshot: %d src(s).", len(dom_before))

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
                page.wait_for_timeout(3000)

                # Wait for generated image
                logger.info("Waiting for generated image from Google Flow (timeout=%ds)...", timeout)
                wait_start = time.time()
                target_aspect = _parse_aspect_ratio_float(aspect_ratio)
                # The uploaded reference, for "is this capture just my own raw
                # product photo back again?" rejection.
                ref_img: Optional[Image.Image] = None
                if reference_image_path and os.path.isfile(reference_image_path):
                    try:
                        ref_img = Image.open(reference_image_path).convert("RGB")
                    except Exception:
                        ref_img = None
                # Emergency fallback: an off-resume / uncaptured candidate we
                # keep around for a late rescue if nothing better arrives.
                fallback_off_aspect: Optional[Image.Image] = None
                while time.time() - wait_start < timeout:
                    elapsed = time.time() - wait_start
                    late_rescue_deadline = timeout * 0.75

                    # 1. Network intercepted image bytes — ranked by
                    #    content-fit, not merely largest: candidates that are
                    #    pixel-near-identical to the uploaded reference are
                    #    discarded (that IS the ingredient preview re-served
                    #    after Start under a fresh URL), and candidates whose
                    #    aspect matches the requested poster format are
                    #    preferred over the largest blob.
                    if captured_image_bytes:
                        captured_image_bytes.sort(key=lambda b: len(b), reverse=True)
                        for raw_data in list(captured_image_bytes):
                            try:
                                img = Image.open(io.BytesIO(raw_data)).convert("RGBA")
                            except Exception as img_err:
                                logger.warning("Failed to open intercepted image bytes: %s", img_err)
                                captured_image_bytes.remove(raw_data)
                                continue
                            if _too_similar_to_reference(img, ref_img):
                                logger.info(
                                    "Rejected capture identical to the uploaded reference (raw product photo, %d bytes).",
                                    len(raw_data),
                                )
                                captured_image_bytes.remove(raw_data)
                                continue
                            gen_aspect = img.width / float(img.height)
                            aspect_ok = target_aspect is None or (
                                abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.15
                            )
                            if aspect_ok:
                                logger.info(
                                    "Successfully received generated image from Google Flow (%d bytes, %dx%d, aspect %.3f)",
                                    len(raw_data),
                                    img.width,
                                    img.height,
                                    gen_aspect,
                                )
                                return img
                            if fallback_off_aspect is None:
                                fallback_off_aspect = img
                            continue

                    # Late rescue: nothing aspect-correct arrived but we do
                    # hold a plausible fresh capture — better to ship it than
                    # fall back to a static plate.
                    if (
                        fallback_off_aspect is not None
                        and elapsed >= late_rescue_deadline
                        and not captured_image_bytes
                    ):
                        logger.warning(
                            "No %s-shaped capture arrived; using best fresh AI image (%dx%d) as a late rescue.",
                            aspect_ratio or "target",
                            fallback_off_aspect.width,
                            fallback_off_aspect.height,
                        )
                        return fallback_off_aspect

                    # 2. DOM fallback — gated until 10s of real waiting. Skips:
                    #    - images whose src existed BEFORE generation
                    #    - images living inside the prompt box (the freshly
                    #      uploaded ingredient preview re-renders with a NEW
                    #      src after Start, so a src-only check misses it)
                    #    - images pixel-near-identical to the reference photo
                    #    - off-aspect images until the late-rescue deadline
                    try:
                        if elapsed >= 10:
                            imgs = page.locator(
                                "img[src*='blob:'], img[src*='flow-content.google'], img[src*='asb']"
                            ).all()
                            for img_loc in reversed(imgs):
                                try:
                                    src = (img_loc.get_attribute("src") or "").split("?")[0]
                                    if src and src in dom_before:
                                        continue  # pre-existing workspace/ingredient image
                                    inside_prompt_box = img_loc.evaluate(
                                        """el => {
                                            const pb = document.querySelector(
                                                "div.ProseMirror, div[contenteditable='true']");
                                            if (!pb) return false;
                                            let box = pb.closest("form");
                                            if (!box) {
                                                let p = pb;
                                                for (let i = 0; i < 3 && p; i++) p = p.parentElement;
                                                box = p;
                                            }
                                            let n = el;
                                            while (n) {
                                                if (n === box) return true;
                                                n = n.parentElement;
                                            }
                                            return false;
                                        }"""
                                    )
                                    if inside_prompt_box:
                                        continue  # own ingredient preview, not a result
                                    bbox = img_loc.bounding_box()
                                    if bbox and bbox["width"] > 200 and bbox["height"] > 200:
                                        screenshot_bytes = img_loc.screenshot()
                                        if len(screenshot_bytes) > 30_000:
                                            img = Image.open(io.BytesIO(screenshot_bytes)).convert("RGBA")
                                            if _too_similar_to_reference(img, ref_img):
                                                continue  # raw reference photo, not the poster
                                            gen_aspect = img.width / float(img.height)
                                            aspect_ok = target_aspect is None or (
                                                abs(gen_aspect - target_aspect) / max(target_aspect, 1e-6) <= 0.15
                                            )
                                            if not aspect_ok and elapsed < late_rescue_deadline:
                                                continue
                                            logger.info(
                                                "Scraped rendered image from DOM (%d bytes, %dx%d)",
                                                len(screenshot_bytes),
                                                img.width,
                                                img.height,
                                            )
                                            return img
                                except Exception:
                                    continue
                    except Exception:
                        pass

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
                try:
                    context.close()
                except Exception:
                    pass

    except Exception as exc:
        logger.error("Google Flow ghost user automation encountered an error: %s", exc, exc_info=True)
        return None


