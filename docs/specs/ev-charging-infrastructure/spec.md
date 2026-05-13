# Spec: EV Charging Infrastructure (Ingestion + API + UI)

> **Slug:** `ev-charging-infrastructure`  **Priority:** P2  **Source:** `docs/features.md` § DL-3 (EV charging stations — data.gov.lt/datasets/1854)

## Background

End-to-end vertical for the **EV charging infrastructure** dataset (`data.gov.lt/datasets/1854`,
published by Via Lietuva). Two DATEX II v3 XML feeds — `EnergyInfrastructureTablePublication`
(catalog: site / station / connector master data, ~17 MB, refreshed several times a day) and
`EnergyInfrastructureStatusPublication` (per-connector live status, refreshed frequently) —
land in a new `ev_charging` bounded context, are exposed through `/api/v1/ev/*` endpoints,
and surface in the frontend as a new **"EV Charging" tab inside the existing `/analytics`
route** (the existing AI page content moves into an "AI" tab) covering map + filterable
table + KPI tiles + breakdown charts + station-detail drawer. This is the first spec in
the project that mixes ingestion + API + UI in a single deliverable so the orchestrator
can `/loop` the whole vertical end-to-end. The REQ blocks below are **cleanly partitioned**
(Schema / Ingestion / API / Frontend / Tests / Design review) so the planner can split
them into ordered task waves.

### Why one spec (not three)

The catalog and status feeds are tightly coupled (status rows reference connector PKs the
catalog ingestion creates). The UI consumes both. Splitting into 3 specs would force
either stubs or out-of-order merges. Planner is free to gate task waves on each other,
but the contract is single.

### Source feeds (no auth required)

| Feed | URL | Cadence |
|---|---|---|
| Catalog | https://ev.vialietuva.lt/publicdata/EnergyInfrastructureTablePublication | every 6h |
| Status | https://ev.vialietuva.lt/publicdata/EnergyInfrastructureStatusPublication | every 5 min |

### Architectural placement

Per ADR-0003 / ADR-0017 (modular monolith, bounded contexts): code lands in
`backend/app/modules/ev_charging/` with the standard `routes.py` / `models.py` /
`schemas.py` / `services.py` shape plus an `ingestion.py` submodule and a `cli.py`
mirroring `backend/app/modules/auth/cli.py`. Frontend places the EV dashboard as a
**second tab inside the existing `/analytics` route** — the current AI landing-page
content becomes the "AI" tab (default), and the new EV dashboard becomes the
"EV Charging" tab. The sidebar entry stays a single "Analytics" entry pointing at
`/analytics`. This is a deliberate, narrowly-scoped refactor of the existing
`frontend/src/routes/_layout/analytics.tsx` (≈30 lines today): a simple Chakra v3
`<Tabs>` component with two `TabList` entries and two `TabPanels`. The AI tab panel
contains the **verbatim** lift of the existing AI page content — no regression in
look or copy.

### Pre-resolved decisions (do NOT re-litigate)

1. **Bounded context**: `backend/app/modules/ev_charging/` per ADR-0003 / ADR-0017.
2. **Auth**: every `/api/v1/ev/*` endpoint requires `current_active_user` (ADR-0007).
   Anonymous request → 401.
3. **Background jobs**: Celery beat schedule registers `ingest_ev_catalog` (every 6h)
   and `ingest_ev_status` (every 5 min) per ADR-0008. Both tasks are dependency additions
   to the existing beat schedule; the implementer registers them, the orchestrator does
   not need to gate on human approval (per the lean-mode autonomous grant on this loop).
4. **Caching**: Redis (ADR-0009) wraps the response of status-derived endpoints with
   TTL = 60s and catalog-derived endpoints with TTL = 10 min. Cache key includes
   `current_user.id` only where the response differs per user — none of the v1 endpoints
   are user-scoped, so cache keys are global per query-string.
5. **XML parser**: `lxml` streaming (`iterparse`) to keep memory flat on the ~17 MB
   catalog. `lxml` is a NEW backend dependency (see Dependencies section).
6. **Map library**: `react-leaflet` (+ `leaflet`) is the default — open-source, lightweight,
   well-supported, no SSR needed. **Clustering** is provided by `react-leaflet-cluster`
   (wraps `leaflet.markercluster` and plays nicely with `react-leaflet`). All three are
   NEW frontend dependencies (see Dependencies section). The planner / implementer may
   deviate from `react-leaflet-cluster` ONLY on a concrete blocker (bundle size >200 KB,
   SSR breakage, etc.); deviation MUST be surfaced in `notes.md`.
7. **Status enum** is stored as `TEXT` (NOT a Postgres `ENUM` type) for forward
   compatibility — the publisher can add new values without a migration. The application
   layer normalises and validates against the known set `{AVAILABLE, OCCUPIED,
   OUT_OF_SERVICE, REMOVED, UNKNOWN}` and persists any unseen value verbatim with a
   single Logfire warning per unseen value per ingest run.
8. **Idempotency**: catalog ingest is upsert-by-natural-key (`site_id` for stations,
   `(station_id, connector_index)` for connectors); status ingest is APPEND-ONLY into
   `ev_status_snapshot`. `ev_station.raw_xml_hash` lets the catalog upsert skip rewrites
   when nothing changed for a given station.
