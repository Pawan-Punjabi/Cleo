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
import re
import uuid

from typing import AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator

from app.agents.orchestrator import build_chat_engine_graph
from app.agents.planner import planner_wrapup_reply
from app.api.routes import _load_brand_kit_or_404, _write_run_manifest
from app.agent_runtime.chat_nodes import chat_node_overrides
from app.agent_runtime.emitter import PING_FRAME, RunEmitter
from app.db.chat_store import append_message, save_plan, upsert_session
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
    chat_history: list[dict[str, str]] | None = None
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
    # EP-16 (REQ-15.1/15.2/15.4): optional offer/price signals for the badge
    # engine. Additive and optional; absent → today's per-angle discount_tag.
    campaign_goal: str = ""
    discount_percent: float | None = None
    price_text: str = ""
    price_was: str = ""
    price_now: str = ""
    region: str = ""
    locale: str = ""
    # EP-15 (REQ-15.2/15.3/15.4/15.6): optional structured brief inputs.
    # Additive and optional; absent/empty reproduces today's behavior.
    audience: str = ""
    tone_of_voice: str = ""
    cta_text: str = ""
    design_archetype: str = ""
    disclaimer_text: str = ""
    require_logo: bool = False
    # EP-17 (REQ-17.1 AC1): optional staged-scene factor
    # ``{"family": "Studio", "framing": "straight-on"}``. Absent/unresolvable
    # degrades to today's grounded cut-out; it never fails the run (AC5).
    scene: dict | None = None
    staging_archetype: str = "auto"
    use_ai_image: bool = True
    image_prompt: str = ""
    image_model: str = "google/flow"
    poster_type: str = ""
    design_style: str = ""
    color_theme: str = ""
    custom_hex: str = ""
    copy_layout: str = ""
    mood_tags: list[str] = []
    aspect_ratio: str = ""
    # Creative variation packs (2026-10-27): the panel's free-text art
    # direction voice; the chat deal seed derives from the run id (no field).
    art_direction_text: str = ""

    @field_validator("design_archetype")
    @classmethod
    def _validate_design_archetype(cls, value: str) -> str:
        """Normalize the REQ-4.3 selector; unknown non-empty values are 422.

        Accepts the PRD labels ("Clean D2C Modern"), their kebab/snake forms and
        the stable snake keys. An ambiguous/unknown label is rejected rather
        than silently guessed.
        """
        from app.render.decision import normalize_archetype

        normalized = normalize_archetype(value)
        if value and value.strip() and not normalized:
            raise ValueError(
                "design_archetype must be one of: clean_d2c_modern, "
                "luxury_editorial, high_impact_retail, neo_brutalist"
            )
        return normalized


_REFERENCE_NOTE_RE = re.compile(r"\[Reference:[^\]]*\]", re.IGNORECASE | re.DOTALL)


def _fold_brief(req: AgentChatRequest) -> tuple[str, str]:
    """Chat §3.4: the message is the turn's campaign brief.

    Structured params always win over text inference: the message folds into
    ``offer_objective`` only when the caller supplied none (primary use) and
    is appended to ``product_description`` when non-empty. The EP-18 UI note
    (``[Reference: ...]`` naming a poster being re-rendered) is metadata for
    the planner, not prompt material — it is stripped from the folded brief
    fields while ``state["user_message"]`` keeps the full text.
    """
    message = _REFERENCE_NOTE_RE.sub(" ", req.message.strip()).strip()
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
        # Plan-first chat (additive): the live plan object — inspect/edit from
        # any client that reads run.completed.final.
        "plan": final_state.get("plan"),
    }


def _context_from_req(req: AgentChatRequest) -> dict:
    """The req's NEW product-context values for the session row (may be empty)."""
    return {
        "product_name": req.product_name.strip(),
        "product_description": req.product_description.strip(),
        "offer_objective": req.offer_objective.strip(),
        "raw_image_path": req.raw_image_path.strip(),
        "clean_image_path": req.clean_image_path.strip(),
        "raw_image_paths": list(req.raw_image_paths or []),
        "clean_image_paths": list(req.clean_image_paths or []),
        "brand_id": req.brand_id.strip(),
    }


