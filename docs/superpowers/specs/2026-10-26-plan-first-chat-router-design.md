# Plan-First Chat Router — Design Spec

**Date:** 2026-10-26
**Status:** Approved design (user-approved in-session)
**Scope:** Backend chat pipeline (`/api/agent/chat`), agent orchestration, session persistence, SSE contract. Sync `/api/generate-ad` is untouched.

---

## 1. Problem

Today every chat turn runs the entire rigid pipeline unconditionally:
`market_intel → art_director → canvas_builder → compliance_critic → (loop)`.
Agents are silent graph nodes; there is no planning stage, no session memory,
and no routing — a one-line request pays the full four-agent cost, and the user
cannot steer which specialist handles what.

## 2. Goal

A chat-native studio where a **Planner agent** co-creates a campaign plan with
the user, routes approved work to the specialist bot whose role fits it, and
each specialist replies **in-character** in the studio chat. Iterating in chat
— plan → approve/adjust → execute → inspect — replaces one-shot pipeline runs
as the primary interaction.

Three user-confirmed decisions underpin this design:

1. **Iterative co-planning** — the planner proposes; agents execute steps only
   as the user approves them in chat.
2. **SQLite sessions** — plan, history and step status persist across turns
   (and restarts) in `backend/data/cleo.db`.
3. **Bot-branded replies** — specialists speak as themselves, each message
   tagged with the speaking bot.

## 3. Turn lifecycle (the core loop)

```
POST /api/agent/chat {message, ...}
   │ 1. load/fold session (404 if unknown, 422 if blank message — as today)
   ▼
PLANNER (new graph node #0 — router + co-planner)
   classifies exactly one intent:
   ─────────────────────────────────────────────────────────────
   plan_propose → compose/update plan → present in chat → STOP (no agent runs)
   amend        → apply requested plan edits → re-propose      → STOP
   execute      → mark approved step(s) approved → run them    → continue
   chit         → answer/clarify in Planner voice              → STOP
   ─────────────────────────────────────────────────────────────
   │ (execute only)
   ▼
run ONLY the assigned agent nodes, in plan step order
   market_intel → art_director → canvas_builder → compliance_critic
   (critic + rebuild loop run only when canvas_builder executed this turn)
   │
   ▼
each assigned bot emits its in-character reply as it works
run.completed still terminates the stream
```

Explicit commands from the user's message map to intents (LLM-normalized, or
keyword rules in fallback mode): "go ahead / approve / do it / build it" →
execute; "change X / instead / different" → amend; "what did you do / why" →
chit; anything that adds requirements → plan_propose or amend.

**Execute granularity.** "Approve" with no step qualifier approves *all*
pending steps; naming steps ("do steps 2 and 3", "just the visual") approves
exactly those. Steps run in plan order; dependencies inside a step list are
honored by ordering, not enforced implicitly (canvas_builder always runs after
art_director when both are assigned).

**Execute with nothing to run.** An execute request with no pending steps is
answered by the Planner in its own voice (what remains, what was delivered,
what it suggests next), treated like a chit — no agents run, `step.updated`
is not emitted.

## 4. The plan object

Structured JSON, stored per session, versioned:

```json
{
  "version": 2,
  "goal": "...", "audience": "...", "offer": "...",
  "copy_direction": "...", "design_direction": "...",
  "ratios": ["1:1", "9:16"],
  "steps": [
    {"id": "step-1", "agent": "market_intel",
     "instruction": "Sharpen audience + USP for the ceramic mug line",
     "status": "pending"}
  ],
  "awaits": "approval" | null
}
```

- `agent` ∈ {`market_intel`, `art_director`, `canvas_builder`, `compliance_critic`}.
- Step `status` lifecycle: `pending → approved → running → done | failed`.
- When agents run, their outputs (per-agent frame payloads, layout overrides,
  render URLs) are folded into the session by `run_id` reference; the plan
  records *which* step produced *which* artifact.
- `awaits: "approval"` marks a freshly proposed/edited plan; cleared on
  successful execute.

## 5. Session persistence (additive SQLite)

Same engine (`app.db.engine.get_session`), two new tables — no changes to
existing tables:

**`chat_sessions`**
- `session_id` PK (the caller-supplied correlator; one planner conversation
  equals one product context)
- product context snapshot first seen: `product_name`, `product_description`,
  `offer_objective`, image path refs, `brand_id` — overwritten when a later
  message supplies newer values
- `plan_json` (current plan or null), `created_at`, `updated_at`

**`chat_messages`**
- autoincrement PK, `session_id` FK, `role` ∈ user|agent, `agent_key`
  (nullable for user rows), `text`, `run_id` nullable, `created_at`
- Appended for every user message and every bot reply (planner or specialist).

## 6. LLM layer, personas, D-10 fallback

- Planner intent classification: one-shot `complete_json` call returning
  `{intent, assignments, plan_edits}`. Plan synthesis/edits: second JSON call.
