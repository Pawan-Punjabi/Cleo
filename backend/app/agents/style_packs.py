"""Creative variation packs + per-run dealing (design 2026-10-27).

Fixes the "same design for several posters" flattening: when a Creative
Director control is left unset, its prompt slot no longer falls back to one
hardcoded look for everyone ("Modern Commercial", "harmonious commercial
palette", ...). Instead the run deals FRESH look-combos from these curated
packs, one hand per poster variant, dealt from a seed-shuffled deck.

Guarantees:
- Deterministic: the same seed deals the same hands (replayable prompts).
- No-replacement per slot pool: posters in one run never share a style or
  color treatment while the pool allows (pools >= 14 entries, runs deal 2).
- Pinned controls stay locked: the caller only applies a hand's slot when
  that control was left unset (see ``app.agents.art_director``).
- D-10: pure data + ``random.Random`` — zero LLM dependency, fully offline.

The phrases are written to slot directly into the master prompt template in
``compile_prompt_from_sidebar_inputs`` (no trailing periods).
"""

from __future__ import annotations

import random
from typing import Any

# --- style packs: the "era / aesthetic" lever (biggest visual lever) ----------

STYLE_PACKS: tuple[dict[str, str], ...] = (
    {
        "id": "swiss_grid",
        "label": "Swiss Editorial Grid",
        "phrase": (
            "Swiss International Typographic Style grid with generous negative "
            "space, disciplined grotesk typography and one saturated accent"
        ),
    },
    {
        "id": "art_deco_luxury",
        "label": "Art Deco Luxury",
        "phrase": (
            "Art Deco luxury with symmetrical geometry, gilded linework, elegant "
            "serif display type and golden-age glamour detail"
        ),
    },
    {
        "id": "y2k_hyperpop",
        "label": "Y2K Hyperpop",
        "phrase": (
            "Y2K hyperpop with chrome blobs, glossy 3D type, airbrush gradients "
            "and frosted-tech playfulness"
        ),
    },
    {
        "id": "risograph_print",
        "label": "Risograph Print",
        "phrase": (
            "risograph print poster with overprinted two-color inks, grainy "
            "halftone texture and charming misregistration"
        ),
    },
    {
        "id": "brutalist_poster",
        "label": "Brutalist Poster",
        "phrase": (
            "brutalist poster design with raw concrete texture, oversized "
            "distorted type and stark black-on-red tension"
        ),
    },
    {
        "id": "super8_nostalgia",
        "label": "70s Film Nostalgia",
        "phrase": (
            "1970s film-photography nostalgia with warm faded grain, "
            "sun-bleached tones and organic hand-lettered type"
        ),
    },
    {
        "id": "bauhaus_geometry",
        "label": "Bauhaus Geometry",
        "phrase": (
            "Bauhaus geometric abstraction with primary-form color fields, "
            "confident circles and bars, and functional sans-serif type"
        ),
    },
    {
        "id": "vaporwave_dream",
        "label": "Vaporwave Dream",
        "phrase": (
            "vaporwave dreamscape with pink-purple sunset gradients, grid "
            "horizons, marble-textured type and retro-futuristic serifs"
        ),
    },
    {
        "id": "scandi_calm",
        "label": "Scandinavian Calm",
        "phrase": (
            "Scandinavian calm with an airy pale palette, quiet matte surfaces, "
            "soft daylight and understated humanist type"
        ),
    },
    {
        "id": "pop_art_comic",
        "label": "Pop Art Comic",
        "phrase": (
            "pop art comic energy with ben-day dots, bold contour lines, "
            "speech-bubble typography and saturated primaries"
        ),
    },
    {
        "id": "neo_tropical",
        "label": "Neo-Tropical",
        "phrase": (
            "neo-tropical botanical maximalism with dense foliage, vivid "
            "hibiscus accents and lush rounded lettering"
        ),
    },
    {
        "id": "techno_monolith",
        "label": "Techno-Monolith",
        "phrase": (
            "techno-monolith futurism with matte black surfaces, precise etched "
            "gradients and engineered stencil type"
        ),
    },
    {
        "id": "watercolor_editorial",
        "label": "Watercolor Editorial",
        "phrase": (
            "watercolor editorial elegance with soft pigment blooms, textured "
            "cotton paper and an airy magazine-grid layout"
        ),
    },
    {
        "id": "industrial_ink",
        "label": "Industrial Ink",
        "phrase": (
            "industrial ink-workshop aesthetic with letterpress texture, "
            "newsprint paper, deep black ink and stamped marks"
        ),
    },
)

