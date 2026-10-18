# CLEO — Agent Runtime Spec (v1)

**Document ID:** `CLEO-DOC-RG-001-SPEC-RUNTIME`
**Author:** Research Guy (Researcher) — runtime brief, defect evidence, Gemini integration
**Counterpart (UI/chat column + binding event consumer):** Idea — `docs/spec-agent-chat-v1.md` §5
**Status:** Draft for build — spec only (no `backend/` or `frontend/` code in this change)
**Date:** 2026-10-17
**Scope lock (Pawan):** The 4 existing pipeline agents are wired into one streaming LangGraph run. Pipeline order is unchanged: `market_intelligence -> art_director -> canvas_builder -> compliance_critic`. LLM stays **Gemini** (Pawan adds `GEMINI_API_KEY`). Research Guy + Idea SPEC; BackNode + Frontline BUILD.
**Builders:** BackNode (backend/streaming/Gemini) + Frontline (chat UI, consumes the vocabulary in §5).

> **Contract boundary:** This document is a *specification*. It does not, by itself, alter `docs/api-contract-v1.md` §1. The streaming route in §6 is **additive** and must land together with contract drift entry **D9** (§9), owned by Archimedes. The existing cyclic workflow in `app/agents/orchestrator.py` and all 6 live contract routes stay byte-compatible; `POST /api/generate-ad` keeps its current synchronous behavior.

---

## 1. Purpose & non-goals

### 1.1 Purpose
1. Make the existing 4-agent LangGraph pipeline **genuinely reason**: today the Gemini path is dead in practice (no key in any environment, retired model id, silent deterministic fallback) — §3 lists the concrete defects with file:line.
2. Run the compiled graph as **one streaming session** per chat turn: intermediate agent state arrives as an ordered SSE event stream instead of a single final JSON blob.
3. Define the backend runtime contract — endpoint, event vocabulary, Gemini streaming integration, fallback behaviour — so BackNode can implement it without inventing names.

### 1.2 Non-goals (v1)
- No new LLM provider, no model-per-agent routing. One Gemini Flash model, shared by `market_intelligence` and `art_director` (the only two nodes that call an LLM).
- No change to graph topology, node ids, or the conditional rebuild router.
- No change to CV tools, renderer, brand-kit routes, or `POST /api/generate-ad` semantics.
- No WebSocket, no mid-run steering, no stream resume/replay (v1.1 candidates).
- No partial graph re-entry (a turn always runs the full pipeline).

---

## 2. Verified baseline (what exists today)

| Fact | Evidence |
|---|---|
| 4 nodes, linear + one conditional rebuild loop | `orchestrator.py:22–43`; node ids `market_intel`, `art_director`, `canvas_builder`, `compliance_critic` |
| Loop router ends on approval **or** iteration ≥ 3 | `orchestrator.py:8–15` (`should_continue_loop`) |
| State is a flat `TypedDict` incl. `iteration_count`, `is_approved`, `self_correction_logs`, `rendered_images` (base64), `rendered_image_urls` | `state.py:3–38` |
| Single sync entry point: `async def generate_ad` calls `graph.invoke` | `routes.py:186`, `routes.py:234` |
| Only `market_intelligence` and `art_director` call Gemini; both read `GEMINI_API_KEY` and fall back to deterministic templates on any failure | `market_intelligence.py:17–64`, `art_director.py:90–125,144–148` |
| Graph compiled per request; routers mounted with `prefix="/api"` | `routes.py:191`, `main.py:40–41` |
| `GenerateResponse` body built at `routes.py:240–254` (includes base64 `rendered_images`) | `routes.py:240–254` |
| Dependency floor is ancient: `langgraph>=0.0.20`, `google-generativeai>=0.3.0` | `requirements.txt:8–9` |
| The REQ-5.3 actuator **does** mutate `variant_spec` today (the older "never mutates" defect from `docs/research-ideas-v1.md` is **fixed**) | `compliance_critic.py:128,159`; applied at render time via `layout_adapter._apply_layout_overrides`; residual shared-reference risk is D-6 below |

