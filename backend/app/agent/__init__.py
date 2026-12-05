"""Tool-calling studio agent (POST /api/agent/chat).

The agent is a ReAct-style loop, not a compiled graph:

- ``tools.py`` exposes the four existing specialists plus planning, rendering,
  auditing and artifact inspection as validated tools;
- ``loop.py`` asks the model for one action at a time (live) and falls back to a
  deterministic policy (offline), executing each tool and streaming its
  lifecycle;
- ``events.py`` carries the additive SSE vocabulary (thought / tool.* /
  artifact / run.paused);
- ``checkpoint.py`` persists a sanitized state after every step so a stopped
  turn can be resumed without re-running completed tools.

The sync ``/api/generate-ad`` LangGraph pipeline is untouched.
"""
