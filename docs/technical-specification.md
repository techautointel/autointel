# Autointel — Technical Specification

**Project:** Autointel (formerly "Girena Duomenys") — open-data analytics platform for the Lithuanian transport sector
**Contract:** Project No. 02-045-K-0031, UAB "Girena"
**Timeline:** 2024-10-01 → 2026-03-31
**Status:** Active development;

---

## Table of contents

1. Executive summary
2. Business context and goals
3. Solution overview
4. System architecture
5. Bounded contexts and modules
6. Functional specifications
7. Data model and database structure
8. Data ingestion pipeline
9. Background processing
10. AI subsystem
11. REST API surface
12. Frontend application
13. Authentication, authorization and session management
14. Technology stack
15. Deployment topology and infrastructure
16. Security, privacy and GDPR compliance
17. Observability and operations
18. Quality assurance and testing
19. Development workflow and governance
20. Appendix A — Architecture Decision Records (ADRs)
21. Appendix B — Feature backlog index
22. Appendix C — Glossary

---

## 1. Executive summary

Autointel is a multi-tenant web platform that ingests Regitra's Lithuanian vehicle-registry open data, persists it in a versioned analytical store, and surfaces it through interactive dashboards, an AI-driven recommendation engine, and a REST API. The platform helps small and medium transport-sector enterprises (SMEs) — workshops, fleet operators, parts distributors and logistics companies — answer three classes of question:

1. **Descriptive** — the current Lithuanian fleet broken down by category, fuel, owner type, region.
2. **Diagnostic** — segment drill-downs by brand, model, year, region; age × mileage cohorts; import-origin patterns.
3. **Prescriptive** — parts-demand forecasts per region × time horizon, stocking recommendations, anomaly alerts, natural-language insights.

The system is built as a modular monolith on FastAPI + PostgreSQL with a React + TypeScript frontend, a Celery worker for background jobs, Redis for cache and job-broker, and a Vertex AI / Gemini Pro integration for the AI features. It is deployed to Google Cloud Platform (Cloud Run for the API, a single Compute Engine VM for Celery + Redis, Cloud SQL for Postgres, all in `europe-west4`). Infrastructure is reproducible via Terraform; runtime secrets live in GCP Secret Manager; observability is split between Sentry (errors) and Logfire (tracing + structured logs).

The platform is engineered to a "spec-driven, agent-implemented" workflow: every feature is captured as an EARS-lite specification, broken into ordered tasks with explicit boundaries and acceptance checks, implemented under a TDD gate, and reviewed by a separate code-reviewer pass before tasks are accepted. Every architectural decision that affects more than one feature is captured as a numbered ADR (29 to date).

---

## 2. Business context and goals

### 2.1 Problem statement

The Lithuanian transport sector lacks an affordable analytics tool that turns the publicly available Regitra vehicle-registry open data into operational insight. Three core pain points motivate the project:

| Pain point | Impact |
|---|---|
| **Demand visibility gap.** SMEs lack timely insight into which vehicle models dominate the regional fleet and which parts are most likely to be needed where. | Inventory mis-allocation and stock-outs. |
| **Reactive supply chains.** Without aggregated registry data, SMEs cannot anticipate parts demand and have to react to breakdowns rather than plan for them. | Vehicle off-road time and avoidable downtime. |
| **No analytics tooling.** SMEs cannot afford enterprise BI platforms, and no off-the-shelf product turns the Regitra registry into a queryable analytical surface for this sector. | Inability to leverage publicly available data. |

### 2.2 Target users

* **Primary:** Lithuanian transport-sector SMEs — workshops, fleet operators, spare-parts distributors, logistics companies.
* **Secondary:** UAB Girena's own internal operations.
* **Out of scope:** B2C consumers and large enterprises with existing ERP/BI infrastructure.

### 2.3 Contractual deliverables (frozen scope)

Five core feature groups are mandated by the grant contract:

| # | Deliverable | Definition of done |
|---|---|---|
| F1 | **Data aggregation** | Ingest Regitra's vehicle-registry open data (the primary signal) published on data.gov.lt, plus the complementary open-data feeds named in the contract; per-record source provenance via versioned snapshots. |
| F2 | **Advanced analytics & forecasting** | At least one ML/AI model in production producing parts-demand forecasts per region × horizon; trend detection on registrations. |
| F3 | **Visualization & reporting** | Interactive dashboards (chart + map + table); pre-built report templates. |
| F4 | **Recommendation engine** | Auto-generated recommendation surfaces (parts to stock, suggested quantities, cited sources). |
| F5 | **System integration** | REST API surface for third-party integration; user auth; rate-limited. |

---

## 3. Solution overview

Autointel is a single-page web application backed by a REST API and a relational analytical store. The user logs in, lands on a dashboard surface, and navigates between five categories of view:

1. **Fleet Overview** — national-level totals and KPIs.
2. **Brand & Model explorer** — drill-down into specific manufacturers and models.
3. **Regional analysis** — county and municipality-level distributions on a choropleth map.
4. **Fuel & Emissions** — fuel-type mix, EV/hybrid adoption trend, Euro-emission-standard distribution.
5. **Vehicle age & mileage** — age histograms, mileage distributions, age × mileage scatter/heatmap per segment.
6. **Import origins** — country-of-origin distribution and brand × origin matrix.
7. **Parts demand panel** — per-region, per-part forecast horizons (3 / 6 / 12 months) with confidence intervals.
8. **AI fleet chat** — natural-language conversational interface that streams answers from a Pydantic-AI agent backed by Gemini Pro.

In addition to the dashboard surfaces, the platform exposes:

* a **Fleet Database** view (tabular browse + powerful multi-filter modal) for free-form data exploration,
* a **Settings** page for per-user preferences (JSONB-backed),
* and a **REST API** that returns the same data driving the UI, suitable for third-party integration.

Behind the scenes a **Celery worker** runs scheduled and on-demand background jobs: CSV ingest finalize hooks, parts-demand materialization refreshes, and AI knowledge-base prefetches.

Every dashboard surface is computed against a single point-in-time fleet snapshot identified by `snapshot_date`; the snapshot picker lives at the top of every dashboard. All numerical values are computed deterministically in SQL — the AI never produces numbers, only narrative.

---

## 4. System architecture

### 4.1 Architectural style

Autointel is a **modular monolith** on the backend (Python 3.12 + FastAPI) and a **single-page application** on the frontend (React 18 + TypeScript + Vite). The "modular monolith" choice (ADR-0003) was made deliberately to avoid microservice operational overhead while still enforcing clean module boundaries; each bounded context (auth, ingestion, vehicles, analytics, recommendations, parts, settings) lives in its own Python package under `backend/app/modules/<context>/` and exposes a `routes`, `models`, `schemas`, `services` quadruple.

### 4.2 Logical component diagram

```
                ┌──────────────────────────────────────────┐
                │         End user (browser, SPA)          │
                └───────────────────┬──────────────────────┘
                                    │  HTTPS, session cookie
                                    ▼
   ┌───────────────────────────────────────────────────────┐
   │  React 18 SPA  (Vite, TypeScript, Chakra UI v3,       │
   │  TanStack Router, openapi-ts client, Recharts)        │
   └───────────────────┬───────────────────────────────────┘
                       │  REST + NDJSON streaming
                       ▼
   ┌───────────────────────────────────────────────────────┐
   │  FastAPI app on Cloud Run (europe-west4)              │
   │  - modules/auth        (fastapi-users + sessions)     │
   │  - modules/ingestion   (CSV stream, validation)       │
   │  - modules/vehicles    (snapshots, lookups)           │
   │  - modules/analytics   (dashboard SQL aggregations)   │
   │  - modules/parts       (catalog, schedule, demand)    │
   │  - modules/recommendations (chat, narrative)          │
   │  - modules/settings    (per-user JSONB prefs)         │
   │  - core/ (config, db, deps, exceptions, logging)      │
   └────┬────────────────┬────────────────┬────────────────┘
        │                │                │
        ▼                ▼                ▼
   ┌─────────┐   ┌──────────────┐   ┌──────────────────┐
   │Postgres │   │ Redis 7      │   │ Vertex AI        │
   │ 16      │   │ - cache      │   │  (Gemini Pro)    │
   │(Cloud   │   │ - Celery     │   │  (ADC auth)      │
   │ SQL)    │   │   broker     │   └──────────────────┘
   └─────────┘   │ - Celery     │
                 │   results    │
                 └──────┬───────┘
                        │
                        ▼
                 ┌─────────────────────────────────────┐
                 │ Celery worker on Compute Engine VM  │
                 │ - ingest finalize hooks             │
                 │ - parts_demand_estimate refresh     │
                 │ - Gemini knowledge-base prefetch    │
                 └─────────────────────────────────────┘
```

