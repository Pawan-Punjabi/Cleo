import os
import sys
from pathlib import Path


def _load_env() -> None:
    """Load ``backend/.env`` so ``uvicorn app.main:app`` sees the real config.

    Skipped under pytest: ``tests/conftest.py`` clears ``GEMINI_API_KEY`` to
    pin the suite to deterministic fallback mode, and loading ``.env`` during
    collection would silently re-enable live Gemini calls (``is_live()`` would
    flip to True). Existing process env always wins (``override=False``).
    """
    if "pytest" in sys.modules:
        return
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.is_file():
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(env_path)


# Must run before any app.* import: modules such as app.db.engine read the
# environment at import time.
_load_env()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.api.routes_agent import router as agent_router
from app.api.routes_brand import router as brand_router
from app.db.engine import init_db

app = FastAPI(
    title="Adaptive Multi-Modal Autonomous Ad Engine",
    description="Multi-Agent Automated Ad Poster Studio powered by LangGraph and Algorithmic Computer Vision",
    version="2.0.0"
)

# CORS: restricted to configured origins (ARCHITECTURE-v1 §8). The wildcard
# from the prototype dies here; default is the Vite dev origin.
_allowed_origins = [
    origin.strip()
    for origin in os.getenv("CLEO_ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static folder for uploads + persisted renders
STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")
os.makedirs(STATIC_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Create the two SQLite tables on startup (§5).
init_db()

app.include_router(api_router, prefix="/api")
app.include_router(brand_router, prefix="/api")
# EP-14 (additive, gated on Archimedes' D9 contract drift landing in
# lockstep — spec-chat-pipeline-v1.md §11).
app.include_router(agent_router, prefix="/api")

@app.get("/")
def read_root():
    return {
        "engine": "Adaptive Multi-Modal Autonomous Ad Poster Studio",
        "status": "online",
        "version": "2.0.0",
        "docs_url": "/docs"
    }


@app.get("/system/google-flow/status")
@app.get("/api/google-flow/status", include_in_schema=False)
def google_flow_status():
    """System health check for Google Flow Chromium persistent profile."""
    try:
        from app.llm.google_flow import (
            get_profile_dir,
            is_flow_profile_initialized,
            is_login_in_progress,
            get_last_login_error,
        )
        p = get_profile_dir()
        is_init = is_flow_profile_initialized()
        in_prog = is_login_in_progress()
        err = get_last_login_error()
        return {
            "status": "success",
            "initialized": is_init,
            "in_progress": in_prog,
            "error": err,
            "profile_dir": str(p),
            "message": "Ready & Connected" if is_init else ("Sign-in browser open..." if in_prog else (err or "Google Login Required")),
        }
    except Exception as e:
        return {
            "status": "error",
            "initialized": False,
            "in_progress": False,
            "error": str(e),
            "message": str(e),
        }


@app.post("/system/google-flow/connect")
@app.post("/api/google-flow/connect", include_in_schema=False)
def google_flow_connect():
    """Triggers 1-click visible browser login for Google Flow with auto-detection."""
    try:
        from app.llm.google_flow import launch_interactive_login, is_login_in_progress
        if is_login_in_progress():
            return {"status": "in_progress", "message": "Login window is already open."}
        launched = launch_interactive_login()
        return {
            "status": "started" if launched else "already_running",
            "message": "Browser opened. Please sign in to Google Flow; the window will automatically close when complete."
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/system/google-flow/cancel")
@app.post("/api/google-flow/cancel", include_in_schema=False)
def google_flow_cancel():
    """Cancels active Google Flow login window."""
    try:
        from app.llm.google_flow import cancel_login
        cancel_login()
        return {"status": "cancelled", "message": "Login cancelled."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
