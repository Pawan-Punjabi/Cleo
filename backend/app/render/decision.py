"""Design-decision layer (ARCHITECTURE-render-v2.md §8).

Turns a six-factor vector — goal, audience, tone, ratio, product, brand — into a
**design plan** ``{template_slug, archetype, tokens, layout_knobs}`` so two
similar briefs do not render identically. The plan is deterministic: a
rule-table category **vote** (§8.2), layered knob resolution with a fixed
precedence ratio → product → tone → audience → goal (§8.3), and a sha1
micro-variation seed that nudges only continuous knobs inside safe bounds.

Everything is expressed through the R8 injected-var/class contract (§8.4) — the
frozen ``manifest.json`` shape is never touched. An optional LLM may contribute
a validated plan; it never raises and offline is the baseline.
"""

from __future__ import annotations

import hashlib
import logging

logger = logging.getLogger(__name__)

GOALS = ("sale", "launch", "awareness")
AUDIENCES = ("luxury", "value", "gen-z", "prosumer", "mass")
TONES = ("bold", "calm", "warm", "playful", "technical")
CATEGORIES = ("editorial", "premium", "product", "dynamic", "sale", "brutalist")
GROUNDS = ("mesh", "vignette", "panel", "marquee", "flat", "grain")
DENSITIES = ("compact", "regular", "airy")
CTA_STYLES = ("pill", "block", "text")
BADGE_DISPLAY = ("block", "none")
SHAPES = ("square", "tall", "wide")

# EP-17 (REQ-17.1 AC1/AC3): the optional staged-scene factor. ``family`` picks
# the plate, ``framing`` picks the plate variant; the light direction and
# reflection strength come from the deterministic scene/tone rule table below.
# Keys are the injected CSS vocabulary (``scene-<family>``, ``--scene-light-angle``, ``--scene-reflection``).
SCENE_FAMILIES = ("studio", "kitchen", "nature", "desk", "festive")
SCENE_FRAMINGS = ("straight-on", "flat-lay")
_SCENE_DEFAULT_FRAMING = "straight-on"
_SCENE_DEFAULT_TONE = "calm"

# Family row: the base staging look (one-direction light azimuth in degrees,
# 0 = above, 90 = right, 180 = below, 270 = left) and the floor-reflection strength.
_SCENE_FAMILY_LAYER = {
    "studio": {"light_angle": 315, "reflection_strength": 0.22},
    "kitchen": {"light_angle": 45, "reflection_strength": 0.16},
    "nature": {"light_angle": 0, "reflection_strength": 0.10},
    "desk": {"light_angle": 340, "reflection_strength": 0.20},
    "festive": {"light_angle": 300, "reflection_strength": 0.28},
}
# Tone row: a deterministic delta on the family look, so the same scene reads
# per the brief's tone but family identity always survives.
_SCENE_TONE_LAYER = {
    "bold": {"angle_delta": 15, "reflection_delta": 0.15},
    "calm": {"angle_delta": 0, "reflection_delta": -0.05},
    "warm": {"angle_delta": -20, "reflection_delta": 0.0},
    "playful": {"angle_delta": 25, "reflection_delta": 0.08},
    "technical": {"angle_delta": -10, "reflection_delta": 0.05},
}

# EP-15 REQ-4.3 selector: the four PRD archetype labels map onto the template
# library's category vocabulary (one category each, so the mapping is
# unambiguous). The category then resolves to its registered slug through
# ``category_slug_map`` — no new manifest key and no new template.
ARCHETYPE_CATEGORIES = {
    "clean_d2c_modern": "premium",
    "luxury_editorial": "editorial",
    "high_impact_retail": "sale",
    "neo_brutalist": "brutalist",
}

# Display labels accepted from the frontend, normalized to the stable keys.
_ARCHETYPE_ALIASES = {
    "clean d2c modern": "clean_d2c_modern",
    "clean-d2c-modern": "clean_d2c_modern",
    "d2c_modern": "clean_d2c_modern",
    "luxury editorial": "luxury_editorial",
    "luxury-editorial": "luxury_editorial",
    "high impact retail": "high_impact_retail",
    "high-impact-retail": "high_impact_retail",
    "high impact": "high_impact_retail",
    "neo brutalist": "neo_brutalist",
    "neo-brutalist": "neo_brutalist",
}


