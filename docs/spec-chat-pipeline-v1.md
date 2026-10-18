# CLEO — Chat Pipeline Spec (v1) — 4-Agent Streaming Chat Column

**Document ID:** `CLEO-DOC-IDEA-003-SPEC-CHAT-PIPELINE`
**Author:** Idea Bot (Ideation & Discovery Partner) — product/UX + orchestration contract
**Status:** **LOCKED for build** — spec only (no `backend/` or `frontend/` code in this change)
**Date:** 2026-10-17
**Scope lock (Pawan):** The chat column drives the **existing 4 pipeline agents**, in their existing order, as ONE pipeline per turn, streaming each step. LLM stays **Gemini** (Pawan adds `GEMINI_API_KEY` himself).
**Builders (after this spec):** BackNode (backend wrappers + SSE route) + Frontline (chat column UI).

**Locked decisions (from Pawan — not to be relitigated):**
1. The 4 agents are the EXISTING pipeline agents: **Market Intelligence → Art Director → Canvas Builder → Compliance Critic**. No new agents.
2. **ONE chat** run drives the whole pipeline and streams its steps.
3. LLM provider stays **Gemini**.

**Research basis (task asked to cite `docs/research-chat-streaming-v1.md`):** that path **does not exist** in `docs\` (verified 2026-10-17). The protocol call is therefore **made and locked here**, consolidating the two existing agreed specs:
- `docs/spec-agent-chat-v1.md` (Idea — UI/consumer contract; source of amendments A1–A8).
- `docs/spec-agent-runtime-v1.md` (Research Guy — runtime/streaming brief; 8-event proposal, defect list D-1..D-10, transport rationale).

Where those two overlap, this document supersedes them as the **single binding pipeline contract**; they remain as the detailed UI and runtime annexes.

> **Contract boundary:** This is a *specification*. It changes no route by itself and does not edit `docs/api-contract-v1.md` §1. The streaming route (§6) is **additive** and must land atomically with contract drift entry **D9** (§11), owned by Archimedes. The existing cyclic graph in `app/agents/orchestrator.py` and all live contract routes stay byte-compatible; `POST /api/generate-ad` keeps its current synchronous behavior.

---

## 1. Purpose & Non-Goals

### 1.1 Purpose
Give CLEO a ChatGPT/Gemini-style **Agent Chat Column**: one text thread where a single user turn runs the whole 4-agent LangGraph pipeline and streams each step as it happens, so a multi-second run is legible instead of a spinner.

### 1.2 Non-Goals (v1) — explicit
- **No new agents.** The four nodes are read-only input to this spec; graph topology, node ids, and the conditional rebuild router are unchanged.
- **No new LLM provider** and no per-agent model routing. Gemini only, one shared Flash model for the two LLM nodes.
- **No natural-language intent parser requirement.** The turn carries structured params; free text is folded into the brief (§3.4).
- **No new ingestion surface.** Images/URLs reuse `POST /api/ingest-product` and `POST /api/ingest-url`.
- **No WebSocket, no mid-run steering, no stream resume/replay** (§12 deferred).
- **No partial graph re-entry** in v1 (a turn always runs the full pipeline).
- **No base64 image bodies on the wire.** Events carry servable render URLs only (§5.7).
- **No change to `POST /api/generate-ad` semantics** or its `GenerateResponse` shape.

---

## 2. Verified baseline (anchored to real code, 2026-10-17)

| Fact | Evidence |
|---|---|
| 4 nodes, linear edges + one conditional rebuild loop | `backend/app/agents/orchestrator.py:17–45`; node ids `market_intel`, `art_director`, `canvas_builder`, `compliance_critic` |
| Loop router ends on approval **or** `iteration_count >= 3` | `orchestrator.py:8–15` (`should_continue_loop`) |
| State is a flat `TypedDict` incl. `iteration_count`, `is_approved`, `self_correction_logs`, `rendered_images` (base64), `rendered_image_urls` | `backend/app/agents/state.py:3–38` |
| Single sync entry point today: `POST /api/generate-ad` calls `graph.invoke(initial_state)` | `backend/app/api/routes.py:186,234` |
| Only `market_intelligence` and `art_director` call Gemini; both read `GEMINI_API_KEY` and silently fall back to deterministic templates | `market_intelligence.py:17–64`, `art_director.py:90–125,144–148` |
| Graph compiled per request; routers mounted with `prefix="/api"` | `routes.py:191`, `backend/app/main.py:40–41` |
| `GenerateResponse` body built at `routes.py:240–254` (includes base64 `rendered_images`) | `routes.py:240–254` |
| Manifest written after settle | `routes.py:238,257–289` (`_write_run_manifest`) |
| `canvas_builder` renders all four ratios unconditionally | `canvas_builder.py:37` (`["1:1","9:16","16:9","A4"]`) |
| Critic actuator mutates `variant_spec` and appends to `self_correction_logs` | `compliance_critic.py:119–189` |
| Dependency floor predates modern LangGraph streaming | `backend/requirements.txt:8` (`langgraph>=0.0.20`), `:9` (`google-generativeai>=0.3.0`) |

**Model fact (external, verified by Research Guy 2026-10-17, carried forward):** the id hardcoded in both node files (`gemini-1.5-flash`, `market_intelligence.py:24`, `art_director.py:99`) was shut down 2025-09-29. Live mode requires a current model id from env (`GEMINI_MODEL`, default `gemini-3.8-flash`) — see the runtime annex §7. Not in scope to re-derive here; it is a **build gate** for BackNode (D-1).

---

## 3. Product spec — the chat column

### 3.1 Placement
The column is a **new collapsible column docked between `MixboardSidebar` and `InteractiveCanvas`** (existing components: `frontend/src/components/MixboardSidebar.tsx`, `InteractiveCanvas.tsx`, `CriticInspector.tsx`, `StudioHeader.tsx`):

```
┌───────────────────────────────────────────────────────────────────────┐
│ StudioHeader   [aspect]  [variant]  [Generate]  [⬇]        [Chat ◱]    │
├──────────────┬───────────────────┬─────────────────────┬───────────────┤
│ Mixboard     │  AgentChatColumn  │  InteractiveCanvas  │ Critic        │
│ Sidebar      │  (NEW, ~360px)    │                     │ Inspector     │
│              │  ┌─────────────┐  │                     │               │
│              │  │ context bar │  │                     │               │
│              │  ├─────────────┤  │                     │               │
│              │  │ transcript  │  │                     │               │
│              │  │ (streaming) │  │                     │               │
│              │  ├─────────────┤  │                     │               │
│              │  │ composer    │  │                     │               │
│              │  └─────────────┘  │                     │               │
└──────────────┴───────────────────┴─────────────────────┴───────────────┘
```

- **Toggle:** a "Chat" button in `StudioHeader`; the column is hidden on first load.
- **Width:** 340–420 px, user-resizable; collapses to a 40 px rail that shows an unread pip while a run streams while collapsed.
- **Ownership:** Frontline builds `AgentChatColumn.tsx`. It owns only its own transcript state; the run result is handed **up** to `App.tsx` via callbacks (`onRenderReady`, `onRunComplete`) so `InteractiveCanvas` and `CriticInspector` keep consuming `adData` as they do today. **No existing component props are removed.**

### 3.2 One turn, end to end (user flow)
1. **Context set** — product imagery + palette + target ratio available, via the pre-existing paths: sidebar upload → `POST /api/ingest-product`; sidebar URL import → `POST /api/ingest-url` (REQ-10); or a composer attachment/paste which the column forwards to those same two routes (**no new endpoint**). The context bar (§3.3) mirrors `ingestData` + `brandId` + `activeAspect`.
2. **User sends a message.** The composer (a) appends a `user` message locally, (b) opens an SSE stream to `POST /api/agent/chat` with session id, message text, and structured params (§6.2).
3. **Streaming.** The backend runs the **existing** compiled graph once and emits the §5 vocabulary in order. The column renders a **step timeline** inside the assistant bubble.
4. **Self-correction is visible.** If the critic fails and the graph routes back to `canvas_builder` (`orchestrator.py:36–43`), the timeline shows a second `canvas_builder` iteration with incremented `iteration` and the applied overrides — no silent re-run.
5. **Render surfaces.** At `run.completed` (and earlier, as soon as the `canvas_builder` `agent.completed.summary.rendered_image_urls` arrives), the column (i) hands `rendered_image_urls` up so `App.tsx` updates `adData`/`activeAspect`, and (ii) shows an inline **Render card** with one thumbnail per ratio, the approve score, a variant switch, "Open on canvas", and Download.
6. **Completion.** `run.completed` closes the stream; the assistant bubble is marked `complete`; the composer re-enables.
7. **Follow-up turns.** Any new message re-runs the full pipeline with the (possibly updated) params. Changing aspect ratio only changes what is *surfaced*, not what is rendered (`canvas_builder.py:37`).

### 3.3 Context bar (studio params)
A compact read-only-with-edit strip above the transcript:

| Param | Source | Shown as |
|---|---|---|
| **Product** | `product_name` + primary thumbnail from `ingestData` | name + 24 px thumb; "Add product" CTA when empty |
| **Palette** | `palette_data.dominant_hex/accent_hex` auto, or `brand_id` kit override | swatch row + `brand_id` chip when a kit is applied (REQ-9) |
| **Ratio** | `activeAspect` (`1:1`/`9:16`/`16:9`/`A4`) | segmented control; drives which render the card features |
| **Variant** | `activeVariant` (`A`/`B`) | A/B toggle, consistent with `StudioHeader` |

Editing product/palette here delegates to the sidebar's existing handlers; there is no second source of truth.

### 3.4 Composer
- Textarea + send, plus image attach (multi), paste-URL, and a "Use sidebar assets" credit line.
- Plain `Enter` sends; `Shift+Enter` newline.
- **Brief semantics:** the message text is the turn's campaign brief; the backend folds it into `offer_objective` (primary) and appends to `product_description` when non-empty. Structured params on the request always win over text inference.
- Composer is disabled while `status === "streaming"`; a Stop button aborts the stream client-side (§6.5).

### 3.5 UI data model (client)

```ts
type ChatRole = "user" | "assistant" | "system";
type ChatStatus = "pending" | "streaming" | "complete" | "error";

