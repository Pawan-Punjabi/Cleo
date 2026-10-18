"""Render-engine seam (ARCHITECTURE-render-v2.md §2).

One :class:`RenderEngine` protocol, two implementations, and a factory that
selects one from ``CLEO_RENDER_ENGINE`` (default ``pil``) with a per-state test
override (``state["render_engine"]``).

``PilRenderEngine`` wraps the existing ``render_poster_image`` unchanged, so the
default path stays byte-identical to the pre-seam renderer (Phase 0).
``ChromiumRenderEngine`` is imported lazily so importing ``app.render`` never
requires Playwright.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Protocol, runtime_checkable

from PIL import Image

logger = logging.getLogger(__name__)

DEFAULT_ENGINE = "pil"
VALID_ENGINES = ("pil", "html")
ENV_VAR = "CLEO_RENDER_ENGINE"


@runtime_checkable
class RenderEngine(Protocol):
    """The single render seam: layout + template → a PIL image (§2.1)."""

    name: str

    def render(
        self,
        layout: dict,
        template=None,
        product_images=None,
        logo_path: str | None = None,
        font_dir: str | None = None,
        *,
        design_knobs: dict | None = None,
        variant_spec: dict | None = None,
        debug_html: bool = False,
    ) -> Image.Image:  # pragma: no cover - structural
        ...


class PilRenderEngine:
    """Parity baseline: delegates to the untouched Pillow renderer."""

    name = "pil"

    def render(
        self,
        layout: dict,
        template=None,
        product_images=None,
        logo_path: str | None = None,
        font_dir: str | None = None,
        *,
        design_knobs: dict | None = None,
        variant_spec: dict | None = None,
        debug_html: bool = False,
    ) -> Image.Image:
        from app.canva_engine.renderer import render_poster_image

        return render_poster_image(
            layout,
            product_images=product_images,
            logo_path=logo_path,
        )


_PIL_ENGINE = PilRenderEngine()
_CHROMIUM_ENGINE = None
_ENGINE_LOCK = threading.Lock()


def _chromium_engine() -> "PilRenderEngine | object":
    global _CHROMIUM_ENGINE
    if _CHROMIUM_ENGINE is None:
        with _ENGINE_LOCK:
            if _CHROMIUM_ENGINE is None:
                from app.render.chromium import ChromiumRenderEngine

                _CHROMIUM_ENGINE = ChromiumRenderEngine()
    return _CHROMIUM_ENGINE


def get_render_engine(state: dict | None = None):
    """Return the engine for this run: state override → env → default ``pil``."""
    choice = None
    if state:
        override = state.get("render_engine")
        if override in VALID_ENGINES:
            choice = override
    if choice is None:
        choice = (os.environ.get(ENV_VAR) or DEFAULT_ENGINE).strip().lower()
    if choice not in VALID_ENGINES:
        logger.warning("Unknown %s=%r; falling back to %s", ENV_VAR, choice, DEFAULT_ENGINE)
        choice = DEFAULT_ENGINE
    if choice == "html":
        return _chromium_engine()
    return _PIL_ENGINE
