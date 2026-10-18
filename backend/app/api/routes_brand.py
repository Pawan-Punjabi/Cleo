"""Brand Kit Vault HTTP surface (REQ-9, api-contract-v1.md §3.4).

Two routes only: ``POST /api/brand-kit`` (create-only, no upsert) and the
read-only companion ``GET /api/brand-kit/{brand_id}``. No list endpoint in
v1 — the client retains its issued id (D8). Brand-route errors always use
the §2 object shape ``{"detail": {"code", "message"}}`` with the §4 codes;
the framework 422 remains for a missing ``brand_name``.

Validation is all-or-nothing: on any failure nothing is persisted and no
logo file is written.
"""

from __future__ import annotations

import io
import os
import re
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image

from app.db.engine import get_session
from app.db.orm import BrandKit
from app.cv_tools.typography_engine import FAMILY_DISPLAY

router = APIRouter()

# backend/  (app/api/routes_brand.py -> api -> app -> backend)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

_MAX_NAME_CHARS = 80
_MAX_DISCLAIMER_CHARS = 300
_MAX_LOGO_BYTES = 10 * 1024 * 1024
_MAX_LOGO_EDGE = 4096

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$")


def _object_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message}
    )


def _normalize_hex(raw: str, code: str = "invalid_hex") -> str:
    """Normalize ``#``-optional 3/6-digit hex to lowercase ``#rrggbb``."""
    value = (raw or "").strip()
    if not value.startswith("#"):
        value = "#" + value
    if not _HEX_RE.match(value):
        raise _object_error(400, code, "Color must be a 3- or 6-digit hex value.")
    hex_body = value[1:].lower()
    if len(hex_body) == 3:
        hex_body = "".join(c * 2 for c in hex_body)
    return f"#{hex_body}"


def _read_and_validate_logo(upload: UploadFile | None) -> bytes | None:
    """Validate the optional logo per §3.4: PNG with alpha, ≤10 MB, ≤4096 px.

    Returns the file bytes, or ``None`` when no file was supplied. On any
    failure an ``invalid_logo`` 400 is raised — nothing is written.
    """
    if upload is None or not upload.filename:
        return None
    data = upload.file.read()
    if not data:
        return None
    if len(data) > _MAX_LOGO_BYTES:
        raise _object_error(
            400, "invalid_logo", "Logo must be a PNG with alpha, ≤10 MB, ≤4096 px."
        )
    if upload.filename.lower().endswith(".svg"):
        raise _object_error(
            400, "invalid_logo", "Logo must be a PNG with alpha, ≤10 MB, ≤4096 px."
        )
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise _object_error(
            400, "invalid_logo", "Logo must be a PNG with alpha, ≤10 MB, ≤4096 px."
        )
    if img.format != "PNG":
        raise _object_error(
            400, "invalid_logo", "Logo must be a PNG with alpha, ≤10 MB, ≤4096 px."
        )
    has_alpha = img.mode == "RGBA" or (
        img.mode == "LA"
        or (img.mode == "P" and "transparency" in img.info)
    )
    if not has_alpha:
        raise _object_error(
            400, "invalid_logo", "Logo must be a PNG with alpha, ≤10 MB, ≤4096 px."
        )
    if max(img.size) > _MAX_LOGO_EDGE:
        raise _object_error(
            400, "invalid_logo", "Logo must be a PNG with alpha, ≤10 MB, ≤4096 px."
        )
    # Convert any palette/alpha variant to a flat RGBA PNG up front so the
    # renderer's alpha-weighted mean reads a consistent format later.
    rgba = img.convert("RGBA")
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    return buf.getvalue()


def _kit_response(kit: BrandKit) -> dict:
    """BrandKitResponse (8 documented keys); optional fields null when unset."""
    logo_url = (
        f"/static/uploads/{os.path.basename(kit.logo_path)}" if kit.logo_path else None
    )
    return {
        "status": "success",
        "brand_id": kit.id,
        "brand_name": kit.brand_name,
        "logo_url": logo_url,
        "primary_hex": kit.primary_hex,
        "secondary_hex": kit.secondary_hex,
        "font_family_preference": kit.font_family_preference,
        # Contract §3.4: every optional field is null when unset — the form
        # default is "", but an omitted disclaimer must never echo "" (a
        # legacy "" row is normalized here too).
        "default_disclaimer": kit.default_disclaimer or None,
    }


