# Tasks: EV Charging Infrastructure (Ingestion + API + UI)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: per-task commits ON per lean-mode Tier 1 (this loop). One commit per
  completed task; commit message follows the `<slug>: <task-id> <summary>` shape
  in CLAUDE.md.
- **Gate**: `make check-backend` MUST be green before any backend-touching task
  flips ✅; `make check-frontend` MUST be green before any frontend-touching task
  flips ✅. Cross-cutting tasks need BOTH.
- **TDD**: every implementer task starts by writing the failing test, then the
  minimum code to turn it green. Tests live alongside the boundary files.
- **Migration policy**: `alembic upgrade head` is applied directly inside the
  migration task per the user's `feedback_apply_migrations` grant (overrides
  CLAUDE.md default human-gating for this codebase).
- **New deps**: T05 adds `lxml` (backend); T11 adds `leaflet` / `react-leaflet`
  / `react-leaflet-cluster` / `@types/leaflet` (frontend). Both are covered by the
  loop's autonomous grant — implementer surfaces in `notes.md` but does NOT pause.
- **Reviewer-skip (lean) eligibility**: mechanical tasks flagged below with
  `reviewer SKIP (lean)` may be flipped ✅ on a green gate without a reviewer
  invocation. Any task touching parser logic, services, route handlers, or
  net-new UI keeps the reviewer.

---

## T01 — Scaffold module + Alembic migration + REQ-1 failing test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/__init__.py` (create — empty package marker)
  - `backend/app/modules/ev_charging/models.py` (create — `EvStation`, `EvConnector`, `EvStatusSnapshot`, `EvIngestionRun` ORM)
  - `backend/alembic/env.py` (modify — add `from app.modules.ev_charging import models as _ev_models  # noqa: F401`)
  - `backend/alembic/versions/<rev>_ev_charging.py` (create — single revision: 4 tables + 7 indexes)
  - `backend/tests/modules/ev_charging/__init__.py` (create — empty)
  - `backend/tests/modules/ev_charging/test_models.py` (create — column-shape + index/CHECK/UNIQUE assertions)
  - `backend/tests/modules/ev_charging/test_migration_file.py` (create — regex assertions over migration text)
  - `docs/specs/ev-charging-infrastructure/notes.md` (create — risk register seeded from design.md)
- **Depends**: —
- **Accept**:
  - `cd backend && uv run pytest tests/modules/ev_charging/test_models.py tests/modules/ev_charging/test_migration_file.py -v` — all green.
  - `cd backend && uv run alembic check` exits 0 (no autogenerate drift).
  - `cd backend && uv run alembic upgrade head` ran and `uv run alembic current` shows the new revision (apply-directly per migration policy).
  - `make check-backend` green.
- **Description**:
  - Write `test_models.py` FIRST (TDD). Assert each of the 4 ORM classes has the columns from REQ-1 with the right `nullable`, `unique`, and FK shape. Inspect via `Base.metadata.tables[...].columns`. Assert presence of the 7 indexes + the `current_type` CHECK + the `feed_kind` CHECK + the `(station_id, connector_index)` UNIQUE constraint.
  - Write `test_migration_file.py`: regex over the generated file's text — one `op.create_table('<name>'` per table, one `op.create_index(` per index, the `CheckConstraint` for `current_type` and `feed_kind`.
  - Implement `models.py` with SQLAlchemy 2.x `Mapped[...]` + `mapped_column` per the sketch in design.md. Status stays a free-form `Text` (NO Postgres ENUM type per Pre-resolved decision §7); the CHECK lives on `current_type` and `feed_kind` only.
  - Generate the migration via `cd backend && uv run alembic revision --autogenerate -m "ev_charging: 4 tables + 7 indexes"`. Inspect + tighten: explicit `op.create_index(...)` for each index, downgrade drops tables in reverse-FK order, `CheckConstraint` for `current_type IN ('AC','DC')` and `feed_kind IN ('catalog','status')`.
  - Wire `alembic/env.py` so autogenerate sees the new tables.
  - Apply `alembic upgrade head` against the dev DB; confirm with `alembic current`. Per migration policy.
  - Seed `notes.md` with the 7 risk bullets from design.md § Risks + a row reserved for the parser sanity-check + final-gate findings.
  - Do NOT write parser / services / routes / CLI in this task.
  - Commit on green.