def _fold_session_text(req: AgentChatRequest, session_state: dict) -> tuple[str, str, str]:
    """Latest-wins fold of req fields over the stored product context.

    Blank req fields fall back to what the session already knows, so the
    planner can co-plan across turns even when one message carries no context.
    """
    stored = (session_state or {}).get("product_context") or {}

    def fold(value: str, stored_key: str) -> str:
        return value.strip() or str(stored.get(stored_key) or "").strip()

    product_name = fold(req.product_name, "product_name")
    offer_objective = fold(req.offer_objective, "offer_objective")
    product_description = fold(req.product_description, "product_description")
    return product_name, offer_objective, product_description


def _safe_error_message(exc: BaseException) -> str:
    """No secrets or stack noise on the wire: type name + short message."""
    return f"{type(exc).__name__}: {exc}"[:300]


def _persist_turn(
    session_id: str, run_id: str, final_state: dict, bot_replies: list[dict]
) -> None:
    """Record the turn's planner bubbles, specialist bubbles and live plan.

    Best-effort after the terminal frame; user bubbles are appended pre-stream
    (spec §9: client stop keeps everything persisted up to that point).
    """
    for text in final_state.get("planner_messages") or []:
        append_message(session_id, "agent", text, agent_key="planner", run_id=run_id)
    for reply in bot_replies or []:
        append_message(
            session_id, "agent", str(reply.get("text") or ""),
            agent_key=reply.get("agent"), run_id=run_id,
        )
    plan = final_state.get("plan")
    if plan is not None:
        save_plan(session_id, plan)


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

    # --- plan-first chat (spec §3, amendment §11) --------------------------
    # Auto-create or fold the session: the studio generates `chat_*` ids
    # client-side, so turn 1 must create the row (no hard session 404).
    session_state = await asyncio.to_thread(
        upsert_session, session_id, _context_from_req(req), req.product_name.strip()
    )
    await asyncio.to_thread(append_message, session_id, "user", req.message.strip())
    stored = session_state.get("product_context") or {}
    product_name = req.product_name.strip() or str(stored.get("product_name") or "").strip()
    # Identity first (req wins over the stored context), then THIS turn's ask
    # overlays the brief (chat §3.4: the message IS the turn's refinement):
    # agents must craft the poster prompt FROM the user's chat request — a
    # follow-up turn may otherwise reuse iteration 1's context verbatim. The
    # EP-18 [Reference: ...] note is stripped from these fields (planner
    # metadata only); the planner keeps the full text in state["user_message"].
    turn_ask = _REFERENCE_NOTE_RE.sub(" ", req.message.strip()).strip()
    if req.offer_objective.strip():
        offer_objective = req.offer_objective.strip()
    elif str(stored.get("offer_objective") or "").strip():
        offer_objective = str(stored.get("offer_objective")).strip()
    if req.product_description.strip():
        product_description = req.product_description.strip()
    elif str(stored.get("product_description") or "").strip():
        product_description = str(stored.get("product_description")).strip()
    if turn_ask and turn_ask not in product_description:
        product_description = f"{product_description}\n{turn_ask}".strip()
    if turn_ask and turn_ask not in offer_objective and not req.offer_objective.strip() and not str(stored.get("offer_objective") or "").strip():
        offer_objective = turn_ask

    initial_state = {
        "run_id": run_id,
        "product_name": product_name,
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
        "chat_history": req.chat_history or [],
        # Input spec #20: the ratio selection reaches the canvas builder.
        "ratios": ratios,
        # EP-16: optional offer/price signals for the badge engine.
        "campaign_goal": req.campaign_goal,
        "discount_percent": req.discount_percent,
        "price_text": req.price_text,
        "price_was": req.price_was,
        "price_now": req.price_now,
        "region": req.region,
        "locale": req.locale,
        # EP-15: optional structured brief inputs (absent/empty = today).
        "audience": req.audience,
        "tone_of_voice": req.tone_of_voice,
        "cta_text": req.cta_text,
        "design_archetype": req.design_archetype,
        "disclaimer_text": req.disclaimer_text,
        "require_logo": req.require_logo,
        # EP-17: optional staged-scene factor (None = today's render).
        "scene": req.scene,
        # Prompt Architect & Staging archetype
        "staging_archetype": getattr(req, "staging_archetype", "auto"),
        "use_ai_image": getattr(req, "use_ai_image", True),
        # Chat turns ALWAYS synthesize a brand-new poster prompt from the
        # brief + the user's message (user decision 2026-10-27): a seeded
        # image_prompt (e.g. a previous iteration's assembled master prompt)
        # must never reach art_director's "preserve assembled prompt" pass.
        # Custom directives remain a sync /api/generate-ad capability.
        "image_prompt": "",
        "image_model": getattr(req, "image_model", "google/flow") or "google/flow",
        "poster_type": req.poster_type,
        "design_style": req.design_style,
        "color_theme": req.color_theme,
        "custom_hex": req.custom_hex,
        "copy_layout": req.copy_layout,
        "mood_tags": req.mood_tags,
        "aspect_ratio": req.aspect_ratio,
        # Creative variation packs: the panel's free-text art direction rides
        # verbatim; the deal seed is THIS turn's run id (fresh look per turn).
        "art_direction_text": req.art_direction_text or "",
        "variation_seed": run_id,
        # Plan-first chat (spec §3/§4): the routing inputs ride in state.
        "plan": session_state.get("plan"),
        "assigned_agents": [],
        "user_message": req.message.strip(),
        "planner_intent": None,
        "planner_messages": [],
        # NOTE: no second "ratios" key here — the ratio selection is set once
        # above (§ Input spec #20). A duplicate literal silently overwrote it
        # with [aspect_ratio] and unrequested canonical ratios rendered.
    }

    emitter = RunEmitter(run_id)
    graph = build_chat_engine_graph(node_overrides=chat_node_overrides(emitter))

    async def _producer() -> None:
        """Drive one chat-graph run, merging updates, then emit run.completed."""
        final_state: dict = dict(initial_state)
        bot_replies: list[dict] = []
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
                            if node_delta.get("bot_reply"):
                                bot_replies.append(node_delta["bot_reply"])
            # Amendment §11.2: the planner closes an execute turn in chat with
            # a status summary + two-option next move.
            if final_state.get("assigned_agents"):
                wrapup = planner_wrapup_reply(final_state)
                emitter.agent_message("planner", "Planner", wrapup)
                final_state.setdefault("planner_messages", []).append(wrapup)
            run_id_final = final_state.get("run_id", run_id)
            await asyncio.to_thread(_write_run_manifest, run_id_final, final_state)
            emitter.run_completed(
                is_approved=bool(final_state.get("is_approved")),
                overall_score=float(final_state.get("overall_quality_score", 0.0)),
                iteration_count=int(final_state.get("iteration_count", 1)),
                final=_final_payload(final_state),
            )
            await asyncio.to_thread(
                _persist_turn, session_id, run_id, final_state, bot_replies
            )
        except Exception as exc:  # hard failure only (A8)
            logger.exception("agent chat run %s failed", run_id)
            emitter.log_line("error", f"Run failed: {_safe_error_message(exc)}")
            emitter.run_error("agent_failed", _safe_error_message(exc), agent=None, retryable=True)
            try:
                await asyncio.to_thread(
                    _persist_turn, session_id, run_id,
                    {"planner_messages": final_state.get("planner_messages") or [],
                     "plan": None},
                    [],
                )
            except Exception:
                logger.exception("chat turn persistence failed after run error")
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