9. **Snapshot retention**: status snapshots can grow large (≈ 50k rows / 5 min worst
   case). v1 ships a Celery beat job `prune_ev_status_snapshots` that DELETEs raw rows
   older than **30 days**. A follow-up spec MAY materialize hourly rollups in a separate
   table; if the implementer adopts that pattern, capture as an ADR. The 30-day window
   is not a hard contract — it lives in config (`EV_STATUS_RETENTION_DAYS`, default 30).
10. **Lookup endpoints**: out of scope. The 3 catalog-derived breakdown endpoints
    (`by-operator`, `by-municipality`, `by-connector-type`) are SQL `GROUP BY` snapshots
    of `ev_station` / `ev_connector`; no separate lookup tables.
11. **Snapshot semantics**: unlike `vehicle_snapshots`, `ev_station` / `ev_connector` are
    LIVE (single mutable "current" row per natural key). The publisher's `last_updated`
    timestamp is preserved per row; cross-snapshot history is captured only for
    per-connector STATUS via `ev_status_snapshot`.
12. **Localisation**: page-title, tab labels, KPI labels, table headers, chart titles,
    filter labels, and drawer headings are all **English** strings, matching every other
    dashboard. See "Frozen UI strings" below; tests assert byte-exact.
13. **Operator-name normalisation**: NONE on ingest. Operator names are stored verbatim
    from the DATEX II `fac:name/com:values/com:value[@lang='lt']` text node. If the
    by-operator breakdown surfaces obvious duplicates in real data (e.g. `"Ignitis ON"`,
    `"ignitis on"`, `"Ignitis ON "`), the implementer raises an **ADR-candidate note for
    a follow-up canonicalisation step** — explicitly OUT of scope for this feature.
14. **`/analytics` tabbed refactor**: the existing single-purpose `/analytics` page
    (`frontend/src/routes/_layout/analytics.tsx`) becomes a 2-tab layout (`AI`,
    `EV Charging`) using Chakra v3 `<Tabs>` (or the token-pinned tab equivalent). The
    AI tab panel contains the existing page content **lifted verbatim**; the EV
    Charging tab panel hosts the new dashboard. Default landing tab = `"AI"` (preserves
    current behaviour for any existing bookmark). The sidebar still has a single
    `"Analytics"` entry pointing at `/analytics`.

## Summary

Ship a new `ev_charging` bounded context with:

- **4 database tables** in one Alembic migration (`ev_station`, `ev_connector`,
  `ev_status_snapshot`, `ev_ingestion_run`).
- **Streaming XML ingestion** (catalog + status) via `lxml`, exposed both as a Celery
  task pair (with beat schedule) and a one-shot CLI command.
- **5 read API endpoints** under `/api/v1/ev/*` (list, detail, summary KPIs, 3
  breakdown stats) — all auth-gated and Redis-cached.
- **Refactor of `frontend/src/routes/_layout/analytics.tsx`** into a 2-tab layout
  (`AI`, `EV Charging`); existing AI content lifted verbatim into the AI tab; the
  EV dashboard mounts inside the EV Charging tab. **No new sidebar entry** — the
  existing `Analytics` entry is reused.
- **EV Charging tab content**: KPI tile row + clustered status-coloured map +
  filterable stations table (FilterModal pattern per ADR-0026) + one-graph-per-row
  breakdown charts (ADR-0027) + station detail drawer with connectors + recent
  status history.
- **Retention** prune job for status snapshots (30 days, config-driven).

## Dependencies (NEW)

These are NEW additions beyond the current `pyproject.toml` / `package.json`. The user
has granted full autonomy for this loop, so the orchestrator does NOT human-gate them,
but they are listed here so reviewers see them:

- Backend: `lxml` (streaming XML parse for the DATEX II feeds; pure-Python `xml.etree`
  is workable but `lxml.iterparse` has materially better memory/perf at 17 MB).
- Frontend: `leaflet` + `react-leaflet` + `react-leaflet-cluster` (clustered
  status-coloured station map). `react-leaflet-cluster` is the pinned cluster
  implementation per Pre-resolved decision §6; deviation only on a concrete blocker
  (bundle size, SSR), surfaced in `notes.md`.

## Requirements (EARS-lite)

### Schema & migration

