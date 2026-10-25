"""Headless-Chromium render engine (ARCHITECTURE-render-v2.md §6).

Composes one self-contained HTML document from a :class:`TemplateSpec` plus the
variant/brand state, screenshots it at the exact ratio pixel dims, reads the
painted slot geometry back into ``canvas_layouts`` (§5.1) and returns a PIL
image. One browser process per process, lazily created under a lock; a fresh
context+page per render. Any failure falls back to the Pillow engine for that
render (§6.5) — a broken browser degrades quality, never fails generation.

The composed document is fully offline: the template CSS is inlined and its
``@font-face`` sources are embedded as ``data:`` URIs, so ``set_content`` needs
no file or network access (see the note on ``CLEO_RENDER_FONT_MODE``).
"""

from __future__ import annotations

import base64
import concurrent.futures
import io
import logging
import os
import re
import threading
from pathlib import Path

from PIL import Image

from app.render.decision import VAR_KNOBS, body_hooks
from app.render.engine import PilRenderEngine
from app.render.templates import TemplateResolver

logger = logging.getLogger(__name__)

RATIO_CLASS = {
    "1:1": "ratio-1-1",
    "9:16": "ratio-9-16",
    "16:9": "ratio-16-9",
    "A4": "ratio-a4",
}

# §6.3 launch flags — determinism + offline.
_LAUNCH_ARGS = [
    "--headless=new",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--hide-scrollbars",
    "--force-color-profile=srgb",
    "--font-render-hinting=none",
    "--disable-lcd-text",
    "--allow-file-access-from-files",
]

_DETERMINISM_CSS = (
    "*,*::before,*::after{animation:none !important;transition:none !important;"
    "caret-color:transparent !important;}"
)

_FILL_JS = """
(payload) => {
  for (const item of payload) {
    const el = document.querySelector(item.selector);
    if (!el) continue;
    if (item.hide) { el.style.display = 'none'; continue; }
    if (item.src) { el.setAttribute('src', item.src); }
    if (item.text !== undefined && item.text !== null) { el.textContent = item.text; }
  }
}
"""

_READY_JS = """
() => Promise.all([
  (document.fonts && document.fonts.ready) ? document.fonts.ready : Promise.resolve(),
  ...Array.from(document.images).map((img) => img.decode().catch(() => null)),
])
"""

_READBACK_JS = """
() => {
  const out = {};
  document.querySelectorAll('[data-slot]').forEach((el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    out[el.getAttribute('data-slot')] = {
      x: r.x, y: r.y, w: r.width, h: r.height,
      display: cs.display, visibility: cs.visibility, opacity: cs.opacity,
    };
  });
  return out;
}
"""

_ICON_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".webp": "image/webp", ".svg": "image/svg+xml"}
_FONT_RE = re.compile(r'url\(\s*["\']?([^"\')]+\.ttf)["\']?\s*\)')
_LINK_RE = re.compile(r'<link[^>]*href=["\']style\.css["\'][^>]*>', re.IGNORECASE)
_BODY_RE = re.compile(r'<body([^>]*)>', re.IGNORECASE)
# Template comments legitimately mention the literal string "<body>" (e.g. the
# design-knob layer notes "the renderer writes the plan onto <body>"). Those
# must never be mistaken for the real document body when injecting the ratio
# class, so the match is taken against a comment-masked copy of the document.
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)


def _mask_comments(text: str) -> str:
    """Blank out HTML/CSS comment bodies, preserving every character offset."""
    text = _HTML_COMMENT_RE.sub(lambda m: " " * len(m.group(0)), text)
    return _CSS_COMMENT_RE.sub(lambda m: " " * len(m.group(0)), text)


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    value = hex_str.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _mix_lighten(hex_str: str, t: float) -> str:
    """Blend a hex toward white by ``t`` — the derived ``--bg-3`` (§3.3)."""
    try:
        r, g, b = _hex_to_rgb(hex_str)
    except Exception:
        return hex_str
    r = int(round(r + (255 - r) * t))
    g = int(round(g + (255 - g) * t))
    b = int(round(b + (255 - b) * t))
    return f"#{r:02x}{g:02x}{b:02x}"