### 4.3 Process boundaries and trust zones

| Process | Trust | Description |
|---|---|---|
| **SPA (browser)** | untrusted | Receives session cookie; never sees secrets. |
| **FastAPI (Cloud Run)** | trusted | Auto-scales 0..N; stateless request-handlers; talks to Postgres + Redis + Vertex AI. |
| **Celery worker (GCE VM)** | trusted | Single-instance long-lived process; co-located with Redis on the same VM. |
| **Cloud SQL Postgres** | trusted | Private IP within the VPC; only API and worker connect. |
| **Vertex AI** | trusted external | Application Default Credentials; only the API and worker call it. |
| **GCP Secret Manager** | trusted external | Runtime secrets injected as env vars at container start. |

### 4.4 Request flow (typical dashboard query)

1. The user opens a dashboard route. TanStack Router resolves the route, the page component reads URL search params (snapshot date, filters), and the openapi-ts-generated client calls a `/api/v1/...` endpoint.
2. FastAPI middleware authenticates the request via the session cookie (looks up the token in `session_tokens`, hydrates the user, attaches to request state).
3. The route handler runs a SQL query against Postgres via SQLAlchemy 2.x (async session), with an optional Redis cache wrapper (key = endpoint + filter hash + snapshot_date).
4. The result is serialized via Pydantic to JSON and returned. Sentry captures any exception; Logfire records the trace.
5. The frontend renders a Chakra UI card with a Recharts chart (bar / pie / line / scatter / treemap depending on the surface).

### 4.5 Background-job flow (parts-demand refresh)

1. A new fleet snapshot finishes ingesting; the ingestion service emits a `snapshot_ready(snapshot_date)` signal at the end of the import transaction.
2. Celery picks up `refresh_parts_demand_estimate(snapshot_date)`. The task acquires a Postgres advisory lock on `(snapshot_date)` to prevent concurrent refreshes.
3. Within a single transaction the task `DELETE`s any rows in `parts_demand_estimate` for that `snapshot_date`, then runs the deterministic SQL that joins `vehicle_snapshots` × `service_schedule` × `parts_catalog` to compute per-bucket eligibility and projection counts. Result rows are bulk-inserted.
4. The cache namespace `dashboard:<snapshot_date>:*` is invalidated in Redis.
5. Failure → row inserted in `import_log` with `status='failed'` + `error_summary`; alert raised in Sentry.

---

## 5. Bounded contexts and modules

The backend codebase is organized under `backend/app/modules/<context>/{routes,models,schemas,services}.py`. Each module is a bounded context with no cross-module imports of internal services — they communicate only via well-typed Pydantic schemas exported in `schemas.py`. Cross-cutting concerns live under `backend/app/core/` (`config.py`, `db.py`, `deps.py`, `exceptions.py`, `logging.py`).

### 5.1 Auth (`modules/auth`)

Owns user identity, password hashing, session-cookie issuance. Built on `fastapi-users` (ADR-0014) with Argon2id via pwdlib (ADR-0019). Sessions are stored in Postgres via fastapi-users' `DatabaseStrategy` (ADR-0018) — the original Redis design (ADR-0007) was superseded once we adopted fastapi-users because its DatabaseStrategy made Postgres the simpler durable store. CLI command `python -m app.modules.auth.cli create-user` provisions admin users (no self-registration at MVP).

Tables owned: `users`, `session_tokens`.

### 5.2 Ingestion (`modules/ingestion`)

Owns the stream-CSV-into-Postgres pipeline. Reads a 1 GB CSV (~2.4 M rows) in chunks, normalizes 3 publisher metadata typos (`INDIVIDUAL_PATVIRTINIMO_NR`, `DARBINIS_TURIS`, `GALIOJIMO_LAIK`), maps 13 low-cardinality enum columns to lookup-table FK ids, computes 6 derived columns (vehicle age + source, fuel category + source, years on LT roads, imported-as-used flag), stamps the soft identity hash for cross-snapshot vehicle tracking (REQ-13), and bulk-inserts with `INSERT ... ON CONFLICT (snapshot_date, row_hash) DO NOTHING` for idempotent re-ingest. Every run logs an `import_log` row with start / finish timestamps and counters.

Tables owned: none (writes through `vehicles` models).

### 5.3 Vehicles (`modules/vehicles`)

Owns the fact table `vehicle_snapshots`, the 13 lookup tables, and the per-ingest audit table `import_log`. Provides catalog endpoints (list of available `snapshot_date`s, lookup tables, distinct values for filterable columns) and exposes the read-side primitives that the analytics module composes into dashboard queries.

Tables owned: `vehicle_snapshots`, `import_log`, plus 13 lookup tables (`apskritis`, `degalai`, `degalu_rezimas`, `kategorija_klase`, `vairas_desineje`, `dae_statusas`, `vald_tipas`, `pavaru_dezes_tipas`, `uzbaigtumo_pakopa`, `hibridines_tp_kategorija`, `elektrine_tp`, `spec_kodas`, `vald_gim_dat_int`).

### 5.4 Analytics (`modules/analytics`)

Pure read-side module that translates dashboard requests into SQL aggregations against `vehicle_snapshots` (joined with the relevant lookup tables). Each dashboard surface — fleet-overview KPIs, regional choropleth, fuel mix, age × mileage heatmap, brand/model rankings, import-origin distribution — has a dedicated service function. Results are cached in Redis with a key derived from `(endpoint, filters_hash, snapshot_date)` and a 24-hour TTL, invalidated on snapshot ingest.

Tables owned: none (read-only).

### 5.5 Parts (`modules/parts`)

Owns the parts-demand subsystem (ADR-0029). Three tables:

* `parts_catalog` — 15-row reference (10 consumables + 5 wear items) with stable `display_order`.
* `service_schedule` — manually-curated service-interval matrix (~450 rows: 10 brands × 1 model × 3 year-bands × 15 parts). Rows can be sourced from `manual` (Phase 1), `gemini` (Phase 2 LLM-prefetched), or `manual_override` (Phase 5 admin override). Source-precedence rule: `manual_override > manual > gemini`, enforced because the composite PK does **not** include `source`.
* `parts_demand_estimate` — materialized fact table, refreshed by the Celery task after each ingest finalize. One row per `(snapshot_date, marke, komercinis_pav, region_code, part_id)` with `eligible_now`, `projected_3mo / 6mo / 12mo`, and 80 % confidence-interval bounds.

The dashboard reads only `parts_demand_estimate`. The LLM is never on the dashboard render path and never produces numbers.

Tables owned: `parts_catalog`, `service_schedule`, `parts_demand_estimate`.

### 5.6 Recommendations (`modules/recommendations`)

Houses the AI fleet-chat agent and the narrative-generation endpoints. The agent is built on Pydantic AI (ADR-0024), authenticates to Vertex AI via Application Default Credentials, streams NDJSON tool-call events to the frontend over HTTP. Tools exposed to the agent are typed Python functions that wrap the analytics-module read services — the agent can ask "show me the fuel mix in Vilnius county for snapshot 2026-04-01" and receive deterministic JSON it then summarizes.

Tables owned: none (read-only).

### 5.7 Settings (`modules/settings`)

Per-user, 0..1 preferences blob in JSONB. The blob always carries `{"version": 1, ...}` so future schema migrations can detect and lazily upgrade older payloads. PK is `user_id` with FK + `ON DELETE CASCADE` to `users.id`.

Tables owned: `user_settings`.

### 5.8 Core (`app/core`)

Cross-cutting only: `config.py` (pydantic-settings, `.env` + GCP Secret Manager), `db.py` (async SQLAlchemy engine, declarative `Base`), `deps.py` (FastAPI dependency providers — db session, current user, redis client), `exceptions.py` (typed application exceptions + handlers), `logging.py` (Logfire wiring + Sentry breadcrumbs).

---

## 6. Functional specifications

This section enumerates the user-facing functionalities currently shipped or in-flight. Each block follows the same shape: **purpose · trigger · inputs · behaviour · outputs · acceptance**.

### 6.1 Authentication (AUTH-1, AUTH-2)

* **Purpose:** restrict platform access to provisioned users.
* **Trigger:** user opens any non-public route.
* **Inputs:** email + password on `/login`.
* **Behaviour:** On submit, the SPA POSTs `/api/v1/auth/login`. Backend looks up the user in `users` (case-insensitive email), verifies the Argon2id password hash, mints a session token, persists it in `session_tokens` with `user_id`, and returns it as a `Set-Cookie: session_token=...; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=...` header. Subsequent requests carry the cookie automatically. Logout deletes the row from `session_tokens`. There is no self-registration; admins use the CLI `python -m app.modules.auth.cli create-user --email ... [--superuser]`.
* **Outputs:** session cookie; `current_user` available in every authenticated handler.
* **Acceptance:** unauthenticated access to `/api/v1/*` (except `/login`, `/health`) returns HTTP 401; brute-force protection via per-IP rate limit on `/login`.