interface ChatMessage {
  id: string;                       // client uuid
  role: ChatRole;
  ts: string;                       // ISO-8601
  content: string;                  // user text, or assistant narration
  status: ChatStatus;
  events?: ChatEvent[];             // ordered stream events (assistant bubbles)
  render?: RenderSummary;           // present after run.completed
  error?: { code: string; message: string; retryable: boolean };
}

interface RenderSummary {
  run_id: string;                   // "run_" + 8 hex
  ratios: string[];                 // ["1:1","9:16","16:9","A4"]
  active_ratio: string;
  rendered_image_urls: Record<string, string>;  // ratio -> /static/renders/...
  overall_quality_score: number;    // 0..1
  is_approved: boolean;
  iteration_count: number;          // 1..3
}

interface ChatSession {
  session_id: string;               // "chat_" + 8 hex, client-generated, echoed
  messages: ChatMessage[];
  context: {
    product_name: string;
    brand_id: string;               // "" = unbranded
    active_variant: string;         // "A" | "B"
    active_ratio: string;
  };
}
```

### 3.6 Empty / loading / error states

| State | Trigger | UI |
|---|---|---|
| **Empty** | no messages | Assistant greeting + 3 starter chips: "Paste a product URL", "Upload a product photo", "Describe your product". |
| **No product** | user sends with no imagery | Inline system bubble "Add a product photo or URL first" + attach/URL actions. Turn is not sent. |
| **Loading / streaming** | stream open | Composer disabled; assistant bubble shows the step timeline (§5) with a spinner on the active step. |
| **Recovered** | `self.correction` with `will_rebuild:true` | Timeline shows the failed iteration and the rebuild; no user action. |
| **Run error** | `run.error` event | Assistant bubble `status:"error"` with `code`/`message` and a **Retry** button when `retryable:true`. |
| **Backend offline** | existing API probe reports offline | Composer disabled with "Studio offline" banner; state preserved. |
| **Stream aborted** | user hits Stop, or socket drops before terminal event | Bubble `status:"error"`, `retryable:true`; last partial events preserved. |

---

## 4. The locked SSE protocol — name and status

**Protocol name:** `CLEO-SSE-Chat-Pipeline/1`. BackNode emits it; Frontline consumes it. The event names and payload field names in §5 are **verbatim and LOCKED** — neither side renames without a new revision of this document and a lockstep update to the two annexes.

The complete event catalogue is in §5; envelope in §5.2; ordering guarantees in §5.6; error frames in §5.8.

---

## 5. Locked SSE event schema

### 5.1 Transport & wire format
- **Route (additive):** `POST /api/agent/chat` → `200 text/event-stream`. This is the adopted route name; the earlier `/api/agent-chat/stream` draft is **superseded**.
- **Request body:** `AdGenerationRequest` fields (contract §3.2) + `message` (string, required) + optional `session_id` (string) + optional `ratios` (string[]). Full table in §6.2.
- **Frame:** `event: <name>` + `data: <json>` + a blank line. Every `data` object carries the envelope (§5.2) plus event-specific fields. JSON keys are **snake_case**.
- **Client consumption:** `fetch` + `ReadableStream` reader (browser `EventSource` cannot POST).
- **Keepalive:** an SSE comment line `: ping` every 15 s (never an event), so proxies and long Gemini calls keep the socket open.
- **Headers:** `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

