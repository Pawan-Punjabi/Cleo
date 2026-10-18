# CLEO — Agent Chat Column Spec (v1)

**Document ID:** `CLEO-DOC-IDEA-002-SPEC-CHAT`
**Author:** Idea Bot (Ideation & Discovery Partner) — product/UX + orchestration contract
**Co-author (runtime/event vocabulary):** Research Guy — `docs/spec-agent-runtime-v1.md`
**Status:** Draft for build — spec only (no `backend/` or `frontend/` code in this change)
**Date:** 2026-10-17
**Scope lock (Pawan):** One chat column drives the **existing 4 pipeline agents** (`market_intelligence` -> `art_director` -> `canvas_builder` -> `compliance_critic`); ONE chat turn runs the whole pipeline and streams each step; LLM stays **Gemini**.
**Builders (after this spec):** BackNode (backend/streaming) + Frontline (chat UI).

> **Contract boundary:** This document is a *specification*. It does not, by itself, alter `docs/api-contract-v1.md` §1. The streaming transport below is an **additive route** that must land together with a new contract drift entry authored by Archimedes (see §6.3). It must not break the existing cyclic workflow in `app/agents/orchestrator.py` or any of the 6 live contract routes.

---

## 1. Purpose & Non-Goals

### 1.1 Purpose
Give CLEO a ChatGPT/Gemini-style **Agent Chat Column**: the user talks to the studio in one thread, and that single turn runs the whole 4-agent LangGraph pipeline, streaming each step into the conversation so a multi-second run is legible instead of a spinner.

### 1.2 Non-Goals (v1)
- No new LLM provider. Gemini only (`GEMINI_API_KEY`, with the existing deterministic rule fallbacks when unset — see `market_intelligence.py` / `art_director.py`).
- No change to which agents exist or their order. The graph is read-only input to this spec.
- No natural-language intent parser requirement. The turn carries **structured params**; free text is folded into the brief (§4.2).
- No new ingestion surface. Images/URLs reuse `POST /api/ingest-product` and `POST /api/ingest-url` (§4.1).
- No partial re-entry of the graph in v1 (e.g. "only re-run canvas_builder"). A turn runs the full pipeline; partial re-entry is a v1.1 candidate (§8).

---

## 2. Where the chat column sits

Current shell (`frontend/src/App.tsx`): `StudioHeader` (top) -> row of `MixboardSidebar` (left) | `InteractiveCanvas` (center) | `CriticInspector` (right).

The chat column is a **new collapsible column docked immediately beside `MixboardSidebar`** — between the sidebar and the canvas:

```
┌───────────────────────────────────────────────────────────────────────┐
│ StudioHeader   [aspect: 1:1|9:16|16:9|A4]  [variant]  [Generate]  [⬇]   │
├──────────────┬───────────────────┬─────────────────────┬───────────────┤
│ Mixboard     │  AgentChatColumn  │  InteractiveCanvas  │ Critic        │
│ Sidebar      │  (NEW, ~360px)    │                     │ Inspector     │
│ (assets/     │  ┌─────────────┐  │                     │               │
│  layers/     │  │ context bar │  │                     │               │
│  pipeline)   │  ├─────────────┤  │                     │               │
│              │  │ transcript  │  │                     │               │
│              │  │ (streaming) │  │                     │               │
│              │  ├─────────────┤  │                     │               │
│              │  │ composer    │  │                     │               │
│              │  └─────────────┘  │                     │               │
└──────────────┴───────────────────┴─────────────────────┴───────────────┘
```

