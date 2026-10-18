"""Publish pipeline: strategy interface + job lifecycle (ARCHITECTURE-v1 §7).

v1 ships ``ImagePublishStrategy`` (model b): upload each rendered PNG as a Canva
asset, then create a flat design from it. ``AutofillStrategy`` (model a) is the
v1.x seam — it slots in behind the same interface without touching the API
contract, only the request's ``strategy`` discriminator.
"""

from __future__ import annotations

import datetime
import json
import os
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import select

from app.canva_engine import token_store
from app.canva_engine.canva_client import CanvaAPIError, CanvaClient
from app.canva_engine.canva_models import (
    PUBLISH_FORMATS,
    CanvaTokenSet,
    PublishResult,
)
from app.canva_engine.layout_adapter import get_aspect_ratio_dimensions
from app.db.engine import get_session
from app.db.orm import PublishJob, utcnow

# backend/  (app/canva_engine/publish_pipeline.py -> canva_engine -> app -> backend)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDER_DIR = os.path.join(BASE_DIR, "static", "renders")
MANIFEST_NAME = "manifest.json"


def render_filename(fmt: str) -> str:
    """Ratio -> file stem. ``1:1`` -> ``1-1``; ``A4`` stays ``A4``."""
    return fmt.replace(":", "-")


@dataclass
class RenderBundle:
    run_id: str
    manifest: dict[str, Any]
    renders: dict[str, str] = field(default_factory=dict)  # fmt -> absolute path
    clean_image_paths: list[str] = field(default_factory=list)

    @property
    def product_name(self) -> str:
        return self.manifest.get("product_name") or "CLEO Ad"


def load_render_bundle(run_id: str) -> Optional[RenderBundle]:
    """Load a run's persisted renders + manifest from ``static/renders/{run_id}/``."""
    run_dir = os.path.join(RENDER_DIR, run_id)
    if not os.path.isdir(run_dir):
        return None

    manifest: dict[str, Any] = {}
    manifest_path = os.path.join(run_dir, MANIFEST_NAME)
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, json.JSONDecodeError):
            manifest = {}

    renders: dict[str, str] = {}
    for fmt in PUBLISH_FORMATS:
        candidate = os.path.join(run_dir, f"{render_filename(fmt)}.png")
        if os.path.isfile(candidate):
            renders[fmt] = candidate

    clean_paths = manifest.get("clean_image_paths") or []
    clean_paths = [p for p in clean_paths if isinstance(p, str) and os.path.isfile(p)]

    return RenderBundle(
        run_id=run_id, manifest=manifest, renders=renders, clean_image_paths=clean_paths
    )


# -- strategies -------------------------------------------------------------

class PublishStrategy(ABC):
    @abstractmethod
    async def publish(
        self,
        run: RenderBundle,
        tokens: CanvaTokenSet,
        formats: list[str],
        variant: str,
    ) -> list[PublishResult]:
        ...


class ImagePublishStrategy(PublishStrategy):
    """Model (b): upload rendered PNG -> create design-from-image, per format."""

    async def publish(
        self,
        run: RenderBundle,
        tokens: CanvaTokenSet,
        formats: list[str],
        variant: str,
    ) -> list[PublishResult]:
        client = CanvaClient(access_token=tokens.access_token)

        # REQ-8.3: upload the cleaned product image first; report its asset id.
        clean_product_asset_id: Optional[str] = None
        if run.clean_image_paths:
            try:
                clean_product_asset_id = await client.upload_asset(
                    run.clean_image_paths[0],
                    name=f"cleo-{run.run_id}-product",
                )
            except CanvaAPIError:
                clean_product_asset_id = None  # non-fatal: the design uses the render

        results: list[PublishResult] = []
        for fmt in formats:
            path = run.renders.get(fmt)
            if not path or not os.path.isfile(path):
                results.append(
                    PublishResult(
                        format=fmt,
                        variant=variant,
                        status="failed",
                        clean_product_asset_id=clean_product_asset_id,
                        error={
                            "code": "canva_job_failed",
                            "message": f"No rendered image on disk for format {fmt}.",
                        },
                    )
                )
                continue

            width, height = get_aspect_ratio_dimensions(fmt)
            try:
                asset_id = await client.upload_asset(
                    path, name=f"cleo-{run.run_id}-{render_filename(fmt)}"
                )
                design = await client.create_design_from_asset(
                    asset_id,
                    title=f"{run.product_name} ({fmt}) - Variant {variant}",
                    width=width,
                    height=height,
                )
                results.append(
                    PublishResult(
                        format=fmt,
                        variant=variant,
                        status="success",
                        design_id=design.get("design_id"),
                        design_url=design.get("design_url"),
                        thumbnail_url=design.get("thumbnail_url"),
                        clean_product_asset_id=clean_product_asset_id,
                    )
                )
            except CanvaAPIError as exc:
                results.append(
                    PublishResult(
                        format=fmt,
                        variant=variant,
                        status="failed",
                        clean_product_asset_id=clean_product_asset_id,
                        error=exc.to_dict(),
                    )
                )
        return results