### 6.2 Fleet Database (data browse)

* **Purpose:** allow users to explore the ~2.4 M-row fact table with arbitrary filters and column visibility.
* **Trigger:** user navigates to `/fleet-database`.
* **Inputs:** filter modal collects criteria across all 80 `vehicle_snapshots` columns (drop-downs for lookup-FK columns, ranges for numeric columns, date pickers for date columns, free-text for high-cardinality strings); URL-encoded `FilterSpec` (ADR-0026) preserves shareable links.
* **Behaviour:** the filter spec is decoded server-side, bound to a parameterized SQLAlchemy query, paginated (page size 50), executed against the chosen `snapshot_date`. Active filters show as chips above the table; clicking a chip removes that filter.
* **Outputs:** paginated JSON response `{rows, total_count, columns}`; CSV export endpoint streams the full result without pagination.
* **Acceptance:** every dashboard filter UI uses the canonical FilterModal pattern; cold latency on a 2.4 M-row snapshot is under 600 ms thanks to composite indexes (see § 7.5).

### 6.3 Fleet Overview dashboard (DB-1)

* **Purpose:** national-level KPI deck for at-a-glance fleet sizing.
* **Trigger:** user navigates to `/dashboard/fleet-overview`.
* **Inputs:** `snapshot_date`; optional filters (category, fuel, owner type, region).
* **Behaviour:** server runs five aggregations in parallel and returns: total active vehicles, owner-type split (private/legal), category breakdown (M1/N1/O/L…), top 10 brands, vehicle-age histogram. KPI tiles are formatted with `Intl.NumberFormat("en-US")` and tabular numerals.
* **Outputs:** Chakra UI card grid with Recharts visualizations; one chart per row at full width (ADR-0027).
* **Acceptance:** loads in ≤ 3 seconds on standard broadband; AA contrast on all text; no horizontal scroll on a 1280-px viewport.

### 6.4 Brand & Model explorer (DB-2)

* **Purpose:** identify dominant brands / models per region or fuel class.
* **Trigger:** user navigates to `/dashboard/brand-model`.
* **Inputs:** `snapshot_date`; optional filter spec; `top_n` (default 20).
* **Behaviour:** ranks brands by registration count; selecting a brand drills down to that brand's top models. Composite index `ix_vehicle_snapshots_snap_marke_model` on `(snapshot_date, marke, komercinis_pav)` flips both queries to Index-Only Scans (cold latency 119 ms / 283 ms on 2.33 M rows after EXPLAIN-ANALYZE-driven tuning).
* **Outputs:** ranked bar chart + drill-down panel.
* **Acceptance:** filters interoperate with the FilterModal; URL is shareable.

### 6.5 Regional dashboard (DB-3)

