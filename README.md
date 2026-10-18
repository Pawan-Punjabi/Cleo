# CLEO — Adaptive Multi-Modal Autonomous Advertisement Poster Studio 🚀

> **A Serious Engineering & Agentic AI System for Automated High-Converting Ad Creative Production**

![CLEO Architecture](https://img.shields.io/badge/LangGraph-Multi--Agent-cyan?style=for-the-badge)
![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.11-emerald?style=for-the-badge)
![Canva API](https://img.shields.io/badge/Canva-Connect_REST_API-purple?style=for-the-badge)
![React + Vite](https://img.shields.io/badge/Frontend-React_19_--_Tailwind_CSS-blue?style=for-the-badge)

---

## 🌟 Executive Summary & Pitch to Evaluation Panel

> *"Sir, traditional poster design automation just takes text and pastes it onto a static pre-made template—which often looks misaligned and artificial.*
> 
> *Our project, **CLEO**, is an **Autonomous Multi-Agent Advertisement Poster Studio**. A user drops a raw photo of a product (e.g. taken from a phone) along with a basic product title.*
> 
> 1. **Algorithmic Computer Vision**: The system isolates the product via `rembg` (U2-Net segmentation), estimates visual gaze direction, and extracts a 5-color dominant hex palette using **K-Means clustering**.
> 2. **Multi-Agent Strategy**: Using a **LangGraph state graph**, specialized AI agents formulate market copy, generate **A/B visual variants** (Feature-focused vs. Urgency-focused), and execute atomic **Canva Connect REST API** operations.
> 3. **Responsive Re-Layout**: The ad is programmatically rendered across 4 target aspect ratios without simple stretching (**1:1 Square, 9:16 Story/Reels, 16:9 Banner, A4 Print Poster**).
> 4. **Multimodal Saliency & Compliance Critic**: An automated critic agent audits the draft against **WCAG 2.1 text contrast math**, the **20% text surface density rule**, and platform UI safe zones. If the quality score falls below 0.85, the critic **triggers an autonomous micro-correction feedback loop** to fix contrast and layout alignment before publishing."*

---

## 🏗️ 4-Agent LangGraph System Architecture

```
                    [ Raw Product Photo + Basic Description ]
                                       │
                                       ▼
                   ┌───────────────────────────────────────┐
                   │  Algorithmic Computer Vision Engine   │
                   │  - rembg Background Removal           │
                   │  - K-Means Dominant Color Clustering   │
                   │  - Gaze Direction & Bounding Box Math  │
                   └───────────────────┬───────────────────┘
                                       │
                                       ▼
                   ┌───────────────────────────────────────┐
                   │ 1. Product & Market Intelligence Agent│
                   │ - Scrapes product specs & USP         │
                   │ - Extracts target audience persona    │
                   └───────────────────┬───────────────────┘
                                       │
                                       ▼
                   ┌───────────────────────────────────────┐
                   │      2. Visual Art Director Agent     │
                   │ - Formulates Variant A & Variant B    │
                   │ - Enforces Z/F-pattern gaze hierarchy  │
                   └───────────────────┬───────────────────┘
                                       │
                                       ▼
                   ┌───────────────────────────────────────┐
                   │   3. Canva Programmatic Canvas Agent  │
                   │ - Maps 1:1, 9:16, 16:9, A4 layouts     │
                   │ - Executes Canva Connect REST payloads│
                   └───────────────────┬───────────────────┘
                                       │ (Draft Preview Render)
                                       ▼
                   ┌───────────────────────────────────────┐
                   │  4. Saliency & Ad Compliance Critic   │
                   │ - WCAG 2.1 Luminance Contrast Math    │
                   │ - 20% Text Density & Safe Zones Check │
                   │ - Simulates Visual Eye Flow Heatmap   │
                   └───────────────────┬───────────────────┘
                                       │
                   ┌───────────────────┴───────────────────┐
             [Score ≥ 0.85]                          [Score < 0.85]
                   │                                       │
                   ▼                                       ▼
       ┌────────────────────────┐             ┌────────────────────────┐
       │ Multi-Format Publisher │             │ Feedback Loop back to  │
       │ (1:1, 9:16, 16:9, A4)  │             │ Art Director & Canvas   │
       └────────────────────────┘             └────────────────────────┘
```

---

## ⚡ Technical Breakdown & Fast Algorithmic Layer

Per project specifications, deterministic computer vision & mathematical computations run locally on zero-cost algorithms for sub-second execution:

| Engine Layer | Component / Tool | Technical Implementation & Rationale |
| :--- | :--- | :--- |
| **Backend API** | FastAPI (Python 3.11) | Async non-blocking API endpoints with automatic Pydantic schema validation. |
| **Orchestration** | LangGraph | Cyclic state graph enabling autonomous feedback self-correction loops. |
| **Segmentation** | `rembg` (U2-Net) | Local ONNX background removal, zero third-party API costs or cloud limits. |
| **Color Math** | K-Means Clustering (`scikit-learn`) | Extracts dominant hex palette (`#1E293B`, `#38BDF8`), computes relative luminance. |
| **Contrast Audit** | WCAG 2.1 Formula | $L = 0.2126 R_{lin} + 0.7152 G_{lin} + 0.0722 B_{lin}$. Audits contrast ratio ($C = \frac{L1 + 0.05}{L2 + 0.05}$). |
| **Collision Math** | 2D AABB Intersection | Axis-Aligned Bounding Box math prevents text collisions & enforces 20% text rule. |
| **Canvas Engine** | Canva Connect REST API | Programmatic atomic element placements, autofill transactions, and high-res export. |
| **Frontend** | React 19 + Vite + Tailwind CSS | Sleek glassmorphic dashboard with live agent workflow status and aspect ratio tabs. |

---

## 🚀 Quick Start & Installation

### 1. Launch FastAPI Backend

```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
*Backend runs on `http://localhost:8000`. Interactive OpenAPI documentation available at `http://localhost:8000/docs`.*

### 2. Launch React Dashboard

```bash
cd frontend
npm run dev
```
*Frontend runs on `http://localhost:3000` with automated API proxying.*

---

## 🛠️ Key Project Directories

```
Cleo/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI Application Entrypoint
│   │   ├── api/routes.py            # Ingestion, Generation, & Compliance Endpoints
│   │   ├── agents/                  # 4 LangGraph Agents (Intel, Director, Canva, Critic)
│   │   ├── cv_tools/                # Pure Math & Algorithmic CV Tools (WCAG, K-Means, rembg)
│   │   └── canva_engine/            # Canva Connect REST API & Responsive Renderer
│   └── requirements.txt
├── frontend/                        # React 19 + Vite + Tailwind CSS Dashboard
│   ├── src/
│   │   ├── components/              # Ingestion, Intelligence, A/B Toggle, Canvas, Critic UI
│   │   ├── App.tsx
│   │   └── main.tsx
│   └── package.json
└── sample_data/                     # Pre-loaded sample product images for 1-click testing
```

---

## 🎓 Evaluation Checklist & Demo Highlights

When presenting this project to evaluators:

- [x] **Raw Photo Cutout**: Upload a product photo to observe instant `rembg` background isolation.
- [x] **K-Means Hex Palette**: Highlight the 5 dominant hex chips extracted via mathematical clustering.
- [x] **A/B Variant Toggle**: Switch between **Variant A (Minimalist Specs)** and **Variant B (Urgency Offer)** to view visual strategy shifts.
- [x] **Responsive Aspect Adaptation**: Click through **1:1 Square, 9:16 Story, 16:9 Banner, and A4 Print** to showcase dynamic element repositioning without simple stretching.
- [x] **Canva REST API Payload**: Click *"Canva API Payload"* to inspect live programmatic atomic operation JSON.
- [x] **Compliance Auditor**: View real-time **WCAG contrast ratio score**, **20% text rule calculation**, **platform safe margin checks**, and **eye-tracking saliency flow**.