def _image_data_uri(src) -> str | None:
    if src is None:
        return None
    if isinstance(src, Image.Image):
        buf = io.BytesIO()
        src.convert("RGBA").save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    if isinstance(src, (str, os.PathLike)):
        path = Path(src)
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        mime = _ICON_MIME.get(path.suffix.lower(), "image/png")
        return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    return None


def _css_string(value) -> str:
    """Escape a content string for safe interpolation into a CSS ``"…"`` value."""
    text = str(value if value is not None else "")
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def _font_mode() -> str:
    # Default ``embed``: set_content runs on an about:blank origin where
    # file:// subresources are blocked, so the default base-href/link path in
    # ARCH §6.4 cannot load fonts. ``file`` restores the doc's default.
    return (os.environ.get("CLEO_RENDER_FONT_MODE") or "embed").strip().lower()


def _inline_css(css_text: str, template_dir: str) -> str:
    if _font_mode() == "file":
        return css_text
    base = Path(template_dir)

    def _replace(match: re.Match) -> str:
        rel = match.group(1)
        if rel.startswith("data:") or rel.startswith("http"):
            return match.group(0)
        font_path = (base / rel).resolve()
        try:
            raw = font_path.read_bytes()
        except OSError:
            return match.group(0)
        data = base64.b64encode(raw).decode("ascii")
        return f'url("data:font/ttf;base64,{data}")'

    return _FONT_RE.sub(_replace, css_text)


