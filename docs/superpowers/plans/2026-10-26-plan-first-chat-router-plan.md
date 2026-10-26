# Implementation Plan — Plan-First Chat Router

**Spec:** `docs/superpowers/specs/2026-10-26-plan-first-chat-router-design.md`
**Strategy:** additive phases, each green under the existing 272-test suite before the next starts.

## Phase A — Session store (foundation)
1. `app/db/orm.py` — `ChatSession` (session_id PK, product context cols, plan_json, timestamps) and `ChatMessage` (FK, role, agent_key, text, run_id, created_at) models.
2. `app/db/engine.py` — `init_db()` creates both tables (additive).
3. New `app/db/chat_store.py` — pure functions: upsert session + fold product context, append message, load plan, save plan, list messages. Engine/file-based, SQLAlchemy.
4. `tests/test_chat_sessions.py` — CRUD, product-context folding, restart persistence (fresh engine), fallback when product context absent.

## Phase B — Planner (router + co-planner)
5. New `app/agents/planner.py` —
   - `classify_intent(message, session)` → `{intent, assignments, plan_edits}` (LLM `complete_json`, keyword-regex fallback per D-10).
   - `draft_plan(session)` / `amend_plan(plan_, edits)` — LLM path + deterministic template/patch path.
   - `planner_reply(...)` — templated in-character lines (LLM optional).
   - Step-name parsing for execute ("approve all" vs named steps), execute-with-nothing-pending → chit.
6. `tests/test_planner_router.py` — classification table, step selection, no-pending edge, D-10 fallback mode (no key).

## Phase C — Chat graph integration
7. `orchestrator.py` — add `ASSIGNMENT_ORDER` router: static graph, conditional edges planner→(first assigned), each node's router skips to next assigned in `market_intel → art_director → canvas_builder`, `canvas_builder` always feeds `compliance_critic` (spec rule), critic loop unchanged. All from `state["assigned_agents"]` — no per-turn recompile.
8. `routes_agent.py` — new `_producer` flow: fold/load session → append user msg → planner run → emit `plan.updated` / `agent.message(planner)` / stop-intents complete; execute intent emits `step.updated(approved→running)`, runs chat graph with instrumented overrides (existing frames preserved), maps node deltas to `step.updated(running→done)`, bot replies via Phase D, run.completed gains `plan` in final; unknown session → 404 `session_not_found`.
9. SSE emitters in `agent_runtime/emitter.py` — additive `plan_updated`, `step_updated`, `agent_message` frames; vocabulary untouched.

## Phase D — In-character replies
10. New `app/agent_runtime/replies.py` — per-bot persona card + template/planner of a 2–4-sentence reply from step outputs; LLM streaming if live, deterministic template under D-10; emitted as `agent.message`.

## Phase E — Frontend (contained)
11. Chat bubble rendering picks up `agent.message` (bot name + color), `plan.updated` renders a plan card with Approve/Change buttons that send ordinary chat messages; `step.updated` updates card badges. Files under `frontend/src/components/` (chat components only).

## Phase F — Flow tests + docs
12. `tests/test_chat_plan_flow.py` — full SSE-shape conversations (propose → approve → execute → done → chit) in offline mode; suppression check: unassigned agents emit no frames, critic loop absent when canvas not assigned.
13. Full backend suite green (272 pre-existing + new); README chat section updated.

## Out of scope (explicit)
`/api/generate-ad` body contract unchanged; no DB migration of existing tables; no auth.
