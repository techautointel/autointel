# Design: EV Charging Infrastructure (Ingestion + API + UI)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Land an end-to-end vertical slice for the data.gov.lt/datasets/1854 EV charging feeds
inside a new `ev_charging` bounded context (`backend/app/modules/ev_charging/`) that
mirrors the canonical module shape established by `vehicles` and `parts` (ADR-0003 /
ADR-0017). The two DATEX II v3 XML feeds are parsed via `lxml.iterparse` (streaming —
the catalog feed is ~17 MB) inside a pair of pure parser functions; the parser output
flows through a thin service layer that does upsert (catalog → `ev_station` +
`ev_connector`) or append-only insert (status → `ev_status_snapshot`) with provenance
tracked via `ev_ingestion_run.id`. Both feeds are exposed as both a Typer CLI
(`app.modules.ev_charging.cli`, mirroring `app.modules.auth.cli`) and a Celery task
pair on the shared beat schedule (ADR-0008). The five read endpoints under
`/api/v1/ev/*` reuse the existing `current_active_user` gate (ADR-0007) and the
`get_redis_cache` dependency (ADR-0009) for path+sorted-querystring response
caching. On the frontend, `/analytics` is refactored — surgically, with a byte-exact
regression-pinned vitest for the AI panel content lifted verbatim — into a 2-tab
Chakra v3 `<Tabs>` layout. The new EV dashboard lives inside a single
`EVChargingPanel.tsx` component that composes a KPI tile row, a `react-leaflet` +
`react-leaflet-cluster` station map, a `FilterModal`-pattern stations table
(ADR-0026), four one-graph-per-row breakdown charts (ADR-0027), and a station
detail drawer. New deps (`lxml` backend; `leaflet` / `react-leaflet` /
`react-leaflet-cluster` frontend) are added in their respective scaffolding tasks
under the loop's autonomous-grant umbrella. No new sidebar entry; no new route file.

## Architecture

```mermaid
flowchart LR
    A[vialietuva.lt<br/>DATEX II XML] -->|HTTP GET| B[lxml.iterparse<br/>parser]
    B --> C1[catalog ingest<br/>service]
    B --> C2[status ingest<br/>service]
    C1 -->|upsert + hash skip| D[(Postgres<br/>ev_station<br/>ev_connector)]
    C2 -->|append-only| D2[(Postgres<br/>ev_status_snapshot)]
    C1 -.->|provenance| D3[(ev_ingestion_run)]
    C2 -.->|provenance| D3
    CLI[cli.py<br/>ingest-catalog/<br/>ingest-status] --> C1
    CLI --> C2
    CEL[Celery beat<br/>6h catalog<br/>5min status<br/>1d prune] --> C1
    CEL --> C2
    CEL -->|DELETE older than<br/>EV_STATUS_RETENTION_DAYS| D2
    F[React<br/>/analytics<br/>EV Charging tab] -->|HTTP+cookie auth| R[FastAPI<br/>/api/v1/ev/*]
    R -->|cache GET| RC[(Redis DB 0<br/>60s status / 10m catalog)]
    R --> S[ev_charging.services]
    S --> D
    S --> D2
    R -->|miss| S
    F --> M[react-leaflet<br/>+ cluster]
    F --> T[FilterModal table]
    F --> CH[Recharts<br/>4 one-graph-per-row]
    F --> DR[Station detail<br/>drawer]
```

## File plan

### Create — backend