## T02 — DATEX II catalog + status parsers (pure functions, vendored fixtures)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/parser.py` (create — pure `parse_catalog_stream(file_or_path)` and `parse_status_stream(file_or_path)` generators)
  - `backend/tests/modules/ev_charging/fixtures/catalog-sample.xml` (create — hand-crafted DATEX II Table fragment with ≥3 stations, ≥2 connectors each, ≥1 station with unknown `current_type`, ≥1 connector with missing `power_kw`)
  - `backend/tests/modules/ev_charging/fixtures/status-sample.xml` (create — matching Status fragment covering all 5 known statuses + ≥1 unknown status string)
  - `backend/tests/modules/ev_charging/test_parser.py` (create)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging/test_parser.py -v` — all green AND `make check-backend` green.
- **Description**:
  - Write `test_parser.py` FIRST (TDD):
    - Catalog: parse the fixture; assert exactly N parsed records; assert one specific station's `(site_id, station_id, operator_name, lat, lng, address, municipality, county)` tuple matches the hand-crafted values byte-exact. Assert lat/lng equal the fixture's WGS84 values to 6 decimal places (coordinate-system risk mitigation).
    - Catalog: connector shape per station (`connector_index`, `connector_type`, `power_kw`, `current_type`, `voltage`, `amperage`, `last_updated`).
    - Catalog: unknown `current_type` value → parsed connector carries `current_type=None` and the parser emits exactly ONE Logfire warning per unseen value per call (use `caplog`).
    - Catalog: each station carries a stable `raw_xml_hash` (SHA-256 of canonical bytes of that station's subtree); two parses of the same fixture yield byte-identical hashes (determinism).
    - Status: parse the fixture; assert each `(site_id, station_id, connector_index, status, observed_at)` tuple matches.
    - Status: unknown status string → yielded verbatim (parser does NOT normalise — services layer owns normalisation in T03), exactly one warning per unseen value per call.
  - Implement `parser.py`:
    - `lxml.iterparse` with a namespace map covering `egi`, `fac`, `com`, `loc`, `pat`.
    - `parse_catalog_stream(source) -> Iterator[CatalogStationDTO]` (dataclass or `TypedDict`).
    - `parse_status_stream(source) -> Iterator[StatusRowDTO]`.
    - Use `element.clear()` after each station to keep memory flat per lxml streaming idiom.
    - NO DB imports; NO SQLAlchemy imports. Pure file-in, records-out.
  - Implementer notes: dep `lxml` lands in T05 — until then this task's tests can be authored but will fail-import. The Boundary explicitly INCLUDES the dep-add: extend `pyproject.toml` with `lxml ~= 5.0` in this task and run `uv sync`. Surface dep-add in `notes.md` (autonomous grant covered).
  - Boundary extension for the dep: `backend/pyproject.toml` (add `lxml`), `backend/uv.lock` (regenerated).
  - Commit on green.

## T03 — Catalog ingest service + REQ-3 idempotency

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/services.py` (create — `ingest_catalog(session, source) -> EvIngestionRunResult` only; status + queries land in T04 / T06+)
  - `backend/tests/modules/ev_charging/test_services.py` (create — only catalog idempotency tests in this task)
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging/test_services.py -v -k catalog` — all green AND `make check-backend` green.
- **Description**:
  - Write the catalog-only cases in `test_services.py` FIRST (TDD):
    1. Happy path: ingest `catalog-sample.xml`; assert `ev_station` row count == fixture count; `ev_connector` row count == sum of per-station connector counts; `ev_ingestion_run` row exists with `feed_kind='catalog'`, `stations_seen` + `connectors_seen` populated, `finished_at` not null.
    2. Idempotency: re-ingest the same fixture; assert `ev_station` / `ev_connector` row counts UNCHANGED. Assert at least one row's `raw_xml_hash` matched (skip path exercised). `last_seen_at` SHOULD be updated; `first_seen_at` MUST NOT change between runs.
    3. Operator-name verbatim: a station with `"  Ignitis ON  "` (trailing whitespace) in the fixture lands in `ev_station.operator_name` with the whitespace preserved (Pre-resolved decision §13).
    4. Unknown `current_type`: a fixture connector with `current_type="DC-mini"` (synthetic) lands as `current_type=None`.
  - Implement `ingest_catalog(session, source)`:
    - Creates the `ev_ingestion_run` row at start; updates it at finish.
    - Calls `parser.parse_catalog_stream(source)` and upserts via `INSERT ... ON CONFLICT (site_id) DO UPDATE` for stations, `INSERT ... ON CONFLICT (station_id, connector_index) DO UPDATE` for connectors.
    - `raw_xml_hash` skip: if the incoming hash matches the stored one, do NOT issue an UPDATE for that station; do issue the `last_seen_at` bump via a separate single-column UPDATE (cheap).
    - `first_seen_at` set only on INSERT (`ON CONFLICT ... DO UPDATE SET ... WHERE ... ` does not touch first_seen_at).
    - On exception: capture `error` (truncated to 4 KB), set `finished_at`, re-raise (CLI exit code path).
  - Boundary extension permitted: a single `_helpers.py`-style private helper in `services.py` only — NO new files.
  - Commit on green.

## T04 — Status ingest service + retention prune

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/services.py` (modify — add `ingest_status(session, source)` and `prune_status_snapshots(session, retention_days)`)
  - `backend/app/core/config.py` (modify — add `EV_STATUS_RETENTION_DAYS: int = 30` setting + the two source-URL settings `EV_CATALOG_FEED_URL` / `EV_STATUS_FEED_URL` with the vialietuva.lt defaults from the spec)
  - `backend/tests/modules/ev_charging/test_services.py` (modify — append status + prune cases)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging/test_services.py -v -k "status or prune"` — all green AND `make check-backend` green.
- **Description**:
  - TDD-first cases:
    1. Status happy path: pre-load catalog (T03 fixture), then ingest `status-sample.xml`; assert N `ev_status_snapshot` rows inserted; assert the rows are correctly resolved to the right `connector_id` by `(site_id, station_id, connector_index)`.
    2. Unknown connector skip: synthetic status row whose `(site_id, station_id, connector_index)` does NOT exist in the catalog → row skipped, exactly one warning logged per unknown tuple per run.
    3. Status normalisation: known values land verbatim; unknown value (e.g. `"BUSY"`) lands verbatim (TEXT column, no enum), one warning logged.
    4. Batch insert: assert the implementation uses `INSERT ... VALUES (...), (...), ...` batches of up to 1000 (parametrise by patching the batch size; assert N inserts == ceil(row_count / batch_size)).
    5. Prune: insert 3 snapshots dated `now()`, `now() - 29 days`, `now() - 31 days`; call `prune_status_snapshots(session, retention_days=30)`; assert only the 31-day-old row is deleted.
    6. Settings: assert `settings.EV_STATUS_RETENTION_DAYS == 30` default.
  - Implement `ingest_status`:
    - Loads `(site_id, station_id, connector_index) -> connector_id` map upfront (single SELECT).
    - Streams the parser; batches inserts (default 1000).
    - Writes the `ev_ingestion_run` row with `feed_kind='status'`, `status_rows_inserted`, `finished_at`.
  - Implement `prune_status_snapshots(session, retention_days)` — single DELETE with `observed_at < now() - INTERVAL :days days` parameter binding.
  - Add the 3 settings to `config.py` next to existing env-derived constants; defaults per spec.
  - Commit on green.

## T05 — CLI (Typer) for catalog + status ingest

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/cli.py` (create — Typer app mirroring `app/modules/auth/cli.py`; `_SESSION_FACTORY` test seam)
  - `backend/tests/modules/ev_charging/test_cli.py` (create)
