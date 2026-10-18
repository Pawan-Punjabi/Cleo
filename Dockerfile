# syntax=docker/dockerfile:1.7
# ---------------------------------------------------------------------------
# CLEO backend runtime image — FastAPI + headless Chromium (Playwright).
#
# Renderer dependency (docs/ARCHITECTURE-render-v2.md §6, §7, R-1, R-10):
#   playwright==1.64.0  ->  pinned Chromium revision 1248
#                           (Chromium 156.0.8078.4)
# The browser is NOT vendored in the wheel; it is provisioned by
# `playwright install --with-deps chromium` at build time, which also apt-
# installs the required shared libs (libnss3, libatk1.0, libatk-bridge2.0,
# libcups2, libxkbcommon0, libpango, libgbm, libasound2, ...). Keep the
# Playwright pin and the `--with-deps` install together: the pin decides the
# Chromium build (R-1 pin drift).
#
# Build context = repository root (needs backend/ AND repo-root templates/):
#   docker build -t cleo-backend:local .
#
# Note on distroless: a distroless runtime is not used because Playwright's
# Chromium needs a glibc userland plus the apt shared libraries above; the
# slim base + a fixed non-root UID/GID is the practical hardened equivalent
# for this dependency. Chromium runs with `--no-sandbox` inside the container
# (see engine launch flags, §6.3) and the stack drops all capabilities.
# ---------------------------------------------------------------------------

ARG PYTHON_VERSION=3.11

# ============================ Stage 1: builder =============================
# Compiles/installs Python deps into a throwaway venv so the runtime stage
# carries no build toolchain.
FROM python:${PYTHON_VERSION}-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv
ENV PATH="${VIRTUAL_ENV}/bin:${PATH}"

RUN python -m venv "${VIRTUAL_ENV}"

# build-essential is needed for wheels that lack a manylinux build
# (numpy/scikit-learn/onnxruntime pull prebuilt wheels; kept for safety and
# removed with the layer's apt lists).
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build
# requirements.txt is the single source of truth for the Playwright pin.
COPY backend/requirements.txt ./requirements.txt
RUN pip install --upgrade pip \
 && pip install -r requirements.txt

# ============================ Stage 2: runtime =============================
FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

# Application user (fixed UID/GID) and Chromium location.
ARG APP_UID=10001
ARG APP_GID=10001

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PLAYWRIGHT_SKIP_BROWSER_GC=1 \
    CLEO_TEMPLATE_DIR=/app/templates
ENV PATH="${VIRTUAL_ENV}/bin:${PATH}"

# Python deps (incl. the pinned playwright CLI) from the builder venv.
COPY --from=builder /opt/venv /opt/venv

# Chromium + its shared libs, pinned by the playwright version in the venv.
# Grows the image by ~350-450 MB (ARCHITECTURE-render-v2.md §7.2).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* \
 && chmod -R 0755 "${PLAYWRIGHT_BROWSERS_PATH}"

# Non-root runtime user.
RUN groupadd --gid "${APP_GID}" cleo \
 && useradd --uid "${APP_UID}" --gid cleo --no-log-init \
      --create-home --shell /usr/sbin/nologin cleo

WORKDIR /app
# App code + server-side template library (R7: repo-root templates/).
COPY --chown=cleo:cleo backend/ /app/backend/
COPY --chown=cleo:cleo templates/ /app/templates/

# Writable runtime state: SQLite store, user uploads, generated renders.
RUN mkdir -p /app/backend/data \
             /app/backend/static/uploads \
             /app/backend/static/renders \
 && chown -R cleo:cleo /app/backend/data \
                    /app/backend/static/uploads \
                    /app/backend/static/renders

USER cleo
WORKDIR /app/backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/').status==200 else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
