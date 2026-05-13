.PHONY: dev up down build logs backend-logs frontend-logs db-logs \
        backend-logs-tail frontend-logs-tail probe-init \
        generate-client check check-backend check-frontend \
        regitra-pull regitra-pull-force \
        gcp-config gcp-whoami \
        tf-init tf-plan tf-apply tf-output \
        docker-build docker-push deploy-backend \
        landing-build landing-push deploy-landing \
        sql-proxy migrate-prod seed-admin-prod \
        worker-ssh worker-logs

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

# Regitra auto-ingest CLI shims (regitra-auto-ingest REQ-9). The Celery
# beat task at 04:00 UTC (REQ-10) is the production path; these Make
# targets are the operator escape hatch for forcing a pull / verifying
# the HEAD compare locally.
regitra-pull:
	cd backend && uv run python -m app.modules.vehicles.cli regitra-pull

regitra-pull-force:
	cd backend && uv run python -m app.modules.vehicles.cli regitra-pull --force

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

# ===== Deployment: Terraform =====
# All targets assume `terraform workspace select production` is already set.
# Required env: GCP_PROJECT_ID, BACKEND_IMAGE_TAG (the git sha), SENTRY_DSN,
# LOGFIRE_TOKEN. The .env file at the repo root populates GCP_PROJECT_ID.

GCP_PROJECT_ID ?= $(shell grep -E '^GCP_PROJECT_ID=' .env | head -1 | cut -d= -f2)
BACKEND_IMAGE_TAG ?= $(shell git rev-parse --short HEAD)
BACKEND_IMAGE = europe-west4-docker.pkg.dev/$(GCP_PROJECT_ID)/autointel/backend:$(BACKEND_IMAGE_TAG)
LANDING_IMAGE_TAG ?= $(shell git rev-parse --short HEAD)
LANDING_IMAGE = europe-west4-docker.pkg.dev/$(GCP_PROJECT_ID)/autointel/landing:$(LANDING_IMAGE_TAG)
ARTIFACT_REGION ?= europe-west4
FRONTEND_URL ?= https://app.autointel.lt
TF_DIR = infra/terraform
TF_VARS = -var project_id=$(GCP_PROJECT_ID) -var environment=production \
          -var "backend_image=$(BACKEND_IMAGE)" \
          -var "landing_image=$(LANDING_IMAGE)" \
          -var "sentry_dsn=$(SENTRY_DSN)" \
          -var "logfire_token=$(LOGFIRE_TOKEN)" \
          -var "frontend_url=$(FRONTEND_URL)"

tf-init:
	cd $(TF_DIR) && terraform init -backend-config="bucket=autointel-tf-state"

tf-plan:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	cd $(TF_DIR) && terraform plan $(TF_VARS)

tf-apply:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	cd $(TF_DIR) && terraform apply $(TF_VARS) -auto-approve

tf-output:
	cd $(TF_DIR) && terraform output

# ===== Deployment: backend image =====
docker-build:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@echo "==> building $(BACKEND_IMAGE)"
	docker buildx build --platform linux/amd64 \
	    --file backend/Dockerfile \
	    --tag $(BACKEND_IMAGE) \
	    --tag europe-west4-docker.pkg.dev/$(GCP_PROJECT_ID)/autointel/backend:latest \
	    --load .

docker-push:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@echo "==> building + pushing $(BACKEND_IMAGE)"
	docker buildx build --platform linux/amd64 \
	    --file backend/Dockerfile \
	    --tag $(BACKEND_IMAGE) \
	    --tag europe-west4-docker.pkg.dev/$(GCP_PROJECT_ID)/autointel/backend:latest \
	    --push .

# Build + push, then re-apply Cloud Run so the new image rolls out.
# The Cloud Run resource picks up the new tag from -var backend_image.
deploy-backend: docker-push
	$(MAKE) tf-apply
	@echo "==> Done. New revision URL:"
	cd $(TF_DIR) && terraform output cloud_run_url

# ===== Landing page (autointel.lt) =====
landing-build:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@echo "==> building $(LANDING_IMAGE)"
	docker buildx build --platform linux/amd64 \
	    --file landing/Dockerfile \
	    --tag $(LANDING_IMAGE) \
	    --tag europe-west4-docker.pkg.dev/$(GCP_PROJECT_ID)/autointel/landing:latest \
	    --load .

landing-push:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@echo "==> building + pushing $(LANDING_IMAGE)"
	docker buildx build --platform linux/amd64 \
	    --file landing/Dockerfile \
	    --tag $(LANDING_IMAGE) \
	    --tag europe-west4-docker.pkg.dev/$(GCP_PROJECT_ID)/autointel/landing:latest \
	    --push .

deploy-landing: landing-push
	$(MAKE) tf-apply
	@echo "==> Done. Landing URL + DNS records:"
	cd $(TF_DIR) && terraform output landing_url
	cd $(TF_DIR) && terraform output landing_apex_dns
	cd $(TF_DIR) && terraform output landing_www_dns

# ===== Production migrations + admin seed via the worker VM =====
# Cloud SQL is private-IP-only (ADR-0010), so the Auth Proxy can't reach it
# from a laptop without a VPN. We instead `docker exec` into the worker VM's
# already-running backend container — which IS in the VPC — and run alembic
# / the auth CLI there. The `sql-proxy` target is kept for the rare case
# where someone enables public IP for ad-hoc psql sessions.
WORKER_INSTANCE = $(shell cd $(TF_DIR) && terraform output -raw gce_worker_instance_name 2>/dev/null)
WORKER_ZONE ?= europe-west4-a
SQL_INSTANCE = $(shell cd $(TF_DIR) && terraform output -raw cloudsql_instance_connection_name 2>/dev/null)
SQL_PROXY_PORT ?= 5434

