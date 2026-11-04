"""Concept Generator + Diversity & Fit Filter (design-reasoning loop, steps 2+3).

From the Market Intelligence output (+ product photo facts, Phase D) this
module produces three DIVERGENT visual concepts — each fixing the scene idea,
camera angle, lighting style, color grade, mood and a named text-safe zone —
then filters out the too-similar, color-clashing or category-norm-violating
ones, and maps the survivors onto the two variants:

- **A = best-fitting** concept (highest fit score after filtering);
- **B = the concept most divergent from A** (never a reskin of A).

Offline it is a deterministic, seeded slot engine (no LLM, no surprises in
tests); with a Gemini key it upgrades to one-shot synthesis and degrades back
on any failure (D-10). Rejected concepts are kept (with reasons) for the chat
"considered" notes.
"""

from __future__ import annotations

import hashlib
import random
import re
from typing import Any, Optional

from app.llm.gemini import complete_json, is_live

# --------------------------------------------------------------------------- #
# Attribute decks (each entry: family key, human phrase)
# --------------------------------------------------------------------------- #

SCENE_FAMILIES: list[tuple[str, str]] = [
    ("studio_pedestal", "on a sculptural studio pedestal against a seamless backdrop"),
    ("lifestyle_tabletop", "on a lived-in tabletop among everyday props"),
    ("outdoor_natural", "outdoors on natural terrain with real environmental depth"),
    ("geometric_void", "floating in a minimal geometric void with soft cast shadows"),
    ("dynamic_motion", "mid-action, frozen with dynamic motion cues around it"),
]

CAMERA_FAMILIES: list[tuple[str, str]] = [
    ("eye_level", "an eye-level straight-on hero shot"),
    ("low_angle", "a dramatic low-angle shot looking up"),
    ("top_down", "a clean top-down flat-lay"),
    ("close_macro", "a tight macro shot emphasizing surface texture"),
    ("three_quarter", "a three-quarter angle hero shot"),
]

LIGHTING_FAMILIES: list[tuple[str, str]] = [
    ("soft_natural", "soft diffused daylight raking from one side"),
    ("dramatic_rim", "dramatic rim lighting with deep falloff"),
    ("warm_golden", "warm golden-hour light wrapping the product"),
    ("cool_studio", "cool, even studio lighting"),
    ("neon_accent", "a moody scene cut by a neon accent glow"),
]

MOOD_FAMILIES: list[tuple[str, str]] = [
    ("premium_calm", "calm and premium"),
    ("energetic_bold", "energetic and bold"),
    ("warm_organic", "warm and organic"),
    ("futuristic_sharp", "futuristic and sharp"),
    ("playful_vivid", "playful and vivid"),
]

GRADE_FAMILIES: list[tuple[str, str, str]] = [
    # family, phrase, reference hex (for the ΔE color-clash check)
    ("clean_neutral", "a clean, neutral color grade with true whites", "#9ca3af"),
    ("warm_film", "a warm filmic color grade with soft amber highlights", "#c2874f"),
    ("cool_cine", "a cool cinematic grade with teal shadows", "#3e6b78"),
    ("high_contrast_pop", "a high-contrast punchy grade with saturated color", "#e0533d"),
    ("muted_pastel", "a muted pastel grade with gentle haze", "#b9aeb6"),
]

ZONE_FAMILIES: list[tuple[str, str]] = [
    ("top-left", "the top-left area"),
    ("top-right", "the top-right area"),
    ("bottom-third", "the bottom third"),
    ("left-margin", "the left margin"),
    ("right-margin", "the right margin"),
]

# Starter category norms: (slot, family) pairs a category's concepts avoid.
CATEGORY_NORMS: dict[str, set[tuple[str, str]]] = {
    "beauty": {("lighting", "neon_accent")},
    "food": {("lighting", "neon_accent"), ("grade", "cool_cine")},
    "beverage": {("camera", "close_macro")},
    "tech": set(),
    "fashion": {("camera", "top_down")},
    "default": set(),
}

_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "beverage": ["drink", "juice", "coffee", "tea", "soda", "water", "beer", "wine",
                 "bottle", "can", "beverage", "smoothie", "shake", "energy", "cola"],
    "beauty": ["serum", "cream", "lotion", "skincare", "moisturizer", "foundation",
               "lipstick", "perfume", "fragrance", "makeup", "beauty", "skin", "face",
               "hair", "glow", "vitamin", "essence", "toner", "sunscreen", "spf"],
    "tech": ["phone", "laptop", "computer", "tablet", "earphone", "headphone",
             "speaker", "camera", "smartwatch", "watch", "gadget", "device",
             "wireless", "bluetooth", "usb", "charger", "router", "keyboard",
             "mouse", "monitor", "gpu", "cpu", "drone"],
    "fashion": ["shoe", "sneaker", "shirt", "jacket", "bag", "handbag", "clothing",
                "apparel", "wear", "dress", "jeans", "accessory", "cap", "hat",
                "belt", "wallet", "sunglasses"],
    "food": ["food", "snack", "chocolate", "candy", "biscuit", "cookie", "cake",
             "bread", "supplement", "protein", "nutrition", "granola", "cereal",
             "sauce", "spice", "oil", "honey", "jam"],
}