- **Depends**: T04
- **Accept**:
  - `cd backend && uv run pytest tests/modules/ev_charging/test_cli.py -v` — all green.
  - `cd backend && uv run python -m app.modules.ev_charging.cli --help` shows `ingest-catalog` + `ingest-status` subcommands with `--url` and `--source-file` options.
  - `make check-backend` green.
- **Description**:
  - TDD-first:
    1. `ingest-catalog --source-file fixtures/catalog-sample.xml`: exit code 0; `ev_station` populated; `ev_ingestion_run` has `feed_kind='catalog'` + `error IS NULL`.
    2. `ingest-status --source-file fixtures/status-sample.xml` (after T03 catalog run): exit code 0; snapshots inserted.
    3. Forced exception path: monkeypatch `ingest_catalog` to raise mid-stream; CLI exits non-zero; `ev_ingestion_run.error` populated, `finished_at` set.
  - Implement `cli.py`:
    - Mirror `app/modules/auth/cli.py` shape — `app = typer.Typer()`, `_SESSION_FACTORY` test seam, `_run_async` helper, `@app.command(name="ingest-catalog")`, `@app.command(name="ingest-status")`.
    - `--source-file` reads from a local path; `--url` (mutually exclusive) fetches via `httpx.AsyncClient`. For the default URL pull from `settings.EV_CATALOG_FEED_URL` / `EV_STATUS_FEED_URL`.
    - Reviewer KEEPS (services-touching, network-touching).
  - Commit on green.

## T06 — Read API: `GET /api/v1/ev/stations` (list + filters + bbox + pagination)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/schemas.py` (create — `StationSummary`, `StationsListQuery`)
  - `backend/app/modules/ev_charging/services.py` (modify — add `list_stations(session, query: StationsListQuery) -> Page[StationSummary]`)
  - `backend/app/modules/ev_charging/routes.py` (create — `APIRouter(prefix="/ev", tags=["ev-charging"])` with this one route; Redis cache wrapper)
  - `backend/app/api/main.py` (modify — register the router)
  - `backend/tests/modules/ev_charging/test_routes.py` (create — only `/stations` cases in this task)
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging/test_routes.py -v -k stations and not stations_id` — all green AND `make check-backend` green.
- **Description**:
  - TDD-first cases (REQ-6 acceptance):
    1. Shape: `Page[StationSummary]` with `items`, `total`, `page`, `page_size`; each item carries the 10 fields from REQ-6 acceptance.
    2. Auth: anonymous → 401 (use `httpx.AsyncClient` without the session cookie).
    3. Filters: each of `operator`, `municipality`, `county`, `connector_type`, `current_type` exercised on the fixture; multi-value via repeated key.
    4. `status` filter: load `ev_status_snapshot` rows; assert station passes only if ANY connector's LATEST status matches.
    5. `bbox`: a query like `bbox=24.0,54.0,25.0,55.0` returns only stations inside the box.
    6. `page` / `page_size`: pagination math; `page_size > 200` clamped or 422 per `Page[T]` semantics.
    7. Cache hit: two identical calls; second call MUST NOT trigger the DB query (use `vi`-style monkeypatch or spy on the service function); cache TTL = 60s.
  - Implement:
    - `schemas.py`: `StationSummary` matches the 10-field acceptance list. `StationsListQuery` consumes the FastAPI query params.
    - `list_stations` in `services.py`: single `select` joining `ev_station` ← `ev_connector` ← latest-per-connector status (LATERAL or window). Use `paginate_query` from `app.core.pagination`.
    - `routes.py`: `@router.get("/stations", response_model=Page[StationSummary])` with `Depends(current_active_user)`, `Depends(get_db)`, `Depends(get_redis_cache)`. Wrap the cache lookup around the service call with key = `f"ev:stations:{sorted_qs}"`, TTL 60.
    - Wire the router in `app/api/main.py` (alphabetical placement to minimise diff churn).
  - Reviewer KEEPS (SQL, auth, cache).
  - Commit on green.

## T07 — Read API: `GET /api/v1/ev/stations/{id}` (detail + recent_history)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/schemas.py` (modify — add `StationDetail`, `ConnectorDetail`, `RecentStatusItem`)
  - `backend/app/modules/ev_charging/services.py` (modify — add `get_station(session, station_id) -> StationDetail | None`)
  - `backend/app/modules/ev_charging/routes.py` (modify — add `/stations/{id}` route)
  - `backend/tests/modules/ev_charging/test_routes.py` (modify — add detail cases)