- **REQ-1**: WHEN `alembic upgrade head` is applied, THE SYSTEM SHALL create
  `ev_station`, `ev_connector`, `ev_status_snapshot`, and `ev_ingestion_run` in a
  single migration revision.
  - **Acceptance**:
    - `ev_station(id PK, site_id TEXT UNIQUE NOT NULL, site_version TEXT NULL,
      station_id TEXT NOT NULL, station_version TEXT NULL, operator_name TEXT NULL,
      operator_phone TEXT NULL, operator_url TEXT NULL, latitude DOUBLE PRECISION
      NULL, longitude DOUBLE PRECISION NULL, address TEXT NULL, municipality TEXT
      NULL, county TEXT NULL, last_updated TIMESTAMPTZ NULL, first_seen_at TIMESTAMPTZ
      NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL, raw_xml_hash BYTEA NULL)`.
    - `ev_connector(id PK, station_id BIGINT NOT NULL REFERENCES ev_station(id) ON
      DELETE CASCADE, connector_index INT NOT NULL, connector_type TEXT NULL,
      power_kw NUMERIC(6,2) NULL, current_type TEXT NULL CHECK (current_type IN
      ('AC','DC') OR current_type IS NULL), voltage INT NULL, amperage INT NULL,
      last_updated TIMESTAMPTZ NULL, UNIQUE (station_id, connector_index))`.
    - `ev_status_snapshot(id PK, connector_id BIGINT NOT NULL REFERENCES
      ev_connector(id) ON DELETE CASCADE, status TEXT NOT NULL, observed_at
      TIMESTAMPTZ NOT NULL, ingestion_run_id BIGINT NOT NULL REFERENCES
      ev_ingestion_run(id))`.
    - `ev_ingestion_run(id PK, started_at TIMESTAMPTZ NOT NULL, finished_at TIMESTAMPTZ
      NULL, source_url TEXT NOT NULL, feed_kind TEXT NOT NULL CHECK (feed_kind IN
      ('catalog','status')), stations_seen INT NULL, connectors_seen INT NULL,
      status_rows_inserted INT NULL, error TEXT NULL)`.
    - The Alembic migration is **human-gated** by default per CLAUDE.md autonomous-loop
      policy; the user's overnight grant (`feedback_apply_migrations`) means this
      orchestrator iteration MAY apply it directly. The implementer surfaces the command
      and runs `uv run alembic upgrade head` after the migration lands.

- **REQ-2**: WHEN the tables are created, THE SYSTEM SHALL ship the index set the v1
  query patterns require.
  - **Acceptance**:
    - Index on `ev_station(operator_name)`, `ev_station(municipality)`,
      `ev_station(county)`, and a GIN/BTREE composite on `(latitude, longitude)` for
      bbox queries (BTREE composite is sufficient for v1; revisit if perf bites).
    - Index on `ev_connector(connector_type)`, `ev_connector(current_type)`.
    - Index on `ev_status_snapshot(connector_id, observed_at DESC)` — partitioned-friendly
      shape so a future partitioning migration is non-breaking.
    - No additional speculative indexes.

### Ingestion (CLI + Celery)

- **REQ-3**: WHEN an operator runs `uv run python -m app.modules.ev_charging.cli
  ingest-catalog [--url URL]`, THE SYSTEM SHALL stream-parse the catalog XML and
  upsert `ev_station` + `ev_connector` rows.
  - **Acceptance**:
    - Parse uses `lxml.iterparse` (streaming, NOT `etree.parse` of the whole document).
    - Per station: upsert by `site_id`; compute `raw_xml_hash = SHA-256` of the
      canonical-bytes form of the station's XML subtree; if `raw_xml_hash` matches the
      stored value, SKIP the row (no UPDATE) and increment a `stations_skipped` counter.
    - Operator name is stored **verbatim** from
      `fac:name/com:values/com:value[@lang='lt']` — no whitespace trimming, no case
      normalisation, no de-duplication. Per Pre-resolved decision §13.
    - Per connector: upsert by `(station_id, connector_index)`; capture `connector_type`,
      `power_kw`, `current_type`, `voltage`, `amperage`, `last_updated`.
    - On unknown `current_type` value (neither `AC` nor `DC`), store NULL and log a
      single Logfire warning per unseen value per run.
    - `first_seen_at` is set on INSERT only; `last_seen_at` is updated on every run
      regardless of hash-skip.
    - An `ev_ingestion_run` row (`feed_kind='catalog'`) is created at run start and
      updated at finish with `stations_seen`, `connectors_seen`, `finished_at`, and
      (on exception) `error` truncated to 4 KB.
    - Exit code 0 on success; non-zero on uncaught exception.

- **REQ-4**: WHEN an operator runs `uv run python -m app.modules.ev_charging.cli
  ingest-status [--url URL]`, THE SYSTEM SHALL stream-parse the status feed and
  APPEND rows to `ev_status_snapshot`.
  - **Acceptance**:
    - Parse uses `lxml.iterparse`.
    - For each `(site_id, station_id, connector_index, status, observed_at)` tuple,
      resolve `connector_id` via the existing `ev_connector` row; if the connector
      is unknown, SKIP and log one warning per unknown `(site_id, station_id,
      connector_index)` per run.
    - Status string is normalised against `{AVAILABLE, OCCUPIED, OUT_OF_SERVICE,
      REMOVED, UNKNOWN}`; unseen values are stored verbatim (TEXT column, no enum
      constraint) and trigger a single warning per unseen value per run.
    - Rows are inserted in batches (default 1,000 per `INSERT VALUES`).
    - An `ev_ingestion_run` row (`feed_kind='status'`) records `status_rows_inserted`
      and `finished_at`.

