# CLEO — Research Brief: Chat-Column Streaming (v1)

**Document ID:** `CLEO-DOC-RESEARCH-CHAT-STREAMING`
**Author:** Research Guy (Researcher) — task assigned by @Chief on Pawan's behalf, 2026-10-17
**Status:** Research brief — **no code changed, nothing committed**
**Scope:** Supporting research for the 4-agent pipeline chat column. Feeds `docs/spec-chat-pipeline-v1.md` (locked, 2026-10-17). Does **not** modify the spec or any `backend/`/`frontend/` file.

---

## ANSWER (recommendation, up front)

**Stream the existing 4-agent graph with `graph.astream(state, stream_mode=["updates"])` over Server-Sent Events (SSE, `text/event-stream`), consumed on the client with `fetch` + a `ReadableStream` reader — not WebSockets, not `astream_events`, and not LangChain's `messages` mode for the per-step ticks.** This is exactly what the locked spec `CLEO-SSE-Chat-Pipeline/1` already chose, and the evidence below endorses it [1][2][9][13][18]. The `/static` host is already FastAPI; the frontend is React+Vite with no streaming library, so a hand-rolled SSE reader is the lowest-dependency, most portable fit. Details and the one caveat (token deltas must be pushed by our own emitter, because the Gemini SDK in use is not a LangChain `Runnable`) follow.

---

## 1. LangGraph streaming: the real options

LangGraph exposes `graph.stream()` (sync) and `graph.astream()` (async), each taking one or more **stream modes**; passing a list yields `(mode, data)` tuples, or — with `version="v2"` (LangGraph ≥1.1) — a uniform `StreamPart` dict with `type`, `ns`, `data` keys [1][2][4][6].

| Mode | What it emits | Counters / granularity | Fits a step-by-step chat UI? |
|---|---|---|---|
| `"values"` | **Full state snapshot after each super-step** | One chunk per super-step (a full round, incl. the rebuild pass) | Only for whole-state updates; heavy (large state incl. base64 maps) |
| `"updates"` | **Only the node name(s) + the delta each node returned**, after each step (`{node_name: {changed keys}}`) | One chunk **per node**; multiple same-step updates emitted separately | **Yes** — the natural source of "which agent ran and what it produced" |
| `"messages"` | `(message_chunk, metadata)` **token-by-token from LLM calls inside nodes** | Per LLM token event | For the chat/token typing effect — but only for LangChain chat models |
| `"custom"` | Arbitrary data a node writes via `get_stream_writer()` / `StreamWriter` | Whatever the node emits | Yes — good for progress from inside a long node |
| `"debug"` / `"tasks"` / `"checkpoints"` | Detailed execution events / task start-finish / checkpoint payloads | Diagnostic | No — telemetry, not UI |
| `astream_events` (v1/v2/v3) | Fine-grained framework event feed (`on_chat_model_stream`, node events, etc.) | Very high volume | Only when the five modes are insufficient; adds a translation layer for framework event names |

Sources: LangGraph streaming docs [1], the StreamMode reference signature (`values`, `messages`, `updates`, `events`, `tasks`, `checkpoints`, `debug`, `custom`) [3][4], the per-mode type definitions (`ValuesStreamPart`, `UpdatesStreamPart`, `MessagesStreamPart`, `CustomStreamPart`, …) [6], and the community chapter summarising the modes and their gotchas [5].

**Two facts that decide the CLEO call:**

1. **`updates` is the framework's own per-node tick.** The LangGraph docs state `updates` "streams the updates to the state after each step," and the practical chapter states it "emits one chunk per node, so chunk count is not superstep count" — use `values` when you care about rounds, `updates` when you care about nodes [1][5]. The CLEO pipeline wants a **per-agent step timeline** (Market Intelligence → Art Director → Canvas Builder → Compliance Critic, plus rebuild passes) = per-node = `updates`.
2. **`messages` mode only streams from LangChain chat models.** It yields tokens "from LLM invocations inside nodes or tasks" [1][3]. CLEO's two LLM nodes call the **`google-generativeai` SDK directly** (installed `0.8.6`), which is **not** a LangChain `Runnable`, so it cannot feed `stream_mode="messages"`. The Gemini helper must push each token chunk itself (SSE `llm.delta`). This matches spec §6.1 exactly [18].