### 5.2 Envelope (present on EVERY event)

| Field | Type | Notes |
|---|---|---|
| `seq` | int | monotonic, 1-based |
| `run_id` | string | `"run_" + 8 hex` (the id `canvas_builder.py:32` sets) |
| `ts` | string | ISO-8601 UTC |

### 5.3 Event catalogue — 8 events, exact names

`agent` is always one of `market_intelligence`, `art_director`, `canvas_builder`, `compliance_critic` (the **full** agent name, never the graph node id). `iteration` is 1..3 (always `1` for MI/AD). Fields marked **+Ax** are the amendments A1–A8 (§5.5).

| # | `event` | Emitted when | Event-specific payload fields |
|---|---|---|---|
| 1 | `run.started` | turn accepted, graph about to invoke | `llm_mode:"live"\|"fallback"`, `model:str\|null`, `active_variant:"A"\|"B"`, `product_name:str`, **A1** `brand_id:str`, **A2** `ratios:list[str]`, **A3** `session_id:str` |
| 2 | `agent.started` | each node begins | `agent:str`, `iteration:int`, **A4** `agent_label:str` |
| 3 | `llm.delta` | Gemini token text, **live mode only** | `agent:str`, `delta:str` |
| 4 | `agent.completed` | each node ends | `agent:str`, `iteration:int`, `summary:object` (§5.4), **A5** `message:str` (mandatory) |
| 5 | `self.correction` | critic rejects and the graph will route back to `canvas_builder` | `iteration:int`, `score:float`, `applied:list[str]`, `layout_overrides:object`, **A6** `will_rebuild:bool` |
| 6 | `log.line` | runtime notices + `self_correction_logs` | `level:"info"\|"warn"\|"error"`, `message:str` |
| 7 | `run.completed` | graph settled approved, **or** iterations exhausted without approval (**A8**) | `is_approved:bool`, `overall_score:float`, `iteration_count:int`, `final:object` (§5.5) |
| 8 | `run.error` | hard failure only (**A8**) | `code:str`, `message:str`, `agent:str\|null`, **A7** `retryable:bool` |

### 5.4 `agent` values and node-id mapping (constant)

| Graph node id (`orchestrator.py:22–25`) | `agent` value in events | `agent_label` (A4) | LLM? |
|---|---|---|---|
| `market_intel` | `market_intelligence` | `Market Intelligence` | yes |
| `art_director` | `art_director` | `Art Direction` | yes |
| `canvas_builder` | `canvas_builder` | `Layout Synthesis` | no |
| `compliance_critic` | `compliance_critic` | `Quality Critic` | no |

Single constant `NODE_TO_AGENT` in `app/agent_runtime/nodes.py`. Events always use the **full agent name**.

