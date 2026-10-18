"""Pydantic v2 models for the EP-8 Canva Connect contract.

These fix CLEO's side of the wire format (ARCHITECTURE-v1 §6.2). Canva's own
request/response field names are pinned separately in ``canva_client``.
"""

import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

# The four publish formats, in a stable order. "A4" is the print format.
PUBLISH_FORMATS = ["1:1", "9:16", "16:9", "A4"]

CanvaAccountState = Literal["not_connected", "connected", "token_expired", "access_denied"]
PublishJobStatus = Literal["running", "completed", "partial", "failed"]
ExportJobStatus = Literal["running", "completed", "failed"]


class CanvaTokenSet(BaseModel):
    """Decrypted token material. Never leaves the server."""

    access_token: str
    refresh_token: str
    expires_at: datetime.datetime
    scopes: list[str] = Field(default_factory=list)
    canva_user_id: str
    token_type: str = "bearer"


class DesignUrls(BaseModel):
    """Create-design response subset CLEO cares about."""

    design_id: str
    title: Optional[str] = None
    edit_url: Optional[str] = None
    view_url: Optional[str] = None
    design_url: Optional[str] = None
    thumbnail_url: Optional[str] = None


class PublishResult(BaseModel):
    format: str
    variant: str
    status: Literal["success", "failed"] = "success"
    design_id: Optional[str] = None
    design_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    clean_product_asset_id: Optional[str] = None
    error: Optional[dict[str, Any]] = None


class PublishJobResponse(BaseModel):
    job_id: str
    run_id: str
    status: PublishJobStatus
    results: list[PublishResult] = Field(default_factory=list)
    error: Optional[dict[str, Any]] = None


class ExportJobResponse(BaseModel):
    job_id: str
    status: ExportJobStatus
    download_urls: list[str] = Field(default_factory=list)
    error: Optional[dict[str, Any]] = None


class CanvaStatusResponse(BaseModel):
    connected: bool
    state: CanvaAccountState
    canva_user_id: Optional[str] = None
    scopes: list[str] = Field(default_factory=list)
    expires_at: Optional[str] = None


class CanvaErrorResponse(BaseModel):
    code: str
    message: str


# ---- Request bodies -------------------------------------------------------

class PublishRequest(BaseModel):
    run_id: str
    formats: list[str] = Field(default_factory=lambda: list(PUBLISH_FORMATS))
    variant: Literal["A", "B"] = "A"
    allow_unapproved: bool = False
    strategy: str = "image"


class ExportRequest(BaseModel):
    design_id: str
    format: Literal["png", "pdf"] = "png"
