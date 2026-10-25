import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.llm.google_flow import generate_image_google_flow, is_flow_profile_initialized

def main():
    print("Checking if Google Flow profile is initialized...")
    if not is_flow_profile_initialized():
        print("ERROR: Google Flow profile is not authenticated. Please run setup_google_flow.py first.")
        return

    print("Profile is authenticated! Running image generation in persistent Cleo Workspace...")
    prompt = "luxury gold wristwatch on black marble pedestal, dramatic commercial rim lighting, ultra sharp 8k"
    img = generate_image_google_flow(prompt, timeout=80, headless=True)
    if img:
        out_path = Path("backend/data/test_wristwatch_output.png")
        img.save(out_path, format="PNG")
        print(f"SUCCESS: Generated image saved to {out_path.resolve()} ({img.size})")
    else:
        print("FAILED: Could not retrieve image from Google Flow.")

if __name__ == "__main__":
    main()
