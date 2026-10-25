"""Interactive one-time Google Flow login setup for Cleo.

Launches a visible Chromium browser pointing to Google Flow with a persistent
profile. You log in manually with your Google account, verify that Google Flow
loads the creation canvas, and then press Enter in this terminal to save the session.
"""

import sys
from pathlib import Path

# Add backend to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.llm.google_flow import get_profile_dir, TARGET_FLOW_URL

def main():
    profile_dir = get_profile_dir()
    print("=" * 65)
    print("  CLEO -> GOOGLE FLOW INTERACTIVE LOGIN SETUP")
    print("=" * 65)
    print(f"Profile directory: {profile_dir}")
    print("\nStarting Chromium browser (visible window)...")

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("\n[ERROR] Playwright is not installed. Run: pip install playwright")
        return

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            ),
        )

        page = context.new_page()
        print(f"Navigating to {TARGET_FLOW_URL}...")
        try:
            page.goto(TARGET_FLOW_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            print(f"[Warning] Initial navigation notice: {e}")

        print("\n" + "-" * 65)
        print("  INSTRUCTIONS:")
        print("  1. In the browser window, click 'Sign In' or 'Create with Google Flow'.")
        print("  2. Complete your Google Account login (and 2FA if prompted).")
        print("  3. Once you reach the Google Flow creation interface, return here.")
        print("-" * 65)
        
        try:
            input("\n👉 Press [ENTER] in this terminal when you have logged in successfully... ")
        except (KeyboardInterrupt, EOFError):
            pass

        print("\nSaving session cookies and closing browser...")
        context.close()

    from app.llm.google_flow import is_flow_profile_initialized
    if is_flow_profile_initialized():
        (profile_dir / ".flow_authenticated").touch()
        print("\n✅ Setup complete! Google account login verified.")
        print(f"Session saved in: {profile_dir}")
        print("Cleo will now use this authenticated session for Google Flow generation.")
    else:
        print("\n⚠️ Note: No active Google session cookies were detected.")
        print("If you closed the window before finishing login, run this script again.")
        print("Cleo will continue using commercial staging plates for ad generation in the meantime.")

if __name__ == "__main__":
    main()