def normalize_archetype(value: str | None) -> str:
    """Return the stable REQ-4.3 archetype key, or ``""`` when unknown/empty.

    Accepts the PRD display label, kebab-case, snake_case or the stable key.
    Anything else returns ``""`` so the caller can reject it (request
    validation) or treat it as a no-op.
    """
    text = " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())
    if not text:
        return ""
    if text in _ARCHETYPE_ALIASES:
        return _ARCHETYPE_ALIASES[text]
    key = text.replace(" ", "_")
    return key if key in ARCHETYPE_CATEGORIES else ""


def normalize_scene(value) -> dict | None:
    """Return ``{"family", "framing"}`` for a usable scene factor, else ``None``.

    Accepts ``{"family": "Studio", "framing": "straight-on"}`` or a plain family
    string (framing defaults to ``straight-on``). An unknown/blank family — or a
    value of the wrong type — returns ``None`` so the caller degrades to today's
    grounded cut-out (REQ-17.1 AC5) instead of failing the run.
    """
    if isinstance(value, str):
        value = {"family": value}
    if not isinstance(value, dict):
        return None

    family = " ".join(str(value.get("family") or "").strip().lower().split())
    if family not in SCENE_FAMILIES:
        return None

    framing = str(value.get("framing") or "").strip().lower().replace("_", "-")
    framing = "-".join(framing.split()) or _SCENE_DEFAULT_FRAMING
    if framing not in SCENE_FRAMINGS:
        framing = _SCENE_DEFAULT_FRAMING
    return {"family": family, "framing": framing}


def resolve_scene(scene, tone: str | None = None) -> dict | None:
    """Deterministic staging plan for the ``scene``/``tone`` factors (§EP-17).

    Returns ``{family, framing, light_angle, reflection_strength}``; the same
    inputs always yield the same plan (REQ-17.1 AC3). ``None`` when the scene
    factor is absent or unresolvable — the no-regression default (AC1/AC5).
    """
    normalized = normalize_scene(scene)
    if not normalized:
        return None

    family = normalized["family"]
    base = _SCENE_FAMILY_LAYER[family]
    delta = _SCENE_TONE_LAYER.get(
        tone if tone in _SCENE_TONE_LAYER else _SCENE_DEFAULT_TONE,
        _SCENE_TONE_LAYER[_SCENE_DEFAULT_TONE],
    )
    return {
        "family": family,
        "framing": normalized["framing"],
        "light_angle": (int(base["light_angle"]) + int(delta["angle_delta"])) % 360,
        "reflection_strength": round(
            _clamp(
                float(base["reflection_strength"]) + float(delta["reflection_delta"]),
                0.0,
                1.0,
            ),
            2,
        ),
    }


# Fixed category order for remaining ties (§8.3).
CATEGORY_ORDER = ("sale", "product", "editorial", "dynamic", "premium", "brutalist")
# Variant-role tie-break preference (§8.3).
ROLE_PREFERENCE = {
    "A": ("product", "editorial", "premium", "dynamic", "sale", "brutalist"),
    "B": ("sale", "dynamic", "brutalist", "product", "editorial", "premium"),
}

# The injected custom-property knobs (§8.4). Keys are stored snake_case and
# written as ``--kebab-case`` CSS custom properties.
VAR_KNOBS = (
    "density",
    "product_scale",
    "badge_display",
    "cta_style",
    "cta_weight",
    "type_scale",
    "accent_strength",
)

# --- §8.2 vote tables (category → weight) ----------------------------------

_GOAL_VOTES = {
    "sale": {"sale": 2, "dynamic": 1},
    "launch": {"product": 2, "editorial": 1},
    "awareness": {"premium": 2, "editorial": 1},
}
_AUDIENCE_VOTES = {
    "luxury": {"premium": 2, "editorial": 1},
    "value": {"sale": 2},
    "gen-z": {"dynamic": 2, "brutalist": 1},
    "prosumer": {"product": 2},
    "mass": {},
}
_TONE_VOTES = {
    "bold": {"dynamic": 2, "sale": 1},
    "calm": {"premium": 2},
    "warm": {"editorial": 2},
    "playful": {"dynamic": 2},
    "technical": {"brutalist": 2},
}

# --- §8.2 layered knob tables (ascending precedence) -----------------------