- `backend/app/modules/ev_charging/__init__.py` — empty package marker
- `backend/app/modules/ev_charging/models.py` — `EvStation`, `EvConnector`, `EvStatusSnapshot`, `EvIngestionRun` SQLAlchemy 2.x ORM
- `backend/app/modules/ev_charging/schemas.py` — Pydantic request/response shapes (`StationSummary`, `StationDetail`, `ConnectorDetail`, `RecentStatusItem`, `EvStatsSummary`, `EvBucketRow`, `EvBucketResponse`, `StationsListQuery`)
- `backend/app/modules/ev_charging/parser.py` — pure `parse_catalog_stream(file)` and `parse_status_stream(file)` generators (lxml.iterparse-based, namespace-aware, no DB import)
- `backend/app/modules/ev_charging/services.py` — `ingest_catalog`, `ingest_status`, `prune_status_snapshots`, `list_stations`, `get_station`, `stats_summary`, `stats_by_operator`, `stats_by_municipality`, `stats_by_connector_type`
- `backend/app/modules/ev_charging/routes.py` — `APIRouter(prefix="/ev", tags=["ev-charging"])` with the 5 endpoints + Redis cache wrappers
- `backend/app/modules/ev_charging/cli.py` — Typer `ingest-catalog` + `ingest-status` mirroring `auth/cli.py` (uses `_SESSION_FACTORY` test seam)
- `backend/app/modules/ev_charging/tasks.py` — Celery `ingest_ev_catalog`, `ingest_ev_status`, `prune_ev_status_snapshots`
- `backend/alembic/versions/<rev>_ev_charging.py` — single migration creating 4 tables + 8 indexes
- `backend/tests/modules/ev_charging/__init__.py` — empty
- `backend/tests/modules/ev_charging/conftest.py` — fixture helpers (sample XML loaders, DB session)
- `backend/tests/modules/ev_charging/fixtures/catalog-sample.xml` — hand-crafted DATEX II Table fragment (≥3 stations × ≥2 connectors each)
- `backend/tests/modules/ev_charging/fixtures/status-sample.xml` — matching Status fragment for the same stations
- `backend/tests/modules/ev_charging/test_models.py` — column-shape + index assertions
- `backend/tests/modules/ev_charging/test_parser.py` — pure-function parser unit tests
- `backend/tests/modules/ev_charging/test_services.py` — ingest idempotency, status append, retention, queries
- `backend/tests/modules/ev_charging/test_routes.py` — 5-endpoint integration tests (auth + cache + filters + bbox)
- `backend/tests/modules/ev_charging/test_cli.py` — CLI runs the same code paths as Celery
- `backend/tests/modules/ev_charging/test_tasks.py` — beat schedule + task-callable presence
- `backend/tests/modules/ev_charging/test_migration_file.py` — text assertions on the migration file
- `docs/specs/ev-charging-infrastructure/notes.md` — risk register + per-task notes + benchmark/final-gate findings

### Create — frontend

- `frontend/src/lib/evCharging.ts` — typed API client wrappers (`evStationsQueryOptions`, `evStationQueryOptions`, `evStatsSummaryQueryOptions`, `evStatsByOperatorQueryOptions`, `evStatsByMunicipalityQueryOptions`, `evStatsByConnectorTypeQueryOptions`) on top of the regenerated openapi-ts client
- `frontend/src/lib/evCharging.test.ts` — query-options factory smoke tests (mock `fetch`)
- `frontend/src/components/Analytics/AnalyticsAIPanel.tsx` — the existing AI page content lifted verbatim
- `frontend/src/components/Analytics/AnalyticsAIPanel.test.tsx` — byte-exact regression pin
- `frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx` — top-level EV tab composition
- `frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx` — KPI tile row
- `frontend/src/components/Analytics/EVCharging/EvKpiTiles.test.tsx`
- `frontend/src/components/Analytics/EVCharging/StationsMap.tsx` — react-leaflet + cluster map
- `frontend/src/components/Analytics/EVCharging/StationsMap.test.tsx`
- `frontend/src/components/Analytics/EVCharging/markerColors.ts` — pure marker-color logic + theme-token sourced palette
- `frontend/src/components/Analytics/EVCharging/markerColors.test.ts`
- `frontend/src/components/Analytics/EVCharging/StationsTable.tsx` — DataTable + FilterModal pattern
- `frontend/src/components/Analytics/EVCharging/StationsTable.test.tsx`
- `frontend/src/components/Analytics/EVCharging/EvFilterModal.tsx` — feature-local FilterModal mirroring `FleetDatabase/FilterModal.tsx`
- `frontend/src/components/Analytics/EVCharging/EvFilterModal.test.tsx`
- `frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.tsx`
- `frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.tsx`
- `frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.tsx`
- `frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.tsx`
- `frontend/src/components/Analytics/EVCharging/charts/*.test.tsx` (one per chart)
- `frontend/src/components/Analytics/EVCharging/StationDetailDrawer.tsx`
- `frontend/src/components/Analytics/EVCharging/StationDetailDrawer.test.tsx`
- `frontend/src/components/Analytics/EVCharging/strings.ts` — Frozen UI strings hoisted into one module
- `frontend/src/routes/_layout/-analytics-flow.test.tsx` — integration flow test (AI default + EV switch + KPI / map / table / charts smoke)

### Modify

- `backend/app/core/config.py` — add `EV_STATUS_RETENTION_DAYS: int = 30` and the two source-URL config keys (defaults match spec table)
- `backend/app/core/celery.py` — register `app.modules.ev_charging` in `autodiscover_tasks`; install the 3 beat-schedule entries (`ingest_ev_catalog` every 6h, `ingest_ev_status` every 5 min, `prune_ev_status_snapshots` daily)
- `backend/app/api/main.py` — register `from app.modules.ev_charging.routes import router as ev_charging_router` + `api_router.include_router(ev_charging_router)`
- `backend/alembic/env.py` — add `from app.modules.ev_charging import models as _ev_models  # noqa: F401`
- `backend/pyproject.toml` — add `lxml` runtime dep (NEW)
- `frontend/package.json` — add `leaflet`, `react-leaflet`, `react-leaflet-cluster`, `@types/leaflet` deps (NEW)
- `frontend/src/routes/_layout/analytics.tsx` — refactor to 2-tab Chakra `<Tabs>`; AI tab renders `<AnalyticsAIPanel />`, EV tab renders `<EVChargingPanel />`; default tab = AI
- `frontend/src/client/` — regenerated via `make generate-client` (openapi-ts)

