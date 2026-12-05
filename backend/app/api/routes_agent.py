"""POST /api/agent/chat — the tool-calling studio agent (SSE).

One turn is driven by ``app.agent.loop.run_agent_turn`` in a worker thread. The
route only validates, seeds or restores state, and forwards emitted frames:

``run.started`` · ``session.restored`` · ``thought`` · ``tool.started`` ·
``tool.completed`` · ``tool.failed`` · ``artifact`` · ``assistant.message`` ·
``plan`` · ``run.paused`` · ``run.completed`` · ``run.error`` · ``log.line``

Pre-stream failures emit no frames (400 ``product_required``, 404
``brand_not_found`` / ``turn_not_found``, 422 framework validation).

Cancel: the client aborts the request and POSTs the same route with
``cancel_turn_id``; the worker observes the cancel at the next tool boundary and
persists a ``paused`` checkpoint. Resume: the same route is called with
``resume_turn_id`` — the checkpoint's state and call history are restored, so
completed tools are never re-run.

``POST /api/generate-ad`` is untouched; this route is the only chat surface.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import threading
import uuid
from typing import AsyncIterator, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from app.agent import cancellation
from app.agent.checkpoint import create_turn, load_turn, rehydrate, save_turn
from app.agent.events import PING_FRAME, AgentEmitter
from app.agent.loop import run_agent_turn
from app.agent.request import (
    AgentChatRequest,
    build_initial_state,
    final_payload,
    product_context,
)
from app.agent.tools import AgentContext, normalize_ratios
from app.agent.ui_cards import validate_action
from app.api.routes import _load_brand_kit_or_404, _write_run_manifest
from app.cv_tools.color_palette import apply_brand_palette
from app.db.chat_store import append_directive, append_message, pop_directives, upsert_session
from app.llm.gemini import get_model_id, is_live

logger = logging.getLogger(__name__)

router = APIRouter()

PING_IDLE_SECONDS = 15.0


class _TurnStop:
    """One ``is_set()`` signal for client abort + explicit cancel."""

    def __init__(self, event: threading.Event, turn_id: str) -> None:
        self._event = event
        self._turn_id = turn_id

    def is_set(self) -> bool:
        return self._event.is_set() or cancellation.is_cancelled(self._turn_id)


def _safe_error_message(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


def _usable_paths(req: AgentChatRequest) -> tuple[list[str], list[str]]:
    raw_paths = req.raw_image_paths or ([req.raw_image_path] if req.raw_image_path else [])
    clean_paths = req.clean_image_paths or (
        [req.clean_image_path] if req.clean_image_path else []
    )
    return raw_paths, clean_paths or raw_paths


def _resume_turn(req: AgentChatRequest, session_id: str) -> Optional[dict]:
    turn_id = (req.resume_turn_id or "").strip()
    if not turn_id:
        return None
    turn = load_turn(turn_id)
    if turn is None or turn.get("session_id") != session_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "turn_not_found", "message": "Saved turn not found."},
        )
    # The client aborting a stream does not kill the worker thread: a resume
    # that lands while that thread is still unwinding would dual-write the row.
    updated = turn.get("updated_at")
    if turn.get("status") == "running" and isinstance(updated, datetime.datetime):
        if (datetime.datetime.utcnow() - updated).total_seconds() < 120:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "turn_running",
                    "message": "That turn is still stopping. Try resuming again in a moment.",
                },
            )
    return rehydrate(turn)


class AgentSteerRequest(BaseModel):
    session_id: str
    action: dict


@router.post("/agent/steer")
async def agent_steer(req: AgentSteerRequest) -> dict:
    """Queue a card click-to-apply action for the session's next fresh turn.

    The action must be a validated card action (apply_palette / use_variant /
    edit_artifact / open_url / send_message). The next non-resumed chat turn
    pops the queue into ``state["ui_directives"]`` where the studio agent's
    state snapshot surfaces it.
    """
    session_id = req.session_id.strip()
    if not session_id:
        raise HTTPException(status_code=422, detail=["session_id must not be blank."])
    action = validate_action(req.action)
    if action is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unsupported_action", "message": "That card action is not supported."},
        )
    await asyncio.to_thread(upsert_session, session_id, {}, "")
    ok = await asyncio.to_thread(append_directive, session_id, action)
    if not ok:
        raise HTTPException(
            status_code=404,
            detail={"code": "session_not_found", "message": "Session not found."},
        )
    return {"ok": True, "action": action}


@router.post("/agent/chat", response_model=None)
async def agent_chat(req: AgentChatRequest) -> StreamingResponse | Response:
    cancel_id = (req.cancel_turn_id or "").strip()
    if cancel_id:
        # Stop signal — no SSE, no turn work. Scoped to the caller's session so
        # a turn id from another session cannot be cancelled.
        turn = await asyncio.to_thread(load_turn, cancel_id)
        session_id = req.session_id.strip()
        if turn is not None and turn.get("session_id") == session_id:
            cancellation.request_cancel(cancel_id)
        return Response(status_code=204)

    session_id = req.session_id.strip()
    if not session_id:
        raise HTTPException(status_code=422, detail=["session_id must not be blank."])

    resume_id = (req.resume_turn_id or "").strip()
    if not resume_id and not req.message.strip():
        raise HTTPException(status_code=422, detail=["message must not be blank."])

    raw_paths, clean_paths = _usable_paths(req)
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

    llm_mode = "live" if is_live() else "fallback"
    model = get_model_id() if llm_mode == "live" else None

    resumed_turn = await asyncio.to_thread(_resume_turn, req, session_id)
    if resumed_turn is None:
        # A fresh turn folds this request over the session's product context.
        session_state = await asyncio.to_thread(
            upsert_session, session_id, product_context(req), req.product_name.strip()
        )
        await asyncio.to_thread(append_message, session_id, "user", req.message.strip())

        run_id = f"run_{uuid.uuid4().hex[:8]}"
        turn_id = f"turn_{uuid.uuid4().hex[:10]}"
        state = build_initial_state(
            req,
            session_state=session_state,
            brand_kit=brand_kit,
            run_id=run_id,
            turn_id=turn_id,
            llm_mode=llm_mode,
        )
        state["ui_directives"] = await asyncio.to_thread(pop_directives, session_id)
        calls: list[dict] = []
        message = req.message.strip()
        resumed = False
    else:
        # Resume the checkpoint exactly as it was paused: same state, same calls.
        state = dict(resumed_turn.get("state") or {})
        calls = list(resumed_turn.get("calls") or [])
        turn_id = str(resumed_turn.get("turn_id") or "")
        run_id = str(state.get("run_id") or f"run_{uuid.uuid4().hex[:8]}")
        state["run_id"] = run_id
        state["turn_id"] = turn_id
        state["llm_mode"] = llm_mode
        message = str(resumed_turn.get("message") or req.message.strip())
        resumed = True

    turn_ratios = normalize_ratios(state.get("ratios"), list(req.ratios or []))
    state["ratios"] = turn_ratios

    ctx = AgentContext(
        session_id=session_id,
        run_id=run_id,
        turn_id=turn_id,
        ratios=turn_ratios,
        reference_artifact_id=req.reference_artifact_id.strip()
        or state.get("reference_artifact_id"),
        reference_ratio=req.reference_ratio.strip() or state.get("reference_ratio"),
    )
    history = list(req.chat_history or [])[-12:]
    product_name_out = str(state.get("product_name") or "")

    if not resumed:
        await asyncio.to_thread(create_turn, turn_id, session_id, message, state)

    emitter = AgentEmitter(run_id, session_id)
    stop_event = threading.Event()
    stop_signal = _TurnStop(stop_event, turn_id)
    prior_calls = list(calls)
    prior_artifacts = [
        a for a in (state.get("agent_artifacts") or []) if isinstance(a, dict)
    ]

    def _worker() -> None:
        try:
            outcome = run_agent_turn(
                state=state,
                ctx=ctx,
                emitter=emitter,
                stop_event=stop_signal,
                message=message,
                history=history,
                llm_mode=llm_mode,
                resumed=resumed,
                calls=prior_calls,
            )
            if outcome.status == "completed":
                try:
                    _write_run_manifest(run_id, state)
                except Exception:
                    logger.warning("run manifest write failed for %s", run_id, exc_info=True)
                payload = final_payload(state)
                save_turn(
                    turn_id,
                    status="completed",
                    state=state,
                    calls=outcome.calls,
                    reply=payload,
                )
                append_message(
                    session_id, "agent", outcome.message, agent_key="agent", run_id=run_id
                )
                emitter.run_completed(
                    turn_id=turn_id,
                    summary=outcome.message,
                    calls=outcome.calls,
                    artifacts=outcome.artifacts,
                    final=payload,
                )
        except Exception as exc:
            logger.exception("agent turn %s failed", turn_id)
            emitter.log("error", f"Turn failed: {_safe_error_message(exc)}")
            save_turn(
                turn_id,
                status="error",
                state=state,
                calls=prior_calls,
                reply={"message": _safe_error_message(exc)},
            )
            emitter.run_error("agent_failed", _safe_error_message(exc), retryable=True)
        finally:
            cancellation.clear(turn_id)
            emitter.finish()

    async def _stream() -> AsyncIterator[bytes]:
        emitter.run_started(
            turn_id=turn_id,
            llm_mode=llm_mode,
            model=model,
            product_name=product_name_out,
            brand_id=req.brand_id,
            ratios=turn_ratios,
            resumed=resumed,
        )
        if resumed:
            emitter.session_restored(prior_calls, prior_artifacts)
            if isinstance(state.get("agent_plan"), dict):
                emitter.plan(state["agent_plan"])

        thread = threading.Thread(target=_worker, name=f"agent-{turn_id}", daemon=True)
        thread.start()
        try:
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
        finally:
            stop_event.set()

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
