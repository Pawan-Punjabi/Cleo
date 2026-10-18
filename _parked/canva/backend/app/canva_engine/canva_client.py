"""Real Canva Connect REST client (httpx async).

Owns **all** outbound Canva HTTP and the central error mapping
(ARCHITECTURE-v1 §4.3, §7). The previous simulator methods
(``create_design_transaction``, fabricated ``canva_dsg_*`` ids) are gone.

Endpoints (confirmed against Canva's live Connect docs):

* ``POST /rest/v1/oauth/token``   — HTTP Basic auth, form-urlencoded
* ``POST /rest/v1/oauth/revoke``  — HTTP Basic auth, form ``token=``
* ``GET  /rest/v1/users/me``      — Bearer
* ``POST /rest/v1/asset-uploads`` — Bearer, ``application/octet-stream`` + ``Asset-Upload-Metadata``
* ``GET  /rest/v1/asset-uploads/{jobId}`` — Bearer (poll)
* ``POST /rest/v1/designs``       — Bearer, JSON
* ``POST /rest/v1/exports``       — Bearer, JSON
* ``GET  /rest/v1/exports/{exportId}`` — Bearer (poll)

Blueprint deltas recorded: asset upload is POST + poll (two steps, not a
"3-step async" flow); create-design returns temporary ``urls.edit_url`` /
``view_url`` + ``thumbnail.url`` (there is no permanent ``design_url``), so
``design_url`` is derived.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from typing import Any, Optional

import httpx

CANVA_API_BASE = "https://api.canva.com/rest/v1"
CANVA_AUTHORIZE_URL = "https://www.canva.com/api/oauth/authorize"

# Canonical §4.3 code -> HTTP status the UI sees.
ERROR_HTTP_STATUS: dict[str, int] = {
    "token_expired": 401,
    "insufficient_scope": 403,
    "plan_restricted": 422,
    "rate_limited": 429,
    "canva_job_failed": 200,  # job-level failure is reported in the job body
    "access_denied": 403,
    "canva_unreachable": 502,
    "canva_api_error": 502,
}

DEFAULT_POLL_INTERVAL = float(os.getenv("CLEO_CANVA_POLL_INTERVAL", "2.0"))
DEFAULT_JOB_TIMEOUT = float(os.getenv("CLEO_CANVA_JOB_TIMEOUT", "120.0"))


class CanvaAPIError(Exception):
    """Typed error carrying a §4.3 ``code``, a user-facing message and HTTP status."""

    def __init__(self, code: str, message: str, http_status: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status if http_status is not None else ERROR_HTTP_STATUS.get(code, 502)

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def http_status_for_code(code: str) -> int:
    return ERROR_HTTP_STATUS.get(code, 502)


def _map_http_error(status_code: int) -> str:
    if status_code == 401:
        return "token_expired"
    if status_code == 403:
        return "insufficient_scope"
    if status_code == 422:
        return "plan_restricted"
    if status_code == 429:
        return "rate_limited"
    if status_code >= 500:
        return "canva_unreachable"
    return "canva_api_error"


class CanvaClient:
    """Async wrapper over the Connect REST API.

    ``access_token`` is required for account-scoped calls; OAuth-token and
    revoke calls use ``client_id``/``client_secret`` (HTTP Basic) instead and
    are the only endpoints ``canva_oauth`` needs.
    """

    def __init__(
        self,
        access_token: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        timeout: float = 30.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.access_token = access_token
        self.client_id = client_id or os.getenv("CANVA_CLIENT_ID")
        self.client_secret = client_secret or os.getenv("CANVA_CLIENT_SECRET")
        self.timeout = timeout
        self._transport = transport

    # -- low level ---------------------------------------------------------

    def _basic_auth_header(self) -> str:
        if not self.client_id or not self.client_secret:
            raise CanvaAPIError(
                "canva_api_error",
                "Canva client credentials are not configured (CANVA_CLIENT_ID / CANVA_CLIENT_SECRET).",
            )
        raw = f"{self.client_id}:{self.client_secret}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def _new_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout, transport=self._transport)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
        json_body: Any = None,
        data: Any = None,
        content: Optional[bytes] = None,
        expected: tuple[int, ...] = (200,),
    ) -> httpx.Response:
        url = path if path.startswith("http") else f"{CANVA_API_BASE}{path}"
        final_headers: dict[str, str] = {}
        if self.access_token:
            final_headers["Authorization"] = f"Bearer {self.access_token}"
        if headers:
            final_headers.update(headers)

        try:
            async with self._new_client() as client:
                response = await client.request(
                    method,
                    url,
                    headers=final_headers,
                    json=json_body,
                    data=data,
                    content=content,
                )
        except httpx.HTTPError as exc:  # network / timeout / connect error
            raise CanvaAPIError(
                "canva_unreachable",
                f"Couldn't reach Canva ({type(exc).__name__}: {exc}). Check connectivity and retry.",
            ) from exc

        if response.status_code in expected:
            return response

        code = _map_http_error(response.status_code)
        message = _extract_error_message(response)
        raise CanvaAPIError(code, message, response.status_code)

    # -- OAuth token + revoke (Basic auth, no Bearer) ----------------------

    async def post_oauth_token(self, form_data: dict[str, str]) -> dict[str, Any]:
        """Exchange an authorization code or refresh token at Canva's token endpoint."""
        response = await self._request(
            "POST",
            "/oauth/token",
            headers={
                "Authorization": self._basic_auth_header(),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data=form_data,
            expected=(200,),
        )
        return response.json()

    async def revoke_token(self, token: str) -> None:
        """Revoke a token at Canva. Best-effort; callers swallow failures."""
        await self._request(
            "POST",
            "/oauth/revoke",
            headers={
                "Authorization": self._basic_auth_header(),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={"token": token},
            expected=(200,),
        )

    # -- Account -----------------------------------------------------------

    async def get_current_user(self) -> dict[str, Any]:
        response = await self._request("GET", "/users/me", expected=(200,))
        body = response.json()
        return body.get("team_user", body)

    # -- Assets ------------------------------------------------------------

    async def upload_asset(
        self,
        file_path: str,
        name: Optional[str] = None,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        timeout: float = DEFAULT_JOB_TIMEOUT,
    ) -> str:
        """Upload a local file as a Canva asset; return the ``asset_id``.

        Connect flow: one POST returning an ``in_progress`` job, then poll
        ``GET /asset-uploads/{jobId}`` until ``success``/``failed``.
        """
        if not self.access_token:
            raise CanvaAPIError("token_expired", "No Canva access token available.")

        asset_name = name or os.path.basename(file_path)
        name_b64 = base64.b64encode(asset_name.encode("utf-8")).decode("ascii")
        with open(file_path, "rb") as handle:
            file_bytes = handle.read()

        response = await self._request(
            "POST",
            "/asset-uploads",
            headers={
                "Content-Type": "application/octet-stream",
                "Asset-Upload-Metadata": json.dumps({"name_base64": name_b64}),
            },
            content=file_bytes,
            expected=(200, 202),
        )
        job = response.json().get("job", {})
        job_id = job.get("id")
        status = job.get("status")
        if not job_id:
            raise CanvaAPIError("canva_job_failed", "Canva did not return an asset upload job id.")

        status, job = await self._poll_job(
            f"/asset-uploads/{job_id}", status, job, poll_interval, timeout
        )
        if status != "success":
            error = job.get("error") or {}
            raise CanvaAPIError(
                "canva_job_failed",
                error.get("message") or "Canva could not process the uploaded asset.",
            )
        asset = job.get("asset") or {}
        asset_id = asset.get("id")
        if not asset_id:
            raise CanvaAPIError(
                "canva_job_failed", "Canva asset upload succeeded without returning an asset id."
            )
        return asset_id

    # -- Designs -----------------------------------------------------------

    async def create_design_from_asset(
        self,
        asset_id: str,
        title: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> dict[str, Any]:
        """Create a design seeded with an image asset (model b)."""
        body: dict[str, Any] = {"type": "type_and_asset", "asset_id": asset_id}
        if title:
            body["title"] = title
        if width and height:
            body["design_type"] = {"type": "custom", "width": int(width), "height": int(height)}

        response = await self._request("POST", "/designs", json_body=body, expected=(200,))
        design = response.json().get("design", {})
        urls = design.get("urls") or {}
        thumbnail = design.get("thumbnail") or {}
        design_id = design.get("id")
        edit_url = urls.get("edit_url")
        view_url = urls.get("view_url")
        design_url = edit_url or view_url or (
            f"https://www.canva.com/design/{design_id}" if design_id else None
        )
        return {
            "design_id": design_id,
            "title": design.get("title"),
            "edit_url": edit_url,
            "view_url": view_url,
            "design_url": design_url,
            "thumbnail_url": thumbnail.get("url"),
        }

    # -- Exports -----------------------------------------------------------

    async def create_export_job(self, design_id: str, export_format: str = "png") -> str:
        fmt: dict[str, Any] = {"type": export_format}
        if export_format == "pdf":
            # A4 is the A4 render's target; Canva validates size against design type.
            fmt["size"] = "a4"
        response = await self._request(
            "POST",
            "/exports",
            json_body={"design_id": design_id, "format": fmt},
            expected=(200, 202),
        )
        job_id = response.json().get("job", {}).get("id")
        if not job_id:
            raise CanvaAPIError("canva_job_failed", "Canva did not return an export job id.")
        return job_id

    async def get_export_job(self, job_id: str) -> dict[str, Any]:
        response = await self._request("GET", f"/exports/{job_id}", expected=(200,))
        job = response.json().get("job", {})
        raw_status = job.get("status")
        result: dict[str, Any] = {
            "job_id": job_id,
            "status": {"success": "completed", "failed": "failed"}.get(raw_status, "running"),
            "download_urls": job.get("urls") or [],
        }
        if raw_status == "failed":
            error = job.get("error") or {}
            code = "plan_restricted" if error.get("code") == "license_required" else "canva_job_failed"
            result["error"] = {
                "code": code,
                "message": error.get("message") or "Canva export failed.",
            }
        return result

    async def wait_for_export(
        self,
        job_id: str,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        timeout: float = DEFAULT_JOB_TIMEOUT,
    ) -> dict[str, Any]:
        """Poll an export to a terminal state: completed / failed."""
        deadline = time.monotonic() + timeout
        result = await self.get_export_job(job_id)
        while result["status"] == "running":
            if time.monotonic() > deadline:
                raise CanvaAPIError(
                    "canva_unreachable", "Timed out waiting for Canva to finish the export."
                )
            await asyncio.sleep(poll_interval)
            result = await self.get_export_job(job_id)
        return result

    # -- internal ----------------------------------------------------------

    async def _poll_job(
        self,
        path: str,
        status: Optional[str],
        job: dict[str, Any],
        poll_interval: float,
        timeout: float,
    ) -> tuple[str, dict[str, Any]]:
        deadline = time.monotonic() + timeout
        while status == "in_progress":
            if time.monotonic() > deadline:
                raise CanvaAPIError(
                    "canva_unreachable", "Timed out waiting for Canva to finish an async job."
                )
            await asyncio.sleep(poll_interval)
            response = await self._request("GET", path, expected=(200,))
            job = response.json().get("job", {})
            status = job.get("status")
        return status or "failed", job


def _extract_error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:
        body = None
    if isinstance(body, dict):
        message = body.get("message")
        if message:
            return str(message)
    text = response.text.strip()
    return text[:300] if text else f"Canva returned HTTP {response.status_code}."