_SLOTS = ("scene", "camera", "lighting", "mood", "grade", "zone")


def detect_category(product_name: str, product_description: str) -> str:
    """Keyword-match name + description start to a product category."""
    text = f"{product_name} {product_description[:200]}".lower()
    best, score = "default", 0
    for cat, keywords in _CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if re.search(r"\b" + re.escape(kw), text))
        if hits > score:
            best, score = cat, hits
    return best


def _stable_seed(*parts: str) -> int:
    """Salt-free deterministic seed (str.hash() is per-process salted)."""
    key = "|".join(str(p) for p in parts)
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16)


def _signature(concept: dict) -> str:
    return "|".join(str(concept.get("attributes", {}).get(k, "")) for k in _SLOTS)


def _pair_distance(a: dict, b: dict) -> int:
    """Count of attribute families the two concepts disagree on (0-6)."""
    aa, bb = a.get("attributes", {}), b.get("attributes", {})
    return sum(1 for k in _SLOTS if aa.get(k) != bb.get(k))


# --------------------------------------------------------------------------- #
# Generation (offline seeded engine; live Gemini upgrade)
# --------------------------------------------------------------------------- #

def _offline_concepts(product_name: str, intel: dict, n: int, seed: int) -> list[dict]:
    """Seeded slot engine: per-slot no-replacement draws → per-attribute diversity."""
    rng = random.Random(seed)
    decks = {
        "scene": SCENE_FAMILIES,
        "camera": CAMERA_FAMILIES,
        "lighting": LIGHTING_FAMILIES,
        "mood": MOOD_FAMILIES,
        "grade": GRADE_FAMILIES,
        "zone": ZONE_FAMILIES,
    }
    picks = {
        slot: rng.sample(deck, k=min(n, len(deck)))
        for slot, deck in decks.items()
    }
    concepts: list[dict] = []
    for i in range(n):
        scene_key, scene_text = picks["scene"][i]
        camera_key, camera_text = picks["camera"][i]
        lighting_key, lighting_text = picks["lighting"][i]
        mood_key, mood_text = picks["mood"][i]
        grade_key, grade_text, _ = picks["grade"][i]
        zone_key, zone_text = picks["zone"][i]
        concepts.append({
            "concept_id": f"concept_{i + 1}",
            "title": f"{mood_key.replace('_', ' ').title()} {scene_key.replace('_', ' ')}",
            "scene": f"{product_name} {scene_text}",
            "camera": camera_text,
            "lighting": lighting_text,
            "color_grade": grade_text,
            "mood": mood_text,
            "negative_space_zone": zone_key,
            "attributes": {
                "scene": scene_key,
                "camera": camera_key,
                "lighting": lighting_key,
                "mood": mood_key,
                "grade": grade_key,
                "zone": zone_key,
            },
        })
    return concepts


def _gemini_concepts(product_name: str, intel: dict, n: int, vision_digest: str = "") -> Optional[list[dict]]:
    """One-shot Gemini synthesis; never raises, None on any failure (D-10)."""
    if not is_live():
        return None
    vision_line = (
        f"The product photo shows: {vision_digest} — keep the scene consistent with it."
        if vision_digest
        else ""
    )
    prompt = f"""
Act as a creative director. Product: {product_name}
Target audience: {intel.get('target_audience')}
Core USP: {intel.get('core_usp')}
{vision_line}
Generate STRICT JSON: {{"concepts": [ ... {n} concepts ... ]}}.
Each concept: title, scene (where the product sits, one sentence), camera
(angle/lighting direction), lighting (style + direction), color_grade,
mood, negative_space_zone (one of: top-left, top-right, bottom-third,
left-margin, right-margin). The concepts must be strongly DIVERGENT from
each other in scene, camera and lighting.
"""
    parsed = complete_json("art_director", prompt)
    rows = parsed.get("concepts") if isinstance(parsed, dict) else None
    if not isinstance(rows, list):
        return None
    out: list[dict] = []
    known_zones = {z for z, _ in ZONE_FAMILIES}
    for i, row in enumerate(rows[:n]):
        if not isinstance(row, dict):
            continue
        zone = str(row.get("negative_space_zone") or "top-left").strip().lower()
        if zone not in known_zones:
            zone = "top-left"
        out.append({
            "concept_id": f"concept_{i + 1}",
            "title": str(row.get("title") or f"Concept {i + 1}"),
            "scene": str(row.get("scene") or "").strip(),
            "camera": str(row.get("camera") or "").strip(),
            "lighting": str(row.get("lighting") or "").strip(),
            "color_grade": str(row.get("color_grade") or "").strip(),
            "mood": str(row.get("mood") or "").strip(),
            "negative_space_zone": zone,
            "attributes": {
                "scene": re.sub(r"\W+", "_", str(row.get("scene") or ""))[:40],
                "camera": re.sub(r"\W+", "_", str(row.get("camera") or ""))[:40],
                "lighting": re.sub(r"\W+", "_", str(row.get("lighting") or ""))[:40],
                "mood": re.sub(r"\W+", "_", str(row.get("mood") or ""))[:40],
                "grade": "live",
                "zone": zone,
            },
        })
    return out or None