def _override_css(overrides: dict | None, ratio: str) -> str:
    """Compliance actuator → high-specificity CSS keyed on data-slot (§5.4)."""
    if not overrides:
        return ""
    parts: list[str] = []
    try:
        scale = float(overrides.get("headline_font_scale", 1.0) or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    try:
        dy = int(overrides.get("headline_y_offset_px", 0) or 0)
    except (TypeError, ValueError):
        dy = 0
    if scale != 1.0 or dy:
        origin = "50% 0"
        parts.append(
            f'[data-slot="headline"]{{transform:scale({scale}) translateY({dy}px);'
            f"transform-origin:{origin};}}"
        )
    if overrides.get("clamp_right_rail") and ratio == "9:16":
        selector = ",".join(
            f'.ratio-9-16 [data-slot="{sid}"]'
            for sid in ("headline", "subtext", "badge", "cta", "disclaimer")
        )
        parts.append(f"{selector}{{right:18%;width:auto;max-width:none;}}")
    return "".join(parts)


def _tokens_from_layout(layout: dict) -> dict:
    """Derive the §3.3 colour tokens from a ready layout dict (single source)."""
    from app.cv_tools.wcag_contrast import suggested_foreground

    gradient = list(layout.get("background_gradient") or ["#0f172a", "#1e293b"])
    bg1 = gradient[0]
    bg2 = gradient[1] if len(gradient) > 1 else gradient[0]

    by_type: dict[str, dict] = {}
    for el in layout.get("elements", []):
        by_type.setdefault(el.get("type"), el)

    text = (by_type.get("headline") or {}).get("color") or "#ffffff"
    accent = (
        (by_type.get("badge") or {}).get("bg_color")
        or (by_type.get("subtext") or {}).get("color")
        or "#38bdf8"
    )
    disclaimer = (by_type.get("disclaimer") or {}).get("text") or ""

    try:
        accent_ink = suggested_foreground(accent)
    except Exception:
        accent_ink = "#0b1020"

    return {
        "bg1": bg1,
        "bg2": bg2,
        "bg3": _mix_lighten(bg2, 0.12),
        "text": text,
        "accent": accent,
        "accent_ink": accent_ink,
        "disclaimer": disclaimer,
    }


def _plan_from_knobs(design_knobs: dict | None) -> dict | None:
    if not design_knobs:
        return None
    if "layout_knobs" in design_knobs:
        return design_knobs
    return {
        "layout_knobs": {k: v for k, v in design_knobs.items() if k in VAR_KNOBS},
        "ground": design_knobs.get("ground"),
        "media_class": design_knobs.get("media_class"),
        "shape_class": design_knobs.get("shape_class"),
        "scene": design_knobs.get("scene"),
    }


# EP-17: the curated scene-plate library lives beside the template folders
# (``templates/_scene-plates``) so Pixel can author it without touching code.
_SCENE_PLATE_DIRNAME = "_scene-plates"


def _scene_plate_uri(template, scene: dict | None) -> str | None:
    """Data-URI for ``scene``'s plate, or ``None`` when no plate is authored.

    A missing plate is the documented degradation path (REQ-17.1 AC5): the
    caller then emits no scene class/var and the render is today's grounded
    cut-out. Framing picks ``<family>-<framing>.png`` first, then the
    framing-agnostic ``<family>.png``.
    """
    if not scene or not scene.get("family"):
        return None
    directory = Path(getattr(template, "directory", "") or "")
    plate_dir = directory.parent / _SCENE_PLATE_DIRNAME
    family = str(scene["family"])
    framing = str(scene.get("framing") or "")
    candidates = []
    if framing:
        candidates.append(plate_dir / f"{family}-{framing}.png")
    candidates.append(plate_dir / f"{family}.png")
    for path in candidates:
        if path.is_file():
            return _image_data_uri(path)
    return None


def compose_html(
    template,
    layout: dict,
    *,
    design_knobs: dict | None = None,
    variant_spec: dict | None = None,
    product_images=None,
    logo_path: str | None = None,
    hide_missing: bool = True,
) -> tuple[str, list[dict]]:
    """Build the self-contained HTML document + the slot-fill payload.

    ``hide_missing`` hides slots that have no bound content (a logo with no
    brand kit, a suppressed badge). The authoring-invariant readback passes
    ``False`` so the template's own placeholder geometry is measured.
    """
    html = Path(template.html_path).read_text(encoding="utf-8")
    css = Path(template.css_path).read_text(encoding="utf-8") if Path(template.css_path).is_file() else ""
    css = _inline_css(css, template.directory)

    ratio = layout.get("aspect_ratio", "1:1")
    ratio_class = RATIO_CLASS.get(ratio, "ratio-1-1")
    canvas_w = int(layout.get("width", 1080))
    canvas_h = int(layout.get("height", 1080))

    tokens = _tokens_from_layout(layout)
    plan = _plan_from_knobs(design_knobs)

    # EP-17: stage the product only when a scene factor resolved AND its plate
    # exists. ``None`` here means the run keeps today's render exactly.
    scene = (plan or {}).get("scene") or None
    scene_uri = _scene_plate_uri(template, scene) if scene else None
    if scene_uri is None and layout.get("background_image"):
        bg_val = layout.get("background_image")
        if isinstance(bg_val, Image.Image):
            buf = io.BytesIO()
            bg_val.save(buf, format="PNG")
            scene_uri = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"
        elif isinstance(bg_val, str) and os.path.isfile(bg_val):
            scene_uri = _image_data_uri(bg_val)

    if scene is not None and scene_uri is None:
        logger.warning(
            "Scene plate missing for %s/%s; rendering the grounded cut-out",
            scene.get("family"), scene.get("framing"),
        )
        scene = None
    if scene is None and plan is not None:
        plan = {**plan, "scene": None}

    classes, declarations = body_hooks(plan or {}, ratio_class=ratio_class)
    class_attr = " ".join(classes)

    product_uri = _image_data_uri((product_images or [None])[0]) if product_images else None
    logo_uri = _image_data_uri(logo_path)
    overrides = (variant_spec or {}).get("layout_overrides")

    # EP-16 (OQ-3): the was/now pair rides the existing injected custom-property
    # channel (the ``--disclaimer-text`` precedent) — frozen interface names
    # consumed by Frontline: --price-now, --price-was, --price-claim. Only
    # emitted when the value is present, so a run without EP-16 inputs is
    # unchanged.
    price_now = (variant_spec or {}).get("price_now")
    price_was = (variant_spec or {}).get("price_was")
    price_claim = (variant_spec or {}).get("discount_tag")

    token_css = (
        f":root, body, .poster {{"
        f"--bg-1:{tokens['bg1']};--bg-2:{tokens['bg2']};--bg-3:{tokens['bg3']};"
        f"--text:{tokens['text']};--accent:{tokens['accent']};"
        f"--accent-ink:{tokens['accent_ink']};"
        f'--disclaimer-text:"{tokens["disclaimer"]}";'
        f"--canvas-w:{canvas_w};--canvas-h:{canvas_h};"
        + (f'--price-now:"{_css_string(price_now)}";' if price_now else "")
        + (f'--price-was:"{_css_string(price_was)}";' if price_was else "")
        + (f'--price-claim:"{_css_string(price_claim)}";' if price_claim else "")
        + (f'--product-image:url("{product_uri}");' if product_uri else "")
        + (f'--logo-image:url("{logo_uri}");' if logo_uri else "")
        + (f'--scene-image:url("{scene_uri}");' if scene_uri else "")
        + "}"
        + (f"body{{{declarations}}}" if declarations else "")
    )
    inject_css = _DETERMINISM_CSS + token_css + _override_css(overrides, ratio)

    style_block = (
        f'<style id="cleo-template-css">{css}</style>'
        f'<style id="cleo-inject">{inject_css}</style>'
    )
    if _LINK_RE.search(html):
        # Function replacement: the inlined CSS contains backslash escapes
        # (e.g. "\2019") that re.sub would treat as group references.
        html = _LINK_RE.sub(lambda _m: style_block, html, count=1)
    else:
        html = html.replace("</head>", style_block + "</head>", 1)

    # Compose the body class list (replace whatever the template authored).
    # Match the real <body> only: comment bodies are masked so a literal
    # "<body>" inside an authoring note is never rewritten (see _mask_comments).
    def _body_sub(attrs: str) -> str:
        attrs = re.sub(r'\s*class\s*=\s*"[^"]*"', "", attrs)
        attrs = re.sub(r"\s*class\s*=\s*'[^']*'", "", attrs)
        return f'<body class="{class_attr}"{attrs}>'

    match = _BODY_RE.search(_mask_comments(html))
    if match:
        html = html[:match.start()] + _body_sub(match.group(1)) + html[match.end():]

    # --- slot fill payload ---
    payload: list[dict] = []
    for el in layout.get("elements", []):
        slot_id = el.get("id")
        el_type = el.get("type")
        if not slot_id:
            continue
        if el_type == "product":
            if product_uri:
                payload.append({"selector": f'[data-slot="{slot_id}"] img', "src": product_uri})
            continue
        if el_type == "logo":
            hide = hide_missing and logo_uri is None
            payload.append({"selector": f'[data-slot="{slot_id}"]',
                            "src": logo_uri, "hide": hide})
            continue
        payload.append({"selector": f'[data-slot="{slot_id}"]', "text": el.get("text", "")})

    # Hide slots the plan suppressed or that the layout omits.
    if hide_missing and plan and plan.get("layout_knobs", {}).get("badge_display") == "none":
        payload.append({"selector": '[data-slot="badge"]', "hide": True})
    present = {el.get("id") for el in layout.get("elements", [])}
    if hide_missing and "logo" not in present:
        payload.append({"selector": '[data-slot="logo"]', "hide": True})

    return html, payload


class ChromiumRenderEngine:
    """Render via a lazily-created Playwright Chromium singleton (§6.6)."""

    name = "html"

    def __init__(self) -> None:
        self._playwright = None
        self._browser = None
        self._lock = threading.Lock()

    # -- browser lifecycle ---------------------------------------------------
    def _get_browser(self):
        if self._browser is not None:
            return self._browser
        with self._lock:
            if self._browser is None:
                from playwright.sync_api import sync_playwright

                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.launch(args=_LAUNCH_ARGS)
        return self._browser

    def _timeout_ms(self) -> int:
        try:
            seconds = float(os.environ.get("CLEO_RENDER_TIMEOUT") or 8)
        except (TypeError, ValueError):
            seconds = 8.0
        return max(1, int(seconds * 1000))

    # -- render --------------------------------------------------------------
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
        try:
            if template is None:
                raise ValueError("ChromiumRenderEngine requires a TemplateSpec")
            canvas_w = int(layout.get("width", 1080))
            canvas_h = int(layout.get("height", 1080))
            html, payload = compose_html(
                template,
                layout,
                design_knobs=design_knobs,
                variant_spec=variant_spec,
                product_images=product_images,
                logo_path=logo_path,
            )
            if debug_html or os.environ.get("CLEO_RENDER_DEBUG") == "1":
                self._dump_debug(html, layout)

            browser = self._get_browser()
            context = browser.new_context(
                viewport={"width": canvas_w, "height": canvas_h},
                device_scale_factor=1,
            )
            try:
                page = context.new_page()
                page.set_default_timeout(self._timeout_ms())
                page.route("**", lambda route: (
                    route.abort()
                    if not route.request.url.startswith(("data:", "file:", "about:"))
                    else route.continue_()
                ))
                page.set_content(html, wait_until="load")
                page.evaluate(_FILL_JS, payload)
                page.evaluate(_READY_JS)
                measured = page.evaluate(_READBACK_JS)
                merge_readback(layout, measured)
                png = page.screenshot(
                    type="png", animations="disabled", caret="hide",
                    full_page=False, omit_background=False,
                )
            finally:
                context.close()
            return Image.open(io.BytesIO(png)).convert("RGBA")
        except Exception as exc:  # §6.5: never fail the run
            logger.warning("Chromium render failed (%s); falling back to PIL", exc)
            return PilRenderEngine().render(
                layout, template, product_images, logo_path, font_dir
            )

    def _dump_debug(self, html: str, layout: dict) -> None:
        try:
            base = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "static", "renders", str(layout.get("run_id") or "debug"),
            )
            os.makedirs(base, exist_ok=True)
            ratio = str(layout.get("aspect_ratio", "1-1")).replace(":", "-")
            with open(os.path.join(base, f"debug_{ratio}.html"), "w", encoding="utf-8") as handle:
                handle.write(html)
        except OSError:
            pass


