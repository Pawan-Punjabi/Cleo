"""Shared helpers for the HTML/Chromium render-path test suite.

This module is NOT a test module (leading underscore) — pytest will not
collect it. It centralises the frozen contracts from
``docs/ARCHITECTURE-render-v2.md`` and ``docs/DESIGN-poster-templates-v1.md``
so the render tests cannot drift from one another.

Import policy: the engine seam (``app.render``) is built by BackNode in a
parallel thread. Every helper that touches it degrades to a clean
``pytest.skip`` with a precise reason, so the default browser-free gate stays
green while the engine is in flight.
"""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

TESTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TESTS_DIR.parent
REPO_ROOT = BACKEND_DIR.parent
TEMPLATES_DIR = REPO_ROOT / "templates"

# --- frozen enums (ARCHITECTURE-render-v2.md §3.2 / DESIGN §4) --------------
SLOT_TYPES = {"headline", "subtext", "product", "badge", "cta", "disclaimer", "logo"}
ALIGNMENTS = {"left", "center", "right"}
CATEGORIES = {"editorial", "premium", "product", "dynamic", "sale", "brutalist"}
RATIOS = ("1:1", "9:16", "16:9", "A4")
RATIO_CLASS = {
    "1:1": "ratio-1-1",
    "9:16": "ratio-9-16",
    "16:9": "ratio-16-9",
    "A4": "ratio-a4",
}
# Exact ratio pixel dimensions (layout_adapter.get_aspect_ratio_dimensions).
RATIO_DIMS = {
    "1:1": (1080, 1080),
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "A4": (1240, 1754),
}

# The six shipped archetypes (DESIGN §7 / §11 inventory).
EXPECTED_SLUGS = {
    "bold-editorial",
    "minimal-premium",
    "product-hero",
    "split-diagonal",
    "sale-urgency",
    "neo-brutalist",
}


def template_dirs() -> list[Path]:
    if not TEMPLATES_DIR.is_dir():
        return []
    # ``_``-prefixed folders are shared asset libraries, not templates: the
    # EP-17 ``_scene-plates`` library sits beside the slug folders and has no
    # manifest/template triple (``TemplateResolver.list_slugs`` already skips it).
    return sorted(
        p for p in TEMPLATES_DIR.iterdir() if p.is_dir() and not p.name.startswith("_")
    )


def manifest_path(slug_dir: Path) -> Path:
    return slug_dir / "manifest.json"


def load_manifest(slug_dir: Path) -> dict[str, Any]:
    return json.loads(manifest_path(slug_dir).read_text("utf-8"))


def font_family_keys() -> set[str]:
    from app.cv_tools.typography_engine import FAMILIES

    return set(FAMILIES)


def _import_first(names: tuple[str, ...]) -> Any | None:
    for name in names:
        try:
            return importlib.import_module(name)
        except Exception:
            continue
    return None


def render_module() -> Any | None:
    """Return the app.render module if BackNode has landed it, else None."""
    return _import_first(("app.render", "app.render.engine", "app.render.factory"))


def find_attr(mod: Any, *names: str) -> Any | None:
    for name in names:
        if mod is None:
            continue
        try:
            return getattr(mod, name)
        except Exception:
            # app.render.__getattr__ imports playwright lazily; a missing
            # browser/extra must not error the browser-free gate.
            continue
    return None


def require_engine() -> Any:
    mod = render_module()
    if mod is None:
        pytest.skip(
            "app.render seam not present yet (BackNode building it in a parallel "
            "thread); engine-dependent test deferred"
        )
    return mod


def html_render_enabled() -> bool:
    return os.environ.get("CLEO_HTML_RENDER") == "1"


_CHROMIUM_OK: bool | None = None


def chromium_launch_ok() -> bool:
    """True only if Playwright can actually launch the engine's browser.

    The browser binary is an environment prerequisite (``playwright install
    chromium``); when it is absent the opt-in HTML tests skip instead of
    erroring. The result is cached for the run.
    """
    global _CHROMIUM_OK
    if _CHROMIUM_OK is not None:
        return _CHROMIUM_OK
    ok = False
    try:
        from playwright.sync_api import sync_playwright

        from app.render.chromium import _LAUNCH_ARGS

        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch(args=_LAUNCH_ARGS)
            browser.close()
            ok = True
        finally:
            pw.stop()
    except Exception:
        ok = False
    _CHROMIUM_OK = ok
    return ok


def require_html_render() -> None:
    if not html_render_enabled():
        pytest.skip(
            "real-Chromium render test; set CLEO_HTML_RENDER=1 to run "
            "(ARCHITECTURE-render-v2.md §7.4)"
        )
    if not chromium_launch_ok():
        pytest.skip(
            "Chromium headless binary not installed; run "
            "`python -m playwright install chromium` (R-1 environment prereq)"
        )


def check_engine_or_html() -> Any:
    """Both the seam and the real browser are needed for a full HTML render."""
    mod = require_engine()
    require_html_render()
    return mod


# --- a deterministic, engine-free fixture state -----------------------------

NEUTRAL_OVERRIDES = {
    "headline_font_scale": 1.0,
    "headline_y_offset_px": 0,
    "clamp_right_rail": False,
    "enforce_text_color_hex": None,
}

COMPLIANT_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#ffffff",
    "accent_hex": "#38bdf8",
}

# Dark text on a dark ground: fails WCAG on iteration 1 (drives the actuator).
FAILING_PALETTE = {
    "background_gradient": ["#0f172a", "#1e293b"],
    "recommended_text_color": "#0f172a",
    "accent_hex": "#38bdf8",
}


def variant_spec(palette: dict | None = None, **overrides: Any) -> dict[str, Any]:
    palette = palette or COMPLIANT_PALETTE
    spec = {
        "variant_id": "Variant A (test)",
        "headline": "Reclaimed Oak, Reimagined",
        "subtext": "Hand-finished solid oak built to outlast the trend cycle.",
        "discount_tag": "Editor's Pick",
        "cta_text": "Shop the Collection",
        "bg_gradient": list(palette["background_gradient"]),
        "text_color": palette["recommended_text_color"],
        "accent_color": palette["accent_hex"],
        "layout_overrides": dict(NEUTRAL_OVERRIDES),
    }
    spec.update(overrides)
    return spec


def build_state(palette: dict | None = None, **state_overrides: Any) -> dict[str, Any]:
    spec = variant_spec(palette)
    state: dict[str, Any] = {
        "run_id": "run_test0000",
        "product_name": "Aurora Headphones",
        "offer_objective": "Launch week 25% off",
        "product_description": "Noise-cancelling over-ear headphones.",
        "raw_image_paths": [],
        "clean_image_paths": [],
        "clean_image_path": None,
        "brand_kit": None,
        "product_bbox": {},
        "variant_a_spec": spec,
        "variant_b_spec": variant_spec(palette),
        "active_variant": "A",
        "variants": {},
        "iteration_count": 1,
    }
    state.update(state_overrides)
    return state