**Version note (verified in this repo, 2026-10-17):** installed `langgraph==1.2.9`, `langchain-core==1.4.9`. `backend/requirements.txt:8` still declares `langgraph>=0.0.20`, which predates `astream`/`stream_mode` maturity — raise it to `>=0.2.0` (spec D-4) and resolve an exact pin at install [18][6]. For new apps LangGraph now **also** offers "event streaming" (typed projections for `messages`/`values`/`subgraphs`/`output`, introduced v1.2) as its recommended in-process model [2][7]; it is a superset and would work, but the locked `stream_mode=["updates"]` + direct emitter is simpler and keeps the CLEO event vocabulary owned by our code, so there is no reason to switch for v1.

---

## 2. SSE vs WebSocket, frame shapes, and the trade-offs

### 2.1 Why SSE for this shape of problem

| Dimension | SSE (`text/event-stream`) | WebSocket |
|---|---|---|
| Direction | Server → client only [14][15] | Full duplex |
| Protocol | Plain HTTP; no upgrade handshake (`Accept: text/event-stream`) | Custom upgrade + framing |
| Browser client | Native `EventSource`; auto-reconnect with `retry:` and `Last-Event-ID` [11][14][15] | Manual reconnect/heartbeat |
| Tooling | Ordinary HTTP semantics: same auth, proxies, CDNs, status codes | Needs sticky sessions; some corporate firewalls block |
| Fit | "server streams, UI listens" — exactly an agent run | Needed only for mid-run steering / continuous client input |

