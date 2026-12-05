"""SSE emitter for the tool-calling agent.

Same wire discipline as the retired chat emitter (monotonic 1-based ``seq``,
thread-safe enqueue, ``: ping`` keepalive) with a new event vocabulary:

``run.started`` · ``session.restored`` · ``thought`` · ``tool.started`` ·
``tool.completed`` · ``tool.failed`` · ``artifact`` · ``assistant.message`` ·
``ui.card`` · ``plan`` · ``run.paused`` · ``run.completed`` · ``run.error`` ·
``log.line``
"""

from __future__ import annotations

import asyncio
import datetime
import json
import threading
from typing import Any, Optional

PING_FRAME = b": ping\n\n"

VALID_LOG_LEVELS = ("info", "warn", "error")


class AgentEmitter:
    """Thread-safe event queue for one agent turn."""

    def __init__(self, run_id: str, session_id: str) -> None:
        self.run_id = run_id
        self.session_id = session_id
        self._seq = 0
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[Optional[tuple[str, dict[str, Any]]]] = asyncio.Queue()
        self._closed = False
        self.events: list[tuple[str, dict[str, Any]]] = []

    # ------------------------------------------------------------------ #
    # queue plumbing
    # ------------------------------------------------------------------ #

    def _finish(self) -> None:
        self._closed = True
        self._queue.put_nowait(None)

    def finish(self) -> None:
        try:
            self._loop.call_soon_threadsafe(self._finish)
        except RuntimeError:  # the route's loop already closed
            self._closed = True

    async def next_event(self, timeout: float):
        return await asyncio.wait_for(self._queue.get(), timeout=timeout)

    @property
    def closed(self) -> bool:
        return self._closed

    def queue_empty(self) -> bool:
        return self._queue.empty()

    def _push(self, event: str, payload: dict[str, Any]) -> None:
        self._seq += 1
        data = {
            "seq": self._seq,
            "run_id": self.run_id,
            "session_id": self.session_id,
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            **payload,
        }
        self.events.append((event, data))
        self._queue.put_nowait((event, data))

    def _enqueue(self, event: str, payload: dict[str, Any]) -> None:
        if self._closed:
            return
        try:
            self._loop.call_soon_threadsafe(self._push, event, payload)
        except RuntimeError:  # the route's loop already closed
            self._closed = True

    def frame(self, event: str, data: dict[str, Any]) -> bytes:
        return (f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n").encode(
            "utf-8"
        )

    # ------------------------------------------------------------------ #
    # turn events
    # ------------------------------------------------------------------ #

    def run_started(
        self,
        *,
        turn_id: str,
        llm_mode: str,
        model: Optional[str],
        product_name: str,
        brand_id: str,
        ratios: list[str],
        resumed: bool,
    ) -> None:
        self._enqueue(
            "run.started",
            {
                "turn_id": turn_id,
                "llm_mode": llm_mode,
                "model": model,
                "product_name": product_name,
                "brand_id": brand_id,
                "ratios": list(ratios),
                "resumed": bool(resumed),
            },
        )

    def session_restored(self, calls: list[dict[str, Any]], artifacts: list[dict[str, Any]]) -> None:
        self._enqueue(
            "session.restored",
            {"calls": list(calls), "artifacts": list(artifacts)},
        )

    def thought(self, step: int, text: str) -> None:
        self._enqueue("thought", {"step": int(step), "text": str(text or "")})

    def tool_started(
        self, step: int, call_id: str, name: str, title: str, args: dict[str, Any]
    ) -> None:
        self._enqueue(
            "tool.started",
            {
                "step": int(step),
                "call_id": call_id,
                "name": name,
                "title": title,
                "args": args or {},
            },
        )

    def tool_completed(
        self,
        *,
        step: int,
        call_id: str,
        name: str,
        summary: str,
        duration_ms: int,
        artifacts: Optional[list[dict[str, Any]]] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> None:
        payload: dict[str, Any] = {
            "step": int(step),
            "call_id": call_id,
            "name": name,
            "summary": str(summary or ""),
            "duration_ms": int(duration_ms),
        }
        if artifacts:
            payload["artifacts"] = list(artifacts)
        if extra:
            payload["extra"] = extra
        self._enqueue("tool.completed", payload)

    def tool_failed(
        self,
        *,
        step: int,
        call_id: str,
        name: str,
        error: str,
        duration_ms: int,
        retryable: bool = True,
    ) -> None:
        self._enqueue(
            "tool.failed",
            {
                "step": int(step),
                "call_id": call_id,
                "name": name,
                "error": str(error or ""),
                "duration_ms": int(duration_ms),
                "retryable": bool(retryable),
            },
        )

    def artifact(self, artifact: dict[str, Any]) -> None:
        self._enqueue("artifact", {"artifact": dict(artifact or {})})

    def assistant_message(self, step: int, text: str) -> None:
        self._enqueue("assistant.message", {"step": int(step), "text": str(text or "")})

    def ui_card(self, card: dict[str, Any]) -> None:
        """One validated generative-UI card (see app.agent.ui_cards)."""
        self._enqueue("ui.card", {"card": dict(card or {})})

    def plan(self, plan: dict[str, Any]) -> None:
        self._enqueue("plan", {"plan": dict(plan or {})})

    def run_paused(
        self,
        *,
        reason: str,
        turn_id: str,
        step: int,
        calls: list[dict[str, Any]],
        artifacts: list[dict[str, Any]],
        message: str,
    ) -> None:
        self._enqueue(
            "run.paused",
            {
                "reason": reason,
                "turn_id": turn_id,
                "step": int(step),
                "calls": list(calls),
                "artifacts": list(artifacts),
                "message": str(message or ""),
            },
        )

    def run_completed(
        self,
        *,
        turn_id: str,
        summary: str,
        calls: list[dict[str, Any]],
        artifacts: list[dict[str, Any]],
        final: dict[str, Any],
    ) -> None:
        self._enqueue(
            "run.completed",
            {
                "turn_id": turn_id,
                "summary": str(summary or ""),
                "calls": list(calls),
                "artifacts": list(artifacts),
                "final": dict(final or {}),
            },
        )

    def run_error(self, code: str, message: str, retryable: bool = True) -> None:
        self._enqueue(
            "run.error",
            {"code": code, "message": message, "retryable": bool(retryable)},
        )

    def log(self, level: str, message: str) -> None:
        if level not in VALID_LOG_LEVELS:
            level = "info"
        self._enqueue("log.line", {"level": level, "message": str(message or "")})
