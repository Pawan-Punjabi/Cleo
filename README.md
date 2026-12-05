<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cleo-logo-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/cleo-logo-light.png" />
  <img alt="Cleo Autonomous Ad Poster Studio" src="docs/assets/cleo-logo-light.png" width="380" />
</picture>

<br /><br />

<img src="docs/assets/cleo-banner.png" alt="Cleo Multi-Modal Autonomous Advertisement Studio — The Four Bear Agents" width="100%" />

<br /><br />

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](backend/requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)](backend/app/main.py)
[![LangGraph](https://img.shields.io/badge/LangGraph-Orchestrator-1C3C3C?style=for-the-badge)](backend/app/agents/orchestrator.py)
[![React 19](https://img.shields.io/badge/React_19-TypeScript-61DAFB?style=for-the-badge&logo=react&logoColor=111827)](frontend/package.json)
[![Google Flow](https://img.shields.io/badge/Google_Flow-Reference_Pipeline-4285F4?style=for-the-badge&logo=google&logoColor=white)](backend/app/llm/google_flow.py)

<p>
  <strong>Drop in a single product photo or store URL.</strong><br />
  Four specialized AI agents collaborate to research positioning, direct photorealistic ad scenes anchored to your exact product photo, compose multi-ratio posters, and audit WCAG readability & visual balance automatically.
</p>

[Launch Film](#-watch-cleo-in-action) ·
[The 4 Bear Agents](#-meet-the-4-bear-agents) ·
[Reference Flow](#-direct-reference-preservation) ·
[Architecture & Workflow](#-architecture--workflow) ·
[How to Work on It](#-how-to-work-on-it)

</div>

---

## 🎬 Watch Cleo in Action

> **24-second Launch Film (`1920x1080 @ 30fps`)** — Follow **SUNNY Lemon Soda** from one raw product photograph through all four agents to finished `1:1 Square`, `9:16 Story`, and `4:3 Banner` creatives.

<div align="center">

<img src="docs/assets/cleo-launch-demo.gif" alt="Cleo Launch Film — Four Bear Agents Turning One Raw Product Photo Into Multi-Ratio Ad Posters" width="100%" />

<br />

**[▶ Watch / Download Full 1080p Render (`Cleo_Render.mp4`)](docs/assets/Cleo_Render.mp4)**

</div>

<details>
<summary>🎞️ Film Beat Breakdown &amp; GitHub Video Hosting Note</summary>

1. **00s – 03s · Raw Input**: A single unedited product shot enters the studio (`SUNNY Fresh Lemon Soda`).
2. **03s – 08s · Market Intelligence (Blue Bear)**: Extracts target moment (`Busy Mornings`), core promise (`Zero Sugar`), and campaign mood (`Warm & Fresh`).
3. **08s – 13s · Art Director (Pink Bear)**: Directs headline copy (`"Taste the Sunshine."`), hero lighting, and prop staging around the preserved product.
4. **13s – 17s · Canvas Builder (Yellow Bear)**: Generates synchronized aspect ratios (`1:1 Square`, `9:16 Story`, `4:3 Banner`) with Google Flow reference injection.
5. **17s – 21s · Compliance Critic (Green Bear)**: Validates safe margins, collision avoidance, Squint Gate balance, and WCAG contrast.
6. **21s – 24s · Studio Lockup**: Cleo — Multi-Agent Ad Poster Studio.

*Tip: GitHub renders `cleo-launch-demo.gif` inline automatically everywhere. You can also open the full lossless `docs/assets/Cleo_Render.mp4` link above (or drag it into GitHub's web Markdown editor if you ever want GitHub's user-attachments `<video>` player).*

</details>

---

## 🧸 Meet the 4 Bear Agents

Every campaign run is executed by four distinct agents—available together in the **Interactive ReAct Chat Studio** (`POST /api/agent/chat`), inside the **Sync LangGraph Graph** (`POST /api/generate-ad`), and individually as **Standalone CLIs** under [`backend/app/agents/standalone/`](backend/app/agents/standalone/).

<table>
  <tr>
    <td align="center" width="25%">
      <img src="docs/assets/bear-blue.png" width="110" alt="Blue Bear — Market Intelligence" /><br />
      <strong>Market Intelligence</strong><br />
      <sub><em>"Finds the angle."</em></sub><br /><br />
      <sub>Analyzes product brief, audience signals, USP hooks, tone of voice, moodboard keywords, and brand palette cues.</sub><br /><br />
      <a href="backend/app/agents/market_intelligence.py"><code>market_intelligence.py</code></a>
    </td>
    <td align="center" width="25%">
      <img src="docs/assets/bear-pink.png" width="110" alt="Pink Bear — Art Director" /><br />
      <strong>Art Director</strong><br />
      <sub><em>"Directs the scene."</em></sub><br /><br />
      <sub>Crafts dual creative directions (Variant A &amp; B), commercial photography prompts, typography hierarchy, and copy layouts.</sub><br /><br />
      <a href="backend/app/agents/art_director.py"><code>art_director.py</code></a>
    </td>
    <td align="center" width="25%">
      <img src="docs/assets/bear-yellow.png" width="110" alt="Yellow Bear — Canvas Builder" /><br />
      <strong>Canvas Builder</strong><br />
      <sub><em>"Builds every size."</em></sub><br /><br />
      <sub>Uploads your clean product reference photo into Google Flow, injects engineered scene prompts, and renders multi-ratio posters.</sub><br /><br />
      <a href="backend/app/agents/canvas_builder.py"><code>canvas_builder.py</code></a>
    </td>
    <td align="center" width="25%">
      <img src="docs/assets/bear-green.png" width="110" alt="Green Bear — Compliance Critic" /><br />
      <strong>Compliance Critic</strong><br />
      <sub><em>"Checks every detail."</em></sub><br /><br />
      <sub>Runs WCAG 2.1 AA/AAA contrast audits, Squint Gate readability checks, saliency/gaze alignment, and auto-rebuilds up to 3 iterations.</sub><br /><br />
      <a href="backend/app/agents/compliance_critic.py"><code>compliance_critic.py</code></a>
    </td>
  </tr>
</table>

---

## 🎯 Direct Reference Preservation

Generic text-to-image prompts hallucinate labels and packaging. Cleo ingests your raw upload directly without destructive guesswork, **preloads the product photo into Google Flow in the background**, and pairs it as a visual ingredient alongside the Art Director's scene prompt—preserving authentic branding, typography, and artwork across every generated creative.

<div align="center">
  <img src="docs/assets/cleo-before-after.png" alt="Before and After Reference Preservation — Raw Product Photo to Finished Kerala Banana Chips Ad Poster" width="100%" />
</div>

<details>
<summary>💬 Preview: Interactive Studio Chat &amp; Agent Tool Cards</summary>

<br />
<div align="center">
  <img src="docs/assets/cleo-studio-chat.jpg" alt="Cleo Studio Chat Workspace UI showing Market Intelligence agent results" width="520" />
</div>

</details>

---

## 🧭 Architecture & Workflow

Cleo exposes **two synchronized execution modes** backed by a single product-ingestion, Brand Kit Vault, Google Flow, and CV compliance layer:

```mermaid
flowchart LR
    U["📸 Product Photo / 🌐 Store URL\n+ Optional Brand Kit"] --> INGEST["POST /api/ingest-product\nPOST /api/ingest-url\n+ Google Flow Ref Preload"]

    INGEST --> MODE{"Studio Mode"}

    MODE -->|"Interactive Chat\nPOST /api/agent/chat (SSE)"| REACT["🧠 ReAct Tool-Calling Studio Agent\nplan_campaign · run_market_intelligence\nrun_art_director · render_posters\naudit_posters · edit_artifact · web_search"]
    MODE -->|"1-Click Generate\nPOST /api/generate-ad"| GRAPH["🔁 LangGraph StateGraph\nmarket_intel → art_director\n→ canvas_builder → compliance_critic"]

    GRAPH -->|"Score < threshold & iter < 3"| GRAPH

    REACT --> FLOW["🎨 Google Flow Local Engine\nPersistent Chromium Workspace\n(Reference Photo + Prompt Injection)"]
    GRAPH --> FLOW

    FLOW --> OUT["🖼️ Multi-Ratio Ad Posters\n1:1 · 9:16 · 16:9 · 4:3 · 3:4 · 4:5 · 2:3 · 11:17 · A4\n+ Interactive Canvas & Manifest"]

    REACT -->|"Checkpoint / Steer\nPOST /api/agent/steer"| REACT
```

### Supported Poster Aspect Ratios

| Ratios | Dimensions Generated | Common Placement |
| :--- | :--- | :--- |
| **`1:1`** | `1024 × 1024` | Social Feed Square (Instagram / Meta) |
| **`4:5`** / **`3:4`** | `896 × 1120` / `864 × 1152` | Mobile Portrait Feeds & Print Flyers |
| **`9:16`** | `768 × 1344` | Stories, Reels, Shorts & Vertical Displays |
| **`16:9`** / **`4:3`** | `1344 × 768` / `1152 × 864` | Widescreen Hero Banners & Display Ads |
| **`2:3`** / **`11:17`** / **`A4`** | `832 × 1248` / `816 × 1264` / `832 × 1152` | Vertical Posters, Editorial & Print Sheets |

### Core Subsystems

| Layer | Where It Lives | Key Capabilities |
| :--- | :--- | :--- |
| **Studio Agent Loop** | [`backend/app/agent/`](backend/app/agent/loop.py) | SSE streaming (`run.started`, `thought`, `tool.started`, `tool.completed`, `artifact`, `plan`, `run.paused`, `run.completed`), deterministic `policy.py`, turn pause/resume checkpoints, and click-to-apply UI card directives (`/api/agent/steer`). |
| **4-Agent Pipeline** | [`backend/app/agents/`](backend/app/agents/orchestrator.py) | Cyclic LangGraph workflow + iterative `design_loop/` (`concepts.py`, `compose.py`, `lint.py`, `revise.py`) + offer/price badge engine (`badge_engine.py`). |
| **Google Flow Engine** | [`backend/app/llm/google_flow.py`](backend/app/llm/google_flow.py) | Persistent Playwright Chromium session management, background reference preloading on ingest, DOM automation (`google_flow_dom.py`), and generated asset retrieval back to `/static/renders/`. |
| **CV & Design Critics** | [`backend/app/cv_tools/`](backend/app/cv_tools/wcag_contrast.py) | WCAG contrast verification (`wcag_contrast.py`), Squint Gate (`squint_gate.py`), contour/gaze math (`contour_gaze.py`), collision bounds (`collision_math.py`), saliency & palette extraction (`saliency_sim.py`, `color_palette.py`). |
| **Interactive Frontend** | [`frontend/src/`](frontend/src/App.tsx) | Cinematic landing page (`/`) + full multi-modal studio (`/studio.html`) with live SSE reasoning traces, bear avatars, interactive artboard canvas (`InteractiveCanvas.tsx`), and Brand Kit Vault UI (`BrandKitVault.tsx`). |

---

## 🛠️ How to Work on It

### Prerequisites

- **Python 3.11+** (with `pip`)
- **Node.js 18+** & **npm**
- **Google Account** for local Google Flow image generation (one-time browser sign-in)
- **Gemini API Key** *(optional — Cleo runs cleanly in deterministic offline fallback mode when `GEMINI_API_KEY` is omitted)*

---

### 1. Start the Backend Server (FastAPI)

> **Important:** The FastAPI ASGI module is `app.main:app` inside the `backend/` folder. Always launch `uvicorn` from `backend/` using `app.main:app` (not `main:app`).

```bash
cd backend
python -m venv venv

# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
playwright install chromium

# Start the API server on port 8000
uvicorn app.main:app --reload --port 8000
```

Once running, interactive Swagger docs are available at **`http://127.0.0.1:8000/docs`**.

---

### 2. Start the Frontend Workspace (Vite + React 19)

Open a second terminal from the repository root (`Cleo/`):

```bash
npm --prefix frontend install
npm run dev
```

Vite starts on **`http://localhost:3000`** and automatically proxies `/api`, `/system`, `/static`, and `/sample_data` to `http://127.0.0.1:8000`:

- **`http://localhost:3000/`** — Cinematic scrolling product landing experience
- **`http://localhost:3000/studio.html`** — Multi-Agent Interactive Ad Poster Studio

---

### 3. Connect Google Flow (One-Time Setup)

Cleo generates AI ad scenes using your local persistent Chromium Google Flow workspace so your reference photos stay grounded cleanly without fragile external workarounds. Authenticate **once** using either option:

**Option A — In the Studio UI (Recommended)**
1. Start both Backend (`:8000`) and Frontend (`:3000`).
2. Click **Connect Google Flow** in the Studio header (calls `POST /api/google-flow/connect`).
3. Sign into your Google account in the opened Chromium window; Cleo detects the workspace automatically via `/api/google-flow/status` and saves the persistent browser profile.

**Option B — Interactive CLI Script**
```bash
cd backend
python scripts/setup_google_flow.py
```
Log into Google Flow inside the Chromium window, wait until the creation canvas loads, and press **Enter** in your terminal. To smoke-test your saved session directly:

```bash
python scripts/test_generate_flow.py
```

---

### 4. Configuration & Environment Variables (`backend/.env`)

Create `backend/.env` if you want to enable live Gemini reasoning or customize storage paths (loaded automatically by `app/main.py` outside `pytest`):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(unset)* | Enables live Gemini LLM agent reasoning & chat copy. Leave blank to run in deterministic offline fallback mode. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Override primary Gemini model ID (`gemini.py` falls back cleanly across configured candidates). |
| `CLEO_ALLOWED_ORIGINS` | `http://localhost:3000` | Comma-separated CORS allowlist for frontend origins. |
| `CLEO_GOOGLE_FLOW_PROFILE` | `backend/data/google_flow_profile` | Directory storing the persistent Chromium Google Flow session. |
| `CLEO_FLOW_DEBUG` | `0` | Set to `1` for verbose Google Flow DOM automation diagnostics. |
| `CLEO_DATA_DIR` / `CLEO_DATABASE_URL` | `backend/data` / SQLite | Override SQLite database path (`cleo.db`) for brand kits, chat sessions, and design learnings. |
| `CLEO_IMAGE_SEARCH_PROVIDER` | *(default provider)* | Optional search backend setting + `CLEO_BING_API_KEY` for competitor image lookup. |
| `CLEO_MATTING_MODEL` / `CLEO_MATTING_TIMEOUT` | *(optional)* | Segmentation model / timeout settings for `cv_tools/segmentation.py`. |
| `CLEO_TEMPLATE_DIR` / `CLEO_RENDER_TIMEOUT` | `templates/` | Directory & timeout overrides used by the HTML template engine. |

---

### 5. Run with Docker Compose (Backend)

A ready [`compose.yaml`](compose.yaml) exposes the FastAPI backend on `127.0.0.1:8000` with persistent volumes for database data, uploads, and renders:

```bash
docker compose up --build backend
```

*(Set `GEMINI_API_KEY` in your shell or root environment before running if you want live Gemini calls inside the container.)*

---

### 6. Developer Workflows (CLIs, Tests & Lint)

#### Run Individual Bear Agents Standalone
Each bear agent is runnable independently via stdin JSON or `--demo` without launching the web UI:

```bash
cd backend
python -m app.agents.standalone.market_intelligence_agent --demo
python -m app.agents.standalone.art_director_agent --demo
python -m app.agents.standalone.canvas_builder_agent --demo
python -m app.agents.standalone.compliance_critic_agent --demo

# Or pipe custom JSON directly:
echo '{"product_name": "SUNNY Lemon Soda", "offer_objective": "Zero Sugar Refresh"}' | python -m app.agents.standalone.market_intelligence_agent
```

#### Backend Test Suite (`pytest`)
Install test dependencies once (`pip install -r backend/requirements-dev.txt`). Notice [`backend/tests/conftest.py`](backend/tests/conftest.py) automatically clears `GEMINI_API_KEY` and isolates a temporary SQLite database so tests run deterministically offline:

```bash
cd backend
pytest
```

Optional headless Chromium HTML-render integration tests (`@pytest.mark.html_render`) are skipped unless `CLEO_HTML_RENDER=1` is set.

#### Frontend Typecheck, Lint & Production Build

```bash
cd frontend
npm run lint       # Runs oxlint across frontend sources
npx tsc --noEmit   # Strict TypeScript check
npm run build      # Compiles TS + bundles landing & studio pages into dist/
```

---

## 🔌 API Quick Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/ingest-product` | Upload 1+ product photos, extract metadata/bboxes, and preload reference asset into Google Flow |
| `POST` | `/api/ingest-url` | Scrape product photo, title, brand & price metadata from a public URL (8s end-to-end budget) |
| `POST` | `/api/agent/chat` | Stream interactive ReAct studio agent turns over SSE (supports `cancel_turn_id` & `resume_turn_id`) |
| `POST` | `/api/agent/steer` | Queue click-to-apply UI card actions (`apply_palette`, `use_variant`, `edit_artifact`, etc.) |
| `POST` | `/api/generate-ad` | Execute synchronous 4-agent LangGraph campaign generation + critic self-correction loop |
| `POST` | `/api/compliance-check` | Run standalone WCAG contrast readability check (`foreground_hex`, `background_hex`, `font_size_pt`) |
| `POST` | `/api/brand-kit` | Create a persistent Brand Kit Vault entry (`primary_hex`, `secondary_hex`, logo, typography, disclaimer) |
| `GET` | `/api/brand-kit/{brand_id}` | Fetch a saved Brand Kit definition |
| `GET` | `/system/google-flow/status` | Check persistent Google Flow Chromium login status (`/api/google-flow/status` alias included) |
| `POST` | `/system/google-flow/connect` | Launch interactive Google Flow login Chromium browser (`/api/google-flow/connect` alias included) |
| `POST` | `/system/google-flow/cancel` | Cancel an active Google Flow login window |

---

## 📁 Repository Structure

```text
Cleo/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint, static mounts, Google Flow status/connect routes
│   │   ├── ingest_url.py            # Public URL OpenGraph / Schema.org scraper
│   │   ├── agent/                   # ReAct streaming chat engine (loop, tools, policy, checkpoints, UI cards)
│   │   ├── agents/                  # 4-agent LangGraph graph + design_loop/ + standalone/ CLIs
│   │   ├── api/                     # REST & SSE routers (routes.py, routes_agent.py, routes_brand.py)
│   │   ├── canva_engine/            # PIL compositor & layout adapter
│   │   ├── cv_tools/                # WCAG contrast, Squint Gate, contour/gaze, saliency, palette & render critique
│   │   ├── db/                      # SQLAlchemy ORM (brand kits, chat sessions, turn checkpoints, learnings)
│   │   ├── llm/                     # Google Flow browser automation (google_flow.py, dom), Gemini wrapper & image_gen
│   │   └── render/                  # HTML/Chromium render helpers & template binder
│   ├── scripts/                     # One-time setup_google_flow.py & test_generate_flow.py
│   ├── tests/                       # Pytest deterministic suite + Test_product sample assets
│   ├── pytest.ini
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── index.html                   # Scrolling atmospheric Landing Experience (/)
│   ├── studio.html                  # Interactive Multi-Agent Studio UI (/studio.html)
│   ├── public/                      # Bear mascot PNGs, SVG marks & landing background assets
│   └── src/
│       ├── App.tsx                  # Root studio workspace state & session controller
│       ├── components/agent/        # Chat column, composer, plan/tool/artifact cards, bear avatars, SSE client
│       ├── components/canvas/       # Interactive artboard canvas, draft brief card & layout geometry
│       └── components/              # StudioHeader, MixboardSidebar, BrandKitVault, ErrorBoundary
├── docs/
│   ├── assets/                      # README banner, dark/light logos, demo GIF/MP4 & bear avatars
│   └── ...                          # Architecture, PRD, API contract & agent specs
├── templates/                       # HTML poster layout templates
├── _parked/                         # Archived integrations kept out of the active runtime tree
├── compose.yaml & Dockerfile        # Containerized backend setup
└── package.json                     # Root convenience scripts (`npm run dev`, `npm run build`)
```

---

<div align="center">
  <sub>Built with 🧸 <strong>Cleo's 4-Agent Studio</strong> — Product truth preserved from raw photo to final poster.</sub>
</div>
