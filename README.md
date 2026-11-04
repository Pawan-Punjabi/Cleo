# CLEO — Adaptive Multi-Modal Autonomous Advertisement Poster Studio 🚀

> **A prompt-based multi-agent AI system that turns a raw product photo + a creative brief into compliant, high-converting ad posters through an automated Google Flow local pipeline — no manual design tools, no fragile CV cropping.**

![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph_cyclic--pipeline-cyan?style=for-the-badge)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI_Python_3.11-emerald?style=for-the-badge)
![Google Flow](https://img.shields.io/badge/Poster_Engine-Google_Flow_Local_Pipeline-blue?style=for-the-badge)
![Gemini](https://img.shields.io/badge/LLM-Gemini__flash--lite__with__deterministic__fallback-purple?style=for-the-badge)
![React + Vite](https://img.shields.io/badge/Frontend-React_19_--_Vite_--_Tailwind-indigo?style=for-the-badge)

---

## 🌟 What CLEO Actually Is (as-built, October 2026)

CLEO is **prompt-driven and multi-modal**: the user provides inputs (a raw product photo and a creative brief), the system **builds an expressive working prompt** from those inputs, and then **four specialist agents each refine the portion of the prompt that belongs to their role**. 

Rather than relying on fragile local computer vision (CV) segmentation, bounding-box midpoints, or pasting cutouts over flat gradients, CLEO drives **whole poster generation through an automated Google Flow local pipeline**. The raw product photo serves as an authentic visual reference ingredient, and the AI model synthesizes complete commercial ad posters with scene staging, typography, and badges across all target aspect ratios.

### The flow in one pass

```
[ User inputs: raw product photo + creative brief ]
        │  (name, offer, audience, tone, campaign goal, ratios,
        │   variant, staging archetype, design style, color theme,
        │   copy layout, mood tags, brand kit…)
        ▼
[ Direct Multi-Modal Reference Ingestion ]
        - Uploaded product photo preserved as visual reference ingredient
        - Zero fragile background removal, no local CV cropping
        ▼
[ 4 specialist agents refine their slice of the prompt ]
   1. Market Intelligence  → refines audience, USP, value props, tone
   2. Visual Art Director  → refines copy & design (6 psychology angles,
                             A/B variants, hero words, badges, staging archetype)
   3. Canvas Builder       → synthesizes master prompt & orchestrates generation
                             via Google Flow local pipeline across all ratios
   4. Compliance Critic    → validates ad creative quality, aesthetics, and approvals
        ▼
[ Automated Google Flow Local Pipeline ]
        - Automates Google Flow (ImageFX) with persistent Chromium profile
        - Generates complete, photorealistic commercial ad posters
          (scene backdrop, product integration, typography, badges, and layout)
        - Sole typography author: Flow bakes ALL text (amendment v1.1)
        ▼
[ Multi-format publish: 1:1, 9:16, 16:9, A4 (+ 4:3, 3:4, 4:5, 2:3, 11:17) ]
        PNGs land in backend/static/renders/{run_id}/iter{N}/ and are
        served as URLs by FastAPI.
```

**Key design rule (D-10):** an LLM failure (quota, outage, bad key) **never fails a run** — every agent falls back to a deterministic baseline (rule-based personas, the six-angle copy matrix, seeded concept decks, CV-only vision facts). One hard boundary, per **spec amendment v1.1**: **Google Flow is the sole typography author** — the code-drawn text layer is deleted, so poster *pixels* require Flow. Offline/unauthenticated runs still plan, write copy, generate concepts and critique (CV facts), and render scene-only compositions with **no typography** instead of drawing code-generated text.

---

## 🏗️ The 4-Agent Refinement Pipeline (LangGraph)

Implemented as a cyclic `StateGraph` in `backend/app/agents/orchestrator.py` sharing one `AdEngineState` dict. The sync run (`POST /api/generate-ad`) executes all four agents unconditionally; the streaming chat pipeline (`POST /api/agent/chat`) is **plan-first** (see below) and emits `CLEO-SSE-Chat-Pipeline/1` events per step.

### 💬 Plan-first chat (Planning Router v1)

Chat is a co-planning studio, not a fire-and-forget pipeline. A **Planner** agent (graph node #0, `agents/planner.py`) classifies every turn into `plan_propose | amend | execute | chit`:

- **plan_propose / amend** — drafts (or edits) a versioned campaign **plan JSON** (goal, audience, ratios, four steps `market_intel → art_director → canvas_builder → compliance_critic`) and posts it as a plan card. No agents run.
- **execute** — approves named or all pending steps and routes **only those agents** through a skip-router over the canonical order (assignment ships in state — never a per-turn recompile). `canvas_builder` always pulls the compliance audit; the rebuild loop runs only on render turns.
- **chit** — status answers in the Planner's voice; with nothing pending, an execute turn degrades to a planner chit too.

Sessions persist in SQLite (`chat_sessions` / `chat_messages` in `backend/data/cleo.db` — auto-created on first message). **Prompts are per-turn**: every chat turn synthesizes a brand-new poster prompt from the product brief + that turn's chat message — a previous iteration's prompt is never reused as input (a reference-poster selection only scopes the render ratio, and its `[Reference: ...]` note is planner metadata, stripped from the brief). Specialist bots reply **in-character** (`planner.py` voices + `agent_runtime/replies.py`), live-mode replies stream `llm.delta`, and every turn closes with a two-option next move (clarify-before-fabricating when the brief is empty). New SSE events are **additive**: `plan.updated`, `step.updated`, `agent.message`; `run.completed.final` gains a top-level `plan` key. D-10 holds for the router too: a missing/failed LLM degrades to the deterministic keyword router — a turn never hard-fails.

Design: `docs/superpowers/specs/2026-10-26-plan-first-chat-router-design.md` · Plan: `docs/superpowers/plans/2026-10-26-plan-first-chat-router-plan.md`

| # | Agent (file) | Refines | LLM | Deterministic fallback |
|---|---|---|---|---|
| 1 | Market Intelligence — `market_intelligence.py` | Audience persona, core USP, moodboard keywords, tone, 3 value props | Gemini (optional) | Rule-based persona/USP templates |
| 2 | Visual Art Director — `art_director.py` | 6-angle psychology matrix (social proof → value comparison), A/B variants, design-reasoning loop steps 1-4 (vision facts → concepts → filter → scene compose), badge/tag | Gemini (optional) | Six-angle templates + seeded concept deck (no LLM) |
| 3 | Canvas Builder — `canvas_builder.py` | Master prompt synthesis, ratio re-layout, and Google Flow engine orchestration | Google Flow / Image Gen | Scene-only gradient render (no typography) when Flow is unauthenticated |
| 4 | Compliance Critic — `compliance_critic.py` | Creative quality validation, contrast review, safe zones, and direct approval for Flow posters | **Self-contained** | Rule-based audit & automatic sign-off |

```
market_intel → art_director → canvas_builder → compliance_critic
                                    ↑____(rebuild loop if needed)____↑
```

### 🧠 Design-reasoning prompt loop (steps 1-8)

Poster prompts are *reasoned*, not fill-in-the-blank: the Art Director runs an 8-component loop (`backend/app/agents/design_loop/`) that studies the actual product photo, generates divergent scene concepts, composes a natural-language scene paragraph, lints it, and learns from how renders score:

1. **Product Vision Analyzer** (`cv_tools/vision_facts.py`) — deterministic CV facts from the real photo (shape, dominant colors, brightness, contrast, edge density, material guess); Gemini adds semantic judgment when a key is present (judgment fields stay empty offline).
2. **Concept Generator** (`design_loop/concepts.py`) — 3 divergent concepts (scene / camera / lighting / mood / color grade / named text-safe zone), one-shot Gemini when live, deterministic seeded slot engine offline.
3. **Diversity & Fit Filter** — rejects near-duplicates, color-clashing grades (ΔE 2000 vs the product's dominant tone) and category-norm violations; maps **A = best-fitting, B = most divergent** (never a reskin). Rejected concepts surface in chat as "considered" notes.
4. **Prompt Composer** (`design_loop/compose.py`) — one natural-language scene paragraph + the single-author typography block; replaces the structured template on the Flow full-poster path only.
5. **Prompt Linter** (`design_loop/lint.py`) — pure rules: banned filler ("8K", "ultra HD", "masterpiece"), contradiction pairs, duplicated clauses, length cap; **validates** the copy words survive into the prompt (Flow bakes the typography). Output is the only prompt Flow sees.
6. **Vision Critic** (`cv_tools/render_critique.py`) — CV critique of the active aspect's render: product prominence, reserved-zone negative space, tonal balance → score + flags; Gemini vibe/realism judgment when live.
7. **Prompt Reviser** (`design_loop/revise.py`) — flag-driven rewrite → one re-render of the active aspect, **≤2 rounds**, improvement-gated (latest good render ships, D-10); offline it is a strict no-op. Other ratios re-derive from the final prompt — no extra Flow calls.
8. **Learning Store** (`db/learning_store.py`, table `prompt_learnings`) — append-only outcomes; top-scoring attribute combos advisory-bias later concept decks for the same category. Best-effort like the manifest: a missing table never fails a run.

Design + phase plan: `docs/superpowers/specs/2026-11-04-design-reasoning-prompt-loop-design.md` (amendment v1.1: **Google Flow bakes ALL typography** — the PIL/HTML text-drawing layer is deleted; offline runs render scene-only compositions with no text).

---

## 🖼️ Rendering Engines & Image Generation

* **Google Flow local pipeline (primary poster generator):** Browser-automation engine (`backend/app/llm/google_flow.py`) that drives **Google Flow** (`https://flow.google.com/` / ImageFX) via Playwright with a persistent Chromium profile (`backend/data/google_flow_profile/`). It generates the **entire commercial ad poster** in one cohesive pass — synthesizing the scene backdrop, authentic product integration, typography, and badges across all target ratios.
  * **One-Time Authentication (CLI):**
    ```bash
    python backend/scripts/setup_google_flow.py
    ```
    *Launches a visible Chromium window. Sign into your Google account, verify that Google Flow loads, and press Enter in the terminal to save the session.*
  * **Direct CLI Verification:**
    ```bash
    python backend/scripts/test_generate_flow.py
    ```
  * **Studio UI Integration:** Studio Header displays a live Google Flow status indicator and provides one-click connect/disconnect modals (`/api/google-flow/*`).

* **Curated Photographic Scene Plates & Staging Archetypes:** `templates/_scene-plates/` (desk / festive / kitchen / nature / studio × flat-lay / straight-on) are design-reference assets for the standalone agents and demos; the active canvas pipeline no longer composites plates.

* **Parked HTML template engine:** the headless-Chromium template renderer (`app/render`, 6 poster templates) is retired from the pipeline — it was a code-drawn *text author*, which amendment v1.1 forbids. Its modules and standalone tests remain parked under `backend/app/render/`.

* **Deterministic Badge Engine (`app/agents/badge_engine.py`):** resolves exactly one urgency/trust/discount claim per variant (`badge_kind` + `discount_tag`, clamped ≤25 chars) — the claim *words* are handed to Flow's typography block; nothing is drawn as a pill anymore.

* **Default PIL engine (`pil`):** Pillow-based **scene-only** compositor (gradient/backdrop, spotlight, podium, product, logo — never text); it renders the offline fallback when Flow is unauthenticated.

---

## 🧩 Standalone Agents (no LangSmith, decoupled from the graph)

`backend/app/agents/standalone/` contains the four agents as **self-contained, individually runnable modules** — each with its own agent card (name / description / tools), prompt, LLM access, and deterministic fallback:

```powershell
python -m app.agents.standalone.market_intelligence_agent --demo
python -m app.agents.standalone.art_director_agent --demo
python -m app.agents.standalone.canvas_builder_agent --demo      # deterministic, 0 quota
python -m app.agents.standalone.compliance_critic_agent --demo   # deterministic, 0 quota
```

Model strategy: `gemini-3.5-flash-lite` by default — the highest free-tier allocation (~500 requests/day vs ~20 for the 3.5+ Flash tiers, limits are per project *and* per model). Per-agent override: `CLEO_AGENT_<KEY>_MODEL=...` in `backend/.env`. Agents 3 and 4 operate deterministically without consuming quota.

---

## ⚡ Technical Stack (as-built)

| Layer | Component | Notes |
| :--- | :--- | :--- |
| Backend API | FastAPI (Python 3.11) | `/api/generate-ad` (sync), `POST /api/agent/chat` (SSE streaming), `/api/google-flow/*` |
| Orchestration | LangGraph cyclic StateGraph | 4 nodes + conditional self-correction loop |
| Primary Poster Engine | Google Flow Local Pipeline | Full commercial ad poster generation via Playwright browser automation |
| LLM | `google-generativeai` via `app/llm/gemini.py` | Isolated module, streaming, model fallback chain, quota-safe |
| Reference Ingestion | Direct Multi-Modal Ingest | Raw product photo preserved as visual reference ingredient (zero CV cropping) |
| Offline Fallback | Deterministic Copy + Scene-Only Renders | Rule-based personas / 6-angle matrix / seeded concepts / CV-only critique; renders without typography when Flow is unauthenticated |
| Frontend | React 19 + Vite + Tailwind | Glassmorphic studio: chat column, interactive canvas, mixboard sidebar, brief panel, brand kit vault |
| Persistence | SQLite (`backend/data/cleo.db`) | Brand kits, session tokens |

---

## 🚀 Quick Start

### 1. FastAPI backend

```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

*Runs on `http://localhost:8000`; OpenAPI docs at `/docs`. `GEMINI_API_KEY` in `backend/.env` is optional — without it planning, copy and critique run on deterministic fallbacks. Poster *pixels* additionally require the one-time Google Flow authentication (below); unauthenticated renders are scene-only compositions without typography.*

### 2. React dashboard

```bash
cd frontend
npm install       # first time / after cleaning node_modules
npm run dev
```

*Runs on `http://localhost:3000` with API proxying configured in `vite.config.ts`.*

### 3. Google Flow setup (optional)

```bash
python backend/scripts/setup_google_flow.py
```

### 4. Run the test suite

```bash
cd backend
# Run all tests
python -m pytest tests/ -q

# Or run specific feature suites
python -m pytest tests/test_agent_chat.py -v       # Agent chat streaming
python -m pytest tests/test_master_prompt.py -v     # Master prompt assembly
python -m pytest tests/test_ep15_inputs.py -v       # Multi-ratio & design parameters
python -m pytest tests/test_ep16_badge_engine.py -v # Deterministic badge engine
python -m pytest tests/test_standalone_agents.py -v # Standalone 4-agent suite
```

---

## 🛠️ Key Project Directories

```
Cleo/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint (.env loader, CORS, static mount)
│   │   ├── api/                     # routes.py, routes_agent.py (SSE chat), routes_brand.py
│   │   ├── agents/                  # 4 LangGraph agent nodes (intel, director, canvas, critic)
│   │   │   └── standalone/          # 4 self-contained agents (own cards, prompts, CLIs)
│   │   ├── agent_runtime/           # per-node instrumented wrappers + run emitter (SSE)
│   │   ├── canva_engine/            # layout adapter + renderer (rendering kept)
│   │   ├── llm/                     # gemini.py (isolated SDK), image_gen.py, google_flow.py
│   │   └── render/                  # templates.py, template_binder.py, decision.py, engine.py
│   ├── data/                        # cleo.db + google_flow_profile (gitignored, local-only)
│   ├── scripts/                     # setup_google_flow.py, test_generate_flow.py
│   ├── static/                      # fonts/ (OFL) + renders/uploads/
│   └── tests/                       # offline-first pytest suite (contracts, prompts, agents)
├── frontend/                        # React 19 + Vite studio (chat, canvas, mixboard, brief panel)
├── templates/                       # 6 poster templates + _scene-plates backgrounds
├── docs/                            # PRD, architecture, specs, QA reports + evidence
├── _parked/canva/                   # v1 Canva Connect integration (parked, contract kept)
├── compose.yaml · Dockerfile        # containerized backend
└── README.md · DESC.md · DESIGN.md  # this file, project description, frontend design ref
```

---

## 🎓 Demo Highlights (updated for the current build)

- [x] **Direct Product Reference Ingest:** Upload raw product photos; the system ingests them directly as authentic visual reference ingredients without requiring local CV processing or fragile background removal.
- [x] **Whole Poster Generation via Google Flow:** Watch the local Google Flow pipeline generate complete, photorealistic commercial ad posters with integrated typography, product staging, and badges.
- [x] **Prompt Refinement, Live:** The chat column streams each agent's refinement (`run.started` → per-step events → `run.completed`) — watch the brief sharpen into audience + copy + layout in real-time.
- [x] **Plan-First Studio Chat:** The Planner proposes a campaign plan card; approve all steps or name specific ones ("do step 3") and only the assigned bots run, each replying in-character with "worked for" badges. Approve-all is one button; "Request changes" refocuses the composer.
- [x] **A/B Variant Toggle:** Variant A (minimal feature spec) vs B (urgency offer) with distinct psychology angles.
- [x] **Multi-Ratio Support:** Generate creatives across 1:1, 9:16, 16:9, A4, 4:3, 3:4, 4:5, 2:3, and 11:17.
- [x] **Design-Reasoning Prompt Loop:** Watch the studio study the actual product photo (vision facts), weigh three divergent scene concepts ("considered" notes show what got filtered out), compose + lint the prompt, then critique the render and revise it (≤2 rounds) — all visible in the chat stream.
- [x] **Offline Deterministic Mode:** Unset the Gemini key and the studio still plans, writes copy, generates concepts and critiques via CV — renders degrade to scene-only compositions (posters require Google Flow; amendment v1.1).
