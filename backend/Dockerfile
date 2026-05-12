# Build context = repo root (so frontend/ is reachable). Build with:
#   docker buildx build -f backend/Dockerfile .
# from the repo root, or via `make docker-build`.

# Stage 1: Frontend build (Vite → /frontend/dist).
FROM node:20-slim AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json frontend/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Backend Python deps + source.
FROM python:3.12-slim AS backend-builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml backend/uv.lock* ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-cache 2>/dev/null || uv sync --no-dev

COPY backend/app/ ./app/
COPY backend/alembic.ini ./
COPY backend/alembic/ ./alembic/

# Stage 3: Runtime — slim Python with the app + the SPA bundle.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    postgresql-client tini curl \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -r appuser && useradd -r -g appuser appuser

COPY --from=backend-builder /app/.venv /app/.venv
COPY --from=backend-builder /app/app /app/app
COPY --from=backend-builder /app/alembic.ini /app/alembic.ini
COPY --from=backend-builder /app/alembic /app/alembic
COPY --from=frontend-builder /frontend/dist /app/static

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

RUN python -m compileall -q /app/app

USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/api/v1/utils/health-check/ || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
# Cloud Run scales horizontally; --workers 1 keeps per-container memory in
# check (see infra/terraform/modules/cloud-run/main.tf). docker-compose
# overrides CMD for the celery worker/beat services.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