- **Depends**: T06
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging/test_routes.py -v -k stations_id` — all green AND `make check-backend` green.
- **Description**:
  - TDD-first (REQ-7 acceptance):
    1. Shape: matches the JSON literal in REQ-7 acceptance, byte-exact key names.
    2. `recent_history` capped at 20 most-recent per connector; insert 25 status rows then assert exactly 20 returned, in `observed_at DESC` order.
    3. 404: `/stations/999999` → 404 with `{"detail": "station not found"}` byte-exact.
    4. 401 anonymous.
    5. Cache TTL = 60s.
  - Implement `get_station` as a single SELECT with `selectinload(EvStation.connectors)` + a window-limited recent-history join (or a Python-side slice of a 1-query LATERAL). Reviewer accepts either as long as the test SQL count is ≤2.
  - Reviewer KEEPS.
  - Commit on green.

## T08 — Read API: 4 stats endpoints (summary + by-operator + by-municipality + by-connector-type) + Celery beat schedule

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ev_charging/schemas.py` (modify — `EvStatsSummary`, `EvBucketRow`, `EvBucketResponse`)
  - `backend/app/modules/ev_charging/services.py` (modify — `stats_summary`, `stats_by_operator`, `stats_by_municipality`, `stats_by_connector_type`)
  - `backend/app/modules/ev_charging/routes.py` (modify — 4 routes)
  - `backend/app/modules/ev_charging/tasks.py` (create — Celery `ingest_ev_catalog`, `ingest_ev_status`, `prune_ev_status_snapshots`)
  - `backend/app/core/celery.py` (modify — add `app.modules.ev_charging` to `autodiscover_tasks`; install the 3 beat_schedule entries)
  - `backend/tests/modules/ev_charging/test_routes.py` (modify — stats cases)
  - `backend/tests/modules/ev_charging/test_tasks.py` (create — beat schedule + task-callable smoke)
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging/test_routes.py tests/modules/ev_charging/test_tasks.py -v` — all green AND `make check-backend` green.
- **Description**:
  - TDD-first (REQ-8, REQ-9, REQ-5 acceptance):
    1. `/stats/summary`: shape per REQ-8; `pct_available` computed correctly across the fixture; empty-status DB → `pct_available = 0.0`.
    2. `/stats/by-operator` / `/stats/by-municipality` / `/stats/by-connector-type`: `items` sorted by `connector_count` desc; NULL bucket collapses to `"Unknown"` only when rows exist; common shape (`<bucket_key>`, `station_count`, `connector_count`).
    3. Cache TTL: status-derived (`/stats/summary`) = 60s; catalog-only (the three bucket endpoints) = 600s. Assert TTL via a spy on the Redis `setex` call.
    4. Celery beat: load `celery_app.conf.beat_schedule`; assert presence of `ingest_ev_catalog` (every 21600s = 6h), `ingest_ev_status` (every 300s = 5min), `prune_ev_status_snapshots` (daily). Assert each scheduled task is a real callable (no typo'd `task=` strings).
    5. Celery tasks share the same code path as the CLI — assert the task body is `services.ingest_catalog(...)` etc. (grep-style assertion on the source via `inspect.getsource`).
  - Implement:
    - 4 services + 4 routes; each route 401-gated and cache-wrapped per the cache table in design.md.
    - `tasks.py`: `@celery_app.task(name="ev_charging.ingest_catalog")` wrappers that open an async session and call the service.
    - Wire the beat schedule in `celery.py` (the current schedule is empty per ADR-0008's initial state; this task installs the first three entries).
  - Reviewer KEEPS (Celery, beat, SQL).
  - Commit on green.

## T09 — Backend integration: 401 matrix + final-gate query test

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/ev_charging/test_routes.py` (modify — 401 matrix + cross-endpoint flow)
  - `docs/specs/ev-charging-infrastructure/notes.md` (modify — backend final-gate findings)
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest tests/modules/ev_charging -v` — every test green AND `make check-backend` green.
- **Description**:
  - Add an explicit 401 row per endpoint (5 routes × 1 assertion each) to lock REQ-7 / Constraints.
  - Add one end-to-end flow test: ingest catalog → ingest status → hit each of the 5 endpoints → assert shape + at least one non-empty row. This is the backend final-gate.
  - Append the final-gate findings (row counts, cache-hit observations, any unexpected warnings) to `notes.md`.
  - Reviewer KEEPS.
  - Commit on green.

## T10 — Frontend: regenerate openapi-ts client + `lib/evCharging.ts` query options

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/client/` (regenerate — output of `make generate-client`)
  - `frontend/src/lib/evCharging.ts` (create — typed `*QueryOptions()` factories on top of the regenerated client)
  - `frontend/src/lib/evCharging.test.ts` (create — fetch-mock smoke tests)
