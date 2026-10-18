"""EP-8 Canva Connect routes (ARCHITECTURE-v1 §6.2).

Eight paths across five capabilities: status, OAuth authorize, OAuth callback,
disconnect, publish (POST + GET), export (POST + GET). Mounted at ``/api`` from
``main.py``.

All routes sit behind ``require_api_key`` — a no-op until ``CLEO_API_KEY`` is
set (REQ-7.3 deferred to v1.x; §8).
"""

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from fastapi.responses import RedirectResponse

from app.canva_engine import export_service, publish_pipeline, token_store
from app.canva_engine.canva_client import (
    CanvaAPIError,
    CanvaClient,
    http_status_for_code,
)
from app.canva_engine.canva_models import (
    PUBLISH_FORMATS,
    CanvaErrorResponse,
    CanvaStatusResponse,
    ExportJobResponse,
    ExportRequest,
    PublishJobResponse,
    PublishRequest,
)
from app.canva_engine.canva_oauth import (
    begin_authorization,
    consume_pending_auth,
    exchange_code,
    get_client_id,
    get_redirect_uri,
)


async def require_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    """No-op auth hook. Enforced only when CLEO_API_KEY is configured."""
    expected = os.getenv("CLEO_API_KEY")
    if expected and x_api_key != expected:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Invalid or missing API key."},
        )


router = APIRouter(dependencies=[Depends(require_api_key)])

LOCAL_FRONTEND_URL = os.getenv("CLEO_FRONTEND_URL", "http://localhost:3000")


def _frontend_redirect(query: str) -> RedirectResponse:
    return RedirectResponse(url=f"{LOCAL_FRONTEND_URL}/?canva={query}", status_code=302)


def _raise_for_canva(exc: CanvaAPIError) -> None:
    status = http_status_for_code(exc.code)
    if status == 200:  # job-level code used on a synchronous endpoint
        status = 502
    raise HTTPException(status_code=status, detail=exc.to_dict())


# -- status -----------------------------------------------------------------

@router.get("/canva/status", response_model=CanvaStatusResponse)
async def canva_status() -> CanvaStatusResponse:
    return CanvaStatusResponse(**await token_store.get_status())


# -- OAuth ------------------------------------------------------------------

@router.get("/canva/oauth/authorize")
async def canva_authorize() -> RedirectResponse:
    client_id = get_client_id()
    if not client_id:
        raise HTTPException(
            status_code=503,
            detail=CanvaErrorResponse(
                code="canva_api_error",
                message="Canva integration is not configured (CANVA_CLIENT_ID is unset).",
            ).model_dump(),
        )
    url, _state = begin_authorization(client_id=client_id, redirect_uri=get_redirect_uri())
    return RedirectResponse(url=url, status_code=302)


@router.get("/canva/oauth/callback")
async def canva_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = Query(default=None),
) -> RedirectResponse:
    if error:
        token_store.mark_auth_error("access_denied")
        return _frontend_redirect("access_denied")

    if not code or not state:
        return _frontend_redirect("error")

    verifier = consume_pending_auth(state)
    if verifier is None:
        # Unknown/expired state (CSRF guard).
        return _frontend_redirect("error")

    try:
        token_response = await exchange_code(code, verifier, redirect_uri=get_redirect_uri())
        client = CanvaClient(access_token=token_response["access_token"])
        user = await client.get_current_user()
        canva_user_id = user.get("user_id") or user.get("team_id")
        if not canva_user_id:
            return _frontend_redirect("error")
        token_store.store_tokens_from_response(canva_user_id, token_response)
    except CanvaAPIError:
        return _frontend_redirect("error")

    return _frontend_redirect("connected")


# -- disconnect -------------------------------------------------------------

@router.post("/canva/disconnect")
async def canva_disconnect() -> dict:
    row = token_store.get_connection()
    if row is not None:
        try:
            from app.canva_engine.token_store import _decrypt  # local import: internal helper

            client = CanvaClient()
            await client.revoke_token(_decrypt(row.refresh_token_enc))
        except Exception:
            pass  # best-effort revoke; deletion proceeds regardless
    token_store.delete_connection()
    return {"connected": False, "state": "not_connected"}


# -- publish ----------------------------------------------------------------

@router.post("/canva/publish", status_code=202)
async def canva_publish(
    req: PublishRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    formats = req.formats or list(PUBLISH_FORMATS)
    unknown = [f for f in formats if f not in PUBLISH_FORMATS]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_format",
                "message": f"Unsupported format(s): {', '.join(unknown)}.",
            },
        )
    if req.strategy not in ("image",):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_strategy",
                "message": f"Publish strategy {req.strategy!r} is not available in v1.",
            },
        )

    bundle = publish_pipeline.load_render_bundle(req.run_id)
    if bundle is None or not bundle.renders or not any(f in bundle.renders for f in formats):
        raise HTTPException(
            status_code=404,
            detail={
                "code": "run_not_found",
                "message": f"No persisted renders found for run_id {req.run_id!r}.",
            },
        )

    if not req.allow_unapproved and not bundle.manifest.get("is_approved", False):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "not_approved",
                "message": "This run is not approved. Pass allow_unapproved=true to publish anyway.",
            },
        )

    job_id = publish_pipeline.create_job(req.run_id, formats, req.variant, req.strategy)
    background_tasks.add_task(publish_pipeline.run_publish_job, job_id)
    return {"job_id": job_id, "status": "running"}


@router.get("/canva/publish/{job_id}", response_model=PublishJobResponse)
async def canva_publish_status(job_id: str) -> PublishJobResponse:
    job = publish_pipeline.get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "job_not_found", "message": f"Unknown publish job {job_id!r}."},
        )
    return PublishJobResponse(**job)


# -- export -----------------------------------------------------------------

@router.post("/canva/export", status_code=202)
async def canva_export(req: ExportRequest) -> dict:
    try:
        job_id = await export_service.start_export(req.design_id, req.format)
    except CanvaAPIError as exc:
        _raise_for_canva(exc)
    return {"job_id": job_id, "status": "running"}


@router.get("/canva/export/{job_id}", response_model=ExportJobResponse)
async def canva_export_status(job_id: str) -> ExportJobResponse:
    try:
        result = await export_service.get_export(job_id)
    except CanvaAPIError as exc:
        _raise_for_canva(exc)
    return ExportJobResponse(**result)
