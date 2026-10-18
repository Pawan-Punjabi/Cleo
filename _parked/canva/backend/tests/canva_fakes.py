"""Helpers for mocking the Canva Connect API with respx.

Every Canva call goes through ``CanvaClient`` -> ``httpx.AsyncClient``; respx
patches httpx at the transport layer so no request leaves the machine.

``canva_mock()`` deliberately sets ``assert_all_mocked=False``: the same respx
router is active while Starlette's ``TestClient`` makes its own ASGI requests
(base URL ``http://testserver``), and those must pass through untouched.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import respx
from PIL import Image

CANVA_BASE = "https://api.canva.com/rest/v1"
AUTHORIZE_URL = "https://www.canva.com/api/oauth/authorize"

DEFAULT_SCOPES = "asset:read asset:write design:content:read design:content:write"


def canva_mock(**kwargs) -> respx.MockRouter:
    kwargs.setdefault("assert_all_mocked", False)
    kwargs.setdefault("assert_all_called", False)
    return respx.mock(**kwargs)


def token_response(
    *,
    access: str = "access-token",
    refresh: str = "refresh-token",
    expires_in: int = 14400,
    scope: str = DEFAULT_SCOPES,
) -> dict:
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": expires_in,
        "scope": scope,
        "token_type": "bearer",
    }


def design_response(design_id: str = "Dsg123", title: str = "CLEO Ad") -> dict:
    return {
        "design": {
            "id": design_id,
            "title": title,
            "urls": {
                "edit_url": f"https://www.canva.com/design/{design_id}/edit",
                "view_url": f"https://www.canva.com/design/{design_id}/view",
            },
            "thumbnail": {"url": f"https://thumb.canva.com/{design_id}.png"},
        }
    }


def mock_full_publish(router: respx.MockRouter, *, asset_id: str = "asset-1", design_id: str = "Dsg123"):
    """Register the asset-upload + create-design routes for a successful publish."""
    router.post(f"{CANVA_BASE}/asset-uploads").mock(
        return_value=httpx.Response(
            200, json={"job": {"id": "upload-job-1", "status": "in_progress"}}
        )
    )
    router.get(f"{CANVA_BASE}/asset-uploads/upload-job-1").mock(
        return_value=httpx.Response(
            200,
            json={"job": {"id": "upload-job-1", "status": "success", "asset": {"id": asset_id}}},
        )
    )
    router.post(f"{CANVA_BASE}/designs").mock(
        return_value=httpx.Response(200, json=design_response(design_id=design_id))
    )


def _write_png(path: Path) -> None:
    Image.new("RGBA", (8, 8), (10, 20, 30, 255)).save(path, format="PNG")


def make_run(
    renders_dir,
    run_id: str = "run_test_1",
    *,
    approved: bool = True,
    present=("1:1", "9:16", "16:9", "A4"),
    clean: bool = False,
    manifest_extra: dict | None = None,
):
    """Create ``static/renders/{run_id}/`` with PNGs + a manifest.json.

    Mirrors what ``canvas_builder`` + ``routes._write_run_manifest`` persist.
    """
    run_dir = Path(renders_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    rendered_urls: dict[str, str] = {}
    for fmt in present:
        stem = fmt.replace(":", "-")
        _write_png(run_dir / f"{stem}.png")
        rendered_urls[fmt] = f"/static/renders/{run_id}/{stem}.png"

    clean_paths: list[str] = []
    if clean:
        clean_path = run_dir / "clean.png"
        _write_png(clean_path)
        clean_paths.append(str(clean_path))

    manifest = {
        "run_id": run_id,
        "product_name": "Test Product",
        "variant": "A",
        "is_approved": approved,
        "overall_quality_score": 1.0,
        "iteration_count": 1,
        "compliance_report": {},
        "rendered_image_urls": rendered_urls,
        "clean_image_paths": clean_paths,
    }
    if manifest_extra:
        manifest.update(manifest_extra)

    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return run_dir