- **Depends**: T09
- **Accept**:
  - `cd frontend && npm run generate-client` exits 0 (the regenerated client compiles).
  - `cd frontend && npx vitest run src/lib/evCharging.test.ts` green.
  - `make check-frontend` green.
- **Description**:
  - Run `make generate-client` against the backend running locally (the dev-helper Makefile target). Commit the regenerated `client/` diff.
  - Mirror `frontend/src/lib/dashboard.ts` shape: export `evStationsQueryOptions(params)`, `evStationQueryOptions(id)`, `evStatsSummaryQueryOptions()`, `evStatsByOperatorQueryOptions()`, `evStatsByMunicipalityQueryOptions()`, `evStatsByConnectorTypeQueryOptions()`. Each pins `staleTime: 30_000` and `retry: (n, err) => !(err instanceof AuthUnauthorizedError)`.
  - Test each factory with `vi.spyOn(global, "fetch")`: 200 → typed payload returned; 401 → throws `AuthUnauthorizedError`; network error → throws `AuthNetworkError`.
  - reviewer SKIP (lean) — mechanical wrapping of the generated client.
  - Commit on green.

## T11 — Frontend: `/analytics` tabbed refactor (AI tab byte-exact regression FIRST)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/AnalyticsAIPanel.tsx` (create — lift the existing AI page content verbatim)
  - `frontend/src/components/Analytics/AnalyticsAIPanel.test.tsx` (create — byte-exact regression)
  - `frontend/src/routes/_layout/analytics.tsx` (modify — replace the inline content with `<Tabs>` containing `<AnalyticsAIPanel />` + an `<EVChargingPanelPlaceholder />`; AI default)
  - `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` (create — minimal "EV Charging dashboard" placeholder shell; details land in T13–T17)
  - `frontend/src/components/Analytics/EVCharging/strings.ts` (create — Frozen UI strings module: tab labels, KPI labels, section headings, table column headers, filter labels, drawer panel headings; one `export const` per string)
  - `frontend/package.json` (modify — add `leaflet`, `react-leaflet`, `react-leaflet-cluster`, `@types/leaflet` deps; surface dep-add in `notes.md` per autonomous grant)
  - `frontend/package-lock.json` (regenerated by `npm install`)
- **Depends**: T10
- **Accept**:
  - `cd frontend && npx vitest run src/components/Analytics/AnalyticsAIPanel.test.tsx` green (regression pinned BEFORE the refactor — the test renders `<AnalyticsAIPanel />` and asserts byte-exact: `"AI Analytics"` heading, `"AI-driven insights, parts demand estimation, and recommendations"` subtitle, and the placeholder card body copy).
  - `cd frontend && npx vitest run` — all suites green (no AI-tab regression in other tests).
  - `make check-frontend` green.
- **Description**:
  - **TDD-first**. Write `AnalyticsAIPanel.test.tsx` BEFORE creating the component file. The test renders the component standalone (no router) and asserts every byte-exact string from the current `frontend/src/routes/_layout/analytics.tsx` is in the DOM. This is the load-bearing regression that pins the lift-verbatim contract from spec REQ-10.
  - Create `AnalyticsAIPanel.tsx` by literally cut-and-paste from the current `analytics.tsx` JSX subtree (the `<Box>` heading + the `<Card.Root>` placeholder). No copy edits, no token changes, no Chakra-version drift.
  - Create `EVChargingPanel.tsx` as a one-Card placeholder showing `"EV Charging dashboard"` text — body fleshed out across T13–T17.
  - Create `strings.ts` with every Frozen UI string from spec § "Frozen UI strings" as a named export. Use this module everywhere downstream — never inline the strings.
  - Refactor `analytics.tsx` to render `<Tabs.Root defaultValue="ai">` with `<Tabs.List>` containing `<Tabs.Trigger value="ai">{TAB_LABEL_AI}</Tabs.Trigger>` and `<Tabs.Trigger value="ev">{TAB_LABEL_EV_CHARGING}</Tabs.Trigger>`, plus matching `<Tabs.Content>` panels. Default value = `"ai"`. Selected-tab persistence via URL search param is OPTIONAL (spec REQ-10) — skip in this task; can land later without breaking tests.
  - Run `npm install` to refresh the lockfile after the dep-add. Surface dep-add in `notes.md` (the 4 packages, expected bundle-size increase, the dynamic-import follow-up flagged for T14).
  - Reviewer KEEPS (load-bearing AI-tab regression + dep-add + route file change).
  - Commit on green.

## T12 — Frontend: EV KPI tile row (REQ-11)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/EvKpiTiles.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` (modify — mount the KPI row at the top of the panel)
- **Depends**: T11
- **Accept**: `cd frontend && npx vitest run src/components/Analytics/EVCharging/EvKpiTiles.test.tsx` green AND `make check-frontend` green.
- **Description**:
  - TDD-first: assert all 5 KPI labels in byte-exact order from `strings.ts` (`Total Stations`, `Total Connectors`, `Available Now`, `AC / DC Mix`, `Fastest Charger`); assert numeric values render with `Intl.NumberFormat("en-US")` and the `style={{ fontVariantNumeric: "tabular-nums" }}` inline style (assert via `getComputedStyle` or `style` attribute); assert null `fastest_charger_kw` renders as `—`; assert `pct_available=12.5` renders as `12.5%`.
  - Implement 5 `<Card.Root bg="ui.surface" borderColor="ui.border" borderRadius="card">` tiles in a `<HStack>` (NOT `SimpleGrid` — 5 tiles fit horizontally at desktop). NO hex literals; only theme tokens.
  - Component takes a `data: EvStatsSummary` prop; the panel passes the `useQuery(evStatsSummaryQueryOptions()).data` through.
  - Reviewer KEEPS (frozen-string contract, numeric formatting compliance).
  - Commit on green.