# --- color treatments: slot into "Color scheme focused on {color_palette}." ---

COLOR_TREATMENTS: tuple[dict[str, str], ...] = (
    {"id": "sepia_film", "label": "Sepia Film Wash", "phrase": "warm sepia film-wash tones of cream, amber and faded cocoa"},
    {"id": "acid_duotone", "label": "Acid Duotone", "phrase": "acid two-color duotone of magenta and chartreuse over deep indigo"},
    {"id": "clay_cream", "label": "Clay & Cream Minimal", "phrase": "soft clay terracotta against bone cream with sand-beige balance"},
    {"id": "deep_sea_jewel", "label": "Deep-Sea Jewel", "phrase": "deep-sea jewel tones of emerald, sapphire and teal with pearl highlights"},
    {"id": "sunset_ombre", "label": "Sunset Ombre", "phrase": "sunset ombre flowing from coral through peach into violet dusk"},
    {"id": "moss_brass", "label": "Forest Moss & Brass", "phrase": "forest moss greens grounded by aged brass and dark walnut"},
    {"id": "neon_noir", "label": "Neon Noir", "phrase": "neon noir of wet-asphalt black pierced by pink and cyan electric light"},
    {"id": "burgundy_velvet", "label": "Burgundy Velvet", "phrase": "burgundy velvet richness with antique gold filigree and plum shadows"},
    {"id": "arctic_mono", "label": "Arctic Monochrome", "phrase": "arctic monochrome of glacial white, silver and cool shadow gray"},
    {"id": "citrus_pop", "label": "Citrus Pop", "phrase": "zesty citrus pop of tangerine, lime and lemon-yellow on crisp white"},
    {"id": "denim_indigo", "label": "Denim Indigo", "phrase": "washed denim indigo and chambray blues with copper stitching accents"},
    {"id": "hypergrass", "label": "Hyper Green Field", "phrase": "hyper-saturated grass green fields with tulip magenta energy accents"},
    {"id": "chocolate_cherry", "label": "Chocolate & Cherry", "phrase": "dark chocolate brown layered with cherry red and mocha cream"},
    {"id": "pearl_lilac", "label": "Pearl Lilac", "phrase": "powdered pearl lilac with lavender mist and soft silver sheen"},
)

# --- lighting treatments: slot into the staging directives clause ---------------

LIGHTING_TREATMENTS: tuple[dict[str, str], ...] = (
    {"id": "golden_hour", "label": "Golden Hour Rim", "phrase": "golden hour rim light with warm lens flare and honeyed edges"},
    {"id": "hard_flash", "label": "Hard Studio Flash", "phrase": "hard studio flash with crisp specular highlights and graphic drop shadows"},
    {"id": "overcast_soft", "label": "Soft Overcast Window", "phrase": "soft overcast window light with gentle falloff and no harsh edges"},
    {"id": "neon_pools", "label": "Neon Pools", "phrase": "neon-soaked reflections in pink and cyan with wet-surface glow"},
    {"id": "gallery_key", "label": "Marble-Gallery Key", "phrase": "marble-gallery cool key light with diffuse museum evenness"},
    {"id": "volumetric_haze", "label": "Backlit Haze", "phrase": "backlit smoke haze with volumetric beams cutting through atmosphere"},
    {"id": "candle_glow", "label": "Candled Warmth", "phrase": "candled warmth with flickering amber pools and deep cozy shadows"},
    {"id": "noon_sheets", "label": "Noon Clear-White", "phrase": "blazing noon clear-white with bleach-bypass contrast and minimal shade"},
    {"id": "fireside_low", "label": "Low Fireside Key", "phrase": "low fireside key light with deep amber falloff and charcoal blacks"},
    {"id": "studio_scrims", "label": "Scrimmed Balloon Light", "phrase": "scrimmed balloon-light softness with seamless wrap and true whites"},
)