**Per-agent `agent.completed.summary` shapes** (exact keys):

| `agent` | `summary` keys |
|---|---|
| `market_intelligence` | `target_audience`, `core_usp`, `tone_of_voice`, `moodboard_keywords`, `key_value_props`, `brand_palette` |
| `art_director` | `variant_ids` (the 6-angle map: `social_proof`, `problem_agitation`, `feature_breakdown`, `direct_urgency`, `lifestyle_identity`, `value_comparison`), `active_variant` |
| `canvas_builder` | `rendered_image_urls` (`{ratio: url}` — URLs only, never base64) |
| `compliance_critic` | `overall_score`, `is_approved`, `wcag_pass`, `density_pass`, `safe_zone_pass`, `saliency_score` |

### 5.5 Amendments A1–A8 (locked)

| # | Event | Add / clarify | Field | Rationale |
|---|---|---|---|---|
| A1 | `run.started` | add | `brand_id: str` | context-bar brand-kit chip (REQ-9) |
| A2 | `run.started` | add | `ratios: list[str]` | ratio segmented control + render-card feature |
| A3 | `run.started` | add | `session_id: str` | echo the client session for correlation |
| A4 | `agent.started` | add | `agent_label: str` | human step label in the timeline |
| A5 | `agent.completed` | add | `message: str` (mandatory) | one-line narration per step |
| A6 | `self.correction` | add | `will_rebuild: bool` | "repairing…" vs terminal without waiting for the next `agent.started`. In live code the actuator only fires when `not is_approved and iteration_count < 3` (`compliance_critic.py:119`), so this is always `true` when emitted; the field makes it explicit and future-proof |
| A7 | `run.error` | add | `retryable: bool` | gates the Retry button |
| A8 | semantics | clarify | — | On iteration exhaustion **without** approval (iteration 3 reached, `is_approved:false`), emit `run.completed{is_approved:false}` — renders still shown with a "not approved" banner — **not** `run.error`. Confirmed by `should_continue_loop` (`orchestrator.py:13–14`: ends on `is_approved or iter >= 3`). `run.error` is reserved for hard failures |

`run.completed.final` shape: the `GenerateResponse` keys from `api-contract-v1.md` §3.2 **except** `rendered_images` (base64 omitted). It **includes** `rendered_image_urls`, `active_variant`, `overall_quality_score`, `is_approved`, `iteration_count`, `self_correction_logs` (verified against `routes.py:240–254`), so `CriticInspector` and `InteractiveCanvas` populate from the same shape they consume today. Intentional aliasing: `run.completed.overall_score` (stream) vs `final.overall_quality_score` (contract name).

### 5.6 Ordering guarantees (binding)
1. `seq` starts at `1` for `run.started` and increases by 1 for every event; no gaps, no reuse. Every non-terminal event precedes the terminal event.
2. `agent.started` and `agent.completed` are **paired per `(agent, iteration)`**: exactly one completion follows each start, and no other agent's `agent.started` may appear before the open agent's `agent.completed` (runs are sequential: `orchestrator.py:31–33`).
3. `llm.delta` appears **only** between the `agent.started` and `agent.completed` of the same `agent`, and **only** in `llm_mode:"live"`. In `fallback` mode there are **zero** `llm.delta` events.
4. `self.correction`, when present, is emitted **after** a `compliance_critic` `agent.completed` with `is_approved:false` and **before** the subsequent `canvas_builder` `agent.started` with `iteration+1`.
5. Pipeline order is fixed for iteration 1: `market_intelligence → art_director → canvas_builder → compliance_critic`. Iterations 2–3 re-run only `canvas_builder → compliance_critic` (per the rebuild edge).
6. Exactly one terminal event: `run.completed` **or** `run.error`. The server closes the stream immediately after it; no event follows.

### 5.7 Base64 policy
Events carry **only** `rendered_image_urls` (servable `/static/renders/...` paths). The heavy `rendered_images` base64 map from `GenerateResponse` (`routes.py:248`) is **never** streamed; the client fetches bytes from the URL on demand.

### 5.8 Error frames
- **Pre-stream HTTP errors** (the stream never opens, so no event frame): `422` framework validation shape (missing `session_id`/`message`/`product_name`/`palette_data`/`product_bbox`); `400` object shape `code:"product_required"` when no usable image; `404` object shape `code:"brand_not_found"` for an unknown `brand_id` (mirrors the existing `_load_brand_kit_or_404`, `routes.py:65–89`).
- **In-stream error frame:** `run.error` with fixed `code` values:
  - `agent_failed` — a node raised (after retries).
  - `llm_failed` — Gemini failed terminally **and** no deterministic fallback was available (note: a normal Gemini failure degrades to templates, so this is rare).
  - `stream_interrupted` — server-side abort after the stream opened, before terminality.
- `run.error.retryable` is `true` for `stream_interrupted` and transitory `agent_failed`; gated by the client for the Retry button.
- A **Gemini failure never fails the run by itself** — it degrades to templates and is surfaced as `log.line{level:"warn"}` with the missing deltas as the signal (runtime annex §7.3).

### 5.9 Worked sequence (happy path, one rebuild)

