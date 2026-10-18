"""Template library resolver (ARCHITECTURE-render-v2.md §3).

Loads a frozen ``templates/<slug>/{template.html,style.css,manifest.json}``
triple into a :class:`TemplateSpec` and resolves ``(slug, ratio)`` to a concrete
template with the ratio-default fallback. Deterministic; a missing or unknown
template is a logged warning, never a run failure (§3.5).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# backend/  (app/render/templates.py -> render -> app -> backend)
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPO_ROOT = os.path.dirname(BACKEND_DIR)
DEFAULT_TEMPLATE_DIR = os.path.join(REPO_ROOT, "templates")

# Frozen enums (ARCH §3.2 / DESIGN §4). Shared with the template-format tests.
RATIOS = ("1:1", "9:16", "16:9", "A4")
SLOT_TYPES = ("headline", "subtext", "product", "badge", "cta", "disclaimer", "logo")
CATEGORIES = ("editorial", "premium", "product", "dynamic", "sale", "brutalist")
ALIGNMENTS = ("left", "center", "right")

# The v2 ratio-default template (§3.5). ``bold-editorial`` for every ratio.
DEFAULT_SLUG = "bold-editorial"
RATIO_DEFAULT_SLUG = {ratio: DEFAULT_SLUG for ratio in RATIOS}


@dataclass(frozen=True)
class TemplateSpec:
    """A parsed template triple: manifest + the paths the engine needs."""

    slug: str
    directory: str
    manifest: dict
    html_path: str
    css_path: str

    @property
    def name(self) -> str:
        return str(self.manifest.get("name") or self.slug)

    @property
    def category(self) -> str | None:
        return self.manifest.get("category")

    @property
    def ratios(self) -> list[str]:
        ratios = self.manifest.get("ratios")
        return list(ratios) if isinstance(ratios, list) else []

    @property
    def slots(self) -> list[dict]:
        slots = self.manifest.get("slots")
        return list(slots) if isinstance(slots, list) else []

    @property
    def fonts(self) -> list[str]:
        fonts = self.manifest.get("fonts")
        return list(fonts) if isinstance(fonts, list) else []

    @property
    def notes(self) -> str:
        return str(self.manifest.get("notes") or "")

    def supports(self, ratio: str) -> bool:
        return ratio in self.ratios


class TemplateResolver:
    """Resolve a template slug + ratio to a :class:`TemplateSpec`."""

    def __init__(self, template_dir: str | None = None):
        self.template_dir = (
            template_dir
            or os.environ.get("CLEO_TEMPLATE_DIR")
            or DEFAULT_TEMPLATE_DIR
        )

    def list_slugs(self) -> list[str]:
        try:
            entries = os.listdir(self.template_dir)
        except OSError:
            return []
        slugs = []
        for entry in entries:
            manifest = os.path.join(self.template_dir, entry, "manifest.json")
            if os.path.isfile(manifest):
                slugs.append(entry)
        return sorted(slugs)

    def load(self, slug: str | None) -> TemplateSpec | None:
        if not slug:
            return None
        directory = os.path.join(self.template_dir, slug)
        manifest_path = os.path.join(directory, "manifest.json")
        if not os.path.isfile(manifest_path):
            return None
        try:
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, ValueError) as exc:
            logger.warning("Template %r manifest unreadable: %s", slug, exc)
            return None
        if not isinstance(manifest, dict):
            logger.warning("Template %r manifest is not an object", slug)
            return None
        return TemplateSpec(
            slug=slug,
            directory=directory,
            manifest=manifest,
            html_path=os.path.join(directory, "template.html"),
            css_path=os.path.join(directory, "style.css"),
        )

    def default_slug(self, ratio: str) -> str:
        return RATIO_DEFAULT_SLUG.get(ratio, DEFAULT_SLUG)

    def resolve(self, slug: str | None, ratio: str) -> TemplateSpec | None:
        """slug+ratio → template; ratio default on omission/unknown (§3.5)."""
        spec = self.load(slug)
        if spec is not None and spec.supports(ratio):
            return spec
        if spec is not None:
            logger.warning(
                "Template %r omits ratio %s; using ratio default", slug, ratio
            )
        elif slug:
            logger.warning("Unknown template %r; using ratio default", slug)

        default = self.load(self.default_slug(ratio))
        if default is not None and default.supports(ratio):
            return default
        # Last resort: any template that supports the ratio (never stretch).
        for candidate_slug in self.list_slugs():
            candidate = self.load(candidate_slug)
            if candidate is not None and candidate.supports(ratio):
                return candidate
        return default


def all_templates(template_dir: str | None = None) -> list[TemplateSpec]:
    resolver = TemplateResolver(template_dir)
    return [spec for slug in resolver.list_slugs() if (spec := resolver.load(slug))]


def category_slug_map(template_dir: str | None = None) -> dict[str, str]:
    """category → a registered slug, for the §8 category vote."""
    mapping: dict[str, str] = {}
    for spec in all_templates(template_dir):
        if spec.category and spec.category not in mapping:
            mapping[spec.category] = spec.slug
    return mapping