- **REQ-5**: WHEN the Celery beat schedule is loaded, THE SYSTEM SHALL register
  `ingest_ev_catalog` (every 6h) and `ingest_ev_status` (every 5 min) tasks plus
  `prune_ev_status_snapshots` (daily) per ADR-0008.
  - **Acceptance**:
    - The two ingest tasks call the same code paths as the CLI (no duplication).
    - The prune task deletes `ev_status_snapshot` rows with
      `observed_at < now() - INTERVAL :EV_STATUS_RETENTION_DAYS days` (default 30,
      from settings).
    - Beat schedule entries are unit-tested for presence + cadence.

### Read API

All endpoints below:

- live under `backend/app/modules/ev_charging/routes.py` per ADR-0003;
- require `current_active_user` per ADR-0007 — anonymous → 401;
- Redis-cache the JSON response per ADR-0009 with TTL 60s for status-derived endpoints
  (`/stations`, `/stations/{id}`, `/stats/summary`) and TTL 10 min for catalog-only
  endpoints (`/stats/by-operator`, `/stats/by-municipality`, `/stats/by-connector-type`);
  cache key = endpoint path + sorted query string (no user-scoping in v1).

- **REQ-6**: WHEN a client calls `GET /api/v1/ev/stations`, THE SYSTEM SHALL return a
  paginated list of stations with optional filters.
  - **Acceptance**:
    - Query params (all optional, multi-value via repeated key or CSV):
      `operator`, `municipality`, `county`, `connector_type`, `current_type`
      (`AC`|`DC`), `status` (latest-status filter against
      `{AVAILABLE,OCCUPIED,OUT_OF_SERVICE,REMOVED,UNKNOWN}`), `bbox=minLng,minLat,maxLng,maxLat`,
      `page` (default 1), `page_size` (default 50, max 200).
    - Response shape: `Page[StationSummary]` reusing
      `backend/app/core/pagination.py`'s `Page[T]`; each item carries `id`, `site_id`,
      `operator_name`, `address`, `municipality`, `county`, `latitude`, `longitude`,
      `connector_count`, `available_count`, `latest_status_observed_at`.
    - `status` filter applies the row's latest per-connector status (most-recent
      `ev_status_snapshot.status` per connector); a station passes if ANY connector
      matches.
    - Bbox filter is `latitude BETWEEN minLat AND maxLat AND longitude BETWEEN minLng
      AND maxLng`.
    - Integration test against a hand-crafted ≤10-row fixture asserts pagination,
      each filter, and the bbox.

- **REQ-7**: WHEN a client calls `GET /api/v1/ev/stations/{id}`, THE SYSTEM SHALL
  return a single station with connectors + latest status per connector + recent
  status history.
  - **Acceptance**:
    - Response shape: `{ "id": int, "site_id": str, "station_id": str,
      "operator_name": str|null, "operator_phone": str|null, "operator_url": str|null,
      "address": str|null, "municipality": str|null, "county": str|null,
      "latitude": float|null, "longitude": float|null, "last_updated": ISO-8601|null,
      "connectors": [{"id": int, "connector_index": int, "connector_type": str|null,
      "power_kw": float|null, "current_type": "AC"|"DC"|null, "voltage": int|null,
      "amperage": int|null, "latest_status": str|null, "latest_status_observed_at":
      ISO-8601|null, "recent_history": [{"status": str, "observed_at": ISO-8601}, ...]}]}`.
    - `recent_history` is capped at the most-recent **20** snapshots per connector.
    - Unknown `{id}` returns `404 {"detail": "station not found"}`.

- **REQ-8**: WHEN a client calls `GET /api/v1/ev/stats/summary`, THE SYSTEM SHALL
  return the KPI tile payload.
  - **Acceptance**:
    - Response shape: `{ "station_count": int, "connector_count": int,
      "pct_available": float, "ac_count": int, "dc_count": int,
      "fastest_charger_kw": float|null, "top_operators": [{"operator_name": str,
      "station_count": int}, ...] }`.
    - `pct_available` = (count of connectors whose LATEST status is `AVAILABLE`) /
      (total connectors with at least one status row), float in `[0, 100]` rounded
      to one decimal. If no status rows exist yet, returns `0.0`.
    - `top_operators` is sorted desc by `station_count`, capped at 10.

- **REQ-9**: WHEN a client calls `GET /api/v1/ev/stats/by-operator`,
  `GET /api/v1/ev/stats/by-municipality`, or `GET /api/v1/ev/stats/by-connector-type`,
  THE SYSTEM SHALL return per-bucket station / connector counts.
  - **Acceptance**:
    - Response shape (common): `{ "items": [{"<bucket_key>": str, "station_count":
      int, "connector_count": int}, ...] }`, sorted by `connector_count` desc.
    - `<bucket_key>` is `operator_name`, `municipality`, or `connector_type`
      respectively; NULL bucket collapses into `"Unknown"` only when such rows
      exist.
    - Each endpoint is a single `GROUP BY` against the catalog tables — no
      `ev_status_snapshot` join.

### Frontend — `/analytics` tabbed refactor