_RATIO_LAYER = {
    "1:1": {"density": "regular", "product_scale": 1.0},
    "9:16": {"type_scale": 0.92, "density": "compact", "product_scale": 0.85},
    "16:9": {"type_scale": 0.95, "product_scale": 0.9},
    "A4": {"type_scale": 1.0, "product_scale": 0.9},
}
_TONE_LAYER = {
    "bold": {"ground": "panel", "density": "compact", "cta_style": "block",
             "type_scale": 1.05, "accent_strength": 0.8},
    "calm": {"ground": "vignette", "density": "airy", "cta_style": "text",
             "accent_strength": 0.15, "product_scale": 0.9},
    "warm": {"ground": "mesh", "density": "regular"},
    "playful": {"ground": "panel", "density": "regular", "cta_style": "block"},
    "technical": {"ground": "flat", "density": "compact", "cta_style": "block"},
}
_AUDIENCE_LAYER = {
    "luxury": {"accent_strength": 0.2, "density": "airy", "product_scale": 0.9,
               "cta_style": "text", "cta_weight": 500},
    "value": {"accent_strength": 0.9, "density": "compact", "cta_style": "block",
              "cta_weight": 900, "badge_display": "block"},
    "gen-z": {"density": "compact", "ground": "panel", "product_scale": 0.9,
              "cta_style": "block"},
    "prosumer": {"density": "regular", "badge_display": "none", "cta_style": "pill"},
    "mass": {},
}
_GOAL_LAYER = {
    "sale": {"accent_strength": 0.9, "badge_display": "block", "cta_style": "block",
             "cta_weight": 900, "density": "compact", "product_scale": 0.85,
             "ground": "panel", "type_scale": 1.05},
    "launch": {"accent_strength": 0.5, "badge_display": "none", "cta_style": "pill",
               "cta_weight": 700, "density": "regular", "product_scale": 1.15,
               "ground": "mesh", "type_scale": 1.0},
    "awareness": {"accent_strength": 0.2, "badge_display": "none", "cta_style": "text",
                  "cta_weight": 500, "density": "airy", "product_scale": 0.9,
                  "ground": "vignette", "type_scale": 0.95},
}

_KNOB_DEFAULTS = {
    "density": "regular",
    "product_scale": 1.0,
    "badge_display": "block",
    "cta_style": "pill",
    "cta_weight": 700,
    "type_scale": 1.0,
    "accent_strength": 0.25,
    "ground": "mesh",
}

# Archetype ground recipes the micro-variation seed may pick among (§8.3.5).
_GROUND_OPTIONS = {
    "editorial": ("mesh", "vignette", "flat"),
    "premium": ("vignette", "flat", "mesh"),
    "product": ("mesh", "vignette", "flat"),
    "dynamic": ("panel", "flat"),
    "sale": ("marquee", "panel"),
    "brutalist": ("flat", "grain"),
}

# --- factor keyword tables --------------------------------------------------