- **Toggle:** a "Chat" button in `StudioHeader`. Hidden by default on first load; opening it does not disturb sidebar/canvas dims beyond a flex reflow.
- **Width:** 340–420 px, user-resizable; collapses to a 40 px rail (mirroring `MixboardSidebar`'s collapsed rail) that shows an unread pip when a run is streaming while collapsed.
- **Layout ownership:** Frontline builds `AgentChatColumn.tsx` (new component). It owns only its own transcript state; the run result is handed *up* to `App.tsx` through callbacks (`onRenderReady`, `onRunComplete`) so `InteractiveCanvas` and `CriticInspector` keep consuming `adData` exactly as they do today (`App.tsx:123–141`). No existing component props are removed.

---

## 3. One turn, end to end (user flow)

1. **Context set.** User has product imagery + palette + target ratio available. Three ways, all pre-existing:
   - `MixboardSidebar` upload -> `POST /api/ingest-product` (sets `palette_data`, `product_bbox`, `clean_image_paths`).
   - `MixboardSidebar` URL import -> `POST /api/ingest-url` (REQ-10).
   - A **chat attachment** (image) or pasted URL in the composer, which the column forwards to those same two routes before the turn (no new endpoint).
   The chat **context bar** (§4.1) mirrors the current `ingestData` + `brandId` + `activeAspect` so the user always sees what will be used.
2. **User sends a message.** The composer submit does two things: (a) appends a `user` chat message locally, (b) opens an SSE stream to `POST /api/agent/chat` with the session id, the message text, and the structured params (§4.2).
3. **Streaming.** The backend runs the **existing** compiled graph once and emits the event vocabulary in §5 in order. The column renders a *step timeline* in the assistant bubble as events arrive (`run.started`, `agent.started`, `agent.completed` per agent, `self.correction`, `run.completed`).
4. **Self-correction loop is visible.** If the critic fails and the graph routes back to `canvas_builder` (`orchestrator.py:36–43`), the timeline shows a second `canvas_builder` iteration with an incremented `iteration` and the applied overrides — no silent re-run.
5. **Render surfaces.** At `run.completed` (and earlier, as soon as the `canvas_builder` `agent.completed.summary.rendered_image_urls` arrives), the column (i) hands `rendered_image_urls` up so `App.tsx` updates `adData`/`activeAspect`, and (ii) shows an inline **Render card** in the transcript with one thumbnail per ratio, the approve score, a variant switch, "Open on canvas", and Download. The center canvas and the right `CriticInspector` populate from the same payload — no divergent state.
6. **Completion.** `run.completed` closes the stream. The assistant bubble is marked `complete`; the composer re-enables.
7. **Follow-up turns.** Any new message re-runs the full pipeline with the (possibly updated) params. Changing aspect ratio only changes what is *surfaced*, not what is rendered — `canvas_builder` always renders all four ratios (`canvas_builder.py:37`).

---

## 4. Product/UX contract

### 4.1 Context bar (studio params)
A compact strip above the transcript showing, read-only with edit affordances:

| Param | Source | Shown as |
|---|---|---|
| **Product** | `product_name` + primary thumbnail from `ingestData` | name + 24 px thumb; "Add product" CTA when empty |
| **Palette** | `palette_data.dominant_hex/accent_hex` auto, or `brand_id` kit override | swatch row + `brand_id` chip when a kit is applied (REQ-9) |
| **Ratio** | `activeAspect` (`1:1`/`9:16`/`16:9`/`A4`) | segmented control; drives which render the card features |
| **Variant** | `activeVariant` (`A`/`B` — the 6-angle matrix is preview-only in v1) | A/B toggle, consistent with `StudioHeader` |

Editing product/palette here is a convenience that delegates to the sidebar's existing handlers; there is no second source of truth.

### 4.2 Composer
- Textarea + send, plus: image attach (multi), paste-URL, and a "Use sidebar assets" credit line.
- Plain `Enter` sends, `Shift+Enter` newline.
- **Brief semantics:** the message text is passed as the turn's campaign brief. In v1 the backend folds it into `offer_objective` (primary) and appends to `product_description` when non-empty. Structured params on the request always win over anything inferred from text.
- Composer is disabled while `status === "streaming"` (a stop button aborts the stream client-side; §6.4).

### 4.3 Message/response schema (UI model)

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
  context: {                        // mirrors ingestData + brandId + activeAspect
    product_name: string;
    brand_id: string;               // "" = unbranded
    active_variant: string;         // "A" | "B"
    active_ratio: string;
  };
}
```

### 4.4 Empty / loading / error states

| State | Trigger | UI |
|---|---|---|
| **Empty** | no messages | Assistant greeting + 3 starter chips: "Paste a product URL", "Upload a product photo", "Describe your product". |
| **No product** | user sends with no imagery | Inline system bubble: "Add a product photo or URL first" + attach/URL actions. Turn is not sent. |
| **Loading / streaming** | stream open | Composer disabled; assistant bubble shows the step timeline with a spinner on the active step and narration text appended from `llm.delta`. |
| **Recovered** | `self.correction` with `will_rebuild:true` | Timeline shows the failed iteration and the rebuild; no user action needed. |
| **Run error** | `run.error` event | Assistant bubble `status:"error"` with `code`/`message` and a **Retry** button when `retryable:true` (resends the same turn). |
| **Backend offline** | `apiOnline === false` (existing probe, `App.tsx:27`) | Composer disabled with "Studio offline" banner; state preserved. |
| **Stream aborted** | user hits Stop, or socket drops before `run.completed`/`run.error` | Bubble `status:"error"`, `retryable:true`; last partial events preserved. |

---

## 5. Shared streaming event contract (the vocabulary)

> **This is the cross-team contract.** BackNode emits it, Frontline consumes it, Research Guy owns the runtime mirror `docs/spec-agent-runtime-v1.md`. The event names and payload field names below are **verbatim**; do not rename without updating both docs.
>
> **Agreement status (2026-10-17, round 2):** This section now **adopts Research Guy's runtime proposal verbatim** (dotted event names, common envelope, unified `agent.completed`) plus the seven field amendments and one semantics clarification the chat column needs (§5.6). The earlier snake_case draft (`run_started`, per-agent `*_done`, `render_ready`, `done`, `assistant_delta`) is **superseded** and must not be used. The 8 event names + envelope here are binding; Research Guy mirrors them in `docs/spec-agent-runtime-v1.md`.

### 5.1 Transport
- **Route (additive):** `POST /api/agent/chat` -> `200 text/event-stream` (SSE). This is the adopted route name (it replaces the earlier `/api/agent-chat/stream` draft). Request body = `AdGenerationRequest` fields (contract §3.2) + `message` (string, required) + optional `session_id` (string). The existing `POST /api/generate-ad` is unchanged.
- **Wire format:** each frame is `event: <name>` + `data: <json>` + a blank line. Every `data` object carries the envelope (§5.2) plus event-specific fields. JSON keys are **snake_case**.
- **Client consumption:** `fetch` + `ReadableStream` reader (EventSource cannot POST).
- **Keepalive:** an SSE comment line `: ping` every 15 s (not an event), so proxies and long Gemini calls keep the socket open.
- **Order:** strictly increasing `seq`, starting at 1. The terminal event is `run.completed` or `run.error`; the server then closes the stream.
- **Base64 policy:** events carry **only** `rendered_image_urls` (servable `/static/renders/...` paths). The heavy `rendered_images` base64 map from `GenerateResponse` is **never** streamed; the client fetches bytes from the URL on demand.

### 5.2 Envelope fields (present on every event)

| Field | Type | Notes |
|---|---|---|
| `seq` | int | monotonic, 1-based |
| `run_id` | string | `"run_" + 8 hex` (same id the graph sets in `canvas_builder`) |
| `ts` | string | ISO-8601 UTC |

### 5.3 Event catalogue (8 events, exact names)

`agent` is always one of `market_intelligence`, `art_director`, `canvas_builder`, `compliance_critic`. `iteration` is 1..3 (always 1 for MI/AD). Fields marked **+Ax** are the amendments requested in §5.6.

| # | `event` | Emitted when | Event-specific payload fields |
|---|---|---|---|
| 1 | `run.started` | turn accepted, graph about to invoke | `llm_mode:"live"\|"fallback"`, `model:str\|null`, `active_variant:"A"\|"B"`, `product_name:str`, **+A1** `brand_id:str`, **+A2** `ratios:list[str]`, **+A3** `session_id:str` |
| 2 | `agent.started` | each node begins | `agent:str`, `iteration:int`, **+A4** `agent_label:str` |
| 3 | `llm.delta` | Gemini token text, **live mode only** | `agent:str`, `delta:str` |
| 4 | `agent.completed` | each node ends | `agent:str`, `iteration:int`, `summary:object` (shape per agent, §5.4), **+A5** `message:str` |
| 5 | `self.correction` | critic rejects and the graph routes back to `canvas_builder` | `iteration:int`, `score:float`, `applied:list[str]`, `layout_overrides:object`, **+A6** `will_rebuild:bool` |
| 6 | `log.line` | runtime notices + `self_correction_logs` | `level:"info"\|"warn"\|"error"`, `message:str` |
| 7 | `run.completed` | graph settled approved, or iterations exhausted | `is_approved:bool`, `overall_score:float`, `iteration_count:int`, `final:object` (§5.8) |
| 8 | `run.error` | hard failure only | `code:str`, `message:str`, `agent:str\|null`, **+A7** `retryable:bool` |

### 5.4 Per-agent `agent.completed.summary` shapes

| `agent` | `summary` keys |
|---|---|
| `market_intelligence` | `target_audience`, `core_usp`, `tone_of_voice`, `moodboard_keywords`, `key_value_props`, `brand_palette` |
| `art_director` | `variant_ids` (keys: `social_proof`, `problem_agitation`, `feature_breakdown`, `direct_urgency`, `lifestyle_identity`, `value_comparison`), `active_variant` |
| `canvas_builder` | `rendered_image_urls` (`{ratio: url}` — URLs only, never base64) |
| `compliance_critic` | `overall_score`, `is_approved`, `wcag_pass`, `density_pass`, `safe_zone_pass`, `saliency_score` |

### 5.5 How the chat column consumes it (UI mapping)

| UI element | Driven by |
|---|---|
| Mode notice ("Gemini live" / "deterministic fallback") | `run.started.llm_mode` (+ `model`); in `"fallback"` **no `llm.delta` will arrive** — UI shows the notice and relies on `agent.completed.message` |
| Context bar (product / palette / ratio / variant) | `run.started.product_name`, `+A1 brand_id`, `+A2 ratios`, `run.started.active_variant`, plus client-held `palette_data` |
| Step timeline rows + labels | `agent.started` / `agent.completed` per agent; label from `+A4 agent_label`, one-line narration from `+A5 message` |
| Token typing effect | `llm.delta`. **UX note:** only `market_intelligence` deltas stream as prose narration; `art_director` deltas are the raw JSON draft and are shown as a generic "typing…" pulse, never as chat prose; `canvas_builder` / `compliance_critic` emit no deltas |
| Repair chip ("Actuator shifted headline +25px") | `self.correction` (`applied`, `layout_overrides`, `score`); `+A6 will_rebuild` decides "repairing…" vs terminal |
| Actuator / runtime log | `log.line` (live) and `run.completed.final.self_correction_logs` (final) |
| Inline Render card + canvas hand-off | `canvas_builder` `agent.completed.summary.rendered_image_urls` (early) and `run.completed.final.rendered_image_urls` + `final.active_variant` (final). `App.tsx` owns `adData`; no divergent canvas state |
| Approve score + "not approved" banner | `run.completed.overall_score`, `run.completed.is_approved` |
| Retry button | `run.error` `+A7 retryable` |
| Terminal close | `run.completed` or `run.error` closes the stream |

### 5.6 Amendments requested from the runtime doc (exact deltas to mirror)

| # | Event | Add / clarify | Field | UX reason |
|---|---|---|---|---|
| A1 | `run.started` | add | `brand_id: str` | context-bar brand-kit chip (REQ-9) |
| A2 | `run.started` | add | `ratios: list[str]` | ratio segmented control + render-card feature |
| A3 | `run.started` | add | `session_id: str` | echo the client session for correlation |
| A4 | `agent.started` | add | `agent_label: str` | human step label in the timeline ("Market Intelligence") |
| A5 | `agent.completed` | add | `message: str` (mandatory) | one-line narration per step ("Audience & USP locked.") |
| A6 | `self.correction` | add | `will_rebuild: bool` | "repairing…" vs terminal without waiting for the next `agent.started`. (Live code: the actuator only fires when `not is_approved and iteration < 3`, so this is `true` whenever emitted — the field makes it explicit and future-proof.) |
| A7 | `run.error` | add | `retryable: bool` | gating the Retry button |
| A8 | semantics | clarify | — | On iteration exhaustion **without** approval (iteration 3 reached, `is_approved:false`), emit `run.completed{is_approved:false}` — renders still shown with a "not approved" banner — **not** `run.error`. `run.error` is reserved for hard failures (`agent_failed`, `llm_failed`, `stream_interrupted`). Confirmed by `orchestrator.py` `should_continue_loop` (ends on `is_approved or iter>=3`). |

**Additional events needed by the chat UX: none.** The 8 events + the common envelope (§5.2) cover every element in §5.5.

### 5.7 Example sequence (happy path, one rebuild)

```
event: run.started        data: {run_id:"run_9f8e7d6c", seq:1, ts:"...", llm_mode:"live", model:"gemini-2.5-flash", active_variant:"A", product_name:"Lumina Headphones", brand_id:"", ratios:["1:1","9:16","16:9","A4"], session_id:"chat_1a2b3c4d"}
event: agent.started      data: {seq:2, run_id:"run_9f8e7d6c", ts:"...", agent:"market_intelligence", agent_label:"Market Intelligence", iteration:1}
event: llm.delta          data: {seq:3, ..., agent:"market_intelligence", delta:"Audience: ..."}
event: agent.completed    data: {seq:4, ..., agent:"market_intelligence", iteration:1, summary:{target_audience:..., core_usp:...}, message:"Audience & USP locked."}
event: agent.started      data: {seq:5, ..., agent:"art_director", agent_label:"Art Direction", iteration:1}
event: llm.delta          data: {seq:6, ..., agent:"art_director", delta:"{\"headline\":"}   // structural JSON; UI shows "typing…" only
event: agent.completed    data: {seq:7, ..., agent:"art_director", iteration:1, summary:{variant_ids:{...}, active_variant:"A"}, message:"6 angles written."}
event: agent.started      data: {seq:8, ..., agent:"canvas_builder", agent_label:"Layout Synthesis", iteration:1}
event: agent.completed    data: {seq:9, ..., agent:"canvas_builder", iteration:1, summary:{rendered_image_urls:{...}}, message:"Rendered 4 ratios."}
event: agent.started      data: {seq:10, ..., agent:"compliance_critic", agent_label:"Quality Critic", iteration:1}
event: self.correction    data: {seq:11, ..., iteration:1, score:0.72, applied:["headline_font_scale=0.85 (density fix)"], layout_overrides:{headline_font_scale:0.85, headline_y_offset_px:25, clamp_right_rail:true, enforce_text_color_hex:null}, will_rebuild:true}
event: agent.started      data: {seq:12, ..., agent:"canvas_builder", agent_label:"Layout Synthesis", iteration:2}
event: agent.completed    data: {seq:13, ..., agent:"canvas_builder", iteration:2, summary:{rendered_image_urls:{...}}, message:"Rendered 4 ratios."}
event: agent.started      data: {seq:14, ..., agent:"compliance_critic", agent_label:"Quality Critic", iteration:2}
event: agent.completed    data: {seq:15, ..., agent:"compliance_critic", iteration:2, summary:{overall_score:0.91, is_approved:true, wcag_pass:true, density_pass:true, safe_zone_pass:true, saliency_score:0.88}, message:"Approved at 0.91."}
event: run.completed      data: {seq:16, ..., is_approved:true, overall_score:0.91, iteration_count:2, final:{...GenerateResponse minus rendered_images...}}
```

### 5.8 `run.completed.final` shape

`final` is the `GenerateResponse` keys from `api-contract-v1.md` §3.2 **except** `rendered_images` (the base64 map is omitted). It **includes** `rendered_image_urls`, `active_variant`, `overall_quality_score`, `is_approved`, `iteration_count` and `self_correction_logs` (verified against `routes.py:222–253`), so `CriticInspector` and `InteractiveCanvas` populate from the same payload they consume today (§7.3). Note the intentional aliasing: `run.completed` top-level uses `overall_score`, while `final` keeps the live `overall_quality_score`.

---

## 6. Orchestration contract (backend)

### 6.1 Graph is untouched
BackNode must **invoke the existing compiled graph once per turn** — `build_ad_engine_graph()` from `orchestrator.py` — and attach an event callback/sink rather than re-implementing nodes. The node ids are fixed: `market_intel`, `art_director`, `canvas_builder`, `compliance_critic`. The `agent` field in events uses the **full** agent name (`market_intelligence`), while the graph/node id is `market_intel`; the mapping is a constant in the runtime spec.

The conditional rebuild edge (`should_continue_loop`, `orchestrator.py:8–15`) is **not** modified. `self.correction.will_rebuild` (+A6) is `true` exactly when that router returns `"rebuild"` (i.e. `not is_approved and iteration_count < 3`); on terminal failure (iteration 3 exhausted) no `self.correction` is emitted and `run.completed{is_approved:false}` closes the run.

### 6.2 Request schema (proposed)

`POST /api/agent/chat` (JSON) mirrors `AdGenerationRequest` fields plus chat/session fields, so the caller reuses the data it already holds after ingest:

| Field | Type | Required | Notes |
|---|---|---|---|
| `session_id` | string | yes | `"chat_" + 8 hex`, client-generated, echoed on `run.started` (+A3) |
| `message` | string | yes | the campaign brief |
| `product_name` | string | yes | as `AdGenerationRequest` |
| `palette_data` | object | yes | as `AdGenerationRequest` |
| `product_bbox` | object | yes | as `AdGenerationRequest` |
| `offer_objective` | string | no | text brief folded here when supplied |
| `product_description` | string | no | |
| `raw_image_paths` | string[] | no | |
| `clean_image_paths` | string[] | no | |
| `active_variant` | string | no | default `"A"` |
| `brand_id` | string | no | default `""` = unbranded |
| `ratios` | string[] | no | default all four (`PUBLISH_FORMATS`) |

Validation errors use the framework `422` shape (§2 of the API contract). A missing product image is a `400` object-shape error (`code: "product_required"`), **not** a stream error, so the UI can offer the attach action.

### 6.3 Non-stream fallback + contract amendment
- **No second route in v1.** The adopted transport is the single SSE route `POST /api/agent/chat` (§5.1). A client that cannot stream simply reads the response to completion and uses `run.completed.final`; a `GenerateResponse`-shaped reply is derivable client-side. (A dedicated non-streaming sibling is deferred, §8.)
- **Contract impact (Archimedes owns):** the SSE route is additive. It must land with a new drift entry (**D9 — Agent Chat streaming surface**) that (a) adds the row to `api-contract-v1.md` §1, (b) updates `test_inventory_matches_registered_routes` (documented 6 -> 7) in the same change, and (c) records the SSE event catalog of §5 as the binding streaming contract. Until that lands, `test_contract_conformance.py` stays green at 6 because nothing is registered yet — this spec changes **no** route by itself.

### 6.4 Abort & reconnect
- Client Stop closes the SSE connection; the server should cancel the in-flight graph task if cancellation is supported, else let it settle and discard (documented limitation).
- Reconnect/replay (resume from last `seq`) is a **v1.1** candidate, not required for v1.

---

## 7. Compatibility & invariants

1. **Cyclic workflow preserved.** The spec invokes the graph unchanged; `iteration_count`, `layout_overrides`, and `self_correction_logs` semantics are exactly as documented in `api-contract-v1.md` §3.2 / D3.
2. **§1 endpoint inventory preserved.** No existing route is renamed, removed, or repurposed. The chat route is additive and gated behind the D9 amendment (§6.3).
3. **Single source of truth for renders.** The chat never renders its own images; it forwards `rendered_image_urls` to `App.tsx`, which owns `adData` for `InteractiveCanvas` and `CriticInspector`. No divergent canvas state.
4. **Gemini-only.** No provider field is introduced. Offline fallbacks already in `market_intelligence.py` / `art_director.py` remain the graceful-degradation path (PRD §10.4), surfaced as `run.started.llm_mode:"fallback"`.
5. **Brand kits unchanged.** `brand_id` flows exactly as in `POST /api/generate-ad` (REQ-9, D8); an unknown id surfaces as the existing `404` body (`code:"brand_not_found"`) on the request, before the stream opens.

---

## 8. Deferred (v1.1+)
- Partial graph re-entry (re-run only `canvas_builder` + `compliance_critic` on a variant/ratio change).
- Stream replay/resume from `seq`.
- A dedicated non-streaming sibling route for non-`fetch`/streaming clients.
- Intent parsing for natural commands ("make it more urgent", "switch to 9:16") beyond the structured params.
- Surfacing all 6 psychology angles as switchable variants inside the chat (v1 keeps the A/B toggle; the matrix rides along in `agent.completed.summary.variant_ids`).
- Multi-session persistence (server-side chat history).

---

## 9. Resolved with Research Guy (2026-10-17, round 2)

Research Guy owns the runtime mirror and proposed the event vocabulary; this spec **adopts it verbatim** (8 dotted event names + the common envelope + the nested `agent.completed.summary` shapes) and requests the seven field amendments + one semantics clarification in **§5.6 (A1–A8)** for inclusion in `docs/spec-agent-runtime-v1.md`.

Closed points:
1. **`agent` value = full agent name** (`market_intelligence`, `art_director`, `canvas_builder`, `compliance_critic`), **not** the graph node id (`market_intel`). The node-id ↔ agent-name mapping is a constant in `docs/spec-agent-runtime-v1.md`.
2. **Narration = `agent.completed.message` (mandatory, +A5).** Token-level `llm.delta` is live-mode-only and optional for the UI; in `fallback` mode no deltas fire and the UI uses `run.started.llm_mode` + the per-step `message`.
3. **Terminal failure = `run.completed{is_approved:false}`** when iteration 3 is exhausted without approval (renders still shown, "not approved" banner). There is **no** separate `critic_exhausted`/`critic_failed` event; `run.error` is reserved for hard failures (**A8**).
4. **One transport route in v1 = `POST /api/agent/chat` (SSE).** No separate non-streaming route (§6.3, §8).

> **Dependency / status:** `docs/spec-agent-runtime-v1.md` is Research Guy's deliverable and must mirror §5 (including A1–A8). As of 2026-10-17 it is **not present** at that path in the repo (verified: absent from `docs\`), so the cross-doc match is currently satisfied by agreement only. It is required before BackNode implements the emitter; this spec's §5 remains the binding source of truth meanwhile.

---

*End of spec-agent-chat-v1.md. Event vocabulary in §5 is the binding cross-team contract; it must match `docs/spec-agent-runtime-v1.md`. Spec-only: no backend/frontend code changed, nothing committed.*