- **REQ-10**: WHEN an authenticated user navigates to `/analytics`, THE SYSTEM SHALL
  render a 2-tab layout (`AI` and `EV Charging`) with `AI` as the default landing
  tab, replacing the current single-panel content of
  `frontend/src/routes/_layout/analytics.tsx`.
  - **Acceptance**:
    - The route file `frontend/src/routes/_layout/analytics.tsx` uses Chakra v3
      `<Tabs>` (or an equivalent token-pinned tab component) with exactly two
      `TabList` entries — `"AI"` and `"EV Charging"` — and exactly two
      `TabPanels`.
    - Default landing tab on first mount is `"AI"`. (Selected-tab persistence
      via URL hash or search param is OPTIONAL and may be added at planner /
      implementer discretion.)
    - The existing AI page content (header `"AI Analytics"`, the
      `"AI-driven insights, parts demand estimation, and recommendations"`
      subtitle, and the placeholder `Card.Root`) is **lifted verbatim** into
      the AI tab panel — same Chakra components, same copy, same tokens. A
      regression test (vitest snapshot or explicit byte-exact string check)
      asserts the AI tab content is unchanged.
    - The sidebar still contains exactly ONE entry pointing at `/analytics`
      labelled `"Analytics"` — no new sidebar entry is introduced by this
      spec.
    - Tab labels are the byte-exact strings `"AI"` and `"EV Charging"` (see
      Frozen UI strings).
    - All UI is Chakra v3 + theme tokens per CLAUDE.md (no raw HTML elements
      where a Chakra equivalent exists, no hex literals, no mobile-responsive
      layout, no `ui.text.muted` on body text).

### Frontend — EV Charging tab