* **Purpose:** geographic distribution at county and municipality grain.
* **Trigger:** user navigates to `/dashboard/regional`.
* **Inputs:** `snapshot_date`; optional filter spec; granularity toggle (apskritis vs savivaldybė; default apskritis per roadmap §6 #12).
* **Behaviour:** chloropleth-style choropleth visualization using county-level boundary data; clicking a county drills down to its municipalities. Numerical values are pure SQL aggregations.
* **Outputs:** map widget + ranked table.
* **Acceptance:** AA contrast on map labels; tooltip readable at viewport widths ≥ 1280 px.

### 6.6 Fuel & Emissions (DB-4)

* **Purpose:** powertrain distribution and environmental impact.
* **Trigger:** user navigates to `/dashboard/fuel-emissions`.
* **Inputs:** `snapshot_date`; optional filter spec.
* **Behaviour:** computes fuel-type pie (uses derived `fuel_category` column with 8-bucket whitelist: `no_engine`, `electric`, `hybrid`, `diesel`, `petrol`, `petrol_gas`, `ice_unspecified`, `unknown`); EV/hybrid adoption trend by registration year; Euro emission-standard distribution; CO₂ histogram.
* **Outputs:** four chart cards in a vertical stack.
* **Acceptance:** the precedence ladder for `fuel_category` (recorded in `fuel_category_source`) means no row is double-counted.

### 6.7 Vehicle age & mileage (DB-5)

* **Purpose:** age and wear cohorts — foundation for parts-demand inference.
* **Trigger:** user navigates to `/dashboard/age-mileage`.
* **Inputs:** `snapshot_date`; optional filter spec.
* **Behaviour:** computes age histogram (bucketed years from `vehicle_age_years` derived column with fallback ladder `gamybos_metai > pirm_reg_data > pirm_reg_data_lt`); mileage histogram (`rida` field); age × mileage scatter / heatmap. The fallback source is recorded in `vehicle_age_years_source` so AI-1 can train only on `gamybos_metai`-derived ages if precision matters.
* **Outputs:** three chart cards.
* **Acceptance:** dashboards display the precision footnote when fallback rows are present in the result.

### 6.8 Import origins (DB-6)

* **Purpose:** answer "where do Lithuania's vehicles come from?".
* **Trigger:** user navigates to `/dashboard/import-origins`.
* **Inputs:** `snapshot_date`; optional filter spec.
* **Behaviour:** ranks `kilmes_salis` codes with country-name resolution; shows brand × origin matrix as a treemap; trend line of imports per year using `pirm_reg_data_lt`.
* **Outputs:** ranked table + treemap.
* **Acceptance:** "domestic" bucket is computed from the registration-date signals per ADR-0025 (not from country code, which is unreliable for in-country first-registrations).

### 6.9 Parts Demand panel

* **Purpose:** show "X thousand vehicles in region Y are eligible for part Z in the next 3 / 6 / 12 months".
* **Trigger:** user navigates to `/dashboard/parts-demand`.
* **Inputs:** `snapshot_date`; optional region, brand, model, part-category filters.
* **Behaviour:** reads pre-materialized `parts_demand_estimate` rows (refreshed by Celery after each ingest finalize). Confidence bounds (10th / 90th percentile of cohort annual km rate) are pre-computed; the dashboard never runs a forecast at request time. The AI panel calls Gemini for a narrative summary of the displayed numbers, but the numbers themselves are deterministic.
* **Outputs:** ranked parts list, projected counts, confidence bands, narrative summary.
* **Acceptance:** dashboard render does not depend on Gemini availability; if Gemini fails the narrative section degrades gracefully to a templated summary.

### 6.10 AI Fleet Chat

* **Purpose:** natural-language exploration interface — "how many EVs in Kaunas county older than 5 years?".
* **Trigger:** user opens the chat slide-over from the dashboard header.
* **Inputs:** free-text user message.
* **Behaviour:** message is sent to `/api/v1/chat/stream`, which spins up a Pydantic-AI agent with Gemini Pro as the model and a typed tool-set (`get_fleet_overview`, `get_brand_ranking`, `get_regional_breakdown`, `get_age_cohort`, `get_parts_demand`, …). The agent reasons, calls tools, and streams NDJSON events (`tool_call`, `tool_result`, `message_delta`, `done`) back to the SPA. Each tool wraps a deterministic SQL query — the agent cannot fabricate numbers.
* **Outputs:** streaming chat UI with tool-call inline display and a final natural-language answer.
* **Acceptance:** every numeric claim in the answer is traceable to a tool call; failure modes (Gemini down, SQL timeout) surface as user-readable errors, not silent hallucinations.

### 6.11 Settings

* **Purpose:** per-user preferences (language, default snapshot_date, default filters, …).
* **Trigger:** user opens `/settings`.
* **Inputs:** form fields.
* **Behaviour:** PUT to `/api/v1/settings` writes the JSONB blob (with `version: 1` envelope); reads come from the cached profile on the request.
* **Outputs:** persisted preferences, applied on next page load.

### 6.12 Settings — admin override of parts schedule (Phase 5)

* **Purpose:** allow an admin to override an LLM- or manually-curated row in `service_schedule`.
* **Behaviour:** admin opens a modal, edits `interval_km` / `interval_years` / `source_confidence`, the change writes a row with `source='manual_override'`. Reading code applies the precedence rule.

### 6.13 Public landing page

* **Purpose:** EU communication & visibility (contractual requirement, Feature 8 in scope).
* **Behaviour:** static SPA at the root domain with project description, problem statement, planned activities, results, EU funding acknowledgment, and the EU emblem ("Bendrai finansuoja Europos Sąjunga"). Lithuanian and English variants. Served as a static container on Cloud Run.

---

## 7. Data model and database structure

### 7.1 Storage technology

PostgreSQL 16 is the single system of record (ADR-0001, ADR-0013 — Postgres-only data store policy). All persistent state — users, sessions, fleet snapshots, lookup tables, parts catalog, demand materialization, settings — lives in Postgres. Redis is used purely as cache + Celery broker (ADR-0009), never as authoritative storage.

### 7.2 Schema overview (19 tables, 4 bounded contexts)

| Module | Table | Purpose |
|---|---|---|
| auth | `users` | User accounts (UUID PK, email UK, Argon2id password hash) |
| auth | `session_tokens` | Active session cookies; FK to users with cascade delete |
| settings | `user_settings` | Per-user JSONB preferences blob; PK = FK = users.id |
| vehicles | `vehicle_snapshots` | ~2.4 M-row fact table per snapshot; composite PK `(snapshot_date, row_hash)`; 80 columns |
| vehicles | `import_log` | One audit row per ingest run (status: running/succeeded/failed) |
| vehicles | `apskritis` | Lookup: county codes |
| vehicles | `degalai` | Lookup: fuel type |
| vehicles | `degalu_rezimas` | Lookup: fuel mode |
| vehicles | `kategorija_klase` | Lookup: vehicle category (M1/N1/O…) |
| vehicles | `vairas_desineje` | Lookup: right-hand-drive flag |
| vehicles | `dae_statusas` | Lookup: in-traffic status (T/N) |
| vehicles | `vald_tipas` | Lookup: holder type (private/legal) |
| vehicles | `pavaru_dezes_tipas` | Lookup: gearbox type |
| vehicles | `uzbaigtumo_pakopa` | Lookup: completion stage |
| vehicles | `hibridines_tp_kategorija` | Lookup: hybrid sub-category |
| vehicles | `elektrine_tp` | Lookup: pure-electric flag |
| vehicles | `spec_kodas` | Lookup: special-purpose code |
| vehicles | `vald_gim_dat_int` | Lookup: holder-DOB band |
| parts | `parts_catalog` | 15-row catalog of tracked parts (10 consumables + 5 wear) |
| parts | `service_schedule` | ~450-row manually-curated service-interval matrix |
| parts | `parts_demand_estimate` | Materialized demand fact, refreshed per ingest finalize |

All 13 lookup tables share the identical 5-column shape: `id (PK) · code (UK) · description_en · description_lt · sort_order`.

### 7.3 The `vehicle_snapshots` fact table (80 columns)

* **Composite PK** `(snapshot_date, row_hash)` with `INSERT ... ON CONFLICT DO NOTHING` for idempotent re-ingest.
* **2 metadata columns:** `snapshot_date` (Date), `row_hash` (32-byte SHA-256, raw).
* **3 identity columns:** `soft_identity_hash` (32-byte SHA-256), `is_anonymized` (Bool), `soft_identity_collision_count` (Int) — see § 7.4 below.
* **13 nullable lookup-FK Integer columns** — one per lookup table (apskritis_id, degalai_id, …, vald_gim_dat_int_id).
* **6 derived columns** computed at ingest time:
  * `vehicle_age_years` (Int) and `vehicle_age_years_source` (Text, whitelist `{gamybos_metai, pirm_reg_data, pirm_reg_data_lt, NULL}`) — fallback ladder per ADR-0028.
  * `fuel_category` (Text, 8-bucket whitelist) and `fuel_category_source` (Text, 6-source whitelist) — precedence ladder fed by `kategorija_klase, elektrine_tp, galia_elektr, hibridines_tp_kategorija, degalai, darbinis_turis`.
  * `years_on_lt_roads` (Int) — derived from `pirm_reg_data_lt`.
  * `imported_as_used` (Bool) — derived from comparing first-LT-registration with first-ever-registration.
* **22 high-cardinality String columns** — the verbatim publisher fields (marke, komercinis_pav, gamintojo_pav, …, savivaldybe). Three columns use the data-file spelling (typos preserved for compatibility): `individual_patvirtinimo_nr`, `darbinis_turis`, `galiojimo_laik`.
* **24 BigInteger columns** — masses, volumes, speeds, mileages, years (BigInteger to tolerate publisher outliers, e.g. an 18 M-kg `MAKS_MASE` row).
* **6 Float columns** — fractional measurements (electric power, CO₂ savings, electric energy consumption, range, power-to-mass ratio).
* **4 Date columns** — first registration, first LT registration, expiry, last operation.

Whitelists for derived `*_source` columns are enforced at the Python layer (no Postgres `ENUM`) to keep migrations cheap when the precedence ladder evolves.

### 7.4 Cross-snapshot vehicle tracking (REQ-13)

The publisher's privacy rule replaces identifying fields with the literal string "Nuasmeninta" when a `(MARKE, KOMERCINIS_PAV, SAVIVALDYBE, VALD_TIPAS=Fizinis)` 4-tuple matches a single vehicle in a snapshot. This means there is no stable per-vehicle PK across snapshots — vehicle identity is compositive and lossy by design.

To enable approximate cross-snapshot tracking (e.g. "this row in March is probably the same vehicle as that row in January"), every row carries a `soft_identity_hash`: a SHA-256 of a stable 9-tuple of rarely-anonymized fields. After bulk-insert, a second-pass UPDATE counts collisions per `(soft_identity_hash, snapshot_date)` and records the count in `soft_identity_collision_count`. A composite index `(soft_identity_hash, snapshot_date)` makes the second pass run in O(N) instead of O(N²).

Aggregations always include "Nuasmeninta" rows (the row count is true). Row-level views display the literal "Nuasmeninta" string. Drill-downs that would expose an underlying vehicle are suppressed.

### 7.5 Index strategy

The full index set for `vehicle_snapshots` is declared on the ORM (so test-container fixtures pick them up automatically via `Base.metadata.create_all`) and mirrored in Alembic migrations:

| Index | Purpose |
|---|---|
| `pk_vehicle_snapshots` | Composite PK `(snapshot_date, row_hash)`. |
| `ix_vehicle_snapshots_soft_id_snap` | `(soft_identity_hash, snapshot_date)` for collision-count UPDATE. |
| `ix_vehicle_snapshots_snapshot_date` | Range scans by snapshot. |
| `ix_vehicle_snapshots_snap_kategorija_klase` | Category breakdown. |
| `ix_vehicle_snapshots_snap_apskritis` | County breakdown. |
| `ix_vehicle_snapshots_snap_degalai` | Fuel breakdown. |
| `ix_vehicle_snapshots_snap_vald_tipas` | Owner-type breakdown. |
| `ix_vehicle_snapshots_gamybos_metai` | Year histograms. |
| `ix_vehicle_snapshots_pirm_reg_data_lt` | LT-registration trend. |
| `ix_vehicle_snapshots_snap_marke` | Top-brands ranking — flips Parallel Seq Scan to Index-Only Scan. |
| `ix_vehicle_snapshots_snap_marke_model` | Top-models drill-down — same effect. |

Indexes on `parts_demand_estimate`:

| Index | Purpose |
|---|---|
| `pk_parts_demand_estimate` | Composite PK `(snapshot_date, marke, komercinis_pav, region_code, part_id)`. |
| `ix_parts_demand_estimate_snap_part` | Per-snapshot, per-part queries. |
| `ix_parts_demand_estimate_snap_region_part` | Per-region, per-part. |
| `ix_parts_demand_estimate_snap_marke_part` | Per-brand, per-part. |

### 7.6 Migrations

Schema changes ship as Alembic migrations under `backend/alembic/versions/`. Migrations are reversible and idempotent (`upgrade head → downgrade -1 → upgrade head` produces byte-identical state). Migrations are human-gated by default in the autonomous loop because they are destructive on a populated database; in interactive sessions an authorized user may apply them directly.

### 7.7 Foreign-key cardinalities

| Relationship | Cardinality | On delete |
|---|---|---|
| `users` ←→ `session_tokens.user_id` | 1 : N | CASCADE |
| `users` ←→ `user_settings.user_id` | 1 : 0..1 (PK = FK) | CASCADE |
| `apskritis…vald_gim_dat_int` ←→ `vehicle_snapshots.{lookup}_id` | 1 : N | restricted (deletes blocked while referenced) |
| `parts_catalog` ←→ `service_schedule.part_id` | 1 : N | restricted |
| `parts_catalog` ←→ `parts_demand_estimate.part_id` | 1 : N | restricted |

---

## 8. Data ingestion pipeline

### 8.1 Source datasets

The platform's **primary** analytical signal is Regitra's vehicle-registry open data, published on the Lithuanian Open Data Portal (data.gov.lt). The contract additionally identifies a set of complementary open-data feeds that the ingestion layer is designed to incorporate:

| Source | Reference | Role |
|---|---|---|
| **Registered road vehicles (TP parko duomenys)** | data.gov.lt/datasets/1211 | **Primary signal** — Regitra national vehicle registry; drives every dashboard and the parts-demand forecast |
| Vehicles registered to legal entities | data.gov.lt/datasets/1212 | Corporate-fleet enrichment of the primary registry |
| Traffic intensity counters | data.gov.lt/datasets/1249 | Road-usage signal |
| EV charging stations | data.gov.lt/datasets/1854 | EV-infrastructure signal |
| Atviri Lietuvos finansai | ataskaitos.lietuvosfinansai.lt | Sector revenue context |
| Statistics Lithuania (OSP) | open-data-ls-osp-sdg.hub.arcgis.com | Regional economic context |
| EU Open Data Portal | data.europa.eu | Cross-border benchmarking |

Regitra's TP registry (1211) is the canonical national vehicle dataset in machine-readable form and provides the full structural surface — make, model, year, fuel type, county, municipality, owner type, mileage, registration history — that powers every dashboard and the parts-demand forecast. **It is the most important data source on the platform.** The other feeds contribute supplementary context around it.

### 8.2 The TP CSV pipeline (the primary signal)

Source file: `Atviri_TP_parko_duomenys.csv`, ~1 GB, ~2.4 M rows, 69 source columns, UTF-8 with BOM, comma-separated, double-quoted fields.

Pipeline steps (executed by the ingestion service, triggered manually or on a Celery schedule):

1. **Open as a streaming reader** — never load the file into memory.
2. **Validate header** against the canonical 69-column schema; abort with descriptive error if columns are missing or reordered.
3. **For each row:**
   * Apply the 3-typo normalization (`INDIVIDUAL_PATVIRTINIMO_NR`, `DARBINIS_TURIS`, `GALIOJIMO_LAIK` use the data-file spelling).
   * Coerce types (BigInt, Float, Date, String). Malformed values become NULL; the ingest counter `row_count_skipped` increments only for hard schema-shape failures.
   * Resolve the 13 lookup-table FKs by `code` lookup; missing codes get auto-inserted on first sight (sort_order populated by insertion order, descriptions populated lazily).
   * Compute the 6 derived columns (vehicle age + source, fuel category + source, years on LT roads, imported-as-used).
   * Compute `soft_identity_hash` (SHA-256 of the 9-field stable tuple) and `is_anonymized` (any field equals `"Nuasmeninta"`).
   * Compute `row_hash` (SHA-256 of the canonicalized full row).
4. **Buffer** rows in 5 000-row chunks, flush via `INSERT ... ON CONFLICT (snapshot_date, row_hash) DO NOTHING`.
5. **Second pass** updates `soft_identity_collision_count` per `(soft_identity_hash, snapshot_date)` using a single `UPDATE ... FROM (SELECT count(*) ...) ...`.
6. **Finalize** transitions the `import_log` row from `running` → `succeeded` with row counters and `finished_at`. Emit the `snapshot_ready(snapshot_date)` signal that schedules the parts-demand refresh.

Idempotency: re-running ingest on the same file is safe — the composite PK + ON CONFLICT DO NOTHING ensures duplicate rows are silently skipped.

Failure handling: any uncaught exception flips the `import_log` row to `failed` with `error_summary` populated; partial state is rolled back inside the batch transaction.

### 8.3 Provenance

Per-record source provenance is implicit in the data model: `snapshot_date` records when the row was published, `import_log.source_file_path` records which file produced this snapshot. The grant audit can produce a complete provenance report by joining `vehicle_snapshots.snapshot_date → import_log` (snapshot-grain) and citing the `data.gov.lt/datasets/1211/` URL recorded in `source_file_path`.

---

## 9. Background processing

### 9.1 Celery + Redis

The system uses Celery 5 with Redis 7 as both broker and result backend (ADR-0008). Celery runs as a single long-lived worker on a dedicated Compute Engine VM colocated with Redis (ADR-0010); this avoids paying for a managed broker and exploits Redis' low-latency loopback access.

### 9.2 Scheduled jobs

| Job | Schedule | Purpose |
|---|---|---|
| `refresh_parts_demand_estimate(snapshot_date)` | on-demand after ingest finalize | Re-materialize `parts_demand_estimate` rows for the new snapshot. |
| `prefetch_gemini_service_schedules` | nightly | Phase 2 of parts-demand: refresh LLM-supplied `(marke, model, year_band) → schedule` rows. |
| `import_tp_csv(file_path)` | manual / cron | Trigger the TP CSV ingestion pipeline. |
| `cleanup_expired_session_tokens` | hourly | Sweep stale `session_tokens` rows. |

### 9.3 Concurrency control

Long jobs that mutate the same `(snapshot_date)` (e.g. re-running `refresh_parts_demand_estimate`) acquire a Postgres advisory lock keyed on `pg_try_advisory_lock(hashtext(snapshot_date))` to serialize execution. If the lock cannot be acquired immediately the task retries with exponential back-off.

### 9.4 Failure handling

* Tasks are retried up to 3 times with exponential back-off (10 s, 30 s, 90 s).
* On terminal failure, an `import_log` row (or task-specific log row) is written with `status='failed'` + `error_summary`, and a Sentry exception is raised.
* Logfire records the full task trace (start, args, retries, exception, traceback) for post-mortem.

---

## 10. AI subsystem

### 10.1 Architecture (ADR-0024, ADR-0029)

The AI capability is split into two complementary patterns, both anchored on **Vertex AI Gemini Pro** (Application Default Credentials locally; service-account credentials in production):

1. **LLM-as-knowledge-base** (parts-demand): Gemini supplies cached `(marke, model, 5-yr-band) → service-schedule` knowledge via structured function calling. The output is parsed into typed Pydantic objects and INSERTed into `service_schedule` with `source='gemini'`. Demand counts are then computed deterministically in SQL against `vehicle_snapshots` × `service_schedule`. **The LLM is never on the dashboard render path and never produces numbers.**
2. **LLM-as-agent** (fleet chat): a Pydantic-AI agent receives the user's free-text question, plans a sequence of tool calls (typed Python wrappers around analytics-module read services), executes them, and produces a streamed natural-language answer with NDJSON tool-trace events.

### 10.2 Streaming protocol

The chat endpoint `/api/v1/chat/stream` returns an HTTP response with `Content-Type: application/x-ndjson` and emits one JSON object per line:

```
{"event":"tool_call","tool":"get_fleet_overview","args":{...},"id":"t1"}
{"event":"tool_result","id":"t1","result":{...}}
{"event":"message_delta","text":"There are 1.2M..."}
{"event":"done","stop_reason":"end_turn"}
```

The SPA reads the stream with `fetch` + `getReader()` and renders tool calls inline + the streaming answer as it arrives.

### 10.3 Confidence and safety

* Multi-temperature ensembling (Gemini called twice with `temperature=0.0` and `temperature=0.3`) backs the parts-demand confidence intervals — divergence in the LLM's interval suggestions tightens or widens the displayed band.
* Every numeric claim in chat answers is traceable to a tool call recorded in the NDJSON stream.
* If Vertex AI returns 5xx the chat surfaces a user-readable error; the parts-demand dashboard reads the materialized table and is unaffected.

### 10.4 Cost discipline

LLM inputs are cached: the parts-demand prefetch only calls Gemini for keys not already in `service_schedule`. The chat agent is rate-limited per user per minute. Application Default Credentials are used in dev (zero infra cost on developer machines); production uses a dedicated service account with `roles/aiplatform.user`.

---

## 11. REST API surface

### 11.1 Conventions

* Base path `/api/v1/`.
* Authentication: session cookie on every endpoint except `/auth/login`, `/health`, and the public landing-page assets.
* Content type: `application/json` for requests and responses, except `/chat/stream` which is `application/x-ndjson` and CSV exports which are `text/csv`.
* Errors: RFC 7807 Problem Details JSON `{type, title, status, detail, instance}`.
* Pagination: `?page=1&page_size=50` with response envelope `{rows, total_count, page, page_size}`.
* Versioning: the URL prefix `/v1/` is the contract; breaking changes ship as `/v2/`.
* OpenAPI 3.1: served at `/openapi.json`; the frontend client is regenerated from this schema via `openapi-ts`.

### 11.2 Endpoint catalogue (selected)

| Path | Method | Purpose |
|---|---|---|
| `/auth/login` | POST | Email + password → set session cookie |
| `/auth/logout` | POST | Invalidate the session token |
| `/auth/me` | GET | Return the current user profile |
| `/snapshots` | GET | List ingested `snapshot_date`s |
| `/lookups/{table}` | GET | Distinct values for a lookup table |
| `/fleet/database` | GET | Filtered + paginated rows from `vehicle_snapshots` |
| `/fleet/database/export` | GET | Stream CSV of the full filter result |
| `/dashboard/fleet-overview` | GET | KPI deck for the Fleet Overview page |
| `/dashboard/brand-model` | GET | Top-brands and top-models rankings |
| `/dashboard/regional` | GET | County / municipality aggregates |
| `/dashboard/fuel-emissions` | GET | Fuel mix, EV adoption, Euro-standard distribution |
| `/dashboard/age-mileage` | GET | Age + mileage histograms and heatmap |
| `/dashboard/import-origins` | GET | Origin-country breakdown + brand × origin matrix |
| `/parts-demand` | GET | Read materialized `parts_demand_estimate` |
| `/parts-demand/narrative` | POST | Generate Gemini narrative for a parts-demand view |
| `/chat/stream` | POST | NDJSON-streamed chat answer |
| `/settings` | GET / PUT | Per-user settings JSONB |
| `/admin/parts-schedule` | POST | Admin override on `service_schedule` (Phase 5) |
| `/health` | GET | Liveness + dependency readiness |

### 11.3 Authentication and rate limiting

* Session cookie: `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=8h`.
* Brute-force protection: per-IP rate limit of 5 failed `/auth/login` attempts per 15 minutes (sliding window in Redis).
* Chat: per-user 30 messages per minute.
* Heavy export: per-user 5 concurrent CSV export downloads.

---

## 12. Frontend application

### 12.1 Stack

* **React 18** + **TypeScript 5** + **Vite 5** (HMR dev server, Rollup production bundler).
* **TanStack Router** (ADR-0012) — type-safe file-based routing via generated `routeTree.gen.ts`; route params and search params are statically typed and validated.
* **Chakra UI v3** + Emotion (ADR-0021) — design-system component library; theme tokens defined in `frontend/src/theme.tsx` (`ui.primary`, `ui.surface`, `ui.border`, `ui.text.{primary,secondary,muted}`, `ui.{success,warning,error}`, `radii.card`, `shadows.card`).
* **Recharts** wrapped in `Card.Root` for all chart visualizations; chart colors come from theme tokens via `system.token.var("colors.ui.primary")` — no hex literals.
* **openapi-ts** generated client from `/openapi.json` — every endpoint and response type is fully typed end-to-end.
* **Vitest** + **React Testing Library** for unit/component tests.

### 12.2 Application shell

A single application shell (header + navigation + main + chat slide-over) wraps every authenticated route. The header carries a snapshot picker, a user menu, and a chat toggle. Navigation lists the dashboard surfaces grouped by Level 1 / Level 2 / Level 3.

### 12.3 Layout and visual rules (enforced by the design-rubric)

* Desktop-only layouts. No mobile responsive variants (sidebar drawers, mobile burgers, ≤ 480 px tweaks).
* All numeric values formatted with `Intl.NumberFormat("en-US")` and tabular numerals (`fontVariantNumeric: "tabular-nums"`).
* `ui.text.muted` is decorative-only — never used for body text (fails AA contrast).
* Filter UIs use the canonical `FilterModal` pattern (ADR-0026): modal popup + `<ActiveFilterChips>` summary + URL-encoded `FilterSpec` for shareable links.
* Main chart areas use one chart per row at full container width (ADR-0027); KPI tile rows and chip rows are exempt.
* Chart cards carry `cursor: default` (charts are non-clickable; only chips and rows are interactive).

### 12.4 Accessibility

WCAG 2.1 AA is a contract requirement (UN Convention reference in the grant contract). The design-reviewer agent runs axe-core on every UI feature and blocks regressions on contrast and keyboard navigation. ARIA labels are mandatory on every icon-only button; focus rings are visible.

### 12.5 Localization

The platform supports Lithuanian (primary) and English (secondary). Date format `YYYY-MM-DD`, currency EUR. Translation strings live in JSON dictionaries co-located with each route module; the language is read from the per-user settings blob and falls back to browser locale.

---

## 13. Authentication, authorization and session management

### 13.1 Identity model

Every user is a row in `users` with a UUID primary key, a unique email, an Argon2id-hashed password, and the standard fastapi-users boolean flags (`is_active`, `is_superuser`, `is_verified`, `created_at`). There is no separate roles table at MVP — `is_superuser` gates admin-only endpoints (e.g. `/admin/parts-schedule`).

### 13.2 Password hashing

Argon2id via pwdlib (ADR-0019). Default parameters: 3 iterations, 64 MB memory cost, 4 lanes, 32-byte output. Migration from the original bcrypt design (ADR-0014) was triggered by the move from passlib to pwdlib (ADR-0019); existing bcrypt hashes are auto-rehashed on first successful login.

### 13.3 Session management

Sessions are stored in Postgres via fastapi-users' `DatabaseStrategy` (ADR-0018), in the `session_tokens` table. The token is a random 43-byte URL-safe string (the fastapi-users default), set as an HttpOnly cookie. Cookie attributes: `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=8h`. A nightly Celery sweep deletes expired tokens.

The original Redis-backed-sessions design (ADR-0007) was superseded by ADR-0018 once we adopted fastapi-users — its DatabaseStrategy made Postgres the simpler durable store and removed the operational concern of "lose Redis = lose every active session".

### 13.4 Provisioning

There is no self-registration. Admins create users via the CLI:

```
python -m app.modules.auth.cli create-user --email user@example.com [--superuser]
```

The first admin is bootstrapped at deploy time from the `AUTH_ADMIN_SEED_PASSWORD` secret (GCP Secret Manager).

### 13.5 Authorization

* Every endpoint requires authentication unless explicitly public.
* Admin-only endpoints check `current_user.is_superuser`.
* Per-user data isolation is enforced at the query layer (e.g. `user_settings.user_id == current_user.id`).
* Multi-tenant org separation is deferred (single-org per user at MVP — roadmap item).

---

## 14. Technology stack

### 14.1 Backend

| Layer | Choice | Rationale |
|---|---|---|
| Language | Python 3.12 | Mature ecosystem for analytics + ML; team expertise. |
| Web framework | FastAPI | Type-first, async-native, automatic OpenAPI generation. |
| ORM | SQLAlchemy 2.x async | Industry standard; explicit query control (ADR-0005, supersedes a brief evaluation of SQLModel). |
| Migrations | Alembic | Native to SQLAlchemy; reversible, autogeneratable migrations. |
| Package manager | uv | 10× faster than pip; reproducible lockfile (ADR-0005). |
| Validation | Pydantic v2 | Used throughout for request/response schemas and config. |
| Auth | fastapi-users (DatabaseStrategy) + pwdlib Argon2id | ADR-0014, ADR-0018, ADR-0019. |
| Background jobs | Celery 5 + Redis 7 | ADR-0008. |
| Cache | Redis 7 | ADR-0009 (also serves as Celery broker/result). |
| AI | Pydantic AI + google-cloud-aiplatform (Vertex AI / Gemini Pro) | ADR-0024. |
| Observability | Sentry (errors) + Logfire (tracing/logs) | ADR-0011. |
| HTTP client | HTTPX | Async, used for outbound calls to data.gov.lt and other open-data endpoints. |
| Browser automation | Playwright + Camoufox | qa-engineer end-to-end flows (ADR-0020); Camoufox for stealth-Firefox crawls of stricter sources. |

### 14.2 Frontend

| Layer | Choice |
|---|---|
| UI library | React 18 |
| Language | TypeScript 5 |
| Build tool | Vite 5 |
| Routing | TanStack Router (ADR-0012) |
| Component library | Chakra UI v3 + Emotion (ADR-0021) |
| Charts | Recharts |
| Type-safe API client | openapi-ts (regenerated from `/openapi.json`) |
| Tests | Vitest + React Testing Library |

### 14.3 Code quality (gate enforced on every change — ADR-0006)

| Side | Tools |
|---|---|
| Backend | ruff (lint + format), mypy (type check), vulture (dead code), deptry (unused deps), pytest + pytest-cov |
| Frontend | eslint, prettier, tsc, knip (unused exports), vitest + coverage |

Aggregated entrypoints: `make check-backend`, `make check-frontend`, `make check`. The autonomous-loop orchestrator gates every task on the appropriate `make check-*` returning green; tasks that cannot satisfy the gate are blocked, never silently bypassed.

### 14.4 Infrastructure

| Layer | Choice |
|---|---|
| Cloud provider | Google Cloud Platform, region `europe-west4` |
| API runtime | Cloud Run (auto-scaling, scale-to-zero) |
| Worker runtime | Compute Engine VM (single instance, colocated with Redis) |
| Database | Cloud SQL Postgres 16 (private IP within VPC) |
| Object storage | Cloud Storage (Terraform state, file uploads) |
| Container registry | Artifact Registry |
| Secrets | GCP Secret Manager (ADR-0016) |
| IaC | Terraform with GCS remote state, per-service modules (ADR-0015) |
| Local dev | Docker Compose for Postgres + Redis; FastAPI + Vite run on host |

---

## 15. Deployment topology and infrastructure

### 15.1 Production topology

```
                          internet
                              │
                              ▼
                   ┌─────────────────────┐
                   │  HTTPS load balancer│
                   │  (managed by GCP)   │
                   └──────────┬──────────┘
                              │
                ┌─────────────┼─────────────┐
                ▼             ▼             ▼
         ┌──────────┐  ┌──────────┐  ┌──────────┐
         │ Cloud    │  │ Cloud    │  │ Cloud    │
         │ Run inst │  │ Run inst │  │ Run inst │ (auto-scaled 0..N)
         │ (FastAPI)│  │ (FastAPI)│  │ (FastAPI)│
         └────┬─────┘  └────┬─────┘  └────┬─────┘
              │             │             │
              └─────────────┴─────────────┘
                            │
        ┌───────────────────┼─────────────────────┐
        ▼                   ▼                     ▼
 ┌──────────────┐    ┌──────────────┐     ┌─────────────┐
 │ Cloud SQL    │    │ Compute      │     │ Vertex AI   │
 │ Postgres 16  │    │ Engine VM    │     │ (Gemini     │
 │ (private IP) │    │ ┌──────────┐ │     │  Pro)       │
 └──────────────┘    │ │  Redis 7 │ │     └─────────────┘
                     │ └──────────┘ │
                     │ ┌──────────┐ │
                     │ │  Celery  │ │
                     │ │  worker  │ │
                     │ └──────────┘ │
                     └──────────────┘
```

Region pinning: every component lives in `europe-west4` for data-residency and latency.

### 15.2 Containers

Two container images:

* `autointel-api` — FastAPI, served on Cloud Run.
* `autointel-worker` — Celery worker, deployed by SSH-pulling on the GCE VM.

Both share the same Python codebase; the entrypoint is the only difference (`uvicorn` vs `celery worker`).

### 15.3 Terraform

Infrastructure is fully reproducible via Terraform (ADR-0015). Modules:

* `infra/terraform/modules/cloud-run` — service + IAM + secrets binding.
* `infra/terraform/modules/cloud-sql` — Postgres instance + DB + user.
* `infra/terraform/modules/gce-worker` — VM + firewall + startup script.
* `infra/terraform/modules/artifact-registry` — container repo.
* `infra/terraform/modules/landing` — public landing page Cloud Run service.

State lives in a versioned GCS bucket. `terraform plan` is run on every infra-touching PR; `terraform apply` requires explicit human authorization (CI-gated).

### 15.4 Secrets

All runtime secrets live in GCP Secret Manager (ADR-0016) and are mounted as env vars at container start. The `.env` file in the repo root carries dev-only defaults and is never deployed. The autonomous-loop orchestrator is hard-blocked from editing `.env`.

### 15.5 Local dev quickstart

```sh
docker compose up -d db redis           # bring up Postgres + Redis
cd backend && uv sync                   # Python deps
cd frontend && npm install              # Node deps
cd backend && uv run alembic upgrade head
make backend-dev                        # FastAPI on :8000 with reload
make frontend-dev                       # Vite on :5173 with HMR
cd backend && uv run python -m app.modules.auth.cli create-user \
    --email admin@example.com --superuser
make check                              # gate (= check-backend + check-frontend)
```

---

## 16. Security, privacy and GDPR compliance

### 16.1 Transport and storage

* All HTTP traffic is HTTPS (TLS 1.2+) — enforced by Cloud Run + the managed load balancer.
* Postgres is reached via private IP within the VPC; no public exposure.
* Cloud SQL data-at-rest is encrypted (GCP-managed keys).
* Application Default Credentials and service-account keys live in Secret Manager, never on disk in production.

### 16.2 Authentication and access

* Argon2id password hashes (ADR-0019).
* Session cookies are HttpOnly, Secure, SameSite=Lax.
* Per-IP rate limit on `/auth/login` (5 failures per 15 min).
* Admin endpoints check `is_superuser`.

### 16.3 GDPR posture

* No PII is collected from end users beyond registration data (name, email, organization).
* The vehicle dataset is published by the LT government with the publisher's own privacy rule applied (the "Nuasmeninta" anonymization for unique private-owner vehicles); the platform preserves this guarantee — anonymized rows are never de-anonymized.
* Cross-snapshot tracking via `soft_identity_hash` is approximate (per § 7.4); it cannot be inverted to recover the cleartext fields.
* Data residency is EU (Cloud SQL + Cloud Run + GCE in `europe-west4`).
* Sentry and Logfire are configured to scrub PII fields from breadcrumbs and tags.
* Document retention: all project documents archived until 2034-12-31 per the grant contract.

### 16.4 Forbidden destructive operations

The autonomous-loop runtime hard-blocks the following commands via `settings.local.json`:

* `rm -rf`
* `git push --force`
* `git reset --hard`
* edits to `.env`

Human-gated (the agent must surface, not execute):

* `alembic upgrade` / `downgrade` (destructive on populated DB)
* dependency additions or upgrades in `pyproject.toml` / `package.json`
* changes to CORS origins, auth, or Docker Compose services

---

## 17. Observability and operations

### 17.1 Tracing and structured logs

Logfire (ADR-0011) wraps every FastAPI request and Celery task with a span. Each span carries: route, user id (when authenticated), snapshot_date filter, response status, duration. Logs are structured JSON (no plaintext); levels are `info`, `warning`, `error`. Logfire's UI is the primary operations console.

### 17.2 Error reporting

Sentry (ADR-0011) captures uncaught exceptions across both backend and frontend. Source maps are uploaded on every frontend build. PII scrubbing rules redact email addresses and password fields.

### 17.3 Health checks

`/health` returns 200 only when Postgres and Redis are both reachable; Cloud Run uses it as the liveness probe.

### 17.4 Metrics

Cloud Run + Cloud SQL surface their own metrics in Cloud Monitoring. Custom application metrics (cache hit rate, ingest throughput, parts-demand refresh duration) are sent as Logfire counter spans and visualized in the Logfire dashboard.

### 17.5 Backups

Cloud SQL automated backups are enabled with 7-day retention. Point-in-time recovery is enabled. Terraform-managed (`infra/terraform/modules/cloud-sql`).

### 17.6 Runbook hooks

* `make backend-logs-tail N=200` — last 200 lines of `make backend-dev` stdout.
* `make frontend-logs-tail N=200` — same for the Vite dev server.
* `cd backend && uv run alembic current` — current migration head.
* `cd backend && uv run python -m app.modules.auth.cli` — auth admin CLI.

---

## 18. Quality assurance and testing

### 18.1 Test pyramid

| Level | Tooling | What it covers |
|---|---|---|
| Backend unit | pytest + pytest-cov | Pure functions, services, schemas; 80 %+ coverage target. |
| Backend integration | pytest with testcontainers (Postgres + Redis) | Routes end-to-end; uses `Base.metadata.create_all` so the schema mirrors production index discipline. |
| Frontend unit/component | Vitest + RTL | Component behavior, hooks, store state. |
| End-to-end | Playwright (qa-engineer agent only) | Cross-feature flows after a feature's tasks are all ✅ — explicitly **not** a `/loop` gate (ADR-0002). |
| Visual + UX | design-reviewer agent | Screenshot a route, run axe-core, score against `docs/design-rubric.md`. Iteration trigger, not a gate (ADR-0022). |

### 18.2 Gate definition

The autonomous-loop orchestrator only flips a task to ✅ when the appropriate gate is green:

* Backend touches → `make check-backend` (ruff check + ruff format --check + mypy + vulture + deptry + pytest).
* Frontend touches → `make check-frontend` (eslint + prettier --check + tsc + knip + vitest).
* Mixed → both.

### 18.3 Test database protection

Tests opt out of `.env` loading via `_PYDANTIC_SETTINGS_DISABLE_ENV_FILE=1` in `backend/tests/conftest.py`; per-test `monkeypatch` is authoritative. Two safety mechanisms guard the dev DB:

* `conftest.py` fails fast if `TEST_DATABASE_URL` resolves to a known dev URL.
* The qa-engineer agent has its own session-scoped guard that aborts before any `DELETE` / `DROP` against a non-test database.

### 18.4 Visual review

The design-reviewer agent runs after a feature's tasks are all ✅ on a UI-touching feature. It takes a Playwright screenshot at 1280 px viewport, runs axe-core for a11y violations and contrast checks, scores the screenshot against the rubric, and emits a fix list. It can append a synthetic `Tdesign-N` task (capped at 2) to drive an iteration; it cannot edit code.

---

## 19. Development workflow and governance

### 19.1 Spec-driven, agent-implemented

Every feature follows a fixed pipeline:

1. **`/spec <prose>`** — a spec-refiner agent produces an EARS-lite `spec.md` under `docs/specs/<slug>/` with numbered requirements (`REQ-N: WHEN <trigger>, THE SYSTEM SHALL <behavior>`) and 1–3 verifiable acceptance bullets per requirement.
2. **`/refine <slug>`** — same agent updates an existing spec when scope or context shifts.
3. **`/plan <slug>`** — a planner agent produces `design.md` (Mermaid component diagram + file plan) and `tasks.md` (ordered tasks with explicit `Boundary`, `Depends`, `Accept`, and `Status`).
4. **`/design-ui <slug>`** — optional ui-designer pass that pins layout, components, theme tokens, charts, and accessibility patterns to the design-rubric before code is written (ADR-0023).
5. **`/implement <slug>`** — an implementer agent picks the next pending task, writes test-first code strictly within the task's `Boundary`, runs the gate, and stops at first green. A reviewer agent then independently checks correctness vs. spec, security (OWASP top 10), and style; only on ACCEPT does the task flip to ✅.
6. **`/review <slug>`** — once all tasks are ✅, a qa-engineer agent runs the end-to-end flow and produces `review.md`.
7. **`/design-review <slug>`** — design-reviewer agent runs the visual + UX critique on UI-touching features.
8. **`/loop <slug>`** — orchestrator runs all phases autonomously, respecting a kill-switch sentinel `.claude/KILLSWITCH`, a 3-attempt retry budget per task, and the forbidden / human-gated command lists from § 16.4.

### 19.2 Architecture decisions

Every decision that affects more than one feature, changes the runtime stack, defines a convention, or is hard to reverse is captured as a numbered ADR under `docs/decisions/NNNN-kebab-title.md`. ADRs are never deleted — superseded ADRs are marked `Status: superseded-by-NNNN`. The `architect` agent (invoked via `/decide <prose>`) writes ADRs and syncs the `## Stack` section of `CLAUDE.md` so the developer-facing index never drifts from the underlying decisions.

### 19.3 Commit hygiene

One commit per completed task in the loop:

```
<slug>: <task-id> <short summary>

Co-Authored-By: Claude <noreply@anthropic.com>
```

Branch protection on `main` requires a passing CI run; the CI pipeline runs `make check` plus a Terraform `plan` on infra-touching PRs.

### 19.4 Progress tracking

`docs/progress.md` is the single source of truth for loop state — every orchestrator iteration appends one line so stalls are diagnosable and resumable. `docs/roadmap.md` carries the longer-horizon sequencing.

### 19.5 Reporting obligations

Per the grant contract, the development team produces or supports:

* Activity reports submitted to CPVA every 70 working days.
* Final activity report by 2026-04-30.
* Annual post-project report by 2027-01-31.
* Per-feature evidence (screenshots, test reports, ADR cross-references).
* Time-tracking records for salary-cost justification.
* Data-source usage logs for grant audit.

---

## 20. Appendix A — Architecture Decision Records (ADRs)

Each ADR captures one decision, its context, the considered alternatives, and the consequence. The full text lives under `docs/decisions/`. Index:

| # | Title | Status |
|---|---|---|
| 0001 | Use PostgreSQL 16 as the primary database | accepted |
| 0002 | Defer Playwright E2E and scope to QA visual review | accepted |
| 0003 | Adopt modular-monolith backend layout | accepted |
| 0004 | Defer full CQRS — use comment-sectioned services | accepted |
| 0005 | Use SQLAlchemy over SQLModel | accepted |
| 0006 | Code-quality toolchain and gate | accepted |
| 0007 | Adopt server-side session cookies day one | superseded by 0018 |
| 0008 | Adopt Celery with Redis broker for background jobs | accepted |
| 0009 | Adopt Redis 7 as cache and session store | accepted |
| 0010 | Deploy on Cloud Run + Compute Engine VM split | accepted |
| 0011 | Adopt Sentry + Logfire for observability | accepted |
| 0012 | Adopt TanStack Router for frontend routing | accepted |
| 0013 | Postgres-only data-store policy | accepted |
| 0014 | Use fastapi-users with bcrypt for auth | superseded by 0019 |
| 0015 | Adopt Terraform for GCP infrastructure | accepted |
| 0016 | Adopt GCP Secret Manager for runtime secrets | accepted |
| 0017 | Add auth as fourth bounded context | accepted |
| 0018 | Postgres-backed sessions via fastapi-users DatabaseStrategy | accepted |
| 0019 | Use Argon2id via pwdlib for password hashing | accepted |
| 0020 | Adopt Playwright MCP for qa-engineer | accepted |
| 0021 | Adopt Chakra UI v3 + theme tokens as frontend UI standard | accepted |
| 0022 | Integrate design-reviewer agent as loop iteration trigger | accepted |
| 0023 | Add ui-designer agent and `/design-ui` stage between plan and implement | accepted |
| 0024 | AI agent stack — Pydantic AI + Vertex AI Gemini Pro | accepted |
| 0025 | Redefine "domestic" bucket using registration-date signals | accepted |
| 0026 | Adopt FilterModal as canonical dashboard filter UI | accepted |
| 0027 | Single graph per row, full width on all dashboards | accepted |
| 0028 | Bucket production year on derived field with asterisk provenance | accepted |
| 0029 | Parts-demand estimation architecture (LLM-as-knowledge-base + deterministic projection) | accepted |

---

## 21. Appendix B — Feature backlog index

Each feature has a dedicated `docs/specs/<slug>/` folder with `spec.md`, `design.md`, `tasks.md`, and (for UI features) optionally `ui-design.md` and `review.md`. Index of currently-tracked features:

**Foundations (shipped)**
auth-foundation · auth-1-frontend-login · backend-modular-layout · celery-setup · code-quality-gate · data-ingestion-tp · data-ingestion-tp-perf · frontend-test-foundation · observability-wiring · redis-setup · secrets-wiring · settings-foundation · sqlalchemy-setup · table-foundation

**Dashboards (shipped or in flight)**
dashboard-age-mileage · dashboard-brand-model · dashboard-fuel-emissions · dashboard-import-origins · dashboard-regional · feature-fleet-overview-trends · feature-regional-drilldown · fleet-database · fleet-overview-dashboard · fleet-overview-emissions-widgets

**AI (in flight)**
ai-1-parts-demand-foundation · ai-1-parts-demand-projection · ai-1-parts-demand-narrative · ai-1-parts-demand-gemini-lookup · ai-chat-generic-tools · ai-fleet-chat

**Quality polish passes**
chakra-token-sweep · fuel-category-derivation · polish-age-mileage · polish-brand-model · polish-data-quality · polish-fleet-database · polish-fleet-overview-labels · polish-fuel-emissions · polish-import-origins

---

## 22. Appendix C — Glossary

| Term | Meaning |
|---|---|
| **ADR** | Architecture Decision Record — one Markdown file per decision. |
| **Apskritis** | County (LT administrative division). 10 buckets. |
| **Bounded context** | A self-contained module with its own routes, models, schemas, services, and no internal-service imports across modules. |
| **CPVA** | Lithuanian Project Management Agency (`Centrinė projektų valdymo agentūra`). |
| **DESI** | Digital Economy and Society Index (EU). |
| **FilterModal** | The canonical dashboard filter UX — modal popup + active-filter chips + URL-encoded `FilterSpec` (ADR-0026). |
| **Gate** | The `make check-*` invocation that must pass before a task is accepted as ✅. |
| **Modular monolith** | One deployable, multiple internal modules with hard boundaries (ADR-0003). |
| **Nuasmeninta** | "Anonymized" — the publisher's own marker for redacted private-owner rows. |
| **Savivaldybė** | Municipality (LT administrative subdivision). 60 buckets. |
| **Snapshot** | The complete TP CSV dump for one publication date, identified by `snapshot_date`. |
| **Soft identity hash** | A SHA-256 over a stable 9-tuple of rarely-anonymized fields, used for approximate cross-snapshot vehicle tracking. |
| **TP** | "Transporto Priemonės" — vehicles. The TP CSV is the registered-vehicles dataset (data.gov.lt 1211). |
| **VALD_TIPAS** | Holder type — `Fizinis` (natural person) or `Juridinis` (legal entity). |

---

*End of Technical Specification.*