def merge_readback(layout: dict, measured: dict, warn_px: float = 2.0) -> dict:
    """Merge measured ``[data-slot]`` geometry into element dicts (§5.1).

    A zero-area / hidden slot is dropped from ``canvas_layouts`` (§8.5).

    R-2 (Chief ruling): the layout element box is the manifest **reserved
    region**, and the authoring invariant is CONTAINMENT — the painted CSS may
    shrink-to-fit and reflow *inside* it (badge/cta shrink to their text,
    auto-height copy is shorter than reserved). So this warns only when a
    painted edge escapes the reserved box by more than ``warn_px`` — a genuine
    authoring defect — never on normal shrink-to-fit. The merged element still
    records the true painted geometry (it is what actually rendered).
    """
    kept: list[dict] = []
    for el in layout.get("elements", []):
        meas = measured.get(el.get("id"))
        if meas is None:
            kept.append(el)
            continue
        if meas.get("display") == "none" or meas.get("visibility") == "hidden":
            continue
        w, h = float(meas.get("w", 0)), float(meas.get("h", 0))
        if w <= 0.5 or h <= 0.5:
            continue
        painted = (float(meas["x"]), float(meas["y"]), w, h)
        reserved = (float(el.get("x", 0)), float(el.get("y", 0)),
                    float(el.get("w", 0)), float(el.get("h", 0)))
        escapes = (
            reserved[0] - painted[0],                                  # painted left
            reserved[1] - painted[1],                                  # painted top
            (painted[0] + painted[2]) - (reserved[0] + reserved[2]),    # painted right
            (painted[1] + painted[3]) - (reserved[1] + reserved[3]),    # painted bottom
        )
        if any(delta > warn_px for delta in escapes):
            # Containment escape: the CSS paints OUTSIDE the reserved box.
            logger.warning(
                "readback escape on slot %r: painted=(%.1f,%.1f,%.1f,%.1f) "
                "escapes reserved=(%.1f,%.1f,%.1f,%.1f) by L=%.1f T=%.1f R=%.1f B=%.1f px",
                el.get("id"), *painted, *reserved, *escapes,
            )
        el["x"] = int(round(painted[0]))
        el["y"] = int(round(painted[1]))
        el["w"] = int(round(w))
        el["h"] = int(round(h))
        kept.append(el)
    layout["elements"] = kept
    return layout


