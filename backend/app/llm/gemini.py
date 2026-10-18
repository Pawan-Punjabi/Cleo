"""EP-14 / D-1: the ONLY module that imports ``google.generativeai``.

Isolations:
- Model id comes from ``GEMINI_MODEL`` (default ``gemini-3.8-flash``), never
  hardcoded in node files — the retired ``gemini-1.5-flash`` id shut down
  2025-09-29 and made every live call fail silently behind a bare except.
- Live/fallback decision: ``GEMINI_API_KEY`` unset or blank ⇒ fallback
  (``False``); the mode is declared on ``run.started`` before the graph runs
  and is NEVER reported as live when it was not.
- Streaming: ``generate_content`` with ``stream=True`` — each ``chunk.text``
  delta is pushed as ``llm.delta`` through the run emitter when one is active
  (live mode only; in fallback mode no delta ever fires).
- Deterministic templates in the node files remain the guaranteed baseline:
  every failure here returns ``None`` and the caller already holds the
  fallback path. A Gemini failure NEVER fails a run by itself.
- One retry with backoff per call; per-call errors surface as
  ``log.line{level:"warn"}`` when streaming and via ``logging`` always.

Migration note: ``google-generativeai`` is the legacy SDK (see
docs/spec-agent-runtime-v1.md §7.4). A later move to ``google-genai`` is a
one-file change here; prompts live in the node files and stay untouched.
"""

import json
import logging
import os
import time

from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_MODEL_ID = "gemini-3.8-flash"

_RETRY_BACKOFF_SECONDS = 1.0
_MAX_CHUNK_CHARS = 4096


def get_model_id() -> str:
    """D-1: exact live model id, overridable by env, never hardcoded."""
    return (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_MODEL_ID


def get_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or "").strip()


def is_live() -> bool:
    """True only when a non-blank key exists (spec §7.3)."""
    return bool(get_api_key())


def _strip_json_fences(text: str) -> str:
    """Markdown-fence stripping, kept from the original node code."""
    if "```json" in text:
        return text.split("```json")[1].split("```")[0].strip()
    if "```" in text:
        return text.split("```")[1].split("```")[0].strip()
    return text.strip()


def _emitter_for_run():
    """Current streaming emitter, if a chat run is in flight."""
    from app.agent_runtime.emitter import current_emitter

    return current_emitter.get()


def _warn(agent: str, where: str, exc: BaseException) -> None:
    message = f"Gemini call failed for {agent} ({where}): {type(exc).__name__}: {exc}"[:300]
    logger.warning(message)
    emitter = _emitter_for_run()
    if emitter is not None:
        emitter.log_line("warn", message)


def stream_completion(agent: str, prompt: str) -> Optional[str]:
    """Sync streaming call designed to run inside ``asyncio.to_thread`` workers.

    Returns the full completion text on success, or ``None`` on terminal
    failure after one retry. Each chunk is forwarded as ``llm.delta`` live
    when an emitter is bound to the current run.
    """
    try:
        import google.generativeai as genai
    except Exception as exc:
        _warn(agent, "import", exc)
        return None

    configured = get_api_key()
    if not configured:
        return None

    genai.configure(api_key=configured)

    last_error: Optional[BaseException] = None
    for attempt in (0, 1):
        try:
            if attempt:
                time.sleep(_RETRY_BACKOFF_SECONDS)
            model = genai.GenerativeModel(get_model_id())
            response = model.generate_content(prompt, stream=True)
            chunks = []
            emitter = _emitter_for_run()
            for chunk in response:
                delta = getattr(chunk, "text", None) or ""
                if not delta:
                    continue
                chunks.append(delta)
                if emitter is not None:
                    # llm.delta rides the same thread-safe emit path the
                    # agent wrappers use; native deltas never leak base64.
                    emitter.llm_delta(agent, delta[:_MAX_CHUNK_CHARS])
            return "".join(chunks)
        except Exception as exc:
            last_error = exc
            _warn(agent, f"stream attempt {attempt + 1}", exc)
    if last_error is not None:
        logger.warning("Gemini stream terminally failed for %s; deterministic fallback applies.", agent)
        emitter = _emitter_for_run()
        if emitter is not None:
            emitter.log_line("warn", f"Gemini failed for {agent}; deterministic fallback applied.")
    return None


def complete_json(agent: str, prompt: str) -> Optional[dict]:
    """Streaming completion parsed to a dict; ``None`` on any failure."""
    text = stream_completion(agent, prompt)
    if text is None:
        return None
    try:
        parsed = json.loads(_strip_json_fences(text))
    except Exception as exc:
        _warn(agent, "json parse", exc)
        return None
    return parsed if isinstance(parsed, dict) else None