## Data model

```python
# backend/app/modules/ev_charging/models.py (sketch)
class EvStation(Base):
    __tablename__ = "ev_station"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    site_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    site_version: Mapped[str | None] = mapped_column(Text)
    station_id: Mapped[str] = mapped_column(Text, nullable=False)
    station_version: Mapped[str | None] = mapped_column(Text)
    operator_name: Mapped[str | None]
    operator_phone: Mapped[str | None]
    operator_url: Mapped[str | None]
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    address: Mapped[str | None]
    municipality: Mapped[str | None]
    county: Mapped[str | None]
    last_updated: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    raw_xml_hash: Mapped[bytes | None] = mapped_column(LargeBinary)

class EvConnector(Base):
    __tablename__ = "ev_connector"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("ev_station.id", ondelete="CASCADE"), nullable=False)
    connector_index: Mapped[int] = mapped_column(Integer, nullable=False)
    connector_type: Mapped[str | None]
    power_kw: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    current_type: Mapped[str | None]  # CHECK in migration
    voltage: Mapped[int | None]
    amperage: Mapped[int | None]
    last_updated: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    __table_args__ = (UniqueConstraint("station_id", "connector_index"),)

class EvStatusSnapshot(Base):
    __tablename__ = "ev_status_snapshot"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    connector_id: Mapped[int] = mapped_column(ForeignKey("ev_connector.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str]
    observed_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    ingestion_run_id: Mapped[int] = mapped_column(ForeignKey("ev_ingestion_run.id"), nullable=False)

class EvIngestionRun(Base):
    __tablename__ = "ev_ingestion_run"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    source_url: Mapped[str]
    feed_kind: Mapped[str]  # CHECK ('catalog','status') in migration
    stations_seen: Mapped[int | None]
    connectors_seen: Mapped[int | None]
    status_rows_inserted: Mapped[int | None]
    error: Mapped[str | None]
```

Indexes (per REQ-2):
- `ev_station(operator_name)`, `ev_station(municipality)`, `ev_station(county)`, `ev_station(latitude, longitude)` (BTREE composite)
- `ev_connector(connector_type)`, `ev_connector(current_type)`
- `ev_status_snapshot(connector_id, observed_at DESC)`

## API contract

All endpoints below require `current_active_user` (401 anonymous). Path-prefix
`/api/v1/ev`. Status-derived endpoints cached 60 s; catalog-only endpoints cached
10 min. Cache key = `path + sorted(query_string)`.

