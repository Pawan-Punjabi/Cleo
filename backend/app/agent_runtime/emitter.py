"""EP-14 / D-4: the SSE run emitter for ``CLEO-SSE-Chat-Pipeline/1``.

One ``RunEmitter`` per chat turn. Owns:
- the monotonic 1-based ``seq`` (assigned on the event loop thread when the
  frame is queued, so concurrent emits from ``asyncio.to_thread`` worker
  threads can never race or reorder),
- an ``asyncio.Queue`` the route consumer drains into the wire,
- the wire format: ``event: <name>`` + ``data: <json>`` + blank line with the
  envelope (seq/run_id/ts) on every event,
- the eight locked emit methods of spec-chat-pipeline-v1.md §5.3.

Thread-safety contract: ``*_threadsafe`` emit paths may be called from any
thread (node wrappers run via ``asyncio.to_thread`` and the Gemini helper
streams from a worker thread); they hop onto the loop once and are therefore
serialized in arrival order. ``llm.delta`` frames are produced only by the
Gemini helper in live mode; fallback mode emits none (REQ-14.3 AC2).

Keepalive: the route consumer awaits the queue with a 15s timeout and writes
the ``: ping`` comment line when idle — never an event.
"""

import asyncio
import contextvars
import datetime
import json
import threading

from typing import Any, Optional

# Bound to the wrapper before the node executes inside asyncio.to_thread,
# whose contextvars context is copied from the loop thread, so the sync node
# code (and the Gemini helper inside it) can reach the run's emitter.
current_emitter: contextvars.ContextVar[Optional["RunEmitter"]] = contextvars.ContextVar(
    "cleo_run_emitter", default=None
)

PING_FRAME = b": ping\n\n"

VALID_LOG_LEVELS = ("info", "warn", "error")


class RunEmitter:
    """Locked §5 vocabulary emitter for one streaming chat run."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._seq = 0
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[tuple[str, dict[str, Any]] | dict] = asyncio.Queue()
        self._seq_lock = threading.Lock()
        self._closed = False
        self.events: list[tuple[str, dict[str, Any]]] = []  # bounded replay for tests

    # ------------------------------------------------------------------ #
    # queue plumbing
    # ------------------------------------------------------------------ #

    def _finish(self) -> None:  # loop-side sentinel
        self._closed = True
        self._queue.put_nowait(None)

    def finish(self) -> None:
        """Terminate the consumer loop; safe from the loop thread."""
        self._loop.call_soon_threadsafe(self._finish)

    async def next_event(self, timeout: float):
        """Await the next queued frame (tuple) or None sentinel; raise
        ``asyncio.TimeoutError`` after ``timeout`` seconds of idleness (used
        by the route consumer for the 15s ``: ping`` keepalive)."""
        return await asyncio.wait_for(self._queue.get(), timeout=timeout)

    @property
    def closed(self) -> bool:
        return self._closed

    def queue_empty(self) -> bool:
        return self._queue.empty()

    def _push(self, event: str, payload: dict[str, Any]) -> None:  # loop-side
        self._seq += 1
        data: dict[str, Any] = {
            "seq": self._seq,
            "run_id": self.run_id,
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            **payload,
        }
        self.events.append((event, data))
        self._queue.put_nowait((event, data))

    def _enqueue(self, event: str, payload: dict[str, Any]) -> None:
        """Thread-safe emit: hop to the loop so seq/order assignment is serial."""
        self._loop.call_soon_threadsafe(self._push, event, payload)

    def emit(self, event: str, payload: dict[str, Any]) -> None:
        """Low-level emit used by the route for the terminal frames."""
        self._enqueue(event, payload)

    def frame(self, event: str, data: dict[str, Any]) -> bytes:
        return (
            f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        ).encode("utf-8")

    def frame_count(self) -> int:
        return self._seq

    # ------------------------------------------------------------------ #
    # the 8 locked events (spec-chat-pipeline-v1.md §5.3)
    # ------------------------------------------------------------------ #

    def run_started(
        self,
        *,
        llm_mode: str,
        model: Optional[str],
        active_variant: str,
        product_name: str,
        brand_id: str,
        ratios: list[str],
        session_id: str,
    ) -> None:
        self._enqueue(
            "run.started",
            {
                "llm_mode": llm_mode,
                "model": model,
                "active_variant": active_variant,
                "product_name": product_name,
                "brand_id": brand_id,
                "ratios": list(ratios),
                "session_id": session_id,
            },
        )

    def agent_started(self, agent: str, iteration: int, agent_label: str) -> None:
        self._enqueue(
            "agent.started",
            {"agent": agent, "iteration": int(iteration), "agent_label": agent_label},
        )

    def llm_delta(self, agent: str, delta: str) -> None:
        # Live mode only by construction: only the Gemini helper calls this.
        self._enqueue("llm.delta", {"agent": agent, "delta": delta})

    def agent_completed(
        self, agent: str, iteration: int, summary: dict[str, Any], message: str
    ) -> None:
        self._enqueue(
            "agent.completed",
            {
                "agent": agent,
                "iteration": int(iteration),
                "summary": summary,
                "message": message,
            },
        )

    def self_correction(
        self,
        *,
        iteration: int,
        score: float,
        applied: list[str],
        layout_overrides: dict[str, Any],
        will_rebuild: bool = True,
    ) -> None:
        self._enqueue(
            "self.correction",
            {
                "iteration": int(iteration),
                "score": score,
                "applied": list(applied),
                "layout_overrides": dict(layout_overrides or {}),
                "will_rebuild": bool(will_rebuild),
            },
        )

    def log_line(self, level: str, message: str) -> None:
        if level not in VALID_LOG_LEVELS:
            level = "info"
        self._enqueue("log.line", {"level": level, "message": message})

    def run_completed(
        self,
        *,
        is_approved: bool,
        overall_score: float,
        iteration_count: int,
        final: dict[str, Any],
    ) -> None:
        self._enqueue(
            "run.completed",
            {
                "is_approved": bool(is_approved),
                "overall_score": overall_score,
                "iteration_count": int(iteration_count),
                "final": final,
            },
        )

    def run_error(
        self, code: str, message: str, agent: Optional[str] = None, retryable: bool = True
    ) -> None:
        self._enqueue(
            "run.error",
            {"code": code, "message": message, "agent": agent, "retryable": bool(retryable)},
        )

    # ------------------------------------------------------------------ #
    # plan-first chat events (ADDITIVE; spec plan-first-chat-router §7,
    # amendment v1.1 §11). The locked §5.3 vocabulary above is untouched;
    # old clients ignore unknown event names.
    # ------------------------------------------------------------------ #

    def plan_updated(
        self, plan: dict[str, Any], awaits: Optional[str] = None
    ) -> None:
        """A freshly proposed or amended plan (propose/amend turns only)."""
        self._enqueue(
            "plan.updated",
            {"plan": plan, "awaits": awaits if plan else None},
        )

    def step_updated(self, step_id: str, agent: str, status: str) -> None:
        """One plan step lifecycle tick (approved/running/done/failed)."""
        self._enqueue(
            "step.updated",
            {"step_id": step_id, "agent": agent, "status": status},
        )

    def agent_message(
        self, agent: str, display_name: str, text: str, recipient: Optional[str] = None
    ) -> None:
        """One bot-branded chat bubble (planner or specialist, in-character)."""
        payload: dict[str, Any] = {
            "agent": agent,
            "display_name": display_name,
            "text": text,
        }
        if recipient:
            payload["recipient"] = recipient
        self._enqueue(
            "agent.message",
            payload,
        )