```
event: run.started       data:{seq:1, run_id:"run_9f8e7d6c", ts:"...", llm_mode:"live", model:"gemini-3.8-flash", active_variant:"A", product_name:"Lumina Headphones", brand_id:"", ratios:["1:1","9:16","16:9","A4"], session_id:"chat_1a2b3c4d"}
event: agent.started     data:{seq:2, ..., agent:"market_intelligence", agent_label:"Market Intelligence", iteration:1}
event: llm.delta         data:{seq:3, ..., agent:"market_intelligence", delta:"Audience: ..."}
event: agent.completed   data:{seq:4, ..., agent:"market_intelligence", iteration:1, summary:{...}, message:"Audience & USP locked."}
event: agent.started     data:{seq:5, ..., agent:"art_director", agent_label:"Art Direction", iteration:1}
event: llm.delta         data:{seq:6, ..., agent:"art_director", delta:"{\"headline\":"}
event: agent.completed   data:{seq:7, ..., agent:"art_director", iteration:1, summary:{variant_ids:{...}, active_variant:"A"}, message:"6 angles written."}
event: agent.started     data:{seq:8, ..., agent:"canvas_builder", agent_label:"Layout Synthesis", iteration:1}
event: agent.completed   data:{seq:9, ..., agent:"canvas_builder", iteration:1, summary:{rendered_image_urls:{...}}, message:"Rendered 4 ratios."}
event: agent.started     data:{seq:10, ..., agent:"compliance_critic", agent_label:"Quality Critic", iteration:1}
event: self.correction   data:{seq:11, ..., iteration:1, score:0.72, applied:["headline_font_scale=0.85 (density fix)"], layout_overrides:{headline_font_scale:0.85, headline_y_offset_px:0, clamp_right_rail:false, enforce_text_color_hex:null}, will_rebuild:true}
event: agent.started     data:{seq:12, ..., agent:"canvas_builder", agent_label:"Layout Synthesis", iteration:2}
event: agent.completed   data:{seq:13, ..., agent:"canvas_builder", iteration:2, summary:{rendered_image_urls:{...}}, message:"Rendered 4 ratios."}
event: agent.started     data:{seq:14, ..., agent:"compliance_critic", agent_label:"Quality Critic", iteration:2}
event: agent.completed   data:{seq:15, ..., agent:"compliance_critic", iteration:2, summary:{overall_score:0.91, is_approved:true, wcag_pass:true, density_pass:true, safe_zone_pass:true, saliency_score:0.88}, message:"Approved at 0.91."}
event: run.completed     data:{seq:16, ..., is_approved:true, overall_score:0.91, iteration_count:2, final:{...GenerateResponse minus rendered_images...}}
```

---

## 6. Backend: how the stream wraps the existing LangGraph run

### 6.1 Streaming mode — the call
Use **`graph.astream(initial_state, stream_mode=["updates"])`**, **not** `astream_events`.
- `stream_mode=["updates"]` gives per-node completion ticks from the framework itself — no polling, no re-implemented loop; the conditional rebuild edge (`should_continue_loop`) keeps routing for free.
- Token-level `llm.delta` **cannot** ride LangChain's `messages` stream mode here, because `google-generativeai` (the Gemini SDK in use, `requirements.txt:9`) is not a LangChain Runnable. Instead the Gemini helper pushes each chunk **directly** onto the emitter queue.
- `astream_events` (framework-emitted event names) is deliberately **not** used: it would let framework event names leak into the contract and require a translation layer. The wrapper-emits-directly design works on any `langgraph>=0.2` and keeps the §5 vocabulary owned by our code.
- Requires raising `requirements.txt:8` to `langgraph>=0.2.0` (D-4; resolve exact stable at install).

**Frame mapping (which mechanism produces each event):**

| SSE event | Produced by |
|---|---|
| `run.started` | route, before `astream` is entered (mode/model resolved here) |
| `agent.started` | node wrapper, on entry |
| `llm.delta` | Gemini helper → emitter queue (live only), during the wrapper's node call |
| `agent.completed` | node wrapper, after the node returns |
| `self.correction` | critic wrapper, from the **returned** state |
| `log.line` | node logging hooks + route-level notices |
| `run.completed` | route, after `astream` settles (uses final state) |
| `run.error` | route, on hard failure |

The `updates` ticks themselves are used for **graph-level bookkeeping and loop detection**, not for emitting the per-agent frames (the wrappers already emitted those).

### 6.2 Node instrumentation (topology untouched)
1. **`build_ad_engine_graph(node_overrides: dict | None = None)`** (`orchestrator.py:17`). With `node_overrides=None` (the default) behavior is **byte-identical** to today. The chat route passes wrapped callables keyed by **node id** (`market_intel`, `art_director`, `canvas_builder`, `compliance_critic`). Edges and the router remain single-sourced; no second graph definition.
2. **Wrapper contract** (new `app/agent_runtime/nodes.py`): `async def wrapped(state) -> state` that
   - resolves the agent name via `NODE_TO_AGENT` and `iteration` from `state["iteration_count"]` (default 1);
   - emits `agent.started`;
   - runs the existing **sync** node via `await asyncio.to_thread(inner, state)` (fixes D-3 sync-event-loop blocking for every endpoint that uses the wrappers);
   - for LLM nodes, consumes the Gemini helper's token stream and emits `llm.delta` per chunk (live only);
   - computes the §5.4 `summary` + the A5 `message` and emits `agent.completed`;
   - emits `log.line` for anything the node logged.
3. **`self.correction`** is emitted by the critic wrapper when `not is_approved and current_iter < 3` (equivalently, the router will return `rebuild`, `orchestrator.py:8–15`). With D-6 fixed, `layout_overrides` and `applied[]` come from the **returned** state, not side effects.
4. **Iteration accounting:** `market_intelligence`/`art_director` always run with `iteration=1`; `canvas_builder`/`compliance_critic` run once per loop pass with `iteration = state["iteration_count"]` at node entry (1..3).

