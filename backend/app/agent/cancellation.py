"""Process-local cancel signals for chat turns.

Aborting the client's fetch is not enough behind a dev proxy: the upstream
SSE response can stay open until the next write, so the worker keeps running.
Stop therefore also POSTs the same chat endpoint with ``cancel_turn_id``; the
worker observes this registry at the next tool boundary and saves a paused
checkpoint.
"""

from __future__ import annotations

import threading

_lock = threading.Lock()
_cancelled: set[str] = set()


def request_cancel(turn_id: str) -> None:
    if not turn_id:
        return
    with _lock:
        _cancelled.add(turn_id)


def is_cancelled(turn_id: str) -> bool:
    with _lock:
        return turn_id in _cancelled


def clear(turn_id: str) -> None:
    with _lock:
        _cancelled.discard(turn_id)
