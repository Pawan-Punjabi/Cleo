# CLEO — Adaptive Multi-Modal Autonomous Advertisement Poster Studio 🚀

> **A prompt-based multi-agent AI system that turns a raw product photo + a short brief into compliant, high-converting ad posters — no design tools, no manual resizing.**

![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph_cyclic--pipeline-cyan?style=for-the-badge)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI_Python_3.11-emerald?style=for-the-badge)
![Gemini](https://img.shields.io/badge/LLM-Gemini__flash--lite__with__deterministic__fallback-purple?style=for-the-badge)
![React + Vite](https://img.shields.io/badge/Frontend-React_19_--_Vite_--_Tailwind-blue?style=for-the-badge)

---

## 🌟 What CLEO Actually Is (as-built, October 2026)

CLEO is **prompt-driven**: the user provides inputs (a product photo and a short brief), the system
**builds a working prompt** from those inputs plus deterministic computer-vision outputs, and then
**four specialist agents each refine the portion of the prompt that belongs to their role**. Nothing
renders until the refined spec is complete — and every agent degrades to a deterministic fallback so
the studio works even with **zero LLM quota**.

### The flow in one pass

```
[ User inputs: product photo + brief ]
        │  (name, offer, audience, tone, campaign goal, ratios,
        │   variant, staging archetype, design style, color theme,
        │   mood tags, brand kit…)
        ▼
[ Algorithmic CV layer — deterministic, no LLM ]
        - rembg (U2-Net) background removal
        - K-Means dominant color palette (+ OKLab harmony notes)
        - bounding box + gaze-direction estimation
        ▼
[ Base prompt assembled from user inputs + CV outputs ]
        ▼
[ 4 specialist agents refine their slice of the prompt ]
   1. Market Intelligence  → refines audience, USP, value props, tone
   2. Visual Art Director  → refines copy & design (6 psychology angles,
                             A/B variants, hero words, badges, archetype)
   3. Canvas Builder       → executes the refined spec: binds 6 poster
                             templates, re-lays elements per ratio, renders
   4. Compliance Critic    → audits the result, mutates layout overrides,
                             sends it back for a smarter re-render
        ▼
[ Draft → audit → fix loop (max 3 iterations) ]
        ▼
[ Multi-format publish: 1:1, 9:16, 16:9, A4 (+ 4:3, 3:4, 4:5, 2:3, 11:17) ]
        PNGs land in backend/static/renders/{run_id}/iter{N}/ and are
        served as URLs by FastAPI.
```

**Key design rule (D-10):** an LLM failure (quota, outage, bad key) **never fails a run** — every
agent falls back to a deterministic baseline (rule-based templates + CV math), so CLEO works fully
offline with zero Gemini usage.

---

## 🏗️ The 4-Agent Refinement Pipeline (LangGraph)

Implemented as a cyclic `StateGraph` in `backend/app/agents/orchestrator.py` sharing one
`AdEngineState` dict; the streaming chat pipeline (`POST /api/agent/chat`) runs the same graph and
emits `CLEO-SSE-Chat-Pipeline/1` events per step.

| # | Agent (file) | Refines | LLM | Deterministic fallback |
|---|---|---|---|---|
| 1 | Market Intelligence — `market_intelligence.py` | Audience persona, core USP, moodboard keywords, tone, 3 value props | Gemini (optional) | Rule-based persona/USP templates |
| 2 | Visual Art Director — `art_director.py` | 6-angle psychology matrix (social proof → value comparison), A/B variants, hero words, badge/tag, staging archetype | Gemini (optional) | Category → archetype map + curated hero words |
| 3 | Canvas Builder — `canvas_builder.py` | Executes: template binding, ratio re-layout (no stretching), design-plan knobs | Only for AI backdrop generation | Full template templates + layout math |
| 4 | Compliance Critic — `compliance_critic.py` | Accepts or fixes: multi-point WCAG 2.1 AA contrast, 20% text-density rule, platform safe zones, saliency eye-flow, squint gate | **Never needs LLM** | Pure CV math + actuator deltas |

```
market_intel → art_director → canvas_builder → compliance_critic
                                    ↑____(rebuild: critic applied overrides)____↑
```

The critic's **actuator** writes concrete fixes (`enforce_text_color_hex`,
`headline_font_scale`, `headline_y_offset_px`, `clamp_right_rail`) into
`variant_spec.layout_overrides`, which the Canvas Builder applies on iterations 2–3. Approval
requires an overall score ≥ 0.85.

---

## 🖼️ Rendering Engines & Image Generation

* **Default engine (`pil`):** Pillow-based compositor using the shipped fonts
  (Playfair Display, Outfit, Plus Jakarta Sans, JetBrains Mono — OFL fonts in
  `backend/static/fonts/`). Byte-identical behavior to the original renderer.
* **HTML engine (`html`, opt-in via `CLEO_RENDER_ENGINE=html`):** Headless-Chromium rendering
  (Playwright, pinned Chromium 156) of the **6 poster templates** in `templates/`
  (bold-editorial, minimal-premium, neo-brutalist, product-hero, sale-urgency, split-diagonal),
  each a frozen `template.html + style.css + manifest.json` triple bound through
  `app.render.template_binder` / `app.render.templates.TemplateResolver`. A decision layer
  (`app/render/decision.py`) derives per-ratio knobs from a six-factor design plan.
* **Photographic Scene Plates & Staging Archetypes:** `templates/_scene-plates/`
  (desk / festive / kitchen / nature / studio × flat-lay / straight-on) provide rich SVG + PNG
  compositions for staged commercial backdrops and zero-cost offline fallbacks.
* **Deterministic Badge Engine (`app/agents/badge_engine.py`):** Dynamically injects
  urgency, trust, guarantee, and discount badges (pills, bursts, ribbons) with strict WCAG
  contrast enforcement and multi-ratio coordinate scaling.
* **Squint Gate Auditing (`app/cv_tools/squint_gate.py`):** Evaluates visual hierarchy through
  perceptual Gaussian blur and saliency math, validating that the hero product immediately
  draws the eye before final render sign-off.

---

## 🌐 Google Flow Automation Engine (Browser-Driven Image Gen)

CLEO includes an automation engine (`backend/app/llm/google_flow.py`) that drives **Google Flow**
(`https://flow.google.com/` / ImageFX) via Playwright with a persistent Chromium profile.

* **Profile Directory:** `backend/data/google_flow_profile/` (stores your authenticated Google session).
* **Zero-Quota Safe:** If unauthenticated or offline, CLEO automatically falls back to photographic
  scene plates with zero pipeline errors.
* **One-Time Authentication (CLI):**
  ```bash
  python backend/scripts/setup_google_flow.py
  ```
  *Launches a visible Chromium window. Sign into your Google account, verify that Google Flow loads,
  and press Enter in the terminal to save the session.*
* **Standalone Prompt Generation Test:**
  ```bash
  python backend/scripts/test_generate_flow.py
  ```
* **FastAPI Endpoints & Studio UI:**
  - `GET /api/google-flow/status` — Live session status (authenticated vs needs login).
  - `POST /api/google-flow/connect` — Triggers interactive login browser from the Studio UI.
  - `POST /api/google-flow/cancel` — Cancels an in-progress login attempt.
  - Accessible directly via the **Google Flow status button** in the top navigation header of the Studio.

---

## 🧩 Standalone Agents (no LangSmith, decoupled from the graph)

`backend/app/agents/standalone/` contains the four agents as **self-contained, individually
runnable modules** — each with its own agent card (name / description / tools), prompt, LLM access,
and deterministic fallback:

```powershell
python -m app.agents.standalone.market_intelligence_agent --demo
python -m app.agents.standalone.art_director_agent --demo
python -m app.agents.standalone.canvas_builder_agent --demo      # deterministic, 0 quota
python -m app.agents.standalone.compliance_critic_agent --demo   # deterministic, 0 quota
```

Model strategy: `gemini-3.5-flash-lite` by default — the highest free-tier allocation
(~500 requests/day vs ~20 for the 3.5+ Flash tiers, limits are per project *and* per model).
Per-agent override: `CLEO_AGENT_<KEY>_MODEL=...` in `backend/.env`. Agents 3 and 4 are pure
deterministic math and never consume quota.

---

## ⚡ Technical Stack (as-built)

| Layer | Component | Notes |
| :--- | :--- | :--- |
| Backend API | FastAPI (Python 3.11) | `/api/generate-ad` (sync), `POST /api/agent/chat` (SSE streaming), `/api/google-flow/*` |
| Orchestration | LangGraph cyclic StateGraph | 4 nodes + conditional self-correction loop |
| LLM | `google-generativeai` via `app/llm/gemini.py` | Isolated module, streaming, model fallback chain, quota-safe |
| Segmentation | `rembg` (U2-Net ONNX) | Local, zero API cost |
| Color math | K-Means (`scikit-learn`) + OKLab notes | Dominant hex palette, perceptual harmonies |
| Compliance | WCAG 2.1 luminance, 2D AABB, saliency, squint gate | `app/cv_tools/*` — all deterministic |
| Rendering | Pillow (default) / Chromium HTML (opt-in) | 6 frozen templates + decision layer + badge engine |
| Image gen | Google Flow (browser automation) | Optional, fallback to scene plates |
| Frontend | React 19 + Vite + Tailwind | Glassmorphic studio: chat column, canvas, mixboard sidebar, brief panel, brand kit vault |
| Persistence | SQLite (`backend/data/cleo.db`) | Brand kits, tokens (Canva parked) |

---

## 🚀 Quick Start

### 1. FastAPI backend

```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

*Runs on `http://localhost:8000`; OpenAPI docs at `/docs`. `GEMINI_API_KEY` in `backend/.env` is
optional — without it CLEO runs entirely on its deterministic fallbacks.*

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
python -m pytest tests/test_ep15_inputs.py -v       # Multi-ratio & design parameters
python -m pytest tests/test_ep16_badge_engine.py -v # Deterministic badge engine
python -m pytest tests/test_ep18_squint_gate.py -v  # Squint test visual hierarchy
python -m pytest tests/test_standalone_agents.py -v # Standalone 4-agent suite
python -m pytest tests/test_master_prompt.py -v     # Master prompt assembly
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
│   │   ├── cv_tools/                # deterministic CV math (WCAG, K-Means, gaze, saliency…)
│   │   ├── canva_engine/            # layout adapter + renderer (Canva parked; rendering kept)
│   │   ├── llm/                     # gemini.py (isolated SDK), image_gen.py, google_flow.py
│   │   └── render/                  # templates.py, template_binder.py, decision.py, engine.py
│   ├── data/                        # cleo.db + google_flow_profile (gitignored, local-only)
│   ├── static/                      # fonts/ (OFL) + phase1 backdrop assets + renders/uploads/
│   └── tests/                       # offline-first pytest suite (contracts, CV, agents)
├── frontend/                        # React 19 + Vite studio (chat, canvas, mixboard)
├── templates/                       # 6 poster templates + _scene-plates backgrounds
├── docs/                            # PRD, architecture, specs, QA reports + evidence
├── _parked/canva/                   # v1 Canva Connect integration (parked, contract kept)
├── compose.yaml · Dockerfile        # containerized backend
└── README.md · DESC.md · DESIGN.md  # this file, project description, frontend design ref
```

---

## 🎓 Demo Highlights (updated for the current build)

- [x] **Photo → cutout → palette:** upload any product photo; `rembg` isolates it and K-Means
      prints the 5 dominant hex chips.
- [x] **Prompt refinement, live:** the chat column streams each agent's refinement
      (`run.started` → per-step events → `run.completed`) — watch the base prompt sharpen into
      audience + copy + layout + audit in one pass.
- [x] **A/B variant toggle:** Variant A (minimal feature spec) vs B (urgency offer) with distinct
      psychology angles.
- [x] **Responsive re-layout:** click 1:1 / 9:16 / 16:9 / A4 — elements reposition mathematically,
      no stretching.
- [x] **Compliance loop	in action:** see the critic apply layout overrides and force a re-render
      (iterations 2–3) until every audit passes or the loop is exhausted — with the score visible.
- [x] **Zero-quota mode:** unset the Gemini key and run the whole studio on deterministic
      fallbacks; also try the standalone agent CLIs above.