_GOAL_KEYWORDS = {
    "sale": ("sale", "clearance", "discount", "deal", "promo", "% off", "save",
             "flash", "coupon", "buy", "order", "limited time", "price"),
    "launch": ("launch", "new", "release", "introduc", "unveil", "debut",
               "arrival", "just dropped", "drop"),
    "awareness": ("awareness", "brand", "discover", "story", "mission",
                  "learn more", "follow", "community"),
}
_AUDIENCE_KEYWORDS = {
    "luxury": ("luxury", "luxe", "premium", "high-end", "high end", "exclusive",
               "connoisseur", "affluent"),
    "value": ("value", "deal", "budget", "affordable", "cheap", "bargain",
              "save", "price-conscious", "cost"),
    "gen-z": ("gen z", "gen-z", "young", "youth", "street", "teen", "tiktok",
              "trendy", "viral"),
    "prosumer": ("prosumer", "tech", "professional", "enthusiast", "power user",
                 "studio", "creator", "engineer"),
}
_TONE_KEYWORDS = {
    "bold": ("bold", "energetic", "loud", "vibrant", "punchy", "high energy"),
    "calm": ("calm", "minimal", "clean", "serene", "quiet", "understated", "elegant"),
    "warm": ("warm", "organic", "earthy", "natural", "cozy", "rustic"),
    "playful": ("playful", "fun", "cheeky", "whimsical", "bright"),
    "technical": ("technical", "precise", "engineered", "spec", "mono",
                  "industrial", "performance"),
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _classify(text: str, table: dict, default: str) -> str:
    """Highest keyword-hit wins; ties fall back to the fixed default."""
    text = (text or "").lower()
    best, best_hits = default, 0
    for label, keywords in table.items():
        hits = sum(1 for kw in keywords if kw in text)
        if hits > best_hits:
            best, best_hits = label, hits
    return best


def product_shape(product_bbox: dict | None) -> str:
    bbox = product_bbox or {}
    w = float(bbox.get("w") or 0)
    h = float(bbox.get("h") or 0)
    if w <= 0 or h <= 0:
        return "square"
    ratio = h / w
    if ratio >= 1.2:
        return "tall"
    if ratio <= 0.83:
        return "wide"
    return "square"


def extract_factors(
    variant_spec: dict,
    market_intelligence: dict | None = None,
    *,
    ratio: str = "1:1",
    product_count: int = 0,
    product_bbox: dict | None = None,
    variant_role: str = "A",
    brand_kit: dict | None = None,
) -> dict:
    """Assemble the six-factor vector (ARCH §8.3 step 1)."""
    intel = market_intelligence or {}
    goal_text = " ".join(
        str(variant_spec.get(key) or "")
        for key in ("variant_id", "visual_hierarchy")
    ) + " " + str(intel.get("core_usp") or "")
    goal = _classify(goal_text, _GOAL_KEYWORDS, "")
    if goal not in GOALS:
        goal = "sale" if variant_role == "B" else "launch"

    audience_text = str(intel.get("target_audience") or "")
    audience = _classify(audience_text, _AUDIENCE_KEYWORDS, "mass")

    mood = intel.get("moodboard_keywords") or []
    tone_text = str(intel.get("tone_of_voice") or "") + " " + " ".join(str(m) for m in mood)
    tone = _classify(tone_text, _TONE_KEYWORDS, "calm")

    return {
        "goal": goal,
        "audience": audience,
        "tone": tone,
        "ratio": ratio if ratio in _RATIO_LAYER else "1:1",
        "count": int(product_count or 0),
        "shape": product_shape(product_bbox),
        "brand": "branded" if brand_kit else "unbranded",
    }


def vote_category(factors: dict, variant_role: str = "A") -> str:
    """Category vote (§8.3 step 3) with role tie-break, then fixed order."""
    scores = {category: 0 for category in CATEGORIES}
    for table, key in (
        (_GOAL_VOTES, factors["goal"]),
        (_AUDIENCE_VOTES, factors["audience"]),
        (_TONE_VOTES, factors["tone"]),
    ):
        for category, weight in table.get(key, {}).items():
            scores[category] += weight

    count = factors.get("count", 0)
    if count >= 2:
        scores["product"] += 2
        scores["editorial"] += 1
    elif count == 1:
        scores["product"] += 1

    top = max(scores.values())
    if top == 0:
        return ROLE_PREFERENCE.get(variant_role, ROLE_PREFERENCE["A"])[0]

    contenders = [c for c in CATEGORIES if scores[c] == top]
    if len(contenders) == 1:
        return contenders[0]
    for category in ROLE_PREFERENCE.get(variant_role, ROLE_PREFERENCE["A"]):
        if category in contenders:
            return category
    for category in CATEGORY_ORDER:
        if category in contenders:
            return category
    return contenders[0]


def _product_layer(factors: dict) -> dict:
    count = factors.get("count", 0)
    if count == 0:
        return {}
    if count >= 2:
        return {"product_scale": 0.8}
    return {"product_scale": {"tall": 1.1, "wide": 0.9, "square": 1.0}[factors["shape"]]}


def resolve_knobs(factors: dict) -> dict:
    """Layered knob resolution: ratio → product → tone → audience → goal."""
    knobs = dict(_KNOB_DEFAULTS)
    layers = (
        _RATIO_LAYER.get(factors["ratio"], {}),
        _product_layer(factors),
        _TONE_LAYER.get(factors["tone"], {}),
        _AUDIENCE_LAYER.get(factors["audience"], {}),
        _GOAL_LAYER.get(factors["goal"], {}),
    )
    for layer in layers:
        knobs.update(layer)
    return knobs


def design_seed(factors: dict, slug: str) -> str:
    key = "|".join(
        str(factors[k]) for k in ("goal", "audience", "tone", "ratio", "count", "shape")
    ) + f"|{slug}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def _rng(seed_hex: str):
    """Deterministic xorshift32 → floats in [0, 1)."""
    state = int(seed_hex[:8], 16) or 1

    def nxt() -> float:
        nonlocal state
        state ^= (state << 13) & 0xFFFFFFFF
        state ^= state >> 17
        state ^= (state << 5) & 0xFFFFFFFF
        state &= 0xFFFFFFFF
        return state / 0xFFFFFFFF

    return nxt


def micro_variation(knobs: dict, category: str, seed: str) -> tuple[dict, str]:
    """Anti-sameness nudge of continuous knobs + one ground pick (§8.3.5)."""
    out = dict(knobs)
    rnd = _rng(seed)
    out["type_scale"] = round(_clamp(float(out.get("type_scale", 1.0)) + (rnd() - 0.5) * 0.04, 0.85, 1.15), 4)
    out["product_scale"] = round(_clamp(float(out.get("product_scale", 1.0)) + (rnd() - 0.5) * 0.06, 0.6, 1.2), 4)
    out["accent_strength"] = round(_clamp(float(out.get("accent_strength", 0.25)) + (rnd() - 0.5) * 0.1, 0.0, 1.0), 4)

    options = _GROUND_OPTIONS.get(category, (str(out.get("ground", "mesh")),))
    ground = options[int(rnd() * len(options)) % len(options)]
    out["ground"] = ground
    return out, ground


def _media_class(count: int) -> str:
    if count <= 0:
        return "media-single"
    if count == 1:
        return "media-single"
    if count == 2:
        return "media-duo"
    return "media-multi"


def _shape_class(shape: str) -> str:
    return {"square": "shape-square", "tall": "shape-tall", "wide": "shape-wide"}.get(shape, "shape-square")


def _validated_llm_overrides(
    variant_spec: dict,
    factors: dict,
    *,
    registry_slugs: set[str],
    llm=None,
) -> dict:
    """Optional advisory LLM contribution; validated, never raises (§8.3.6)."""
    try:
        data = None
        if llm is not None:
            data = llm(variant_spec, factors)
        else:
            from app.llm.gemini import complete_json, is_live

            if not is_live():
                return {}
            prompt = (
                "You are a performance ad art director. Given the brief, reply with STRICT "
                "JSON only: {template_slug, knobs:{density, ground, badge_display, "
                "cta_style, product_scale}}. Valid template_slug values: "
                f"{sorted(registry_slugs)}. Valid densities: {list(DENSITIES)}; grounds: "
                f"{list(GROUNDS)}; badge_display: {list(BADGE_DISPLAY)}; cta_style: "
                f"{list(CTA_STYLES)}; product_scale: 0.6-1.2. Brief: "
                f"{variant_spec.get('headline', '')} / {variant_spec.get('subtext', '')}"
            )
            data = complete_json("art_director_design", prompt)
        if not isinstance(data, dict):
            return {}

        out: dict = {}
        slug = data.get("template_slug")
        if isinstance(slug, str) and slug in registry_slugs:
            out["template_slug"] = slug
        knobs = data.get("knobs")
        if isinstance(knobs, dict):
            clean: dict = {}
            if knobs.get("density") in DENSITIES:
                clean["density"] = knobs["density"]
            if knobs.get("ground") in GROUNDS:
                clean["ground"] = knobs["ground"]
            if knobs.get("badge_display") in BADGE_DISPLAY:
                clean["badge_display"] = knobs["badge_display"]
            if knobs.get("cta_style") in CTA_STYLES:
                clean["cta_style"] = knobs["cta_style"]
            if "product_scale" in knobs:
                try:
                    clean["product_scale"] = round(_clamp(float(knobs["product_scale"]), 0.6, 1.2), 4)
                except (TypeError, ValueError):
                    pass
            if clean:
                out["knobs"] = clean
        return out
    except Exception as exc:  # never raises: offline is the baseline
        logger.warning("Design-decision LLM skipped: %s", exc)
        return {}


def build_design_plan(
    variant_spec: dict,
    market_intelligence: dict | None = None,
    *,
    ratio: str = "1:1",
    product_count: int = 0,
    product_bbox: dict | None = None,
    variant_role: str = "A",
    brand_kit: dict | None = None,
    category_map: dict | None = None,
    registry_slugs: set | None = None,
    default_slug: str = "bold-editorial",
    archetype_override: str | None = None,
    scene=None,
    llm=None,
) -> dict:
    """Deterministic design plan (§8). Optional LLM is validated, never raises.

    ``archetype_override`` is the EP-15 REQ-4.3 selector as a template category
    (``premium`` / ``editorial`` / ``sale`` / ``brutalist``). It replaces only
    the vote result; ``None`` (the default) keeps today's vote byte-for-byte.

    ``scene`` is the EP-17 optional factor (family + framing). It resolves into
    a staging plan stored beside the other knobs; absent/unresolvable → ``None``
    and the plan is byte-identical to today's (REQ-17.1 AC1/AC5).
    """
    factors = extract_factors(
        variant_spec,
        market_intelligence,
        ratio=ratio,
        product_count=product_count,
        product_bbox=product_bbox,
        variant_role=variant_role,
        brand_kit=brand_kit,
    )
    category = vote_category(factors, variant_role)
    if archetype_override in ARCHETYPE_CATEGORIES.values():
        category = archetype_override
    category_map = category_map or {}
    registry_slugs = registry_slugs or set()

    slug = category_map.get(category, default_slug)
    if registry_slugs and slug not in registry_slugs:
        slug = default_slug if default_slug in registry_slugs else next(iter(sorted(registry_slugs)), default_slug)

    knobs = resolve_knobs(factors)
    seed = design_seed(factors, slug)
    knobs, ground = micro_variation(knobs, category, seed)

    llm_out = _validated_llm_overrides(
        variant_spec, factors, registry_slugs=registry_slugs, llm=llm
    )
    if llm_out.get("template_slug"):
        slug = llm_out["template_slug"]
    for key, value in (llm_out.get("knobs") or {}).items():
        knobs[key] = value
    if "ground" in (llm_out.get("knobs") or {}):
        ground = knobs["ground"]

    return {
        "template_slug": slug,
        "archetype": category,
        "tokens": {},
        "layout_knobs": knobs,
        "ground": ground,
        "seed": seed,
        "media_class": _media_class(factors["count"]),
        "shape_class": _shape_class(factors["shape"]),
        "scene": resolve_scene(scene, factors["tone"]),
        "factors": factors,
    }


def plan_to_design_knobs(plan: dict) -> dict:
    """The persisted ``design_knobs`` dict (injected knob values, §8.1)."""
    knobs = dict(plan.get("layout_knobs") or {})
    if plan.get("ground"):
        knobs["ground"] = plan["ground"]
    if plan.get("media_class"):
        knobs["media_class"] = plan["media_class"]
    if plan.get("shape_class"):
        knobs["shape_class"] = plan["shape_class"]
    if plan.get("scene"):
        knobs["scene"] = dict(plan["scene"])
    return knobs


def attach_design_plan(variant_spec: dict, plan: dict) -> dict:
    """Write ``template_slug`` / ``archetype`` / ``design_knobs`` onto a spec (R6)."""
    variant_spec["template_slug"] = plan["template_slug"]
    variant_spec["archetype"] = plan["archetype"]
    variant_spec["design_knobs"] = plan_to_design_knobs(plan)
    return variant_spec


def body_hooks(plan: dict, ratio_class: str | None = None) -> tuple[list[str], str]:
    """Body classes + CSS custom-property declarations for a plan (§8.4 writer)."""
    knobs = plan.get("layout_knobs") or {}
    classes: list[str] = []
    if ratio_class:
        classes.append(ratio_class)
    if plan.get("ground"):
        classes.append(f"ground-{plan['ground']}")
    if knobs.get("density"):
        classes.append(f"density-{knobs['density']}")
    if knobs.get("cta_style"):
        classes.append(f"cta-{knobs['cta_style']}")
    if plan.get("media_class"):
        classes.append(plan["media_class"])
    if plan.get("shape_class"):
        classes.append(plan["shape_class"])

    declarations = []
    for key in VAR_KNOBS:
        if key in knobs:
            value = knobs[key]
            declarations.append(f"--{key.replace('_', '-')}: {value};")

    # EP-17: the scene layer rides the same injected-var/class contract. The
    # plate itself (``--scene-image``) is written by the engine, which owns the
    # template directory; absent scene → nothing is emitted (AC1).
    scene = plan.get("scene") or {}
    if scene.get("family"):
        classes.append(f"scene-{scene['family']}")
    if scene.get("light_angle") is not None:
        declarations.append(f"--scene-light-angle: {int(scene['light_angle'])}deg;")
    if scene.get("reflection_strength") is not None:
        declarations.append(f"--scene-reflection: {scene['reflection_strength']};")
    return classes, " ".join(declarations)
