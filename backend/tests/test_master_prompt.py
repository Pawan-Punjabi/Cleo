import sys
import os

sys.path.insert(0, os.path.abspath("backend"))

from app.agents.art_director import compile_prompt_from_sidebar_inputs, _craft_commercial_image_prompt

def test_master_prompt_template():
    prompt = compile_prompt_from_sidebar_inputs(
        prod_name="Aura Glow Serum",
        prod_desc="Infused with hyaluronic acid and niacinamide for radiant skin",
        offer_obj="50% Off Launch Special",
        poster_type="commercial_product",
        design_style="luxury_editorial",
        color_theme="dark_moody_gold",
        custom_hex="#D4AF37",
        copy_layout="top_header",
        mood_tags=["Sophisticated", "Radiant", "Luminous"],
        aspect_ratio="1:1",
        archetype="pedestal_studio",
        custom_directives="soft volumetric sunbeams and suspended golden dew drops",
        has_image_reference=True,
    )

    print("=== SYNTHESIZED MASTER PROMPT ===")
    print(prompt)
    print("================================")

    # Assertions
    assert "A commercial advertising poster for Aura Glow Serum featuring bold graphic design typography reading \"50% Off Launch Special\"." in prompt, "Header mismatch"
    assert "• Headline & Typography (Rendered on Poster):" in prompt
    assert '"50% Off Launch Special"' in prompt
    assert '"Aura Glow Serum"' in prompt
    assert "top header zone" in prompt
    
    assert "• Subject & Visual Staging:" in prompt
    assert "Aura Glow Serum (using the uploaded reference product photo as the hero centerpiece)" in prompt
    assert "Infused with hyaluronic acid and niacinamide for radiant skin." in prompt
    assert "pedestal studio staging with luxury 3D geometric plinths and dramatic rim lighting" in prompt
    assert "soft volumetric sunbeams and suspended golden dew drops, razor-sharp focus, and atmospheric depth" in prompt
    
    assert "• Style & Art Direction:" in prompt
    assert "Luxury Editorial commercial advertising poster aesthetic, creative graphic design layout" in prompt
    
    assert "• Color Palette & Mood:" in prompt
    assert "deep obsidian black with luminous warm gold rim lights and specular highlights and custom brand accent #D4AF37" in prompt
    assert "Sophisticated, Radiant, Luminous" in prompt
    
    assert "• Output Specifications:" in prompt
    assert "Aspect ratio 1:1, ultra-high resolution, 8k. A complete, print-ready commercial advertising poster with integrated typography." in prompt

    print("\nALL MASTER PROMPT TEMPLATE ASSERTIONS PASSED!")

def test_craft_commercial_image_prompt():
    intel = {"core_usp": "Triple-action sonic vibration deep clean", "brand_tone": "Energetic, Innovative"}
    palette = {"accent_hex": "#00FFCC", "dominant_hex": "#0A0A0A"}
    
    prompt = _craft_commercial_image_prompt(
        prod_name="SonicPulse Toothbrush",
        prod_desc="",
        intel=intel,
        palette=palette,
        archetype="dynamic_splash",
        headline="Upgrade Your Smile Today",
        subtext="Revolutionary ultrasonic dental care",
        offer_obj="",
        custom_directives="electric blue water droplets suspended mid-air",
        campaign_goal="Global Product Launch",
        poster_type="commercial_product",
        design_style="cyberpunk_futuristic",
        color_theme="monochrome_neon",
        aspect_ratio="16:9",
        copy_layout="bottom_banner",
    )
    
    assert "A commercial advertising poster for SonicPulse Toothbrush featuring bold graphic design typography reading \"Global Product Launch\"." in prompt
    assert "dynamic splash staging with suspended liquid droplets and energetic high-speed action" in prompt
    assert "electric blue water droplets suspended mid-air, razor-sharp focus, and atmospheric depth" in prompt
    assert "Cyberpunk Futuristic commercial advertising poster aesthetic" in prompt
    assert "high-contrast monochrome with electric neon accent illumination" in prompt
    assert "bottom banner third" in prompt
    assert "Aspect ratio 16:9, ultra-high resolution, 8k. A complete, print-ready commercial advertising poster with integrated typography." in prompt
    print("ALL CRAFT COMMERCIAL IMAGE PROMPT ASSERTIONS PASSED!")

def test_google_flow_prompt_cleaning():
    import re
    raw_prompt = """A professional commercial poster design for commercial product advertisement: featuring SonicPulse Toothbrush.

• Primary Subject & Composition:
  High-end commercial hero shot of SonicPulse Toothbrush.   Triple-action sonic vibration deep clean.

• Style & Art Direction:
  Cyberpunk Futuristic aesthetic.
"""
    cleaned_prompt = re.sub(r"[ \t]+", " ", raw_prompt)
    cleaned_prompt = re.sub(r"\n{3,}", "\n\n", cleaned_prompt).strip()
    
    assert "• Primary Subject & Composition:" in cleaned_prompt
    assert "• Style & Art Direction:" in cleaned_prompt
    assert "\n\n" in cleaned_prompt
    print("ALL GOOGLE FLOW CLEANING ASSERTIONS PASSED!")

def test_minimalist_dynamic_prompt():
    prompt = compile_prompt_from_sidebar_inputs(
        prod_name="Diet Coke",
        prod_desc="Crisp, refreshing sugar-free soda in a sleek aluminum can",
        offer_obj="Pure Refreshment",
        design_style="modern_minimalist",
        aspect_ratio="1:1",
        archetype="auto",
        custom_directives="ice-frosted surface with condensation droplets",
        has_image_reference=True,
    )
    print("=== MINIMALIST DYNAMIC PROMPT ===")
    print(prompt)
    print("================================")
    assert "Modern Minimalist" in prompt
    assert "ice-frosted surface with condensation droplets" in prompt
    assert "clean monochrome and neutral tones with subtle natural accents" in prompt
    assert "luxury 3D geometric plinths" not in prompt, "Minimalist should NOT force heavy plinths"
    assert "deep obsidian black with luminous warm gold" not in prompt, "Minimalist should NOT force dark gold"
    print("ALL MINIMALIST DYNAMIC PROMPT ASSERTIONS PASSED!")

if __name__ == "__main__":
    test_master_prompt_template()
    test_craft_commercial_image_prompt()
    test_minimalist_dynamic_prompt()
    test_google_flow_prompt_cleaning()