## T13 — Frontend: stations map (REQ-12) + `markerColors` helper

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/markerColors.ts` (create — pure aggregate-availability → token-name function)
  - `frontend/src/components/Analytics/EVCharging/markerColors.test.ts` (create)
  - `frontend/src/components/Analytics/EVCharging/StationsMap.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/StationsMap.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` (modify — mount the map under section heading `"Stations Map"`)
- **Depends**: T12
- **Accept**: `cd frontend && npx vitest run src/components/Analytics/EVCharging/StationsMap.test.tsx src/components/Analytics/EVCharging/markerColors.test.ts` green AND `make check-frontend` green.
- **Description**:
  - TDD-first for `markerColors`:
    1. `available_count > 0` → `"ui.success"`.
    2. All connectors `OCCUPIED` → `"ui.warning"`.
    3. All connectors in `{OUT_OF_SERVICE, REMOVED}` → `"ui.error"`.
    4. Otherwise (no status, mixed unknown) → `"ui.text.muted"` (decorative-only exception per CLAUDE.md rule (a) — marker dots, NOT body text).
  - TDD-first for `StationsMap`:
    1. Renders `<MapContainer>` wrapped in `<Card.Root cursor="default">`.
    2. Section heading `"Stations Map"` byte-exact (sourced from `strings.ts`).
    3. Renders one `<Marker>` per fixture station (mock data: 3 stations); each marker's color prop matches the `markerColors` output.
    4. Clicking a marker fires the `onStationSelect` callback with the station id (spy via `vi.fn()`).
  - Implement:
    - `import "leaflet/dist/leaflet.css"` at top of `StationsMap.tsx` (surface in `notes.md` if `knip` flags).
    - Use `react-leaflet-cluster`'s `MarkerClusterGroup` as the parent of the marker list.
    - Lithuania-centered default view (`[55.3, 24.0]`, zoom 7).
    - All colors via `system.token.var("colors.ui.<token>")` — NO hex.
  - Reviewer KEEPS (new external dep on the render path + a11y considerations).
  - Commit on green.

## T14 — Frontend: stations table + EV-feature FilterModal (REQ-13)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/StationsTable.tsx` (create — uses `frontend/src/components/DataTable/DataTable.tsx`)
  - `frontend/src/components/Analytics/EVCharging/StationsTable.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/EvFilterModal.tsx` (create — mirrors `frontend/src/components/FleetDatabase/FilterModal.tsx` but for the 6 EV dimensions)
  - `frontend/src/components/Analytics/EVCharging/EvFilterModal.test.tsx` (create — URL search-param round-trip)
  - `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` (modify — mount the table under section heading `"Stations"`)