def readback_slots(
    template_dir: str,
    ratio: str,
    variant_spec: dict | None = None,
) -> dict:
    """Measured slot geometry for a template, as **normalised** fractions.

    Standalone readback helper used by the template-authoring invariant test
    (manifest mirror vs painted CSS, ARCH §5.1). Returns
    ``{slot_id: {x, y, w, h}}`` in 0–1 canvas fractions.
    """
    ratio = ratio if ratio in RATIO_CLASS else "1:1"
    path = Path(template_dir).resolve()
    resolver = TemplateResolver(template_dir=str(path.parent))
    template = resolver.load(path.name)
    if template is None:
        return {}

    if variant_spec is None:
        from app.render.template_binder import build_layout

        variant_spec = {
            "headline": "Headline", "subtext": "Subtext", "discount_tag": "Badge",
            "cta_text": "CTA", "bg_gradient": ["#0f172a", "#1e293b"],
            "text_color": "#ffffff", "accent_color": "#38bdf8",
        }
        layout = build_layout(template, ratio, variant_spec)
    else:
        from app.render.template_binder import build_layout

        layout = build_layout(template, ratio, variant_spec)

    html, payload = compose_html(template, layout, variant_spec=variant_spec, hide_missing=False)
    canvas_w = int(layout["width"])
    canvas_h = int(layout["height"])

    # Playwright's sync API refuses to start when an asyncio loop is active on
    # the calling thread (pytest.ini sets asyncio_mode=auto, so the normal gate
    # runs one) and its objects are bound to their creating thread. All browser
    # work therefore runs on one dedicated worker thread that owns no loop, so
    # readback_slots() is safe whether or not the caller has a running loop.
    measured = _readback_executor().submit(
        _measure_slots_in_browser, html, payload, canvas_w, canvas_h
    ).result()

    normalised: dict = {}
    for slot_id, m in measured.items():
        if m.get("display") == "none" or float(m.get("w", 0)) <= 0.5:
            continue
        normalised[slot_id] = {
            "x": float(m["x"]) / canvas_w,
            "y": float(m["y"]) / canvas_h,
            "w": float(m["w"]) / canvas_w,
            "h": float(m["h"]) / canvas_h,
        }
    return normalised