- **REQ-11**: WHEN the user selects the `"EV Charging"` tab, THE SYSTEM SHALL render
  a KPI tile row using `/api/v1/ev/stats/summary`.
  - **Acceptance**:
    - Five tiles in the order `Total Stations`, `Total Connectors`, `Available Now`,
      `AC / DC Mix`, `Fastest Charger` (byte-exact labels — see Frozen UI strings).
    - `Total Stations` = `station_count`; `Total Connectors` = `connector_count`;
      `Available Now` = `pct_available` rendered as `{value}%` (one decimal);
      `AC / DC Mix` = `{ac_count} / {dc_count}`; `Fastest Charger` =
      `{fastest_charger_kw} kW` or `—` when null.
    - Numeric values formatted via `Intl.NumberFormat("en-US")` with
      `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md.
    - Tile cards wrapped in `Card.Root` with `bg="ui.surface"`, `borderColor="ui.border"`,
      `borderRadius="card"`; no hex literals.

- **REQ-12**: WHEN the EV Charging tab is active, THE SYSTEM SHALL render a clustered,
  status-coloured station map under the section heading `"Stations Map"`.
  - **Acceptance**:
    - Map uses `react-leaflet` with clustering provided by `react-leaflet-cluster`
      (per Pre-resolved decision §6). Deviation requires a `notes.md` entry.
    - Marker colour reflects the station's aggregate availability: green when
      `available_count > 0`, amber when all connectors are `OCCUPIED`, red when all
      are `OUT_OF_SERVICE`/`REMOVED`, grey otherwise — exact thresholds in
      `frontend/src/components/EvCharging/markerColors.ts`, all colours sourced from
      theme tokens (`ui.success`, `ui.warning`, `ui.error`, `ui.text.muted` as an
      exception for marker dots — NOT body text — see CLAUDE.md rule (a)).
    - Map container wrapped in `Card.Root` with `cursor="default"` on the card (the
      map itself remains interactive); the card honours theme tokens.
    - Clicking a marker opens the station detail drawer (REQ-15).

- **REQ-13**: WHEN the EV Charging tab is active, THE SYSTEM SHALL render a filterable
  stations table under the section heading `"Stations"` using the canonical
  FilterModal pattern (ADR-0026).
  - **Acceptance**:
    - Table uses the existing `<DataTable>` primitive from `table-foundation`,
      paged via `GET /api/v1/ev/stations`.
    - Filter UI uses `FilterModal` (NOT an inline always-visible filter panel)
      with `<ActiveFilterChips>` above the table per ADR-0026; the canonical
      reference implementation is `frontend/src/components/FleetDatabase/FilterModal.tsx`.
    - Filter labels in the modal are the byte-exact strings `"Operator"`,
      `"Municipality"`, `"County"`, `"Connector Type"`, `"Current Type"`,
      `"Status"` (see Frozen UI strings).
    - Filter dimensions: `operator` (multi-select), `municipality` (multi-select),
      `county` (multi-select), `connector_type` (multi-select), `current_type`
      (radio AC/DC/Both), `status` (multi-select against the 5-value enum).
    - Filter state is encoded in URL search params via the same `FilterSpec` pattern
      used by `fleet-database`.
    - Columns (byte-exact headers — see Frozen UI strings): `"Operator"`,
      `"Station"`, `"Municipality"`, `"County"`, `"Connectors"`, `"Max Power"`,
      `"Status"`. Numeric cells (`Connectors`, `Max Power`) use tabular-nums.

- **REQ-14**: WHEN the EV Charging tab is active, THE SYSTEM SHALL render 4 breakdown
  charts, one graph per row at full container width per ADR-0027, each under a
  byte-exact section heading.
  - **Acceptance**:
    - Charts in order (each in its own row, full-width inside a `Card.Root`, each
      preceded by its section heading from Frozen UI strings):
      1. **`Charging by Operator`** — Recharts `<BarChart>` from `/stats/by-operator`,
         top 15 + `"Other"`.
      2. **`Charging by Municipality`** — Recharts `<BarChart>` from
         `/stats/by-municipality`, top 15 + `"Other"`.
      3. **`AC vs DC`** — Recharts `<PieChart>` (2 slices) computed from
         `/stats/summary.ac_count` / `dc_count`.
      4. **`Connector Types`** — Recharts `<BarChart>` from
         `/stats/by-connector-type`.
    - Bar fills use `system.token.var("colors.ui.primary")` (NOT hex literals).
    - Each chart card has `cursor="default"` per CLAUDE.md.
    - Layout MUST NOT use `SimpleGrid` to stack 2-up or 3-up; charts stack vertically.

- **REQ-15**: WHEN a user clicks a map marker or a table row, THE SYSTEM SHALL open a
  station detail drawer.
  - **Acceptance**:
    - Drawer uses Chakra's `Drawer` primitives; opens from the right at desktop width.
    - Drawer contents: station metadata (operator, address, municipality, county,
      lat/lng, last-updated), a `"Connectors"` panel (index, type, current-type,
      kW, voltage, amperage, latest status), and a `"Recent Status"` per-connector
      history panel (last 20 snapshots, sourced from
      `/stations/{id}.connectors[].recent_history`). The two panel headings
      `"Connectors"` and `"Recent Status"` are byte-exact (see Frozen UI strings).
    - All labels in English; numeric values use tabular-nums; no `ui.text.muted` on
      body text (decorative only per CLAUDE.md rule (a)).
    - Close button + Esc + backdrop click all close the drawer (Chakra defaults).

- **REQ-16**: WHEN any of the backend EV endpoints lands, THE SYSTEM SHALL regenerate
  the `openapi-ts` client so the frontend imports typed operations.
  - **Acceptance**:
    - `frontend/src/client/` is regenerated via the existing `make` target.
    - No hand-written `fetch(...)` calls to `/api/v1/ev/*`; all calls go through the
      typed client and react-query.

- **REQ-17**: WHEN the EV Charging tab is rendered, THE SYSTEM SHALL surface the
  Frozen UI strings (see "Frozen UI strings" section) byte-exactly in the DOM so
  vitest assertions can pin them.
  - **Acceptance**:
    - Vitest tests for the EV tab assert byte-exact occurrence of every label in
      the Frozen UI strings section that the tab is responsible for rendering
      (tab labels, KPI tile labels, section headings, table column headers,
      filter labels, drawer panel headings).
    - Any future copy edit MUST update both `spec.md` (Frozen UI strings) AND the
      asserting tests in the same change.

### Tests

- **REQ-18**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the EV ingestion
  + API test matrix.
  - **Acceptance**:
    - Unit tests cover the catalog XML parser (≥3 stations with ≥2 connectors each
      from a hand-crafted DATEX II fragment in
      `backend/tests/ev_charging/fixtures/catalog-sample.xml`).
    - Unit tests cover the status XML parser (matching fragment in
      `status-sample.xml`).
    - Idempotency test: ingest catalog twice; assert `stations_seen` matches both
      runs but row counts in `ev_station` / `ev_connector` are unchanged after the
      second run (raw_xml_hash skip path exercised).
    - Integration test (testcontainer Postgres) for each of the 5 read endpoints,
      asserting shape + auth (401 on anonymous) + filter / bbox behaviour.
    - Retention prune test asserts `ev_status_snapshot` rows older than the configured
      window are deleted.

- **REQ-19**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the EV dashboard
  + tabbed-refactor test matrix.
  - **Acceptance**:
    - **`/analytics` tabbed-refactor regression test**: vitest asserts the
      AI tab panel still renders the existing `"AI Analytics"` heading, the
      `"AI-driven insights, parts demand estimation, and recommendations"` subtitle,
      and the placeholder card copy — byte-exact, no regression from the pre-refactor
      page.
    - One unit test per chart component asserts the expected Recharts primitive +
      data shape (mocked fetch).
    - Integration test
      `frontend/src/routes/_layout/-analytics-flow.test.tsx` (the `-` prefix is
      mandatory inside `routes/_layout/` so TanStack Router does NOT treat it as a
      route) mocks all backend calls, mounts the `/analytics` route, asserts default
      landing tab is `"AI"`, switches to `"EV Charging"`, and asserts the KPI tiles,
      the map container, the filterable table, and each chart renders with their
      byte-exact section headings.
    - FilterModal test asserts URL search params round-trip per ADR-0026 and that
      filter labels match the byte-exact strings from Frozen UI strings.
    - Station-detail drawer test asserts open / close + `"Connectors"` panel +
      `"Recent Status"` panel render with mocked data.

### Design review

- **REQ-20**: WHEN the `design-reviewer` runs against the `/analytics` route (both
  tabs), THE SYSTEM SHALL pass the axe-core a11y audit (no critical violations), AA
  contrast on all text and KPI numbers, and the `docs/design-rubric.md` §10
  (anti-patterns) / §11 (proven patterns) checks.
  - **Acceptance**:
    - No `ui.text.muted` on body text (decorative only per CLAUDE.md rule (a)).
    - All numeric values are tabular-nums.
    - Charts use theme-token fills, not hex literals.
    - No 2-up / 3-up `SimpleGrid` stacking of main charts (ADR-0027).
    - FilterModal pattern used; no inline always-visible filter panel (ADR-0026).
    - Desktop-only layout — no mobile drawer / burger / ≤480 px tweaks.
    - Tab control passes a11y (keyboard arrow-key navigation, correct ARIA roles
      via Chakra's `<Tabs>` defaults).
    - The synthetic `Tdesign-N` task cap (2 per ADR-0022) applies.

## Frozen UI strings (assert byte-exact in tests)

These strings are byte-exact contracts. Tests MUST pin every entry below; any copy
change MUST update both this section and the asserting tests in the same diff.

### Tab labels (`/analytics`)
- `AI`
- `EV Charging`

### KPI tile labels (EV Charging tab)
- `Total Stations`
- `Total Connectors`
- `Available Now`
- `AC / DC Mix`
- `Fastest Charger`

### Section headings (EV Charging tab)
- `Stations Map`
- `Stations`
- `Charging by Operator`
- `Charging by Municipality`
- `AC vs DC`
- `Connector Types`

### Table column headers (Stations table)
- `Operator`
- `Station`
- `Municipality`
- `County`
- `Connectors`
- `Max Power`
- `Status`

### Filter labels (FilterModal on the Stations table)
- `Operator`
- `Municipality`
- `County`
- `Connector Type`
- `Current Type`
- `Status`

### Station-detail drawer headings
- `Connectors`
- `Recent Status`

## Non-goals

- **Historical / replay analytics** beyond the most-recent 20 status snapshots per
  connector exposed by `/stations/{id}.connectors[].recent_history`. Aggregate
  time-series ("availability % over the past 30 days") is OUT — capture in a
  follow-up spec if usage warrants.
- **Hourly status rollup table**. The 30-day raw-row retention is sufficient for v1.
  If the implementer prototypes a rollup table, capture as an ADR (see Pre-resolved
  decision §9).
- **Choropleth map** of LT municipalities. v1 ships a point-marker clustered map.
- **CSV / Excel export** of the stations table.
- **Saved-filter presets**.
- **Mobile-responsive layout** — desktop-only per CLAUDE.md.
- **Cross-snapshot identity for stations** (the catalog feed already carries
  stable `site_id`; no soft-identity needed).
- **i18n / Lithuanian translations** — locked to English (matches every other
  dashboard).
- **Self-service operator dashboards** (operators viewing their own stations) — read
  the public open-data view only.
- **Writes** — open data, read-only.
- **Operator-name canonicalisation / de-duplication on ingest** — verbatim storage
  per Pre-resolved decision §13. If duplicates appear in real data, the implementer
  raises an ADR-candidate note for a follow-up canonicalisation step — explicitly
  OUT of scope for this feature.
- **New sidebar entry** — the EV dashboard mounts inside the existing `"Analytics"`
  sidebar entry as a second tab; no new entry is added.
- **Generic tab-framework abstraction** — the `/analytics` refactor is a narrow,
  single-route change using Chakra v3 `<Tabs>` directly. No reusable `<DashboardTabs>`
  primitive, no shared tab-state context. If a second route ever needs tabs, that
  spec can extract.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001, ADR-0005).
  Module shape `backend/app/modules/ev_charging/{routes,models,schemas,services}.py`
  plus `ingestion.py` and `cli.py` per ADR-0003 / ADR-0017.
- **Auth**: every `/api/v1/ev/*` endpoint requires `current_active_user`
  (ADR-0007). Anonymous → 401. Integration test exercises 401 explicitly.
- **Background jobs**: Celery tasks + beat schedule per ADR-0008. The two ingest
  tasks share the same code paths as the CLI; no duplication.
- **Cache**: Redis (ADR-0009) wraps each read endpoint's response (status: 60s
  TTL; catalog: 10 min TTL). Cache key = `path + sorted query string`.
- **Observability**: Logfire span per ingestion run + per request (ADR-0011);
  Sentry on uncaught exceptions.
- **Frontend stack**: React 18 + Vite + TS + TanStack Router (file-based,
  ADR-0012) + Chakra UI v3 + Emotion (ADR-0021) + react-query + Recharts +
  `react-leaflet` + `react-leaflet-cluster` + `leaflet` (NEW deps).
- **UI rules (CLAUDE.md, hard-blocked at design-review)**: Chakra components only
  (no raw HTML when Chakra equivalent exists); theme tokens only (no hex literals);
  desktop-only (no mobile-responsive tweaks); `Intl.NumberFormat("en-US")` + tabular-nums
  on numeric values; charts in `Card.Root` with `cursor="default"`; bar fills via
  `system.token.var("colors.ui.primary")`; `ui.text.muted` is decorative-only
  (never body text). FilterModal pattern per ADR-0026. One graph per row at full
  container width per ADR-0027.
- **Routing**: TanStack Router file-based per ADR-0012; the EV dashboard mounts
  inside the existing route file `frontend/src/routes/_layout/analytics.tsx` (no
  new route file).
- **`/analytics` refactor scope**: a narrow, one-route change. The existing AI
  page content MUST be lifted verbatim into the AI tab panel — no copy edits, no
  Chakra-version drift, no token changes inside the AI panel as part of this spec.
- **Migration safety**: `alembic upgrade head` is HUMAN-GATED by default per
  CLAUDE.md; the user's overnight grant
  (`feedback_apply_migrations`, lean-mode Tier 1) permits direct application in this
  loop. Implementer surfaces the command in the task and may run it.
- **Performance targets** (informational; not a hard pass/fail gate):
  - Catalog ingest end-to-end ≤ 60 s on local Postgres against the live ~17 MB feed.
  - Status ingest ≤ 5 s wall-time (so the 5-min beat cadence has ample headroom).
  - `/stations` paginated list p95 < 500 ms uncached at the live data size.
- **Gate**: `make check` (backend + frontend) MUST be green before any task flips
  to ✅. `design-reviewer` is an iteration trigger per ADR-0022, not a gate.

## Open questions

None — all resolved on 2026-05-12 by user.

## References

- `docs/scope.md` — contract scope (F1 Data Aggregation; EV charging is one of the
  contract's listed data sources)
- `docs/features.md` § DL-3 — EV charging stations (P2 backlog item)
- `docs/findings.md` — frozen vehicle-registry schema (unrelated to EV charging
  except that the project's overall data conventions live here; the EV feed has its
  own DATEX II schema documented inline above)
- `docs/specs/data-ingestion-tp/spec.md` — closest prior art for an ingestion
  feature (snapshot model, idempotency, `import_log` pattern)
- `docs/specs/fleet-overview-dashboard/spec.md` — closest prior art for a dashboard
  (KPI tile + chart grid + empty-state + frozen UI strings)
- `docs/specs/dashboard-fuel-emissions/spec.md` — prior art for one-graph-per-row
  layout + frozen-strings discipline
- `docs/specs/fleet-database/spec.md` — canonical FilterModal pattern + URL-encoded
  `FilterSpec` (ADR-0026) reused here
- `docs/decisions/0003-adopt-modular-monolith-backend-layout.md` — module shape
- `docs/decisions/0007-adopt-server-side-session-cookies-day-one.md` — auth contract
- `docs/decisions/0008-adopt-celery-with-redis-broker-for-background-jobs.md` —
  Celery beat for ingest + retention
- `docs/decisions/0009-adopt-redis-7-as-cache-and-session-store.md` — Redis caching
  TTLs for the read endpoints
- `docs/decisions/0011-adopt-sentry-plus-logfire-for-observability.md` — span
  conventions for the ingest tasks
- `docs/decisions/0012-adopt-tanstack-router-for-frontend-routing.md` — route file
  convention
- `docs/decisions/0017-add-auth-as-fourth-bounded-context.md` — module-shape
  reinforcement
- `docs/decisions/0021-adopt-chakra-ui-v3-and-theme-tokens-as-frontend-ui-standard.md`
  — theme-token discipline
- `docs/decisions/0026-adopt-filter-modal-as-canonical-dashboard-filter-ui.md` —
  FilterModal pattern (REQ-13)
- `docs/decisions/0027-single-graph-per-row-full-width-on-all-dashboards.md` —
  one-graph-per-row layout (REQ-14)

## Change log

- 2026-05-11 — initial draft (19 REQs, 4 open questions). End-to-end ingestion +
  API + UI spec for the data.gov.lt/datasets/1854 EV charging feed; partitions
  cleanly into Schema (REQ-1,2), Ingestion (REQ-3,4,5), API (REQ-6,7,8,9),
  Frontend (REQ-10–16), Tests (REQ-17,18), and Design review (REQ-19). Two new
  dependencies flagged (`lxml`, `react-leaflet`). Retention policy proposed at 30
  days (config-driven; ADR candidate if rollup table is adopted).
- 2026-05-12 — refined: all 4 open questions resolved. (§1) Sidebar placement —
  the EV dashboard becomes a second tab inside the existing `/analytics` route
  (AI tab default, EV Charging tab second); the existing single-purpose AI page
  content is lifted verbatim into the AI tab. No new sidebar entry. (§2) Page
  labels — English locked across all chrome (tab labels, KPI tiles, headings,
  table columns, filter labels, drawer headings). (§3) Map clustering library —
  `react-leaflet-cluster` pinned as the default; deviation requires a
  `notes.md` entry. (§4) Operator-name normalisation — verbatim storage on
  ingest; duplicates (if observed) become an ADR-candidate follow-up, not in
  scope here. Added a new REQ for the `/analytics` tabbed refactor (now REQ-10);
  added a Frozen UI strings section near the end (tab labels, KPI labels,
  section headings, table columns, filter labels, drawer headings); added a
  byte-exact-string REQ (REQ-17) and a regression test acceptance bullet on
  REQ-19 to guarantee no AI-tab copy regression. Renumbering: previous REQ-10
  (route + sidebar) replaced by REQ-10 (tabbed refactor); previous
  REQ-11..REQ-19 shifted to REQ-11..REQ-20; new REQ-17 (frozen strings) inserted
  inside the Frontend block. Total REQ count: **20**. Open questions: **0**.
