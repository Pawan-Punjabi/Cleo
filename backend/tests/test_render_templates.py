"""Template-library contract tests (ARCHITECTURE-render-v2.md §9.1).

Browser-free. These guard the frozen ``manifest.json`` shape (DESIGN §4) and
the DOM/manifest mirror against drift, and they run today against the six
shipped templates. The geometry readback invariant (manifest mirror vs the
painted CSS) is engine-dependent and lives in ``test_render_html_integration``.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _render_support as rs  # noqa: E402

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

_TEMPLATE_DIRS = rs.template_dirs()
_SLUGS = [d.name for d in _TEMPLATE_DIRS]


def _require_templates() -> None:
    if not _TEMPLATE_DIRS:
        pytest.skip(f"no templates found under {rs.TEMPLATES_DIR}")


def test_all_six_expected_archetypes_present():
    _require_templates()
    assert set(_SLUGS) == rs.EXPECTED_SLUGS, (
        f"templates/ inventory drifted: found {sorted(_SLUGS)}"
    )


@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_template_directory_has_the_three_frozen_files(slug_dir: Path):
    for name in ("template.html", "style.css", "manifest.json"):
        assert (slug_dir / name).is_file(), f"{slug_dir.name} is missing {name}"


@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_manifest_parses_and_matches_the_frozen_shape(slug_dir: Path):
    manifest = rs.load_manifest(slug_dir)

    assert isinstance(manifest.get("name"), str) and manifest["name"].strip()
    assert isinstance(manifest.get("notes"), str)
    assert manifest.get("category") in rs.CATEGORIES, (
        f"{slug_dir.name}: category {manifest.get('category')!r} not in {sorted(rs.CATEGORIES)}"
    )

    ratios = manifest.get("ratios")
    assert isinstance(ratios, list) and ratios, f"{slug_dir.name}: ratios must be a non-empty list"
    assert set(ratios) <= set(rs.RATIOS), f"{slug_dir.name}: ratios {ratios} not a subset of {rs.RATIOS}"

    fonts = manifest.get("fonts")
    assert isinstance(fonts, list) and fonts, f"{slug_dir.name}: fonts must be a non-empty list"
    unknown = set(fonts) - rs.font_family_keys()
    assert not unknown, f"{slug_dir.name}: fonts not in typography_engine.FAMILIES: {sorted(unknown)}"

    slots = manifest.get("slots")
    assert isinstance(slots, list) and slots, f"{slug_dir.name}: slots must be a non-empty list"


@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_slot_ids_are_unique_and_types_are_in_the_seven_enum(slug_dir: Path):
    slots = rs.load_manifest(slug_dir)["slots"]
    ids = [s.get("id") for s in slots]
    assert len(ids) == len(set(ids)), f"{slug_dir.name}: duplicate slot ids {ids}"
    for s in slots:
        assert s.get("type") in rs.SLOT_TYPES, (
            f"{slug_dir.name}/{s.get('id')}: type {s.get('type')!r} not in {sorted(rs.SLOT_TYPES)}"
        )
        assert s.get("align") in rs.ALIGNMENTS, (
            f"{slug_dir.name}/{s.get('id')}: align {s.get('align')!r} not in {sorted(rs.ALIGNMENTS)}"
        )


@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_slot_coordinates_are_normalised_and_inside_the_canvas(slug_dir: Path):
    for s in rs.load_manifest(slug_dir)["slots"]:
        sid = s.get("id")
        for key in ("x", "y", "w", "h"):
            val = s.get(key)
            assert isinstance(val, (int, float)) and not isinstance(val, bool), (
                f"{slug_dir.name}/{sid}: {key} must be numeric, got {val!r}"
            )
            assert 0.0 <= float(val) <= 1.0, f"{slug_dir.name}/{sid}: {key}={val} outside 0..1"
        assert float(s["w"]) > 0 and float(s["h"]) > 0, f"{slug_dir.name}/{sid}: non-positive w/h"
        assert float(s["x"]) + float(s["w"]) <= 1.0 + 1e-9, (
            f"{slug_dir.name}/{sid}: x+w = {s['x'] + s['w']} > 1"
        )
        assert float(s["y"]) + float(s["h"]) <= 1.0 + 1e-9, (
            f"{slug_dir.name}/{sid}: y+h = {s['y'] + s['h']} > 1"
        )


@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_dom_slots_exactly_match_manifest_slots(slug_dir: Path):
    """The DOM's ``data-slot`` ids must equal the manifest's slot ids (DESIGN §4)."""
    html = (slug_dir / "template.html").read_text("utf-8")
    dom_ids = re.findall(r'data-slot=["\']([^"\']+)["\']', html)
    assert len(dom_ids) == len(set(dom_ids)), f"{slug_dir.name}: duplicate data-slot in DOM: {dom_ids}"

    manifest_ids = [s["id"] for s in rs.load_manifest(slug_dir)["slots"]]
    assert set(dom_ids) == set(manifest_ids), (
        f"{slug_dir.name}: DOM data-slot ids {sorted(set(dom_ids))} != manifest ids "
        f"{sorted(set(manifest_ids))}"
    )


@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_css_defines_a_rule_for_every_ratio_class(slug_dir: Path):
    css = (slug_dir / "style.css").read_text("utf-8")
    for ratio in rs.RATIOS:
        cls = rs.RATIO_CLASS[ratio]
        assert f".{cls}" in css, f"{slug_dir.name}: style.css never selects .{cls}"


# --- engine-dependent: manifest mirror vs painted CSS (guards DESIGN §4) -----


@pytest.mark.engine_seam
@pytest.mark.html_render
@pytest.mark.parametrize("slug_dir", _TEMPLATE_DIRS, ids=_SLUGS)
def test_readback_geometry_matches_manifest_mirror(slug_dir: Path):
    """Painted ``[data-slot]`` geometry must lie WITHIN its manifest box (R-2).

    Chief ruling (R-2 resolution): a manifest slot is the **reserved region** on
    the 1:1 canvas, not a painted mirror. The CSS may shrink-to-fit and reflow
    *inside* that region (badge/cta shrink to their text; auto-height text slots
    are shorter than reserved), so the invariant is CONTAINMENT, not equality:
    every painted edge must sit inside the reserved box plus ``tol``. A slot
    painting *outside* its reserved box is a real template (authoring) defect,
    reported per slot/template/key with its overflow amount.

    The manifest boxes are authored as **1:1** coordinates (each ``notes`` says
    so) and the CSS reflows per ratio, so only the 1:1 canvas is compared.
    NOTE (adversarial, R-2): the frozen flat ``slots[]`` shape cannot express a
    per-ratio mirror, so this test is necessarily 1:1-only. See the QA report.
    """
    mod = rs.check_engine_or_html()
    readback = rs.find_attr(mod, "readback_slots", "read_slots", "readback_geometry")
    if readback is None:
        pytest.skip("readback helper not exposed by app.render yet; name TBD with BackNode")

    manifest = rs.load_manifest(slug_dir)
    measured = readback(str(slug_dir), "1:1")  # app.render.chromium.readback_slots
    by_id = {m["id"]: m for m in manifest["slots"]}
    tol = 0.004  # ~4 px on 1080 — READBACK_TOLERANCE in ARCH §5.1 is ±1px/>2px warn.

    overflows: list[str] = []
    logo_missing = False
    for sid, m in by_id.items():
        got = measured.get(sid)
        if got is None:
            if sid == "logo":
                # The logo reserves a box but its src comes from
                # brand_kit.logo_path; with none set nothing is painted. Checked
                # after every other slot so its absence cannot mask an overflow.
                logo_missing = True
                continue
            overflows.append(f"{slug_dir.name}/{sid}: no readback geometry for slot")
            continue
        left = float(m["x"]) - float(got["x"])
        top = float(m["y"]) - float(got["y"])
        right = (float(got["x"]) + float(got["w"])) - (float(m["x"]) + float(m["w"]))
        bottom = (float(got["y"]) + float(got["h"])) - (float(m["y"]) + float(m["h"]))
        for edge, delta in (("x", left), ("y", top), ("x+w", right), ("y+h", bottom)):
            if delta > tol:
                overflows.append(
                    f"{slug_dir.name}/{sid}: {edge} escapes reserved box by {delta:.4f} "
                    f"(painted x={float(got['x']):.4f} y={float(got['y']):.4f} "
                    f"w={float(got['w']):.4f} h={float(got['h']):.4f}; reserved "
                    f"x={float(m['x']):.4f} y={float(m['y']):.4f} "
                    f"w={float(m['w']):.4f} h={float(m['h']):.4f}; tol={tol})"
                )

    assert not overflows, (
        "R-2: painted slot geometry escapes the manifest reserved region:\n  "
        + "\n  ".join(overflows)
    )
    if logo_missing:
        pytest.xfail(
            "logo slot absent from readback: no brand_kit.logo_path was supplied, "
            "so no logo is painted; supply a real logo path to verify its geometry"
        )