| Method | Path | Request | Response | Cache | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/ev/stations` | `operator`, `municipality`, `county`, `connector_type`, `current_type`, `status`, `bbox`, `page`, `page_size` | `Page[StationSummary]` | 60 s | bbox = `minLng,minLat,maxLng,maxLat`; `status` filter uses latest-per-connector snapshot |
| GET | `/api/v1/ev/stations/{id}` | path id | `StationDetail` w/ connectors + `recent_history[≤20]` | 60 s | 404 `{"detail": "station not found"}` |
| GET | `/api/v1/ev/stats/summary` | — | `EvStatsSummary` | 60 s | KPI tile payload |
| GET | `/api/v1/ev/stats/by-operator` | — | `EvBucketResponse` | 10 min | sorted by `connector_count` desc; NULL → `"Unknown"` |
| GET | `/api/v1/ev/stats/by-municipality` | — | `EvBucketResponse` | 10 min | as above |
| GET | `/api/v1/ev/stats/by-connector-type` | — | `EvBucketResponse` | 10 min | as above |

OpenAPI delta auto-generated; frontend client regenerated via `make generate-client`.

## Test strategy

- **Unit (pytest)**:
  - `test_parser.py`: catalog parser against `catalog-sample.xml` (≥3 stations, ≥2 connectors each); status parser against `status-sample.xml`; unknown `current_type` → `None` + single warning; unknown status → stored verbatim + single warning.
  - `test_models.py`: column shape + index/UNIQUE/CHECK presence via `Base.metadata`.
- **Integration (pytest + testcontainer Postgres)**:
  - `test_services.py`: `ingest_catalog` twice on the same fixture → second run skips via `raw_xml_hash`; `ingest_status` appends rows; `prune_status_snapshots` deletes rows older than `EV_STATUS_RETENTION_DAYS`.
  - `test_routes.py`: each endpoint shape + 401 anonymous + filter / bbox / pagination matrix.
  - `test_cli.py`: CLI runs the same code path as `ingest_catalog`/`ingest_status` services.
  - `test_tasks.py`: beat schedule entries present + each Celery task callable.
  - `test_migration_file.py`: regex assertions over the migration file text (4 `create_table` + 7 `create_index`).
- **Frontend (vitest + jsdom)**:
  - `AnalyticsAIPanel.test.tsx`: byte-exact regression on the lifted AI content (heading, subtitle, placeholder copy).
  - `markerColors.test.ts`: pure function over the four input shapes (any available / all occupied / all OOS or removed / otherwise).
  - `EvFilterModal.test.tsx`: URL search-param round-trip per ADR-0026; byte-exact filter labels.
  - `EvKpiTiles.test.tsx`: byte-exact tile labels + tabular-nums formatting.
  - `StationsMap.test.tsx`: renders inside `<MapContainer>`; markers carry color from `markerColors`.
  - `StationsTable.test.tsx`: column-header byte-exact; row click opens drawer (callback fired).
  - One test per chart asserting Recharts primitive + theme-token fill (no hex literals).
  - `StationDetailDrawer.test.tsx`: open/close + `"Connectors"` + `"Recent Status"` panels.
  - `-analytics-flow.test.tsx`: mounts `/analytics`; asserts default = AI tab; switches to EV; KPI / map / table / 4 chart section headings render byte-exact; default landing tab is AI on first mount.
- **E2E**: out of scope per CLAUDE.md (browser-probe is not a `/loop` gate).
- **Design review** (REQ-20, ADR-0022): single synthetic `Tdesign-1` task placeholder; `/loop` step 7.5 may append up to one more, capped at 2 per ADR-0022.

## Risks & rollback

- **DATEX II parser correctness** — xmlns prefixes must be tracked via lxml's namespace map; hard-coded `{namespace}localname` strings break when the publisher renames a prefix. *Mitigation*: ship parser tests against the vendored fixture FIRST; on first live run, diff the parsed counts against an `xmllint --xpath 'count(...)'` sanity check (recorded in `notes.md`).
- **Map bundle size** — `leaflet` + `react-leaflet` + `react-leaflet-cluster` adds ~150 KB minified. *Mitigation*: dynamic import the map component inside the EV tab so the AI tab and unrelated routes don't pay the cost; `knip` will catch unused imports.
- **`leaflet` CSS** — `import "leaflet/dist/leaflet.css"` must land in the panel or the main entry; if `knip` flags the CSS import as unused, surface in `notes.md`.
- **Status table growth** — at 50 k rows / 5 min worst-case, the 30-day retention bound is ~432 M rows. *Mitigation*: prune task ships in the same migration wave (T08); follow-up ADR-candidate captures the option to materialise an hourly rollup.
- **Tabbed-refactor regression** — the AI tab content MUST be byte-exact identical post-refactor. *Mitigation*: pin via vitest regression in T02 BEFORE refactoring the route file in T03 (TDD).
- **Dependency lockfile drift** — new backend dep (`lxml`) and frontend deps require lockfile updates. *Mitigation*: T05 (backend dep add) and T11 (frontend dep add) are gated on `make check-backend` / `make check-frontend` passing post-install, which catches lockfile mismatches.
- **Coordinate system** — DATEX II publishes WGS84 lat/lng directly; verify against fixture before trusting. *Mitigation*: T04 parser test asserts the fixture's known lat/lng tuple matches the parser output to 6 decimal places.
- **Operator-name dupes** — verbatim storage per Pre-resolved decision §13. *Mitigation*: implementer raises an ADR-candidate note if the live by-operator breakdown surfaces obvious collisions; explicitly OUT of scope here.

- **Rollback**: `git revert <commit>` + `alembic downgrade -1` rolls the schema back cleanly (4-table create flips to 4-table drop in reverse-FK order: status_snapshot → ingestion_run → connector → station). No cross-spec coupling.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/ev-charging-infrastructure/spec.md`

NEW runtime deps (autonomous-grant covered — implementer adds, gates catch lockfile drift):
- Backend: `lxml` (streaming XML)
- Frontend: `leaflet`, `react-leaflet`, `react-leaflet-cluster`, `@types/leaflet`

## Decisions recorded

- No new ADRs proposed by this spec. Two ADR-candidate triggers documented in `notes.md` per the spec's pre-resolved decisions:
  1. If implementer prototypes an hourly status-rollup table → ADR.
  2. If by-operator breakdown surfaces obvious dupes → ADR for canonicalisation.
- Existing ADRs cited: 0003 (module shape), 0007 (auth gate), 0008 (Celery beat), 0009 (Redis cache), 0011 (Logfire spans), 0012 (TanStack file-routed), 0017 (module reinforcement), 0021 (Chakra v3 + tokens), 0026 (FilterModal), 0027 (one-graph-per-row).