# --------------------------------------------------------------------------- #
# Diversity & fit filter
# --------------------------------------------------------------------------- #

def filter_concepts(
    concepts: list[dict],
    *,
    palette_data: dict | None = None,
    category: str = "default",
    min_distance: int = 2,
    avoid_signatures: list[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Rank concepts for fit and reject: duplicates, near-duplicates of each
    other or of earlier signatures (this session), color-clashing grades and
    category-norm violations. Returns (ranked, rejected-with-reasons)."""
    from app.cv_tools.color_palette import delta_e_2000, hex_to_rgb

    avoid = set(avoid_signatures or [])
    norms = CATEGORY_NORMS.get(category, CATEGORY_NORMS["default"])
    dominant_hex = str((palette_data or {}).get("dominant_hex") or "").strip()
    dominant_rgb = hex_to_rgb(dominant_hex) if dominant_hex else None

    grade_refs = {family: hex_to_rgb(ref) for family, _, ref in GRADE_FAMILIES}
    ranked: list[dict] = []
    rejected: list[dict] = []

    for concept in concepts:
        attrs = concept.get("attributes", {})
        sig = _signature(concept)
        if sig in avoid or any(_pair_distance(concept, kept) < 1 and sig == _signature(kept) for kept in ranked):
            rejected.append({**concept, "reject_reason": "duplicate of an already-kept concept"})
            continue

        norm_hits = [
            f"{slot}:{attrs.get(slot)}"
            for slot in _SLOTS
            if (slot, str(attrs.get(slot))) in norms
        ]
        if norm_hits:
            rejected.append({
                **concept,
                "reject_reason": f"clashes with {category} category norms ({', '.join(norm_hits)})",
            })
            continue

        grade_ref = grade_refs.get(str(attrs.get("grade", "")))
        if dominant_rgb is not None and grade_ref is not None:
            delta = delta_e_2000(grade_ref, dominant_rgb)
            if delta < 10.0:
                rejected.append({
                    **concept,
                    "reject_reason": (
                        f"color grade is nearly identical to the product color (ΔE {delta:.1f} < 10)"
                    ),
                })
                continue

        if any(_pair_distance(concept, kept) < min_distance for kept in ranked):
            nearest = min(ranked, key=lambda kept: _pair_distance(concept, kept))
            rejected.append({
                **concept,
                "reject_reason": (
                    f"too similar to '{nearest.get('title', '')}' "
                    f"(attribute distance {_pair_distance(concept, nearest)} < {min_distance})"
                ),
            })
            continue

        ranked.append(concept)

    return ranked, rejected


def map_concepts_to_variants(ranked: list[dict]) -> dict:
    """A = best-fitting (top-ranked); B = most divergent from A. Never a reskin."""
    if not ranked:
        return {"A": None, "B": None}
    best = ranked[0]
    if len(ranked) == 1:
        return {"A": best, "B": None}
    most_divergent = max(ranked[1:], key=lambda c: (_pair_distance(c, best),))
    return {"A": best, "B": most_divergent}


def _concept_from_combo(combo: dict, product_name: str, index: int = 0) -> dict | None:
    """Validate a learned attribute combo against the family decks.

    Advisory (step 8): only a combo whose keys ALL match known families
    becomes a learned concept; anything else is ignored. Deterministic.
    """
    combo = combo or {}
    decks = {
        "scene": SCENE_FAMILIES,
        "camera": CAMERA_FAMILIES,
        "lighting": LIGHTING_FAMILIES,
        "mood": MOOD_FAMILIES,
        "grade": GRADE_FAMILIES,
        "zone": ZONE_FAMILIES,
    }
    try:
        attributes: dict[str, str] = {}
        phrases: dict[str, str] = {}
        for slot, deck in decks.items():
            key = str(combo.get(slot) or "").strip()
            matches = [entry for entry in deck if entry[0] == key]
            if not matches:
                return None
            attributes[slot] = key
            phrases[slot] = matches[0][1]
    except Exception:
        return None

    title = f"Learned {attributes['mood'].replace('_', ' ')} {attributes['scene'].replace('_', ' ')}"
    return {
        "concept_id": f"concept_learned_{index}",
        "title": title,
        "scene": f"{product_name} {phrases['scene']}",
        "camera": phrases["camera"],
        "lighting": phrases["lighting"],
        "color_grade": phrases["grade"],
        "mood": phrases["mood"],
        "negative_space_zone": attributes["zone"],
        "attributes": attributes,
    }


def _apply_vision_bias(ranked: list[dict], vision: dict) -> list[dict]:
    """Deterministic offline fit-bias from the CV facts (step 1 → step 3).

    The reference photo's measured look nudges which scene ideas fit: dark
    matte products read dull under flat studio light, bright products do not
    want heavy rim falloff, textured products reward macro work. Stable sort
    by (penalty, original order) — same vision facts, same order, always.
    """
    facts = (vision or {}).get("facts") or {}
    if not facts:
        return ranked
    brightness = str((facts.get("brightness") or {}).get("label") or "")
    material = str((facts.get("material_guess") or {}).get("value") or "")
    edge = str((facts.get("edge_density") or {}).get("label") or "")

    def penalty(concept: dict) -> int:
        attrs = concept.get("attributes", {})
        p = 0
        if brightness == "dark" and material == "matte":
            if attrs.get("lighting") == "cool_studio":
                p += 1
            if attrs.get("grade") == "muted_pastel":
                p += 1
        if brightness == "bright" and attrs.get("lighting") == "dramatic_rim":
            p += 1
        if edge == "textured" and attrs.get("camera") == "close_macro":
            p -= 1
        return p

    return sorted(ranked, key=lambda c: (penalty(c), ranked.index(c)))


def generate_and_select(
    *,
    product_name: str,
    product_description: str = "",
    intel: dict | None = None,
    palette_data: dict | None = None,
    n: int = 3,
    seed_extra: str = "",
    avoid_signatures: list[str] | None = None,
    vision: dict | None = None,
    learned_combos: list[dict] | None = None,
) -> dict:
    """Full step 2+3 pipeline. Never raises (D-10): any failure degrades to
    the offline slot engine. Returns the design_concepts state block.

    ``vision`` (Phase D analyzer output) grounds generation: its digest rides
    the live Gemini prompt, and offline the CV facts apply a deterministic
    fit-bias before variant mapping. ``learned_combos`` (Phase F learning
    store, advisory) seed one top-scoring attribute combo into the offline
    deck; invalid combos are ignored.
    """
    intel = intel or {}
    vision_digest = str((vision or {}).get("vision_digest") or "")
    category = detect_category(product_name, product_description)
    seed = _stable_seed(product_name, category, seed_extra)
    concepts: list[dict] = []
    generator = "offline_seeded"
    try:
        concepts = _gemini_concepts(product_name, intel, n, vision_digest) or []
        if concepts:
            generator = "gemini"
    except Exception:
        concepts = []
    if len(concepts) < n:
        offline = _offline_concepts(product_name, intel, n, seed)
        merged = {c["concept_id"]: c for c in concepts}
        for c in offline:
            merged.setdefault(c["concept_id"], c)
        concepts = list(merged.values())[:n] if concepts else offline
        if concepts:
            generator = generator if generator == "gemini" else "offline_seeded"

    # Advisory learning bias (step 8): a top-scoring learned combo replaces
    # the last offline slot — only when the whole combo validates. Best-effort
    # and deterministic; any problem keeps the plain seeded deck.
    if generator == "offline_seeded" and learned_combos:
        try:
            for i, combo in enumerate(learned_combos):
                learned = _concept_from_combo(combo, product_name, index=i)
                if learned is not None and all(
                    c.get("concept_id") != learned["concept_id"] for c in concepts
                ):
                    concepts = concepts[:-1] + [learned]
                    generator = "offline_seeded+learned"
                    break
        except Exception:
            pass

    try:
        ranked, rejected = filter_concepts(
            concepts,
            palette_data=palette_data,
            category=category,
            avoid_signatures=avoid_signatures,
        )
        if ranked and vision and generator == "offline_seeded":
            ranked = _apply_vision_bias(ranked, vision)
        selected = map_concepts_to_variants(ranked)
    except Exception:
        ranked, rejected = [], [{"c": c, "reject_reason": "filter failure"} for c in concepts]
        selected = {"A": None, "B": None}

    block = {
        "selected": selected,
        "ranked": ranked,
        "considered": [
            {"title": r.get("title", ""), "reason": r.get("reject_reason", "")}
            for r in rejected
        ],
        "category": category,
        "generator": generator,
    }
    if vision_digest:
        block["vision_digest"] = vision_digest
    return block