def get_strategy(name: str) -> PublishStrategy:
    if name == "image":
        return ImagePublishStrategy()
    if name == "autofill":
        raise CanvaAPIError("plan_restricted", "The autofill strategy is not available in v1.")
    raise CanvaAPIError("canva_api_error", f"Unknown publish strategy: {name!r}.")


# -- job lifecycle ----------------------------------------------------------

def create_job(run_id: str, formats: list[str], variant: str, strategy: str) -> str:
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    with get_session() as session:
        session.add(
            PublishJob(
                id=job_id,
                run_id=run_id,
                status="running",
                formats_json=json.dumps(formats),
                variant=variant,
                strategy=strategy,
                results_json="[]",
            )
        )
    return job_id


def _update_job(
    job_id: str,
    status: str,
    results: list[dict],
    error: Optional[dict],
) -> None:
    with get_session() as session:
        row = session.get(PublishJob, job_id)
        if row is None:
            return
        row.status = status
        row.results_json = json.dumps(results)
        row.error_json = json.dumps(error) if error else None
        row.updated_at = utcnow()


async def run_publish_job(job_id: str) -> None:
    """Background runner. Never raises: every failure lands in the job row."""
    with get_session() as session:
        row = session.get(PublishJob, job_id)
        if row is None:
            return
        run_id = row.run_id
        formats = json.loads(row.formats_json or "[]")
        variant = row.variant
        strategy_name = row.strategy

    def _fail(code: str, message: str) -> None:
        _update_job(job_id, "failed", [], {"code": code, "message": message})

    tokens = await token_store.get_valid_tokens()
    if tokens is None:
        _fail("token_expired", "Your Canva session expired. Reconnect your account.")
        return

    bundle = load_render_bundle(run_id)
    if bundle is None or not bundle.renders:
        _fail("canva_job_failed", f"No rendered images found for run {run_id}.")
        return

    try:
        strategy = get_strategy(strategy_name)
    except CanvaAPIError as exc:
        _fail(exc.code, exc.message)
        return

    try:
        results = await strategy.publish(bundle, tokens, formats, variant)
    except CanvaAPIError as exc:
        _fail(exc.code, exc.message)
        return
    except Exception as exc:  # pragma: no cover - defensive
        _fail("canva_job_failed", f"Unexpected publish error: {exc}")
        return

    dumped = [r.model_dump() for r in results]
    successes = [r for r in results if r.status == "success"]
    if not successes:
        first_error = next((r.error for r in results if r.error), None) or {
            "code": "canva_job_failed",
            "message": "Canva could not create any of the requested designs.",
        }
        _update_job(job_id, "failed", dumped, first_error)
    elif len(successes) < len(formats):
        _update_job(job_id, "partial", dumped, None)
    else:
        _update_job(job_id, "completed", dumped, None)


def get_job(job_id: str) -> Optional[dict]:
    with get_session() as session:
        row = session.get(PublishJob, job_id)
        if row is None:
            return None
        return {
            "job_id": row.id,
            "run_id": row.run_id,
            "status": row.status,
            "results": json.loads(row.results_json or "[]"),
            "error": json.loads(row.error_json) if row.error_json else None,
        }