@router.post("/brand-kit")
async def create_brand_kit(
    brand_name: str = Form(...),
    logo_file: UploadFile | None = File(default=None),
    primary_hex: str = Form(""),
    secondary_hex: str = Form(""),
    font_family_preference: str = Form(""),
    default_disclaimer: str = Form(""),
):
    """Create a brand kit. Always inserts; no upsert, no name uniqueness.

    Validation order is the documented one: ``brand_name`` → ``primary_hex``
    → ``secondary_hex`` → ``font_family_preference`` → ``default_disclaimer``
    → ``logo_file``.
    """
    # 1. brand_name (missing from the request is the framework 422; present
    #    but blank/whitespace or over-length is the 400 object shape).
    name = (brand_name or "").strip()
    if not name or len(name) > _MAX_NAME_CHARS:
        raise _object_error(
            400,
            "invalid_brand_name",
            "Brand name must be 1–80 characters.",
        )

    # 2/3. hex colors (normalized, validated).
    normalized_primary = _normalize_hex(primary_hex) if (primary_hex or "").strip() else None
    normalized_secondary = _normalize_hex(secondary_hex) if (secondary_hex or "").strip() else None

    # 4. font family (case-insensitive canonical token).
    font_pref_raw = (font_family_preference or "").strip()
    canonical_font = None
    if font_pref_raw:
        for display in FAMILY_DISPLAY.values():
            if display.lower() == font_pref_raw.lower():
                canonical_font = display
                break
        if canonical_font is None:
            raise _object_error(
                400,
                "invalid_font_family",
                "Font must be one of the four documented families.",
            )

    # 5. disclaimer length.
    disclaimer_raw = (default_disclaimer or "").strip()
    if len(disclaimer_raw) > _MAX_DISCLAIMER_CHARS:
        raise _object_error(
            400,
            "disclaimer_too_long",
            "Disclaimer must be 300 characters or fewer.",
        )

    # 6. logo (validated fully before anything is written).
    logo_bytes = _read_and_validate_logo(logo_file)

    # All-or-nothing is now guaranteed: everything above is validated.
    brand_id = "brand_" + uuid.uuid4().hex[:12]
    logo_path: str | None = None
    if logo_bytes is not None:
        # brand_id already carries the "brand_" prefix (§3.4 sample:
        # /static/uploads/brand_4a8f9c2d1e0b_logo.png).
        filename = f"{brand_id}_logo.png"
        logo_path = os.path.join(UPLOAD_DIR, filename)
        with open(logo_path, "wb") as handle:
            handle.write(logo_bytes)

    try:
        with get_session() as session:
            kit = BrandKit(
                id=brand_id,
                brand_name=name,
                logo_path=logo_path,
                primary_hex=normalized_primary,
                secondary_hex=normalized_secondary,
                font_family_preference=canonical_font,
                # Store unset as NULL (not ""), matching the §3.4 "optional
                # fields serialize as null" rule at write time as well.
                default_disclaimer=disclaimer_raw or None,
            )
            session.add(kit)
    except Exception:
        # Keep the failure atomic: no row without its file, no file without
        # its row.
        if logo_path and os.path.isfile(logo_path):
            os.remove(logo_path)
        raise

    return _kit_response(kit)


@router.get("/brand-kit/{brand_id}")
def get_brand_kit(brand_id: str):
    """Read-only companion: identical BrandKitResponse, no side effects."""
    with get_session() as session:
        kit = session.get(BrandKit, brand_id)
    if kit is None:
        raise _object_error(
            404,
            "brand_not_found",
            f"Brand kit {brand_id} not found.",
        )
    return _kit_response(kit)