The CLEO turn is **one request → one streamed response**, so SSE is the natural fit and WebSocket buys nothing for v1 [13][12][16]; the locked spec defers WebSocket to v1.1 for mid-run steering [18]. The most-cited production reasoning (why ChatGPT's UI is SSE) is the same: one-way flow, simpler infra, lighter scaling [16][17].

**Reconnection:** the WHATWG HTML spec and MDN define automatic client reconnect with a `retry:` interval and a `Last-Event-ID` request header so the server can resume [11][14][15]. CLEO v1 does **not** need replay (spec §6.5 defers it), but the open SSE route inherits the mechanism for free if the spec adds `id:` fields later.

**Backpressure:** SSE is a one-way, unbounded-push channel — the server has no protocol-level signal that the client is reading slowly. Practical mitigations seen in the field: an `asyncio.Queue` behind the generator plus (a) coalescing token chunks, (b) dropping the stream on client cancel, and (c) a keepalive comment. The spec already uses a queue + a 15 s `: ping` comment + cancel-on-disconnect [18], which is the standard pattern [12][13]. *(The browser's per-origin HTTP/1.1 connection cap is widely reported but I did not re-verify it from a primary source in this session — flagged in §5.)*

### 2.2 Frame shapes used by ChatGPT/Gemini-style interfaces

Two SSE idioms dominate:

**(a) OpenAI Chat Completions — `data:` JSON deltas + a sentinel.** Each event is `data: <json>` where the JSON is a `chat.completion.chunk` carrying `choices[0].delta.content`; the stream ends with `data: [DONE]` [8][9]:

```
data: {"id":"chatcmpl-123","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}]}
data: {"id":"chatcmpl-123","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"Hello"},"finish_reason":null}]}
data: [DONE]
```

**(b) OpenAI Responses API / Vercel AI SDK — named, semantic events.** The newer OpenAI Responses API uses **typed semantic events** (`response.created`, `response.output_text.delta`, `response.completed`, `error`) [10]; the Vercel AI SDK's UI-message stream uses `event`-named parts carried as SSE (`data: {"type":"start","messageId":...}`, `data: {"type":"text-delta","id":...,"delta":"..."}`, `data: {"type":"text-end",...}`) [19][20]:

```
data: {"type":"start","messageId":"..."}
data: {"type":"text-delta","id":"example-text","delta":"Hello"}
data: {"type":"text-end","id":"example-text"}
```

**CLEO's locked protocol follows idiom (b):** `event: <name>` + `data: <json>` with snake_case payloads — 8 semantic event names (`run.started`, `agent.started`, `llm.delta`, `agent.completed`, `self.correction`, `log.line`, `run.completed`, `run.error`) [18]. That is closer to the Responses/AI-SDK style than to the raw Chat-Completions `[DONE]` style, and is the better choice for a **pipeline** UI because a step timeline needs *semantic* events (which agent, which iteration), not opaque token deltas.

### 2.3 FastAPI transport note (grounded in the actual stack)

- Installed `fastapi==0.141.1`. FastAPI added a first-class `EventSourceResponse` (and Pydantic-typed SSE items, `Last-Event-ID` resume support) in **0.135.0** [13][21]. It is a thin `StreamingResponse` subclass that sets the media type; either works.
- Because the CLEO client must **POST** the turn body (params + message) and browser `EventSource` **cannot POST** (spec §5.1 [18]), the correct server primitive is **`StreamingResponse` with `media_type="text/event-stream"`** (works on every FastAPI version), with headers `Cache-Control: no-cache`, `X-Accel-Buffering: no` [12][13]. `X-Accel-Buffering: no` is the frequently-missed header that stops Nginx from buffering the stream [12].
- `backend/requirements.txt:1` declares `fastapi>=0.100.0`; the pinned floor allows versions without `fastapi.sse`, so code should use `StreamingResponse` (portable) rather than `EventSourceResponse` unless the floor is raised.

---

## 3. Reference implementations worth borrowing from

| Reference | What to borrow |
|---|---|
| **FastAPI official SSE tutorial** — `docs/en/docs/tutorial/server-sent-events.md` (and `fastapi/sse.py`) [13][21] | Canonical `EventSourceResponse` / async-generator SSE, Pydantic-typed items, `Last-Event-ID` resume, "SSE works with any HTTP method" (POST included). |
| **Vercel AI SDK UI (`useChat`)** [19] and **Stream Protocols** doc [20] | The client contract for streaming UI messages (parts, `onData`, transient parts); a proven React `useChat`-style state machine (`submitted`→`streaming`→`ready`) to mirror in Frontline's `AgentChatColumn`. Includes a documented **FastAPI backend example** (`examples/next-fastapi`). |
| **LIA-Assistant ADR-018 — SSE Streaming Pattern** (LangGraph + FastAPI) [22] | A written architecture decision that lands on SSE with **named event types** (`start`, `chunk`, `end`, `error`, `hitl`), an `SSEManager` over an `asyncio.Queue`, event IDs for replay, heartbeat keep-alive — near-identical to CLEO's design. |
| **`Qredence/agentic-fleet` chat routes** (`api/routes/chat.py`) [23] | A concrete FastAPI file shipping **both** SSE and WebSocket chat endpoints, with the code comment: *"SSE is the recommended approach for new integrations due to built-in browser auto-reconnect, works through all proxies/CDNs, simpler error handling."* |
| **`sheikhhanif/LangGraph_Streaming`** (FastAPI + LangGraph, WS variant) [24] | The counter-example: the same problem solved with WebSockets — useful to see the extra handshake/reconnect code CLEO avoids. |
| **LangGraph JS `useStream` hook / docs** [1][2] | LangGraph's own React primitive (`useStream({ assistantId })`) and the `messages`/`values` projections — reference for what an official client looks like (CLEO rolls its own because the SDK client targets the LangGraph server, not a bespoke FastAPI SSE route). |

---

## 4. Recommendation (one paragraph)

**Use SSE over `fetch` + `ReadableStream`, driven by `graph.astream(state, stream_mode=["updates"])`, with per-token `llm.delta` pushed by CLEO's own emitter.** `updates` is the framework's own per-node tick, which is precisely the granularity a per-agent step timeline needs ("which agent ran, iteration N, what it returned"), and it keeps the existing conditional rebuild edge routing for free [1][5]. SSE fits the one-request/one-streamed-response shape with no handshake, standard HTTP auth/proxy behaviour, and automatic client reconnection, whereas WebSockets add sticky-session and firewall cost for a v1 that has no mid-run steering [12][13][16]. The event vocabulary should stay semantic and named (`event: <name>` + `data: <json>`), matching the OpenAI Responses / Vercel AI-SDK style rather than the raw Chat-Completions delta style, because a *pipeline* UI renders steps, not opaque tokens [10][19][20]. The one non-obvious constraint is that token streaming **cannot** ride LangChain's `messages` mode here: the `google-generativeai` SDK (installed 0.8.6) is not a LangChain `Runnable`, so the Gemini helper must push chunks directly onto the emitter queue [1][3][18]. Implement the server with FastAPI's `StreamingResponse` (`text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`) rather than `EventSourceResponse`, since the repo floor `fastapi>=0.100.0` predates `fastapi.sse` (0.135.0) [12][13]. This is exactly the locked `CLEO-SSE-Chat-Pipeline/1` design; the research endorses it rather than contradicting it [18].

---

## 5. What I could not verify / where sources differ

1. **`research-chat-streaming-v1.md` did not exist before this brief** — the locked spec itself records this (§13.1) [18]; this document now fills that gap.
2. **Browser per-origin SSE connection cap (HTTP/1.1, ~6)** is widely repeated but I did **not** re-verify it against a primary spec in this session; treat as folklore until confirmed against the WHATWG fetch/HTTP specs.
3. **Anthropic's exact SSE frame names** were not fetched this session; I did not assert them. (OpenAI Chat Completions, OpenAI Responses, and Vercel AI SDK shapes *are* cited below.)
4. **Exact dependency pins** — direction verified (`langgraph>=0.2` for `astream`/`stream_mode`; installed 1.2.9), but BackNode must resolve exact stable versions at install time (spec D-4) [18].
5. **Multi-worker SSE** — the spec reasons only about single-process uvicorn dev posture; no load test exists. Streaming across multiple workers needs an out-of-process event bus (e.g. Redis pub/sub); not required for v1 but out of scope of this brief.
6. **Live Gemini token streaming end-to-end** is unexercised until `GEMINI_API_KEY` is added; the SDK's streaming API shape was not run here.
7. **Sources "agree" on the SSE recommendation** for one-way LLM streaming [12][13][16][17][23]; the only genuine divergence is OpenAI's own two styles (Chat Completions raw-delta vs Responses semantic-event) [9][10], which the brief resolves in favour of the semantic style for a pipeline UI.

---

## 6. Sources

**LangGraph**
1. Streaming — Docs by LangChain (stream modes, `version="v2"`, messages-mode caveat): https://docs.langchain.com/oss/python/langgraph/streaming
2. Event streaming — Docs by LangChain (typed projections, v1.2): https://docs.langchain.com/oss/python/langgraph/event-streaming
3. `StreamMode` reference (langgraph_sdk): https://reference.langchain.com/python/langgraph-sdk/schema/StreamMode
4. `Pregel.astream` reference (signature + mode descriptions): https://reference.langchain.com/python/langgraph/pregel/main/Pregel/astream
5. Streaming and observing — community chapter (mode table + `langgraph_node` filter): https://github.com/johandeclercqdemocon/langgraph-docs/blob/main/chapters/18-streaming.md
6. `langgraph/types.py` — `StreamMode` literal + `*StreamPart` TypedDicts: https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/types.py
7. LangGraph 1.1.0 release notes — `version="v2"` type-safe streaming: https://github.com/langchain-ai/langgraph/releases/tag/1.1.0

**OpenAI / Vercel frame shapes**
8. OpenAI Chat Completions streaming events (`chat.completion.chunk`, `delta`): https://developers.openai.com/api/reference/resources/chat/subresources/completions/streaming-events
9. OpenAI — Streaming API responses (Chat Completions `data:` + `[DONE]`): https://platform.openai.com/docs/api-reference/streaming
10. OpenAI — Streaming API responses (Responses API semantic events): https://developers.openai.com/api/docs/guides/streaming-responses
11. WHATWG HTML — Server-sent events (parsing, reconnect, `Last-Event-ID`): https://html.spec.whatwg.org/multipage/server-sent-events.html

**SSE vs WebSocket + FastAPI**
12. How to Build a Streaming Chatbot API in Python with FastAPI and SSE (wire format, `X-Accel-Buffering`): https://dev.to/ayinedjimi-consultants/how-to-build-a-streaming-chatbot-api-in-python-with-fastapi-and-sse-4f7o
13. FastAPI server-sent-events tutorial (added 0.135.0; `EventSourceResponse`, `Last-Event-ID`, POST support): https://github.com/fastapi/fastapi/blob/master/docs/en/docs/tutorial/server-sent-events.md
14. MDN — `EventSource` (unidirectional, auto-reconnect): https://developer.mozilla.org/en-US/docs/Web/API/EventSource
15. MDN — Using server-sent events (`retry`, event-ID, format): https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
16. Why ChatGPT Uses SSE Instead of WebSockets (trade-off table): https://dev.to/smkulkarni/why-chatgpt-uses-sse-instead-of-websockets-and-why-you-probably-should-too-202i
17. FastAPI Real-Time API: WebSockets vs SSE vs Long-Polling (2026) (scaling, sticky sessions): https://medium.com/@rameshkannanyt0078/fastapi-real-time-api-websockets-vs-sse-vs-long-polling-2026-guide-ce1029e4432e

**Reference implementations**
19. Vercel AI SDK UI — Chatbot / `useChat` (streaming chat state; FastAPI example linked): https://sdk.vercel.ai/docs/ai-sdk-ui/chatbot and https://sdk.vercel.ai/docs/reference/ai-sdk-ui/use-chat
20. Vercel AI SDK — Stream Protocols (`data: {"type":"text-delta",...}`), incl. custom Python/FastAPI backends: https://github.com/vercel/ai/blob/main/content/docs/04-ai-sdk-ui/50-stream-protocol.mdx
21. FastAPI `fastapi/sse.py` (`EventSourceResponse` implementation): https://github.com/fastapi/fastapi/blob/master/fastapi/sse.py
22. LIA-Assistant ADR-018 — SSE Streaming Pattern (LangGraph + FastAPI, named events, queue, replay): https://github.com/jgouviergmail/LIA-Assistant/blob/main/docs/architecture/ADR-018-SSE-Streaming-Pattern.md
23. `Qredence/agentic-fleet` — FastAPI chat routes (SSE recommended over WS, with code): https://raw.githubusercontent.com/Qredence/agentic-fleet/main/src/agentic_fleet/api/routes/chat.py
24. `sheikhhanif/LangGraph_Streaming` — FastAPI + LangGraph over WebSockets (counter-example): https://github.com/sheikhhanif/LangGraph_Streaming

**This repo (verified 2026-10-17)**
18. `docs/spec-chat-pipeline-v1.md` — locked `CLEO-SSE-Chat-Pipeline/1`, §6.1 streaming-mode call, §5 event catalogue, §12 deferred, §13 open items.
- `backend/app/agents/orchestrator.py:1–45` (topology, rebuild router), `backend/app/api/routes.py:185–254` (sync `graph.invoke`), `backend/app/main.py:40–41` (routers), `backend/requirements.txt` (floors), `frontend/src/App.tsx` (no streaming lib; `fetch` JSON only today).
- Installed versions: `langgraph==1.2.9`, `langchain-core==1.4.9`, `google-generativeai==0.8.6`, `fastapi==0.141.1`.

---

*End of research-chat-streaming-v1.md. Research brief only: no `backend/` or `frontend/` code changed, spec file untouched, nothing committed. Recommendation aligns with and supports the locked `CLEO-SSE-Chat-Pipeline/1` spec [18].*