- **Depends**: T13
- **Accept**: `cd frontend && npx vitest run src/components/Analytics/EVCharging/StationsTable.test.tsx src/components/Analytics/EVCharging/EvFilterModal.test.tsx` green AND `make check-frontend` green.
- **Description**:
  - TDD-first table:
    1. 7 column headers byte-exact from `strings.ts` (`Operator`, `Station`, `Municipality`, `County`, `Connectors`, `Max Power`, `Status`).
    2. Numeric cells (`Connectors`, `Max Power`) carry `style={{ fontVariantNumeric: "tabular-nums" }}`.
    3. Clicking a row fires `onStationSelect(id)`.
    4. `<ActiveFilterChips>` row renders above the table when filters are set (mirroring `FleetDatabase`'s use).
  - TDD-first FilterModal:
    1. 6 filter labels byte-exact (`Operator`, `Municipality`, `County`, `Connector Type`, `Current Type`, `Status`).
    2. URL search-param round-trip: set filters via the modal → assert URL search params encoded; reload with the same URL → modal opens with the same filters pre-populated.
    3. Empty modal → cleared filters → empty `?filter=...` query.
  - Implement:
    - `StationsTable` consumes `useQuery(evStationsQueryOptions(filterSpec))`; passes the query function the encoded filter params.
    - `EvFilterModal` mirrors `FleetDatabase/FilterModal.tsx` shape — modal popup + per-dimension multi-select / radio. NO inline always-visible filter panel (ADR-0026).
    - Filter URL encoding: same `FilterSpec` shape used by `fleet-database`, scoped under a `evFilter` search-param key (or whatever the implementer chooses — surface the choice in `notes.md`).
  - Reviewer KEEPS (FilterModal pattern compliance + URL contract).
  - Commit on green.

## T15 — Frontend: 4 breakdown charts (REQ-14) — one graph per row

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` (modify — mount the 4 charts vertically below the table)
- **Depends**: T14
- **Accept**: `cd frontend && npx vitest run src/components/Analytics/EVCharging/charts/` green AND `make check-frontend` green.
- **Description**:
  - TDD-first per chart:
    1. Section heading byte-exact from `strings.ts` (`Charging by Operator`, `Charging by Municipality`, `AC vs DC`, `Connector Types`).
    2. Recharts primitive present (`BarChart` for 3; `PieChart` for AC vs DC) — assert via `.recharts-bar-rectangle` / `.recharts-pie-sector` selectors.
    3. Bar fill / pie fill use `system.token.var("colors.ui.primary")` — assert via the rendered `fill` attribute resolving to a CSS var, NOT a hex literal.
    4. Chart card wraps each chart in `<Card.Root cursor="default">`.
    5. Top-15-plus-Other folding for the two top-N charts.
  - Layout: charts MUST stack vertically inside `EVChargingPanel.tsx`. NO `SimpleGrid columns={...}` for the chart row. One chart per row at full container width per ADR-0027.
  - Reviewer KEEPS (token-fill + ADR-0027 compliance).
  - Commit on green.

## T16 — Frontend: station detail drawer (REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/StationDetailDrawer.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/StationDetailDrawer.test.tsx` (create)
  - `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` (modify — wire drawer open/close state to the map + table callbacks)
- **Depends**: T15
- **Accept**: `cd frontend && npx vitest run src/components/Analytics/EVCharging/StationDetailDrawer.test.tsx` green AND `make check-frontend` green.
- **Description**:
  - TDD-first:
    1. Drawer renders with `"Connectors"` and `"Recent Status"` panel headings byte-exact from `strings.ts`.
    2. Drawer opens when `stationId !== null`; closes via Esc, close button, backdrop click (Chakra defaults — assert each path closes the drawer).
    3. Connector list renders `connector_index`, `connector_type`, `current_type`, `power_kw kW`, `voltage V`, `amperage A`, latest status — numeric values tabular-nums.
    4. Recent Status list renders ≤20 snapshots in `observed_at DESC` order.
    5. NO `ui.text.muted` on body text (CLAUDE.md rule (a)).
  - Implement using Chakra v3 `Drawer` primitives — open from right at desktop width. Consumes `useQuery(evStationQueryOptions(stationId))`.
  - Wire `EVChargingPanel.tsx` to track `selectedStationId` state; pass `onStationSelect={(id) => setSelectedStationId(id)}` to both the map and the table.
  - Reviewer KEEPS (drawer a11y + frozen strings).
  - Commit on green.

## T17 — Frontend: frozen-strings pin (REQ-17) + analytics-flow integration test (REQ-19)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/strings.test.ts` (create — assert every export in `strings.ts` is the byte-exact value from spec § "Frozen UI strings")
  - `frontend/src/routes/_layout/-analytics-flow.test.tsx` (create — full mount, AI default, switch to EV, KPI / map / table / charts smoke)
- **Depends**: T16
- **Accept**: `cd frontend && npx vitest run src/components/Analytics/EVCharging/strings.test.ts src/routes/_layout/-analytics-flow.test.tsx` green AND `make check-frontend` green.
- **Description**:
  - `strings.test.ts`: literal `expect(X).toBe("<frozen string>")` per the spec's "Frozen UI strings" section. This is the canonical pin for REQ-17.
  - `-analytics-flow.test.tsx`: mount the `/analytics` route inside the TanStack Router `RouterProvider` test harness (mirror the existing `routes/_layout/` flow tests). Mock all backend calls happy-path. Assert:
    1. Default active tab is `"AI"` (assert via `aria-selected="true"` on the AI trigger).
    2. AI panel content is the byte-exact lifted copy (re-uses the regression assertions from T11's `AnalyticsAIPanel.test.tsx`).
    3. Click the EV trigger → EV panel renders.
    4. KPI tile labels + 5 section headings (`Stations Map`, `Stations`, `Charging by Operator`, `Charging by Municipality`, `AC vs DC`, `Connector Types`) appear byte-exact in the EV panel.
    5. Map container + DataTable + 4 Recharts surfaces present.
  - The `-` prefix on the test filename is mandatory inside `routes/_layout/` so TanStack Router file-based discovery does NOT treat it as a route.
  - Reviewer KEEPS (load-bearing integration coverage).
  - Commit on green.

## T18 — Final gate: cross-REQ integration test + design-review placeholder

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/ev_charging/test_final_gate.py` (create — single E2E asserting every backend REQ via observable behaviour)
  - `docs/specs/ev-charging-infrastructure/notes.md` (modify — append final-gate findings: row counts, cache hits, beat-schedule presence, any ADR-candidate flags from live-data observations)
- **Depends**: T17
- **Accept**:
  - `cd backend && uv run pytest tests/modules/ev_charging -v` — every test green.
  - `cd frontend && npx vitest run` — every test green.
  - `make check` — green (both sides).
  - `notes.md` has a `## Final-gate findings` section confirming: (a) all 4 tables present (`pg_tables`); (b) all 7 indexes present (`pg_indexes`); (c) catalog + status fixtures parse + ingest end-to-end; (d) prune deletes only old rows; (e) all 5 endpoints return shape-correct payloads with 401 on anonymous; (f) beat schedule contains the 3 entries; (g) any deviation from `react-leaflet-cluster` documented (per Pre-resolved decision §6); (h) any ADR-candidate flag from live-data observations (operator-name dupes; rollup table prototype).
- **Description**:
  - Write `test_final_gate.py` (TDD where possible — most of this is integration). Single test function exercises:
    - REQ-1, REQ-2: all 4 tables + 7 indexes present (`pg_tables` / `pg_indexes` query).
    - REQ-3, REQ-4: ingest the catalog twice, then the status twice; assert idempotency on catalog and append-only on status.
    - REQ-5: load `celery_app.conf.beat_schedule`; assert 3 entries.
    - REQ-6–9: hit each route once via the in-process test client; assert shape.
    - REQ-18: this test, plus the per-task suites, IS the test matrix; assert `make check-backend` passes from a clean tree (out-of-band check captured in notes).
  - Append findings to `notes.md`.
  - This task is the spec's executable contract per the data-ingestion-tp T13 pattern.

## Tdesign-1 — Apply design-review fixes (iteration 1)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/analytics.tsx`
  - `frontend/src/components/Analytics/EVCharging/StationsMap.tsx`
  - `frontend/src/components/Analytics/EVCharging/StationsTable.tsx`
  - `frontend/src/components/Analytics/EVCharging/EvFilterModal.tsx`
  - `frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx`
  - `frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.tsx`
  - `frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.tsx`
  - `frontend/src/components/Analytics/EVCharging/*.test.tsx`
  - `frontend/src/components/Analytics/EVCharging/charts/*.test.tsx`
- **Depends**: T18
- **Accept**: `make check-frontend` green AND `/design-review ev-charging-infrastructure` (iteration 2) no longer flags the 8 items in `design-review.md` iteration 1.
- **Description**:
  - See `docs/specs/ev-charging-infrastructure/design-review.md` iteration 1 (2026-05-12). Apply the 8 listed Fixes — do not refactor beyond them.
  - Fix 1 (high): map.invalidateSize on EV-tab activation via useMap + ResizeObserver child component in `StationsMap.tsx`.
  - Fix 2: AC vs DC empty-state copy when ac+dc==0.
  - Fix 3: Charging by Municipality empty-state copy when only "Unknown".
  - Fix 4: Stations table banner row when all rows have null Municipality/County/Max Power.
  - Fix 5: axe — leaflet markers `role="img"` + `aria-label`.
  - Fix 6: axe — `<main>` landmark + `<h1>` (srOnly) on `/analytics`.
  - Fix 7: visible `<Dialog.CloseTrigger>` X button on FilterModal.
  - Fix 8: KPI tiles gradient + 4xl value + icons (rubric §11 #1).
  - Update tests where Frozen UI strings remain byte-pinned but new copy is added (empty-state text, banner).
  - reviewer SKIP (lean) — design-reviewer IS the reviewer for this task.

## Tdesign-2 — Apply design-review fixes (iteration 2, FINAL cap)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx`
  - `frontend/src/components/Analytics/EVCharging/EvKpiTiles.test.tsx`
- **Depends**: Tdesign-1
- **Accept**: `make check-frontend` green AND iteration-3 design-review reports POLISHED (or final-cap acceptable) on the KPI tile layout — no value wrap at 1440px desktop.
- **Description**:
  - Iteration 2 found Fix 8 only partially landed: visual pattern (4xl + gradient + icons) is correct, but the 5-up `SimpleGrid` at 1440px only gives each tile ~204px and the 56px right-icon leaves ~100px for the value, causing `AC / DC Mix` and `Fastest Charger` values to wrap onto multiple lines.
  - Restructure the KPI row to give each tile ≥300px so all 4xl values render on a single line. Options the implementer can pick:
    (a) two-row layout: 3 lead tiles on row 1, 2 supporting tiles on row 2 (rubric §11 #1's canonical 3-up shape);
    (b) hide the icon on the narrower secondary tiles;
    (c) drop value size from 4xl → 3xl on the AC/DC + Fastest Charger tiles only (uneven, less ideal);
    (d) tighten tile internal padding + icon size on all 5 tiles.
  - Recommended: (a) — `<VStack gap={8}><HStack gap={6}>{tiles 0-2}</HStack><HStack gap={6}>{tiles 3-4}</HStack></VStack>`. Each lead tile gets ~440px, secondary tiles get ~660px each.
  - Keep every Frozen UI string byte-exact. Keep all existing tests passing. Add a test asserting no `wrap` on the value strings (e.g. `getComputedStyle(valueEl).whiteSpace === "nowrap"` or assert the value element's text content equals the expected formatted string with no inserted line break).
  - reviewer SKIP (lean) — design-reviewer IS the reviewer.

---

## Implementation notes

Appended by implementer/debugger/design-reviewer. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

### T10 notes

- (empty)

### T11 notes

- (empty)

### T12 notes

- (empty)

### T13 notes

- (empty)

### T14 notes

- (empty)

### T15 notes

- (empty)

### T16 notes

- (empty)

### T17 notes

- (empty)

### T18 notes

- (empty — final-gate findings go here)

### Tdesign-1 notes

- See `notes.md` § "Tdesign-1 notes" for the per-fix breakdown,
  byte-exact new copy, KPI gradient tokens chosen, and final-gate
  results. All 8 design-review iteration 1 items applied; gate green;
  130/130 EV-charging tests pass; full `make check-frontend` exits 0.