_READBACK_BROWSER = None
_READBACK_LOCK = threading.Lock()
_READBACK_EXECUTOR: concurrent.futures.ThreadPoolExecutor | None = None
_READBACK_EXECUTOR_LOCK = threading.Lock()


def _readback_executor() -> concurrent.futures.ThreadPoolExecutor:
    """Single dedicated worker thread for all sync-Playwright readback work.

    One long-lived thread (never the caller's) means the browser is created on,
    and only ever touched from, a thread with no running asyncio loop — the
    precondition ``playwright.sync_api`` enforces.
    """
    global _READBACK_EXECUTOR
    if _READBACK_EXECUTOR is None:
        with _READBACK_EXECUTOR_LOCK:
            if _READBACK_EXECUTOR is None:
                _READBACK_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="cleo-readback"
                )
    return _READBACK_EXECUTOR


def _measure_slots_in_browser(html, payload, canvas_w, canvas_h):
    """Runs ONLY on the ``_readback_executor`` thread (see its docstring)."""
    browser = _readback_browser()
    context = browser.new_context(
        viewport={"width": canvas_w, "height": canvas_h}, device_scale_factor=1
    )
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        page.set_content(html, wait_until="load")
        page.evaluate(_FILL_JS, payload)
        page.evaluate(_READY_JS)
        return page.evaluate(_READBACK_JS)
    finally:
        context.close()


def _readback_browser():
    """Lazily launch the readback browser; must run on the executor thread."""
    global _READBACK_BROWSER
    if _READBACK_BROWSER is None:
        with _READBACK_LOCK:
            if _READBACK_BROWSER is None:
                from playwright.sync_api import sync_playwright

                pw = sync_playwright().start()
                _READBACK_BROWSER = pw.chromium.launch(args=_LAUNCH_ARGS)
    return _READBACK_BROWSER