### 6.3 Request schema — `POST /api/agent/chat`

Mirrors `AdGenerationRequest` (contract §3.2) so the caller reuses the data it already holds after ingest, plus chat/session fields:

| Field | Type | Required | Notes |
|---|---|---|---|
| `session_id` | string | yes | `"chat_" + 8 hex`, client-generated, echoed on `run.started` (A3) |
| `message` | string | yes | the campaign brief |
| `product_name` | string | yes | as `AdGenerationRequest` |
| `palette_data` | object | yes | as `AdGenerationRequest` |
| `product_bbox` | object | yes | as `AdGenerationRequest` |
| `offer_objective` | string | no | text brief folded here when supplied |
| `product_description` | string | no | |
| `raw_image_paths` | string[] | no | |
| `clean_image_paths` | string[] | no | |
| `active_variant` | string | no | default `"A"` |
| `brand_id` | string | no | default `""` = unbranded; unknown id → `404 brand_not_found` before the stream |
| `ratios` | string[] | no | default all four (`1:1`,`9:16`,`16:9`,`A4`) |

### 6.4 Placement & the `generate-ad` tie-in
- New router `app/api/routes_agent.py`, registered in `main.py` alongside the existing includes (`main.py:40–41`, `prefix="/api"`). Keeping the SSE handler out of `routes.py` avoids touching the live routes there.
- **`POST /api/generate-ad` is unchanged** (`routes.py:185–254`): still `graph.invoke`, still returns the full `GenerateResponse` including base64 `rendered_images`. It may optionally adopt the same async node wrappers (D-3 fix) while keeping its behavior and response shape identical.
- **How the existing result ties in:** the chat route builds the same `initial_state` shape as `routes.py:207–232` (plus `llm_mode` + `session_id`), invokes the **same** graph, and after settle builds `run.completed.final` as the `GenerateResponse` body (`routes.py:240–254`) **minus `rendered_images`** (§5.5). So the chat's final payload and `/api/generate-ad`'s response are the same object modulo the base64 map — one source of truth for the canvas/critic.
- Manifest: the chat path still writes `static/renders/{run_id}/manifest.json` after settle (reuse `_write_run_manifest`, `routes.py:257–289`), with iteration-aware render paths (D-7).

### 6.5 Abort, disconnect, keepalive
- Client Stop closes the SSE connection; the server cancels the `StreamingResponse` generator, catches `asyncio.CancelledError`, best-effort cancels the in-flight graph task, and lets any started render settle to disk (documented limitation). No partial `run.completed` is emitted on cancellation; the client treats a dropped stream as `retryable:true`.
- A background ping task writes `: ping` every 15 s while the queue is idle.
- Reconnect/replay from the last `seq` is a **v1.1** candidate, not required for v1.

---

## 7. UI behaviour

### 7.1 The pipeline appears as a collapsible step timeline
The assistant bubble renders a vertical **step timeline**, one row per `agent.started`/`agent.completed` pair. Each row shows:

| UI element | Driven by |
|---|---|
| Step label ("Market Intelligence") | `agent.started.agent_label` (+A4) |
| Active step spinner | row exists, `agent.completed` not yet received |
| One-line narration ("Audience & USP locked.") | `agent.completed.message` (+A5) |
| Token typing effect | `llm.delta` (live only) |
| Repair chip ("Score 0.72 → repairing") | `self.correction` (`score`, `applied`, `layout_overrides`, `will_rebuild`) |
| Runtime log lines | `log.line` |
| Per-step detail (collapsed) | `agent.completed.summary` (§5.4) |

### 7.2 Collapse behaviour
- **While running:** the active step row is expanded; completed rows auto-collapse to a single summary line (label + narration + a status icon). Clicking a collapsed row expands its `summary` detail.
- **On completion:** the whole timeline collapses to one header line — "Pipeline complete · 2 iterations · approved 0.91" — with a disclosure to re-open every step. The inline **Render card** (§3.2 step 5) sits below the collapsed header.
- **On error:** the failing step stays expanded with the error, and the timeline does not auto-collapse.

### 7.3 Token streaming rules
- `market_intelligence` deltas are **prose** and are shown as live narration text in its step row.
- `art_director` deltas are the **raw JSON draft** and must be shown as a generic "typing…" pulse, **never** as chat prose.
- `canvas_builder` and `compliance_critic` emit **no** deltas (render/audit are non-LLM).
- In `fallback` mode no deltas arrive; the UI shows the "Deterministic mode" notice from `run.started.llm_mode` and narrates purely from `agent.completed.message`.

### 7.4 Run / stop
- **Run:** send in the composer triggers `POST /api/agent/chat`; the assistant bubble is created with `status:"streaming"`.
- **Stop:** a Stop button replaces Send while streaming; it aborts the client reader and marks the bubble `status:"error"`, `retryable:true`, preserving partial events.

### 7.5 Error surface
- `run.error` → assistant bubble `status:"error"` with the `code` mapped to a human message; a **Retry** button appears only when `retryable:true` and resends the same turn.
- Pre-stream HTTP errors (`400`/`404`/`422`) → a system bubble with the actionable message (e.g. brand-not-found, add-a-photo) and no assistant run bubble; the composer stays enabled.
- "Recovered" (`self.correction.will_rebuild:true`) shows a repair chip and continues — never a blocker.
- Approve score + a "not approved" banner come from `run.completed.overall_score` / `is_approved`.

