"""EP-14: POST /api/agent/chat — the streaming chat pipeline route.

Contract: docs/spec-chat-pipeline-v1.md §6 (§5 is the locked
``CLEO-SSE-Chat-Pipeline/1`` vocabulary; the event names/payload fields are
verbatim and additive). Everything here wraps the EXISTING compiled graph —
same ``build_ad_engine_graph``, same initial-state shape as POST
/api/generate-ad — with the §6.2 instrumented node wrappers. One turn runs
the whole 4-agent pipeline once and streams each step.

Modes & errors (§5.8/§7.3):
- llm_mode is declared on run.started BEFORE the graph starts ("live" only
  when a non-blank GEMINI_API_KEY exists; otherwise "fallback"), and a
  Gemini failure never fails the run — it degrades to templates + log.line.
- Pre-stream failures never emit event frames: 422 framework validation for
  missing required fields, 400 object code "product_required" with no usable
  clean image, 404 object code "brand_not_found" for an unknown brand_id
  (the shared _load_brand_kit_or_404 helper).
- In-stream hard failures: a single terminal run.error (agent_failed,
  retryable). Iteration exhaustion WITHOUT approval is NOT an error: it
  terminates with run.completed{is_approved:false} (A8, per the router
  ending on approval or iteration >= 3).
- run.completed.final = the GenerateResponse body of /api/generate-ad MINUS
  rendered_images (base64 policy §5.7) — events carry servable
  /static/renders/... URLs only (D-7 iteration-scoped paths).
- Client Stop / socket drop cancels the generator: best-effort task
  cancellation, no partial terminal event (§6.5).

Contract note (owned by Archimedes): the route is additive and lands
atomically with drift entry D9 + the conformance inventory update 6 -> 7.
"""

import asyncio

import logging
import uuid

from typing import AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.agents.orchestrator import build_ad_engine_graph
from app.api.routes import _load_brand_kit_or_404, _write_run_manifest
from app.agent_runtime.emitter import PING_FRAME, RunEmitter
from app.agent_runtime.nodes import instrumented_node_overrides
from app.cv_tools.color_palette import apply_brand_palette
from app.llm.gemini import get_model_id, is_live

logger = logging.getLogger(__name__)

router = APIRouter()

PING_IDLE_SECONDS = 15.0

DEFAULT_RATIOS = ["1:1", "9:16", "16:9", "A4"]

RENDER_URL_PREFIX_LEN = len("/static/renders/")


class AgentChatRequest(BaseModel):
    """Contract §3.2 fields + the chat/session fields (spec §6.3)."""

    session_id: str
    message: str
    product_name: str
    palette_data: dict
    product_bbox: dict
    offer_objective: str = ""
    product_description: str = ""
    raw_image_path: str = ""
    clean_image_path: str = ""
    raw_image_paths: list[str] = []
    clean_image_paths: list[str] = []
    active_variant: str = "A"
    brand_id: str = ""
    ratios: list[str] | None = None


def _fold_brief(req: AgentChatRequest) -> tuple[str, str]:
    """Chat §3.4: the message is the turn's campaign brief.

    Structured params always win over text inference: the message folds into
    ``offer_objective`` only when the caller supplied none (primaryuse) and
    is appended to ``product_description`` when non-empty.
    """
    message = req.message.strip()
    offer_objective = req.offer_objective.strip() or message
    product_description = req.product_description.strip()
    if message and message not in product_description:
        product_description = f"{product_description}\n{message}".strip()
    return offer_objective, product_description


def _final_payload(final_state: dict) -> dict:
    """GenerateResponse body (routes.py /generate-ad) minus rendered_images."""
    return {
        "run_id": final_state.get("run_id", ""),
        "market_intelligence": final_state.get("market_intelligence", {}),
        "variant_a_spec": final_state.get("variant_a_spec", {}),
        "variant_b_spec": final_state.get("variant_b_spec", {}),
        "active_variant": final_state.get("active_variant", "A"),
        "canvas_layouts": final_state.get("canvas_layouts", {}),
        "rendered_image_urls": final_state.get("rendered_image_urls", {}),
        "compliance_report": final_state.get("compliance_report", {}),
        "overall_quality_score": final_state.get("overall_quality_score", 0.0),
        "iteration_count": final_state.get("iteration_count", 1),
        "is_approved": final_state.get("is_approved", False),
        "self_correction_logs": final_state.get("self_correction_logs", []),
    }


def _safe_error_message(exc: BaseException) -> str:
    """No secrets or stack noise on the wire: type name + short message."""
    return f"{type(exc).__name__}: {exc}"[:300]