# --- composition treatments: slot into the typography/negative-space clause ----

COMPOSITION_TREATMENTS: tuple[dict[str, str], ...] = (
    {"id": "diagonal_tension", "label": "Diagonal Tension", "phrase": "diagonal dynamic tension band"},
    {"id": "sacred_center", "label": "Sacred-Center Hero", "phrase": "sacred-center hero lockup"},
    {"id": "thirds_counterweight", "label": "Thirds Counterweight", "phrase": "thirds-split with negative-space counterweight"},
    {"id": "stacked_margin", "label": "Stacked Margin Column", "phrase": "stacked left-margin text column"},
    {"id": "top_band", "label": "Full-Bleed Top Band", "phrase": "full-bleed top band"},
    {"id": "emblem_arc", "label": "Emblem Arc", "phrase": "circular emblem arc composition"},
    {"id": "l_gravity", "label": "Asymmetric L-Gravity", "phrase": "asymmetric L-gravity layout"},
    {"id": "floating_caption", "label": "Floating Caption Cluster", "phrase": "floating mid-air caption cluster"},
    {"id": "baseline_ledger", "label": "Grounded Baseline Ledger", "phrase": "grounded bottom baseline ledger"},
    {"id": "scale_bleed", "label": "Edge-Bleed Oversize", "phrase": "edge-bleed oversized scale contrast"},
)

# --- mood adjectives: dealt three-per-hand into the mood slot when unset --------

MOOD_ADJECTIVES: tuple[str, ...] = (
    "Decisive",
    "Wry",
    "Magnetic",
    "Sunlit",
    "Cinematic",
    "Effortless",
    "Uptempo",
    "Hushed",
    "Analog",
    "Feverish",
    "Pristine",
    "Rebellious",
    "Dreamlike",
    "Grounded",
    "Electric",
    "Velvet",
    "Sunny",
    "Nocturnal",
    "Fresh-Cut",
    "Grand",
)

_POOLS = (
    ("style_pack", STYLE_PACKS),
    ("color", COLOR_TREATMENTS),
    ("lighting", LIGHTING_TREATMENTS),
    ("composition", COMPOSITION_TREATMENTS),
)


def _shuffled(rng: random.Random, items: tuple) -> list:
    deck = list(items)
    rng.shuffle(deck)
    return deck


def deal_hands(seed: str, count: int) -> list[dict[str, Any]]:
    """Deal ``count`` distinct creative hands for one run (deterministic).

    The same seed deals the same hands; a different seed deals a different
    set. Slot decks are seed-shuffled, then dealt in order — no replacement
    while the pool allows (pools >= 14, runs deal 2). Each hand:

    ``{"style_pack": {id,label,phrase}, "color": {...}, "lighting": {...},
       "composition": {...}, "moods": [3 adjectives]}``

    The caller (art director) applies a slot ONLY when the corresponding
    Creative Director control was left unset — pinned chips stay locked.
    """
    count = max(1, int(count))
    rng = random.Random(str(seed or "cleo"))
    decks = {name: _shuffled(rng, pool) for name, pool in _POOLS}
    mood_deck = _shuffled(rng, MOOD_ADJECTIVES)

    hands: list[dict[str, Any]] = []
    for i in range(count):
        hand: dict[str, Any] = {
            name: decks[name][i % len(decks[name])] for name, _pool in _POOLS
        }
        hand["moods"] = [
            mood_deck[(i * 3 + j) % len(mood_deck)] for j in range(3)
        ]
        hands.append(hand)
    return hands