- Personas for the four specialists + planner come from the existing standalone
  agent cards (`app/agents/standalone/`, reused — single source).
- Specialist replies: streamed generation composed from that agent's step
  outputs, bounded to ~2–4 sentences; ride the stream as `agent.message`.
- **D-10 (never fails a turn):** with no key/quota/outage the planner degrades
  to a deterministic keyword-intent router (`approve|go|build|do it` → execute;
  `change|instead|different|no,` → amend; `what|why|how` → chit; else
  plan_propose), plans come from fixed templates per context, and bot replies
  are templated in-character lines from step outputs. Every failure path logs
  per D-10 conventions and still completes the turn.

## 7. SSE contract — additive only

New events, inserted between `run.started` and `run.completed`; the
`CLEO-SSE-Chat-Pipeline/1` vocabulary is otherwise untouched (old clients
ignore unknown event names):

| Event | Payload |
|---|---|
| `plan.updated` | `{plan, awaits: "approval"\|null}` |
| `step.updated` | `{step_id, agent, status}` |
| `agent.message` | `{agent, display_name, text}` |

`run.completed.final` gains a top-level `plan` key (additive). Existing frames
(`agent.started/completed`, `llm.delta`, `log.line`, iteration events)
continue exactly as built — assigned specialists run through the same
instrumented node wrappers as today.

## 8. Compatibility guarantees

1. **`POST /api/generate-ad` unchanged**: same request schema, same full
   pipeline run, same response body. It implicitly executes an auto-generated
   internal plan with all four agents — no chat, no sessions, no planner.
2. **Chat request schema unchanged**: all existing fields (images, brand kit,
   sidebar controls, ratios…) remain valid and are folded into plan proposals
   when present.
3. **Frontend delta is contained**: chat bubbles render bot-branded (name +
   color per bot), plus a plan card with Approve / Change controls that send
   ordinary chat messages.
4. The existing 272-test suite passes with zero modifications.

## 9. Error handling

- Unknown `session_id` → `404` object shape `{code: "session_not_found"}`;
  blank message → `422` (unchanged).
- Planner LLM failure → deterministic fallback (§6); turn always completes.
- Assigned step failure → step.status `failed`, owning bot apologizes
  in-character and proposes the fix in chat; turn completes with
  `run.completed`.
- Client stop / socket drop cancels the producer exactly as today (§6.5 of the
  chat spec); the session retains all persisted messages and current plan.

## 10. Testing plan

All offline (no key under pytest — existing mode):

1. **Router fallback unit tests** — keyword classification table (execute /
   amend / chit / propose, step selection, "approve all" vs step names).
2. **Session store CRUD** — upsert plan JSON, append messages, product-context
   folding across messages, restart persistence (fresh engine instance).
3. **SSE stream shape tests** — plan_propose turn emits exactly
   `[run.started, plan.updated, agent.message(planner), run.completed]`;
   execute turn emits run.started → per-agent frames → step.updated sequence →
   agent.message per bot → run.completed{final.plan}.
4. **Suppression check** — unassigned agents emit *no* frames and render
   nothing; critic loop absent when canvas_builder not assigned.
5. **Compatibility gate** — full existing suite green untouched, including
   contract conformance and the streaming contract tests.

---

## 11. Amendment v1.1 — conversational planner (2026-10-26, post-approval)

Adopted from a user-provided reference multi-agent chat (an orchestrator
"Chief" that co-plans, visibly delegates "Sent to \<Bot\>", reports
"Worked for 22s", and closes every turn by proposing the next move).
CLEO's planner adopts the same conversation patterns:

1. **Clarify before fabricating.** A `plan_propose` turn with no usable
   product context (no `product_name` *and* no `product_description`)
   does not invent a plan: the planner asks for the missing essentials
   and sets `awaits: "info"` (no plan card yet, or a provisional draft
   clearly marked). Any partial context proposes immediately from the
   template — gaps are filled, the loop never stalls.
2. **Choice prompts.** Planner and specialist replies end with one
   concrete next-action question offering two options drawn from session
   state — e.g. after a failed audit: *"Have Canvas rebuild with the
   fix, or revise the design direction first?"* Deterministic templates
   in fallback mode; LLM-polished when live.
3. **Visible delegation, no new events.** Assignment chips
   ("Sent to Art Director") render from the additive `step.updated`
   events (`approved → running`); the "Worked for Ns" progress badge
   derives client-side from `agent.started`/`agent.completed`
   timestamps.
4. **Multi-bubble replies.** A turn may emit several `agent.message`
   frames from the same bot (ack / detail / question) — each renders as
   its own bubble.

**§9 corrected:** `POST /api/agent/chat` **auto-creates the session row
on first message** (the studio generates `chat_*` session ids
client-side, so a hard session 404 would make turn 1 impossible). The
`session_not_found` 404 is removed from this route; misrouted sessions
simply start fresh.