sql-proxy:
	@if [ -z "$(SQL_INSTANCE)" ]; then \
		echo "ERROR: cloudsql_instance_connection_name terraform output missing — run 'make tf-apply' first"; exit 1; \
	fi
	@echo "==> Cloud SQL Auth Proxy (note: only works when the instance has a public IP — private-IP-only instances are unreachable from a laptop)"
	@command -v cloud-sql-proxy >/dev/null 2>&1 || { \
		echo "ERROR: cloud-sql-proxy not on PATH. Install: brew install cloud-sql-proxy"; exit 1; }
	cloud-sql-proxy --address 127.0.0.1 --port $(SQL_PROXY_PORT) $(SQL_INSTANCE)

# `docker exec worker alembic upgrade head` from inside the worker VM.
# Pulls DATABASE_URL from Secret Manager so the migration uses the same
# DSN Cloud Run does — no duplicate secret state.
migrate-prod:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@if [ -z "$(WORKER_INSTANCE)" ]; then echo "ERROR: WORKER_INSTANCE empty — run tf-apply first"; exit 1; fi
	gcloud compute ssh $(WORKER_INSTANCE) --zone=$(WORKER_ZONE) --tunnel-through-iap \
	    --project=$(GCP_PROJECT_ID) \
	    --command='set -e; \
	      DB_URL=$$(gcloud secrets versions access latest \
	        --secret=autointel-production-database-url --project=$(GCP_PROJECT_ID)); \
	      sudo docker exec -e PYTHONPATH=/app -e DATABASE_URL="$$DB_URL" \
	        worker alembic upgrade head'

# Seed an admin user. Pass EMAIL=tech@example.com.
seed-admin-prod:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@if [ -z "$(WORKER_INSTANCE)" ]; then echo "ERROR: WORKER_INSTANCE empty — run tf-apply first"; exit 1; fi
	@if [ -z "$(EMAIL)" ]; then echo "ERROR: pass EMAIL=admin@example.com"; exit 1; fi
	gcloud compute ssh $(WORKER_INSTANCE) --zone=$(WORKER_ZONE) --tunnel-through-iap \
	    --project=$(GCP_PROJECT_ID) \
	    --command='set -e; \
	      ADMIN_PW=$$(gcloud secrets versions access latest \
	        --secret=autointel-production-auth-admin-seed-password --project=$(GCP_PROJECT_ID)); \
	      sudo docker exec -e PYTHONPATH=/app -e AUTH_ADMIN_SEED_PASSWORD="$$ADMIN_PW" \
	        worker python -m app.modules.auth.cli create-user \
	        --email "$(EMAIL)" --superuser'

# (legacy laptop-side seed retained for reference — only useful if the DB is
# reachable via Cloud SQL Auth Proxy, which it currently is not).
seed-admin-prod-via-proxy:
	@if [ -z "$(GCP_PROJECT_ID)" ]; then echo "ERROR: GCP_PROJECT_ID unset"; exit 1; fi
	@if [ -z "$(EMAIL)" ]; then echo "ERROR: pass EMAIL=admin@example.com"; exit 1; fi
	@DB_URL_REMOTE=$$(gcloud secrets versions access latest \
	    --secret=autointel-production-database-url --project=$(GCP_PROJECT_ID)); \
	DB_URL_LOCAL=$$(echo "$$DB_URL_REMOTE" | sed -E 's#@[0-9.]+:5432/#@127.0.0.1:$(SQL_PROXY_PORT)/#'); \
	ADMIN_PW=$$(gcloud secrets versions access latest \
	    --secret=autointel-production-auth-admin-seed-password --project=$(GCP_PROJECT_ID)); \
	cd backend && DATABASE_URL="$$DB_URL_LOCAL" \
	    POSTGRES_PASSWORD=ignored \
	    AUTH_ADMIN_SEED_PASSWORD="$$ADMIN_PW" \
	    AUTH_SESSION_SECRET=unused-cli-only \
	    REDIS_HOST=localhost REDIS_PASSWORD=unused REDIS_URL=redis://localhost \
	    ENVIRONMENT=local _PYDANTIC_SETTINGS_DISABLE_ENV_FILE=1 \
	    uv run python -m app.modules.auth.cli create-user \
	    --email "$(EMAIL)" --superuser

# ===== Worker VM admin =====
WORKER_INSTANCE = $(shell cd $(TF_DIR) && terraform output -raw gce_worker_instance_name 2>/dev/null)
WORKER_ZONE ?= europe-west4-a

worker-ssh:
	@if [ -z "$(WORKER_INSTANCE)" ]; then echo "ERROR: WORKER_INSTANCE empty — run tf-apply first"; exit 1; fi
	gcloud compute ssh $(WORKER_INSTANCE) --zone $(WORKER_ZONE) --tunnel-through-iap

worker-logs:
	@if [ -z "$(WORKER_INSTANCE)" ]; then echo "ERROR: WORKER_INSTANCE empty — run tf-apply first"; exit 1; fi
	@echo "==> serial console (last 200 lines)"
	gcloud compute instances get-serial-port-output $(WORKER_INSTANCE) --zone $(WORKER_ZONE) | tail -200