---

## 8. Acceptance criteria (REQ-style)

> Numbered as a new epic **EP-14** (PRD currently ends at EP-13). AC text is written so QA can verify against the wire and the real code.

### REQ-14.1: One-Turn Pipeline Chat Column
*As a studio user, I want a chat column that runs the whole 4-agent pipeline in one message so that I can steer the studio conversationally.*
- **AC1:** The column accepts a text message + structured params and issues exactly one `POST /api/agent/chat` per turn.
- **AC2:** A single turn invokes the **existing** compiled graph via `build_ad_engine_graph` exactly once, in the order `market_intelligence → art_director → canvas_builder → compliance_critic` (`orchestrator.py:22–33`); no new agent nodes are added.
- **AC3:** No `MixboardSidebar` / `InteractiveCanvas` / `CriticInspector` prop is removed; the run result is handed up to `App.tsx` and populates the canvas and critic from the same payload.

### REQ-14.2: Locked Streaming Step Protocol
*As a frontend engineer, I want a fixed SSE event schema so that the backend and UI cannot drift.*
- **AC1:** The endpoint is `POST /api/agent/chat` returning `text/event-stream`; frames are `event: <name>` + `data: <json>` + blank line; JSON keys are snake_case.
- **AC2:** The stream emits exactly the 8 event names of §5.3 (`run.started`, `agent.started`, `llm.delta`, `agent.completed`, `self.correction`, `log.line`, `run.completed`, `run.error`) — no others.
- **AC3:** Every event carries the envelope `seq` (int from 1), `run_id` (`run_` + 8 hex), `ts` (ISO-8601 UTC); `seq` is strictly increasing with no gaps.
- **AC4:** `agent` is one of the 4 full agent names of §5.4 (never a graph node id); `agent.started`/`agent.completed` are paired per `(agent, iteration)`.
- **AC5:** `run.started` carries `llm_mode`, `model`, `active_variant`, `product_name`, `brand_id`, `ratios`, `session_id`; `agent.started` carries `agent_label`; `agent.completed` carries a non-empty `message` and the per-agent `summary` keys of §5.4.
- **AC6:** `self.correction` carries `iteration`, `score`, `applied`, `layout_overrides`, `will_rebuild`; `run.error` carries `code`, `message`, `agent`, `retryable`.

### REQ-14.3: Ordering, Terminality & No Base64
*As QA, I want deterministic stream structure so that runs are verifiable.*
- **AC1:** Exactly one terminal event (`run.completed` **or** `run.error`) is emitted and it is last; the server closes the stream after it.
- **AC2:** `llm.delta` occurs only between the `agent.started` and `agent.completed` of the same agent, and **zero** `llm.delta` frames are emitted in `fallback` mode.
- **AC3:** Iteration exhaustion without approval emits `run.completed{is_approved:false}` (A8), not `run.error`.
- **AC4:** No event payload contains a base64 image; render bytes are referenced by `/static/renders/...` URL only.
- **AC5:** A `: ping` comment is emitted at most every 15 s while the stream is open and idle, and is never parsed as an event.

### REQ-14.4: Visible Self-Correction & Render Card
*As a user, I want the loop and the output visible in the thread.*
- **AC1:** When the critic rejects (`is_approved:false`, `iteration<3`), the timeline shows a `self.correction` repair chip and a subsequent `canvas_builder` `iteration+1` row.
- **AC2:** As soon as the `canvas_builder` `agent.completed.summary.rendered_image_urls` arrives, the column surfaces thumbnails for all four ratios and hands `rendered_image_urls` up to `App.tsx`.
- **AC3:** `run.completed.final` equals the `GenerateResponse` keys (`routes.py:240–254`) minus `rendered_images`, and includes `rendered_image_urls`, `active_variant`, `overall_quality_score`, `is_approved`, `iteration_count`, `self_correction_logs`.

### REQ-14.5: Modes, Errors & Non-Regression
*As an operator, I want honest mode/error signalling without breaking the current studio.*
- **AC1:** With no `GEMINI_API_KEY`, `run.started.llm_mode:"fallback"` is emitted before the graph starts and the run completes using the existing deterministic templates (`market_intelligence.py:52–64`, `art_director.py:31–87`).
- **AC2:** Pre-stream failures use HTTP `422` (framework), `400 product_required`, or `404 brand_not_found`; in-stream hard failures use `run.error` with a `code` from §5.8.
- **AC3:** `POST /api/generate-ad` keeps its current synchronous behavior and full `GenerateResponse` (base64 included); the cyclic graph and all existing contract routes are unchanged.
- **AC4:** `build_ad_engine_graph()` with the default (no overrides) is behavior-identical to today's graph (golden final-state test).
- **AC5:** The SSE route is additive and lands atomically with contract drift entry **D9** and the conformance-count update (documented 6 → 7) — until then the conformance suite stays green at 6 because the route is not registered.

---

## 9. Compatibility & invariants

