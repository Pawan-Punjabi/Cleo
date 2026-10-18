"""Canva export job lifecycle (REQ-8.4).

Export jobs are tracked in-process rather than in a third table, honouring
ARCHITECTURE-v1 §5's fixed two-table schema. This is a deliberate deviation
from §7's "same job table pattern" wording; status is always re-read from
Canva, so a job id remains pollable even after a restart.
"""

from __future__ import annotations

import time
from typing import Any, Optional

from app.canva_engine import token_store
from app.canva_engine.canva_client import CanvaAPIError, CanvaClient

# job_id -> {"design_id": str, "format": str, "created": float}
_EXPORT_JOBS: dict[str, dict[str, Any]] = {}
_EXPORT_TTL_SECONDS = 24 * 3600  # Canva download URLs live 24h


async def start_export(design_id: str, export_format: str = "png") -> str:
    """Create a Canva export job and return its id (Canva's, used for polling)."""
    tokens = await token_store.get_valid_tokens()
    if tokens is None:
        raise CanvaAPIError(
            "token_expired", "Your Canva session expired. Reconnect your account."
        )
    client = CanvaClient(access_token=tokens.access_token)
    job_id = await client.create_export_job(design_id, export_format)
    _purge_expired()
    _EXPORT_JOBS[job_id] = {
        "design_id": design_id,
        "format": export_format,
        "created": time.monotonic(),
    }
    return job_id


async def get_export(job_id: str) -> dict[str, Any]:
    """Poll an export job to its current state at Canva."""
    tokens = await token_store.get_valid_tokens()
    if tokens is None:
        raise CanvaAPIError(
            "token_expired", "Your Canva session expired. Reconnect your account."
        )
    client = CanvaClient(access_token=tokens.access_token)
    return await client.get_export_job(job_id)


def known_export(job_id: str) -> bool:
    _purge_expired()
    return job_id in _EXPORT_JOBS


def _purge_expired() -> None:
    cutoff = time.monotonic() - _EXPORT_TTL_SECONDS
    for job_id in [j for j, rec in _EXPORT_JOBS.items() if rec["created"] < cutoff]:
        _EXPORT_JOBS.pop(job_id, None)
