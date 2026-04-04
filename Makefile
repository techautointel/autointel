.PHONY: dev up down build logs backend-logs frontend-logs db-logs \
        backend-logs-tail frontend-logs-tail probe-init \
        generate-client check check-backend check-frontend \
        gcp-config gcp-whoami

# Local development
dev:
	docker compose up --build

up:
	docker compose up -d --build

down:
	docker compose down

build:
	docker compose build

# Logs (compose stream — for Docker-mode dev)
logs:
	docker compose logs -f

backend-logs:
	docker compose logs -f backend

frontend-logs:
	docker compose logs -f frontend

db-logs:
	docker compose logs -f db

# Log tails (for `make backend-dev` / `make frontend-dev` mode)
# Falls back to `docker compose logs --tail=N` when the file is absent so the
# qa-engineer agent gets useful output regardless of dev mode.
N ?= 200
backend-logs-tail:
	@if [ -f backend/.logs/dev.log ]; then \
		echo "==> backend/.logs/dev.log (last $(N))"; \
		tail -n $(N) backend/.logs/dev.log; \
	else \
		echo "==> docker compose logs backend --tail=$(N) (no local dev.log found)"; \
		docker compose logs --tail=$(N) backend 2>&1 || echo "(no backend container running)"; \
	fi

frontend-logs-tail:
	@if [ -f frontend/.logs/dev.log ]; then \
		echo "==> frontend/.logs/dev.log (last $(N))"; \
		tail -n $(N) frontend/.logs/dev.log; \
	else \
		echo "==> docker compose logs frontend --tail=$(N) (no local dev.log found)"; \
		docker compose logs --tail=$(N) frontend 2>&1 || echo "(no frontend container running)"; \
	fi

# OpenAPI client generation
generate-client:
	cd frontend && npm run generate-client

# Backend dev (without Docker) — tees stdout to backend/.logs/dev.log so the
# qa-engineer agent can `make backend-logs-tail` afterwards.
backend-dev:
	@mkdir -p backend/.logs
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 2>&1 | tee .logs/dev.log

# Frontend dev (without Docker) — same tee pattern.
frontend-dev:
	@mkdir -p frontend/.logs
	cd frontend && npm run dev 2>&1 | tee .logs/dev.log

# Browser-probe init — installs Playwright Chromium binary so the
# `@playwright/mcp` server (registered in .mcp.json) can drive a browser
# from the qa-engineer agent. One-time ~200MB download to the user's
# Playwright cache (~/Library/Caches/ms-playwright on macOS).
probe-init:
	@echo "==> Installing Playwright Chromium for browser-probe..."
	npx -y playwright install chromium

# Database
db-shell:
	docker compose exec db psql -U autointel -d autointel

# Alembic migrations
migrate:
	cd backend && uv run alembic upgrade head

migration:
	cd backend && uv run alembic revision --autogenerate -m "$(msg)"

# Code quality gate (ADR-0006)
check-backend:
	@echo "==> ruff check"
	cd backend && uv run ruff check .
	@echo "==> ruff format --check"
	cd backend && uv run ruff format --check .
	@echo "==> mypy"
	cd backend && uv run mypy .
	@echo "==> vulture"
	cd backend && uv run vulture app .vulture_whitelist.py --min-confidence 80
	@echo "==> deptry"
	cd backend && uv run deptry .
	@echo "==> pytest --cov"
	cd backend && uv run pytest --cov=app

check-frontend:
	@echo "==> npm run lint"
	cd frontend && npm run lint
	@echo "==> prettier --check"
	cd frontend && npx prettier --check .
	@echo "==> tsc --noEmit"
	cd frontend && npx tsc --noEmit
	@echo "==> knip"
	cd frontend && npx knip
	@echo "==> vitest run --coverage"
	cd frontend && npx vitest run --coverage

check:
	$(MAKE) check-backend
	$(MAKE) check-frontend

# GCP project pinning — reads GCP_PROJECT_ID from .env so any contributor
# (or AI loop) lands in the project declared in the repo, not their shell.
gcp-config:
	@if [ ! -f .env ]; then echo "ERROR: .env not found at repo root"; exit 1; fi
	@PROJECT_ID=$$(grep -E '^GCP_PROJECT_ID=' .env | head -1 | cut -d= -f2); \
	if [ -z "$$PROJECT_ID" ]; then \
		echo "ERROR: GCP_PROJECT_ID is unset in .env"; exit 1; \
	fi; \
	echo "==> gcloud config set project $$PROJECT_ID"; \
	gcloud config set project "$$PROJECT_ID"

# Print the gcloud identity + project currently in use — handy sanity check
# before any apply/deploy.
gcp-whoami:
	@gcloud config list account project 2>&1
	@echo "---"
	@gcloud auth list 2>&1