**Model fact (external, verified 2026-10-17):** `gemini-1.5-flash` — the id hardcoded in this repo — was **shut down 2025-09-29** ([deprecations](https://ai.google.dev/gemini-api/docs/deprecations)). Also gone: `gemini-2.0-flash` (shut down 2026-06-01), `gemini-3.5-flash` and `gemini-3.7-flash` (deprecated, auto-routed). The current GA Flash model is **`gemini-3.8-flash`** ([latest model](https://ai.google.dev/gemini-api/docs/latest-model), [models index](https://ai.google.dev/gemini-api/docs/models)). With a live key, every current Gemini call in this repo would fail on the model id alone — and the bare `except` hides it (D-1).

---

## 3. Defects that must be fixed (build gate)

Severity: **P0** blocks the locked feature; **P1** breaks correctness/observability of the self-correcting loop; **P2** hygiene, fix in the same pass. All line numbers verified against the tree on 2026-10-17.

### D-1 (P0) — Retired model id + silent failure
- `market_intelligence.py:24` and `art_director.py:99` hardcode `"gemini-1.5-flash"` (shut down 2025-09-29).
- Any API error is swallowed by a bare `except Exception` at `market_intelligence.py:49` / `art_director.py:123` and the run silently continues on deterministic templates **even when a valid key is configured**.
- **Fix:** model id from env `GEMINI_MODEL`, default `gemini-3.8-flash` (§7). Catch narrow exceptions; surface failures as `log.line` warnings and set `llm_mode` honestly (§5, §7).

### D-2 (P0) — No live/fallback mode signal in state or response
- Key presence is checked (`market_intelligence.py:17–20`, `art_director.py:92–94`) but nothing records whether the run actually used the LLM. Fallback prints to stdout only (`market_intelligence.py:50`, `art_director.py:124`).
- **Fix:** add `llm_mode: "live" | "fallback"` to the run (carried on `run.started`; mirrored in state for the manifest). Emitted before the graph starts (§5.1). In `fallback` mode the stream emits **no** `llm.delta` events — the chat column relies on `agent.completed.message` (chat spec §5.5).

### D-3 (P0) — Sync graph blocks the event loop
- `async def generate_ad` (`routes.py:186`) calls `graph.invoke` (`routes.py:234`). All four nodes are sync defs (`market_intelligence.py:5`, `art_director.py:128`, `canvas_builder.py:18`, `compliance_critic.py:26`); two contain blocking LLM calls (`market_intelligence.py:41`, `art_director.py:111`) and canvas_builder runs Pillow rendering for 4 ratios.
- Under the current single-request dev usage this only freezes other requests during a run; with an SSE stream it would freeze the keepalive and every other connection on the same worker.
- **Fix:** async node wrappers that offload sync work with `asyncio.to_thread` (§4.3). `POST /api/generate-ad` should use the same wrappers so the loop fix is shared, not duplicated.

### D-4 (P1) — No streaming seam
- `routes.py:234–254` returns only the final state after the graph settles. There is no callback, queue, or generator anywhere in the run path.
- **Fix:** §4 (emitter + instrumented nodes + `astream`).

### D-5 (P1) — Terminal-failure log gap in the critic
- The critic appends to `self_correction_logs` in exactly two branches: `not is_approved and current_iter < 3` (`compliance_critic.py:119`) and `is_approved and current_iter > 1` (`compliance_critic.py:168`).
- Consequences: a run that **fails at iteration 3** (exhausted, not approved) appends **no** log; a run **approved at iteration 1** appends **no** log. Both are legitimate terminal states (A8: exhaustion → `run.completed{is_approved:false}`).
- **Fix:** restructure so every critic pass appends exactly one log line (failure-with-repair, terminal-failure, or approval), and iteration-1 approval is recorded.

### D-6 (P1) — Critic mutates nested state by shared reference
- `variant_spec` is taken by reference from state (`compliance_critic.py:30`) and mutated in place: `variant_spec["text_color"] = suggested` (`:128`), `variant_spec["layout_overrides"] = overrides` (`:159`). The function then `return state` (`:190`) **without** re-assigning `state["variant_a_spec"]` / `state["variant_b_spec"]`.
- Today this works only because LangGraph's in-memory invoke shares the same dict objects end-to-end. It is invisible to per-node update diffs (streaming), and it is lost or corrupted under any serializing checkpointer.
- **Fix:** after mutation, explicitly re-assign the top-level key (`state["variant_a_spec"] = variant_spec` or the B equivalent) so the update is a real state transition. The actuator itself stays — REQ-5.3 is otherwise correctly wired (`layout_adapter._apply_layout_overrides` consumes the overrides at render time).

### D-7 (P2) — Renders overwrite across iterations
- `canvas_builder.py:57–58` writes `{stem}.png` into `static/renders/{run_id}/` with no iteration component. Iteration 2/3 silently overwrite iteration 1's PNGs; `rendered_image_urls` therefore always points at the latest pass, and manifest/history comparison is impossible.
- **Fix:** write `static/renders/{run_id}/iter{N}/{stem}.png` (N = `iteration_count` at node entry). Keep the top-level `rendered_image_urls` shape (`{ratio: url}`) contract-compatible — only the URL path changes; `manifest.json` records the iteration path it was written with.

### D-8 (P2) — Base64 renders in state and HTTP response
- `canvas_builder.py:55` stores full base64 PNGs in state; `routes.py:248` ships the whole map in `GenerateResponse`.
- The SSE stream **must never** carry this map (chat spec §5.1 base64 policy). Events use `rendered_image_urls` only; the client fetches bytes from `/static/...` on demand.
- v1 keeps `GenerateResponse.rendered_images` for backward compatibility (contract §3.2). Dropping it is a contract-breaking change, deferred.

### D-9 (P2) — Duplicated `NEUTRAL_OVERRIDES`
- Identical dict at `art_director.py:7–12` and `compliance_critic.py:18–23`. Drift risk: a key added to one and not the other breaks the actuator contract silently.
- **Fix:** single source in `app/agents/state.py` (or a tiny `app/agents/overrides.py`); both modules import it.

### D-10 (P2) — `print()` diagnostics
- `market_intelligence.py:50`, `art_director.py:124`. stdout from a Uvicorn worker is not structured and is invisible to the stream.
- **Fix:** Python `logging` + emit as `log.line` events when a run is streaming (§5, event 6).

### Dependency pins (same change)
- `requirements.txt:8` — `langgraph>=0.0.20` predates modern streaming (`astream` with `stream_mode` lists, custom events). **Pin `langgraph>=0.2.0`** (verify current stable at build; do not stay on 0.0.x).
- `requirements.txt:9` — `google-generativeai>=0.3.0` is the legacy SDK (see §7.3 migration note). Raise the floor to a current 0.x pin that supports `generate_content_async(..., stream=True)`; isolate it behind `app/llm/gemini.py` so a later move to `google-genai` is a one-file change.

---

## 4. Streaming design

### 4.1 Transport: SSE, not WebSocket — justification
| Criterion | SSE (chosen) | WebSocket |
|---|---|---|
| Direction | Server→client only, which is exactly the model (one turn, one stream) | Bidirectional — needed only for mid-run user steering, which is v1.1+ |
| Transport | Plain HTTP on the existing uvicorn server; works with the CORS setup in `main.py:18–29`; no upgrade handshake | Upgrade handshake; more proxy/session friction in dev |
| Client | `fetch` + `ReadableStream` reader (EventSource cannot POST, but the browser-native streaming read is enough) | Custom client code |
| Failure handling | HTTP status before stream opens covers validation/404 (brand kit) cleanly; inside the stream, `run.error` is an event | Errors multiplexed into the socket protocol |
| FastAPI fit | `StreamingResponse(media_type="text/event-stream")` — first-class | `WebSocket` endpoint + manual lifecycle |

WebSocket is deferred to v1.x for mid-run steering (chat spec §8).

### 4.2 Run architecture (one turn)
```
POST /api/agent/chat
  └─ validate (422/400/404 BEFORE the stream opens)
  └─ build initial_state (same shape as routes.py:207–232 + llm_mode + session_id)
  └─ RunEmitter (asyncio.Queue, seq counter, SSE frame writer)
  └─ instrumented graph = build_ad_engine_graph(node_overrides=wrapped_nodes)
  └─ async for update in graph.astream(initial_state, stream_mode=["updates"]):
        # node wrappers already emitted agent.started / llm.delta / agent.completed
        # "updates" ticks are used for graph-level bookkeeping + loop detection
  └─ after settle: manifest write, run.completed | run.error, close stream
  └─ background task: ": ping" SSE comment every 15s while the queue is idle
```

### 4.3 Node instrumentation (topology untouched)
1. **`build_ad_engine_graph(node_overrides: dict | None = None)`** (`orchestrator.py:17`). When `node_overrides` is `None` — the default — behavior is byte-identical to today (the conformance suite and `/generate-ad` depend on this). The chat route passes wrapped callables keyed by **node id** (`market_intel`, `art_director`, `canvas_builder`, `compliance_critic`). Edges and `should_continue_loop` remain single-sourced; there is no second graph definition.
2. **Wrapper contract** (new `app/agent_runtime/nodes.py`): `async def wrapped(state) -> state` that
   - resolves the **agent name** via the constant `NODE_TO_AGENT` (§5.3) and the current `iteration` from `state["iteration_count"]` (default 1);
   - emits `agent.started`;
   - executes the existing sync node via `await asyncio.to_thread(inner, state)` (fixes D-3 for both endpoints that use the wrappers);
   - for LLM nodes, the Gemini helper streams tokens and emits `llm.delta` per chunk (§7);
   - computes the per-agent `summary` + `message` (chat spec §5.4 shapes) and emits `agent.completed`;
   - emits `log.line` for anything the node logged via the new logging hooks (D-10).
3. **`self.correction`** is emitted by the critic wrapper when it observes: previous verdict not approved **and** `iteration_count` advanced **and** the router will route `rebuild` — equivalently, `not is_approved and current_iter < 3` at `compliance_critic.py:119`. With D-6 fixed, `layout_overrides` and `applied[]` are read from the **returned** state, not from side effects. `will_rebuild` is always `true` when the event is emitted (A6); it is carried explicitly so the UI does not wait for the next `agent.started`.
4. **Iteration accounting:** `market_intelligence` and `art_director` always run with `iteration = 1`. `canvas_builder` and `compliance_critic` run once per loop pass; their `iteration` is `state["iteration_count"]` at node entry (1..3).

### 4.4 Why `astream` (vs callbacks-only or a custom scheduler)
- `graph.astream(..., stream_mode=["updates"])` gives per-node completion ticks from the framework itself — no polling, no re-implemented loop; the conditional rebuild edge keeps routing for free.
- Token-level deltas cannot ride LangChain's `messages` stream mode here (`google-generativeai` is not a LangChain Runnable), so they are pushed directly from the Gemini helper onto the emitter queue — the two mechanisms compose cleanly.
- `dispatch_custom_event` is an alternative on newer LangGraph, but it is not required: the wrapper-emits-directly design works on any `langgraph>=0.2` and keeps the event vocabulary (§5) owned by our code, not by framework event names.

### 4.5 Cancellation & disconnect
- Client Stop / socket drop cancels the `StreamingResponse` generator; the runtime catches `asyncio.CancelledError`, cancels the in-flight graph task best-effort, and lets any started render settle to disk (documented limitation, chat spec §6.4). No partial `run.completed` is emitted on cancellation; a dropped stream is `retryable:true` client-side.

---

## 5. Shared streaming event vocabulary (binding cross-team contract)

> Mirrors `docs/spec-agent-chat-v1.md` §5 **verbatim**, including amendments A1–A8 agreed 2026-10-17 (Idea adopted our 8-event proposal; we adopt their field amendments). Neither doc may rename without updating both. Idea's earlier snake_case draft (`run_started`, `*_done`, `render_ready`, `done`, `assistant_delta`) and route `/api/agent-chat/stream` are **superseded**.

### 5.1 Transport & wire format
- **Route (additive):** `POST /api/agent/chat` → `200 text/event-stream` (SSE).
- **Frame:** `event: <name>` + `data: <json>` + blank line. JSON keys **snake_case**.
- **Envelope on every event:** `run_id` (string, `"run_" + 8 hex`), `seq` (int, monotonic from 1), `ts` (ISO-8601 UTC).
- **Keepalive:** SSE comment `: ping` every 15 s (not an event) while the stream is open and idle.
- **Order:** strictly increasing `seq`. Terminal event is `run.completed` **or** `run.error`; server then closes.
- **Base64 policy:** events carry `rendered_image_urls` only — never the `rendered_images` base64 map (D-8).

### 5.2 Event catalogue (8 events, exact names)

| # | `event` | Emitted when | Event-specific payload |
|---|---|---|---|
| 1 | `run.started` | Turn accepted, graph about to start | `llm_mode:"live"\|"fallback"`, `model:str\|null`, `active_variant:"A"\|"B"`, `product_name:str`, **A1** `brand_id:str`, **A2** `ratios:list[str]`, **A3** `session_id:str` |
| 2 | `agent.started` | Each node begins | `agent:str`, `iteration:int`, **A4** `agent_label:str` |
| 3 | `llm.delta` | Gemini token text (**live mode only**) | `agent:str`, `delta:str` |
| 4 | `agent.completed` | Each node ends | `agent:str`, `iteration:int`, `summary:object` (§5.4), **A5** `message:str` (mandatory) |
| 5 | `self.correction` | Critic rejects and the graph will route back to `canvas_builder` | `iteration:int`, `score:float`, `applied:list[str]`, `layout_overrides:object`, **A6** `will_rebuild:bool` (always `true` when emitted — §4.3) |
| 6 | `log.line` | Runtime notices + critic log lines | `level:"info"\|"warn"\|"error"`, `message:str` |
| 7 | `run.completed` | Graph settled approved, **or** iterations exhausted without approval (**A8**) | `is_approved:bool`, `overall_score:float`, `iteration_count:int`, `final:object` (§5.5) |
| 8 | `run.error` | Hard failure only (**A8**) | `code:str`, `message:str`, `agent:str\|null`, **A7** `retryable:bool` |

**A8 semantics (verified against live code):** iteration exhaustion **without** approval (iteration 3 reached, `is_approved:false`) emits `run.completed{is_approved:false}` — renders still shown, "not approved" banner — **not** `run.error`. Confirmed by `should_continue_loop` (`orchestrator.py:13–14`: ends on `is_approved or iter >= 3`). `run.error` is reserved for hard failures: `agent_failed`, `llm_failed`, `stream_interrupted`.

### 5.3 `agent` values (full names) and node-id mapping (constant)
| Graph node id (`orchestrator.py:22–25`) | `agent` value in events | `agent_label` (A4) | LLM? |
|---|---|---|---|
| `market_intel` | `market_intelligence` | `Market Intelligence` | yes |
| `art_director` | `art_director` | `Art Direction` | yes |
| `canvas_builder` | `canvas_builder` | `Layout Synthesis` | no |
| `compliance_critic` | `compliance_critic` | `Quality Critic` | no |

Single constant `NODE_TO_AGENT` in `app/agent_runtime/nodes.py`. Events always use the **full agent name**, never the node id.

### 5.4 Per-agent `agent.completed.summary` shapes
| `agent` | `summary` keys |
|---|---|
| `market_intelligence` | `target_audience`, `core_usp`, `tone_of_voice`, `moodboard_keywords`, `key_value_props`, `brand_palette` |
| `art_director` | `variant_ids` (the 6-angle map), `active_variant` |
| `canvas_builder` | `rendered_image_urls` (`{ratio: url}` — URLs only) |
| `compliance_critic` | `overall_score`, `is_approved`, `wcag_pass`, `density_pass`, `safe_zone_pass`, `saliency_score` |

### 5.5 `run.completed.final` shape
`final` = the `GenerateResponse` keys from `api-contract-v1.md` §3.2 **except** `rendered_images` (base64 omitted). It **includes** `rendered_image_urls`, `active_variant`, `overall_quality_score`, `is_approved`, `iteration_count`, `self_correction_logs` (payload built at `routes.py:240–254`), so `CriticInspector` / `InteractiveCanvas` populate from the same shape they consume today. Intentional aliasing: `run.completed.overall_score` (stream) vs `final.overall_quality_score` (contract name).

### 5.6 Amendments adopted from the chat spec (A1–A8)
Mirrored in §5.2 above; source of product rationale: chat spec §5.6. All eight accepted without change after checking the live code (A6/A8 in particular against `orchestrator.py:8–15` and `compliance_critic.py:119`). **No additional events** are required by the chat UX.

---

## 6. Endpoint contract (proposed, additive)

### 6.1 `POST /api/agent/chat` → `200 text/event-stream` | `400` | `404` | `422`

Request (JSON) — `AdGenerationRequest` fields (contract §3.2) plus chat fields:

| Field | Type | Required | Notes |
|---|---|---|---|
| `session_id` | string | **yes** | `"chat_" + 8 hex`, client-generated; echoed on `run.started` (A3) |
| `message` | string | **yes** | the campaign brief; folded into `offer_objective` (primary) + appended to `product_description` when non-empty (chat spec §4.2) |
| `product_name` | string | **yes** | as `AdGenerationRequest` |
| `palette_data` | object | **yes** | as `AdGenerationRequest` |
| `product_bbox` | object | **yes** | as `AdGenerationRequest` |
| `offer_objective` | string | no | structured params always win over text inference |
| `product_description` | string | no | |
| `raw_image_paths` | string[] | no | |
| `clean_image_paths` | string[] | no | |
| `active_variant` | string | no | default `"A"` |
| `brand_id` | string | no | default `""` = unbranded; unknown id → `404` object shape `brand_not_found` **before** the stream opens |
| `ratios` | string[] | no | default all four (`1:1`, `9:16`, `16:9`, `A4`) |

- `422` = framework shape (missing `product_name` / `palette_data` / `product_bbox` / `session_id` / `message`). Missing product imagery = `400` object shape `code:"product_required"` **before** the stream opens, so the UI can offer the attach action.
- No product images in paths **and** no usable clean image → `400 product_required` (a chat turn cannot invent imagery; ingest stays on the existing routes).

### 6.2 Placement
- New router `app/api/routes_agent.py`, registered in `main.py` alongside the existing includes (`main.py:40–41`, `prefix="/api"`). Keeping the SSE handler out of `routes.py` avoids touching the 4 live routes there.
- `POST /api/generate-ad` is **unchanged** (contract §3.2). It may internally adopt the async node wrappers (D-3 fix) while still returning the full `GenerateResponse`, base64 included, for compatibility.
- Manifest: the chat path still writes `static/renders/{run_id}/manifest.json` after the graph settles (reuse `_write_run_manifest`, `routes.py:257–289`), with the D-7 iteration-aware render paths.

### 6.3 Contract & conformance impact (Archimedes owns; dependency for BackNode)
- The SSE route is **row 7** in contract §1. It must land atomically with: the §1 inventory update, drift entry **D9 — Agent Chat streaming surface**, and the conformance test update (`test_inventory_matches_registered_routes`: documented 6 → 7) in `backend/tests/test_contract_conformance.py`.
- Until that lands, the conformance suite must stay green at 6 **because the route is not registered yet** — this spec changes no route by itself. BackNode must not register the router without the D9 contract change in the same PR, or the gate goes red for the wrong reason.

---

## 7. Gemini integration

### 7.1 Configuration
| Env | Required | Default | Meaning |
|---|---|---|---|
| `GEMINI_API_KEY` | For live mode | — | Unset **or** blank ⇒ deterministic fallback mode, declared up front via `run.started.llm_mode:"fallback"` |
| `GEMINI_MODEL` | no | `gemini-3.8-flash` | Current GA Flash (verified 2026-10-17, §2). Never hardcode a model id in node files (D-1) |

`.env` is not committed (`.gitignore`); Pawan adds `GEMINI_API_KEY` locally / in the deployment environment. No key material appears in logs, events, or the manifest.

### 7.2 Streaming call (legacy `google-generativeai`, async)
Isolated in new `app/llm/gemini.py` — the **only** module that imports `google.generativeai`:
- `configure()` once per process from env.
- `async def stream_completion(agent, prompt) -> AsyncIterator[str]` wrapping `GenerativeModel(MODEL_ID).generate_content_async(prompt, stream=True)`; yields `chunk.text` deltas; the node forwards each delta to the emitter as `llm.delta` (live mode only).
- `async def complete_json(agent, prompt) -> dict` for callers that do not need tokens; keeps the existing markdown-fence stripping (`market_intelligence.py:44–47`, `art_director.py:113–116`) plus a hardening note: prefer the SDK's structured-output / `response_schema` support when the pinned version offers it, so `json.loads` is not fighting prose.
- Per-call timeout (suggest 30 s) and one retry with backoff; on terminal failure → `log.line{level:"warn"}` + deterministic fallback for that agent. A Gemini failure **never** fails the run by itself; it degrades to templates and the mode is visible.
- Prompt content stays as-is (market brief at `market_intelligence.py:26–40`, 6-angle JSON at `art_director.py:100–110`); this spec does not redesign prompts.

### 7.3 Live vs fallback decision (explicit, never silent)
```
llm_mode = "live"      if GEMINI_API_KEY is set and non-blank
llm_mode = "fallback"  otherwise
```
- Determined **before** the graph starts and emitted on `run.started` with `model` (the resolved id, or `null` in fallback).
- In `fallback`: deterministic templates (`market_intelligence.py:52–64`, `art_director.py:31–87`) run exactly as today; **no** `llm.delta` events fire; chat UI shows the "Deterministic mode" notice and narrates from `agent.completed.message` (chat spec §5.5).
- In `live`: a mid-run Gemini failure degrades that one agent to templates, emits `log.line` warn(s), and does **not** flip `run.started.llm_mode` retroactively (that event is already on the wire). The logs + missing deltas are the signal.

### 7.4 SDK status & migration path
`google-generativeai` is Google's **legacy** Python SDK; new integration work is moving to the unified `google-genai` package. v1 stays on `google-generativeai` (already in `requirements.txt:9`, named in the locked decision) **behind `app/llm/gemini.py`**. Migration to `google-genai` (`client.aio.models.generate_content_stream(...)`) later is a single-file swap with no node or event changes. Record this in the risk list (§10), do not block v1 on it.

---

## 8. Build plan for BackNode (file-level)

New:
- `app/llm/gemini.py` — §7 isolation module.
- `app/agent_runtime/emitter.py` — `RunEmitter`: seq counter, `asyncio.Queue`, `frame(event, payload)` writer, `ping()` helper, `run_started/agent_started/llm_delta/agent_completed/self_correction/log_line/run_completed/run_error`.
- `app/agent_runtime/nodes.py` — `NODE_TO_AGENT`, `AGENT_LABELS`, async wrappers (§4.3), per-agent summary builders (§5.4).
- `app/api/routes_agent.py` — `POST /api/agent/chat` (§6), SSE `StreamingResponse`, pre-stream validation, manifest write, ping task.

Modified (additive, behavior-preserving defaults):
- `app/agents/orchestrator.py` — `build_ad_engine_graph(node_overrides: dict | None = None)`.
- `app/agents/compliance_critic.py` — D-5 log restructure; D-6 explicit top-level re-assignment; D-9 import shared `NEUTRAL_OVERRIDES`.
- `app/agents/art_director.py` — D-1 model id from `app/llm/gemini.py`; D-9 import; D-10 logging.
- `app/agents/market_intelligence.py` — same as art_director.
- `app/agents/canvas_builder.py` — D-7 iteration-scoped render paths.
- `app/main.py` — register `routes_agent` router.
- `backend/requirements.txt` — `langgraph>=0.2.0`, raised `google-generativeai` floor (§3 pins).
- `backend/tests/test_contract_conformance.py` — **only** in the same change as D9 (§6.3); documented count 6 → 7.

Tests BackNode should add (suggested, not prescriptive):
- Emitter unit test: seq strictly increasing; terminal exactly once; fallback mode emits zero `llm.delta`.
- Wrapper test: `node_overrides=None` path is indistinguishable from today's graph (golden final-state test).
- Critic fix tests: iteration-3 failure appends a log (D-5); returned state carries mutated `variant_a_spec` at the top level (D-6).
- Route test: missing `message` → 422 before stream; unknown `brand_id` → 404 before stream; happy path parses SSE frames in order and ends on `run.completed`.

---

## 9. Sequencing & dependencies
1. **Pawan:** add `GEMINI_API_KEY` (and optionally `GEMINI_MODEL`) to the environment. Without it, the feature still ships in declared fallback mode (visible, not broken).
2. **BackNode:** D-1..D-10 + runtime modules + route (spec §8). Route registration gated on D9 landing in the same PR (§6.3).
3. **Frontline:** chat column consumes §5 exactly as mirrored in chat spec §5/§7.
4. **Archimedes:** D9 drift entry + §1 row + conformance test delta, atomic with the route.
5. **Inspector:** adversarial pass on the SSE contract (order, terminality, fallback silence, base64 absence) against §5.

---

## 10. Risk list

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R-1 | Legacy `google-generativeai` SDK is in maintenance; `google-genai` is the forward path | Future model features / fixes may not land | Isolation module (§7.4); migration is one file |
| R-2 | Hardcoded model ids rot quickly (D-1 already proved this: 1.5 → shut down) | Silent degradation or hard failure | `GEMINI_MODEL` env with a pinned current default; no ids in node files; `llm_mode` always declared |
| R-3 | Event-loop regression if any sync heavy path bypasses `to_thread` (D-3) | SSE keepalive stalls; all connections on the worker freeze | Wrapper is the only execution path for nodes; code review + a slow-node test asserting ping frames continue |
| R-4 | In-place nested mutation (D-6) resurfaces under a future checkpointer | Lost actuator updates, heisenbugs in loop | Explicit top-level re-assignment now; no reliance on shared references in new code |
| R-5 | Render path change (D-7) breaks any consumer assuming `/static/renders/{run_id}/{stem}.png` | Stale thumbnails in old manifests | Only new runs use `iter{N}/`; `rendered_image_urls` shape unchanged; manifest records the paths it wrote |
| R-6 | Route registered without the D9 contract change | Conformance gate red for the wrong reason, review confusion | §6.3 is a hard gate; single PR |
| R-7 | SSE through dev proxies / buffering | Stream appears blocked | `X-Accel-Buffering: no` header; `Cache-Control: no-cache`; local uvicorn needs no proxy — note for any future deployment |
| R-8 | Long Gemini calls on a single worker | Concurrent chat turns queue behind one run | v1 is single-user local (same posture as D7/SSRF ruling); document; multi-worker is out of scope |
| R-9 | Prompt asks for raw JSON; model may wrap in prose despite fences | Parse failure → silent fallback (looks like "Gemini is down") | Keep fence-stripping; prefer `response_schema` where the pinned SDK supports it; emit `log.line` on parse failure so it is visible |

---

## 11. Sources

**Primary (code, this repo, verified 2026-10-17):**
- `backend/app/agents/orchestrator.py` (graph, router), `state.py`, `market_intelligence.py`, `art_director.py`, `canvas_builder.py`, `compliance_critic.py`
- `backend/app/api/routes.py` (`generate_ad`, `_write_run_manifest`), `backend/app/main.py`, `backend/requirements.txt`
- `backend/app/canva_engine/layout_adapter.py` (overrides applied at render — proves REQ-5.3 actuator wired)
- `docs/api-contract-v1.md` (§1 inventory, §3.2 GenerateResponse, §5 drift), `backend/tests/test_contract_conformance.py`
- `docs/spec-agent-chat-v1.md` (Idea — binding event consumer, §5/§6; A1–A8 source)
- `docs/research-ideas-v1.md`, `docs/feature-ideation-v1.md`, `docs/ARCHITECTURE-v1.md`

**External (verified 2026-10-17):**
- Gemini API deprecations — `gemini-1.5-flash` shut down 2025-09-29; `gemini-2.0-flash` shut down 2026-06-01: https://ai.google.dev/gemini-api/docs/deprecations
- Gemini models index — current stable Flash `gemini-3.8-flash`; 3.7/3.5 deprecated with auto-routing: https://ai.google.dev/gemini-api/docs/models
- What's new in Gemini 3.8 Flash (GA, pricing, limits): https://ai.google.dev/gemini-api/docs/latest-model
- Gemini 3.8 Flash model card (Google DeepMind): https://deepmind.google/models/model-cards/gemini-3-8-flash/
- LangGraph streaming (`astream`, `stream_mode`, custom events) — https://docs.langchain.langgraph.com/ (pin `>=0.2.0` at build)
- `google-generativeai` (legacy SDK) vs `google-genai` (unified SDK) — https://ai.google.dev/gemini-api/docs/ (migration note §7.4)

---

## 12. Unverified / open (honest gaps)

1. **Exact current `langgraph` / `google-generativeai` pin numbers** — direction verified (≥0.2 for LangGraph streaming; raise the SDK floor); BackNode should resolve exact stable versions at install time rather than trusting a number from this doc.
2. **`response_schema` / structured-output availability in the pinned legacy SDK version** — flagged as hardening (R-9), not required for v1; fence-stripping remains the baseline.
3. **Multi-worker SSE behavior** — only single-process uvicorn dev posture was reasoned about (same as the rest of CLEO v1); no load test was run (spec-only).
4. **Pawan's actual `GEMINI_API_KEY`** — not present in any environment checked; live-mode behavior is specified but not exercised end-to-end until the key exists. Fallback mode is the guaranteed baseline.
5. **Idea's claim of `run.completed.final` payload keys** — verified against `routes.py:240–254` (Idea cited 222–253; the response body is 240–254 — same keys, tighter line range).

---

*End of spec-agent-runtime-v1.md. Event vocabulary in §5 is the binding cross-team contract and must match `docs/spec-agent-chat-v1.md` §5. Spec-only: no `backend/` or `frontend/` code changed, nothing committed.*