@router.post("/agent/chat")
async def agent_chat(req: AgentChatRequest):
    """
    EP-14 Streaming Chat: Market Intel -> Art Director -> Canvas Builder ->
    Compliance Critic -> Self-Correction Loop, one graph run per turn,
    streamed as CLEO-SSE-Chat-Pipeline/1 events.
    """
    # --- pre-stream validation (§5.8): no event frame may be emitted ------
    raw_paths = req.raw_image_paths or ([req.raw_image_path] if req.raw_image_path else [])
    clean_paths = req.clean_image_paths or (
        [req.clean_image_path] if req.clean_image_path else []
    )
    clean_paths = clean_paths or raw_paths
    if not clean_paths:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "product_required",
                "message": "Add a product photo or URL before chatting.",
            },
        )

    brand_kit = _load_brand_kit_or_404(req.brand_id)
    if brand_kit:
        req.palette_data = apply_brand_palette(
            req.palette_data, brand_kit["primary_hex"], brand_kit["secondary_hex"]
        )

    offer_objective, product_description = _fold_brief(req)
    ratios = list(req.ratios) if req.ratios else list(DEFAULT_RATIOS)
    session_id = req.session_id.strip()
    if not session_id:
        raise HTTPException(status_code=422, detail=["session_id must not be blank."])
    if not req.message.strip():
        raise HTTPException(status_code=422, detail=["message must not be blank."])

    llm_mode = "live" if is_live() else "fallback"
    model = get_model_id() if llm_mode == "live" else None

    run_id = f"run_{uuid.uuid4().hex[:8]}"

    initial_state = {
        "run_id": run_id,
        "product_name": req.product_name,
        "offer_objective": offer_objective,
        "product_description": product_description,
        "raw_image_path": raw_paths[0] if raw_paths else None,
        "clean_image_path": clean_paths[0] if clean_paths else None,
        "raw_image_paths": raw_paths,
        "clean_image_paths": clean_paths,
        "palette_data": req.palette_data,
        "product_bbox": req.product_bbox,
        "market_intelligence": {},
        "variant_a_spec": {},
        "variant_b_spec": {},
        "variants": {},
        "active_variant": req.active_variant,
        "canvas_layouts": {},
        "rendered_images": {},
        "rendered_image_urls": {},
        "compliance_report": {},
        "overall_quality_score": 0.0,
        "iteration_count": 1,
        "is_approved": False,
        "self_correction_logs": [],
        "brand_kit": brand_kit,
        # Streaming-runtime additions (D-2 / EP-14):
        "self_correction_applied": [],
        "llm_mode": llm_mode,
        "session_id": session_id,
    }

    emitter = RunEmitter(run_id)
    graph = build_ad_engine_graph(node_overrides=instrumented_node_overrides(emitter))

    async def _producer() -> None:
        """Drive one graph run, merging updates, then emit run.completed."""
        final_state: dict = dict(initial_state)
        try:
            async for update in graph.astream(initial_state, stream_mode=["updates"]):
                # stream_mode as a list yields (mode, {node: delta}) tuples
                # per tick; the ticks are bookkeeping only — the wrappers
                # already emitted the per-agent frames (§6.1 frame mapping).
                chunk = update[1] if isinstance(update, tuple) else update
                if isinstance(chunk, dict):
                    for node_delta in chunk.values():
                        if isinstance(node_delta, dict):
                            final_state.update(node_delta)
            run_id_final = final_state.get("run_id", run_id)
            await asyncio.to_thread(_write_run_manifest, run_id_final, final_state)
            emitter.run_completed(
                is_approved=bool(final_state.get("is_approved")),
                overall_score=float(final_state.get("overall_quality_score", 0.0)),
                iteration_count=int(final_state.get("iteration_count", 1)),
                final=_final_payload(final_state),
            )
        except Exception as exc:  # hard failure only (A8)
            logger.exception("agent chat run %s failed", run_id)
            emitter.log_line("error", f"Run failed: {_safe_error_message(exc)}")
            emitter.run_error("agent_failed", _safe_error_message(exc), agent=None, retryable=True)
        finally:
            emitter.finish()

    task = asyncio.create_task(_producer())

    async def _stream() -> AsyncIterator[bytes]:
        try:
            emitter.run_started(
                llm_mode=llm_mode,
                model=model,
                active_variant=req.active_variant,
                product_name=req.product_name,
                brand_id=req.brand_id,
                ratios=ratios,
                session_id=session_id,
            )
            while True:
                if emitter.closed and emitter.queue_empty():
                    break
                try:
                    item = await emitter.next_event(timeout=PING_IDLE_SECONDS)
                except asyncio.TimeoutError:
                    if not emitter.closed:
                        yield PING_FRAME
                    continue
                if item is None:
                    break
                event, data = item
                yield emitter.frame(event, data)
            await task
        except asyncio.CancelledError:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
            raise

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