1. **Cyclic workflow preserved.** The spec invokes the graph unchanged; `iteration_count`, `layout_overrides`, and `self_correction_logs` semantics are exactly as documented in `api-contract-v1.md` §3.2 / D3.
2. **§1 endpoint inventory preserved.** No existing route is renamed, removed, or repurposed. The chat route is additive and gated behind D9.
3. **Single source of truth for renders.** The chat never renders its own images; it forwards `rendered_image_urls` to `App.tsx`, which owns `adData` for `InteractiveCanvas` and `CriticInspector`. No divergent canvas state.
4. **Gemini-only.** No provider field is introduced. Offline fallbacks already in the two LLM nodes remain the graceful-degradation path (PRD §10.4), surfaced as `run.started.llm_mode:"fallback"`.
5. **Brand kits unchanged.** `brand_id` flows as in `POST /api/generate-ad` (REQ-9, D8); an unknown id surfaces as the existing `404 brand_not_found` body before the stream opens.

---

## 10. Builders' contract & sequencing

**BackNode (backend):**
- New: `app/llm/gemini.py` (isolation of the Gemini SDK), `app/agent_runtime/emitter.py` (`RunEmitter`: seq counter, `asyncio.Queue`, frame writer, ping helper, the 8 emit methods), `app/agent_runtime/nodes.py` (`NODE_TO_AGENT`, `AGENT_LABELS`, async wrappers, per-agent summary builders), `app/api/routes_agent.py` (the SSE route).
- Modified (additive, behavior-preserving defaults): `app/agents/orchestrator.py` (`node_overrides` param), `app/agents/compliance_critic.py` (D-5 log restructure, D-6 explicit top-level re-assignment, D-9 shared `NEUTRAL_OVERRIDES`), `market_intelligence.py` / `art_director.py` (D-1 model id from env, D-9, D-10 logging), `canvas_builder.py` (D-7 iteration-scoped render paths), `app/main.py` (register the router), `backend/requirements.txt` (LangGraph `>=0.2.0`, raised SDK floor).
- Route registration is gated on **D9** landing in the same change.

**Frontline (frontend):**
- New `AgentChatColumn.tsx` consuming §5 exactly as mapped in §7; no existing component props removed; hand-off to `App.tsx` via `onRenderReady`/`onRunComplete`.

**Sequencing:** Pawan adds `GEMINI_API_KEY` (feature ships in declared fallback mode without it) → BackNode implements §6 + D-1..D-10 → Frontline builds the column → Archimedes lands D9 atomically → Inspector adversarially verifies the stream (order, terminality, fallback silence, base64 absence).

---

## 11. Contract impact (Archimedes owns)

The SSE route is **row 7** in `api-contract-v1.md` §1. It must land atomically with: the §1 inventory update, drift entry **D9 — Agent Chat streaming surface**, and the conformance test update (`test_inventory_matches_registered_routes`: documented 6 → 7) in `backend/tests/test_contract_conformance.py`. Until then, the suite stays green at 6 because nothing is registered — this spec changes no route by itself.

---

## 12. Deferred (v1.1+)
- Partial graph re-entry (re-run only `canvas_builder` + `compliance_critic` on a variant/ratio change).
- Stream replay/resume from `seq`; server-side multi-session persistence.
- A dedicated non-streaming sibling route for non-`fetch`/streaming clients.
- Mid-run steering (WebSocket) and intent parsing ("make it more urgent").
- Surfacing all 6 psychology angles as switchable variants inside the chat (v1 keeps the A/B toggle; the matrix rides along in `agent.completed.summary.variant_ids`).

---

## 13. Open / unverified
1. **`docs/research-chat-streaming-v1.md`** does not exist (verified 2026-10-17); the protocol call is locked here, consolidated from `docs/spec-agent-chat-v1.md` §5 and `docs/spec-agent-runtime-v1.md` §5.
2. **Exact dependency pins** (`langgraph`, `google-generativeai`) — direction verified (LangGraph ≥0.2 for `astream`/`stream_mode`); BackNode must resolve exact stable versions at install.
3. **Live-mode end-to-end behavior** is specified but not exercised until Pawan adds `GEMINI_API_KEY`; fallback mode is the guaranteed baseline.
4. **Multi-worker SSE** — only single-process uvicorn dev posture was reasoned about; no load test (spec-only).
5. **Frontend file/line specifics** — component names are verified present under `frontend/src/components/`; exact prop wiring is Frontline's build detail.

---

## 14. Sources
- **Code (this repo, verified 2026-10-17):** `backend/app/agents/{orchestrator,state,market_intelligence,art_director,canvas_builder,compliance_critic}.py`, `backend/app/api/routes.py`, `backend/app/main.py`, `backend/requirements.txt`, `backend/static/renders/...` path conventions.
- **Docs (this repo):** `docs/spec-agent-chat-v1.md` (Idea — UI/consumer contract, A1–A8 source), `docs/spec-agent-runtime-v1.md` (Research Guy — runtime/streaming + defects D-1..D-10), `docs/api-contract-v1.md` (§1 inventory, §3.2 `GenerateResponse`, §5 drift), `docs/PRD-v1.md` (EP-1..EP-13, REQ tree), `docs/ARCHITECTURE-v1.md`, `docs/feature-ideation-v1.md` (Feature ENG-4: SSE event-stream pipeline), `docs/research-ideas-v1.md` (REQ-5.3 actuator fix).
- **External:** LangGraph streaming (`astream`, `stream_mode`) — pin `>=0.2.0` at build.

---

*End of spec-chat-pipeline-v1.md. Status: LOCKED for build. §5 is the binding cross-team protocol (`CLEO-SSE-Chat-Pipeline/1`); it must match `docs/spec-agent-chat-v1.md` §5 and `docs/spec-agent-runtime-v1.md` §5. Spec-only: no `backend/` or `frontend/` code changed, nothing committed.*
