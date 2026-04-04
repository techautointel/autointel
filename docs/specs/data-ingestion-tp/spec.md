# Spec: TP Vehicle-Registry CSV Ingestion

> **Slug:** `data-ingestion-tp`  **Priority:** P0  **Source:** `docs/features.md` § DL-1

## Background

The Lithuanian Open Data Portal publishes the national road-vehicle registry
(`data.gov.lt/datasets/1211`) as a quarterly CSV snapshot. This spec lands the
publisher's TP (*Transporto Priemonės* = vehicles) snapshots in Postgres in a
shape that powers Level-1 dashboards (DB-1 Fleet Overview, DB-3 Regional
Distribution, DB-4 Fuel & Emissions) and downstream analytics. **Nothing in the
Level-1/2/3 product map ships without this spec.**

Empirical analysis: `docs/data-analysis/tp-parko-report.md` (rows scanned
2,404,151 · 69 columns · 13 lookup-table-grade enums · 24 int / 6 float / 4 date
columns · 22 high-cardinality strings · 0 always-empty columns).

### Snapshots in scope

| Filename | Snapshot date |
|---|---|
| `src/data/Atviri_TP_parko_duomenys.csv` | 2026-01 |
| `src/data/Atviri_TP_parko_duomenys 2.csv` | 2026-04 |

The publisher exports quarterly. Schema MUST support backfilling older
snapshots later, hence `vehicle_snapshots(snapshot_date, …)` keyed on
`snapshot_date` — NOT a single mutable "current" table. Backfilling
pre-2026-01 snapshots is out of scope here.

### Storage model: append-only per snapshot, no row-level dedup across snapshots

Every row in `vehicle_snapshots` is namespaced by `snapshot_date`. We do NOT
deduplicate identical rows across snapshots — a vehicle that appears unchanged
in both January and April snapshots is stored twice (once per `snapshot_date`).
This keeps the storage model dead-simple and makes "as-of `<date>`" queries
trivial: every read filters to a single `snapshot_date`. Sizing reality check:

- 2 snapshots × 2.4M rows ≈ 4.8M rows total
- 8 snapshots/yr × 2 yr ≈ 38M rows

Postgres handles this trivially with the indexes specified in REQ-2 + REQ-12.

### Snapshot-default read semantics

The read API and every downstream dashboard query default to "the latest
snapshot" UNLESS the caller explicitly opts into a specific `snapshot_date`
or a multi-snapshot range (for trend queries). See REQ-11 for the
`snapshots/latest` convenience endpoint and the per-endpoint default rule.

### Cross-snapshot vehicle identity (`soft_identity_hash`)

The publisher's `Nuasmeninta` rule means there is no stable per-vehicle PK we
can trust universally. But ~95% of rows are NOT anonymized, and for those we
can synthesize a soft identity from nine physically-immutable columns
(make, commercial name, type, variant, version, production year, world-first
registration date, country of origin, EU type-approval number). REQ-13
defines the exact composition.

Trade-off (informs dashboard authors): roughly 95% of non-anonymized vehicles
will be uniquely trackable across snapshots; the rest fall into two buckets
that consumers MUST handle explicitly:

1. `is_anonymized = true` — most identity-bearing fields collapse to the
   literal string `"Nuasmeninta"`, so the hash is shared by all anonymized
   rows in the same shape. Tracking is unreliable; precise queries should
   filter `WHERE is_anonymized = false`.
2. `soft_identity_collision_count > 1` — multiple non-anonymized rows in the
   SAME snapshot share the same nine-tuple (e.g. a fleet of 50 identical
   leased vehicles imported the same day). Track-precise queries should
   filter `soft_identity_collision_count = 1`.

Hardening for collision-pair disambiguation (e.g., adding the holder's
birth-year-bucket as a tiebreaker) is out of scope; revisit only if precision
becomes an issue with real dashboard usage.

### Worked-example query patterns

These are the canonical queries the schema is designed to answer. They live
in Background (not as REQs) to guide future spec authors and dashboard
implementers — the schema enables them; downstream specs build the UI.

**1. "How many vehicles in segment X right now"**

```sql
SELECT count(*) FROM vehicle_snapshots
WHERE snapshot_date = (SELECT max(snapshot_date) FROM vehicle_snapshots)
  AND MARKE = 'TOYOTA' AND APSKRITIS = 'KAU';
```

**2. "How many Mercedes S600 imported between Jan and March 2026"**

```sql
SELECT count(*) FROM vehicle_snapshots
WHERE snapshot_date = '2026-04-01'  -- the March snapshot
  AND PIRM_REG_DATA_LT BETWEEN '2026-01-02' AND '2026-04-01'
  AND MARKE LIKE 'MERCEDES%' AND KOMERCINIS_PAV = 'S 600';
```

**3. "How many vehicles from Germany imported in Q2 2026"**

```sql
SELECT count(*) FROM vehicle_snapshots
WHERE snapshot_date = '2026-04-01'
  AND PIRM_REG_DATA_LT BETWEEN '2026-04-01' AND '2026-06-30'
  AND KILMES_SALIS = 'DEU';
```

**4. "Vehicles present in Jan but missing from March (likely exported / deregistered)"**

```sql
SELECT j.* FROM vehicle_snapshots j
WHERE j.snapshot_date = '2026-01-01' AND j.is_anonymized = false
  AND j.soft_identity_collision_count = 1
  AND NOT EXISTS (
    SELECT 1 FROM vehicle_snapshots m
    WHERE m.snapshot_date = '2026-04-01'
      AND m.soft_identity_hash = j.soft_identity_hash
  );
```

### Why we keep all 69 source columns

We materialize ALL 69 source columns even though many (niche-EV, sparse-truck)
are >95% null. Postgres NULL columns are essentially free (1-bit per row in
the null bitmap), niche-EV and sparse-truck columns may light up future
dashboards (e.g. EV-fleet adoption trends, truck-permit analytics), and
audit/grant work benefits from completeness. If/when API response size
becomes a concern we trim at the serialization layer, NOT at storage.

### Pre-resolved decisions (do not re-open)

1. **Vehicle-age + import-date semantics.** Materialize three derived columns
   at ingest time:
   - `vehicle_age_years` (int, from `GAMYBOS_METAI` vs the snapshot date's year)
   - `years_on_lt_roads` (int, from `PIRM_REG_DATA_LT` vs snapshot date)
   - `imported_as_used` (bool, true when `PIRM_REG_DATA < PIRM_REG_DATA_LT`)

   `GAMYBOS_METAI` is canonical "vehicle age". `PIRM_REG_DATA_LT` is canonical
   "imported to LT" date. `PIRM_REG_DATA` is canonical "world-first
   registration". All three derived columns are `NULL` when source dates are
   missing (significant fraction; non-null is NOT enforced).

2. **`Nuasmeninta` (anonymized) records pass through verbatim.** ~4.5% of
   rows (107,515 / 2,404,151) have certain identification fields replaced
   with the literal string `"Nuasmeninta"`. We DO NOT filter, hide, relabel,
   or aggregate them — the raw string is stored exactly as the publisher
   provides. Aggregate counts MUST include them. No GDPR-side processing on
   our end (publisher already did it). Documented in schema notes. Anonymized
   rows are flagged via the materialized `is_anonymized` column (REQ-13) so
   downstream dashboards can opt out of them when precise per-vehicle
   tracking matters.

3. **Three publisher metadata typos** are tolerated; the DATA file's column
   names are authoritative:
   - data `INDIVIDUAL_PATVIRTINIMO_NR` ↔ metadata `INVIDUAL_PATVIRTINIMO_NR`
   - data `DARBINIS_TURIS` ↔ metadata `DARB_TURIS`
   - data `GALIOJIMO_LAIK` ↔ metadata `GALIOJIMO_LAIKAS`

4. **No hard row-level vehicle ID across snapshots.** Snapshot rows are
   unique within a snapshot by `(snapshot_date, row_hash)`. For
   cross-snapshot identity we synthesize a `soft_identity_hash` (REQ-13)
   from nine immutable columns; consumers must check `is_anonymized` and
   `soft_identity_collision_count` to know whether tracking is reliable for
   a given row.

5. **`row_hash` storage type and algorithm.** SHA-256 raw, stored as
   `bytea` (32 bytes). Collision-safe at any plausible scale and half the
   index size of hex. Hash is computed deterministically across the 69
   source columns in a documented canonical order (see REQ-3) so re-running
   the same file produces the same `row_hash`.

### Architectural placement

Per ADR-0003 (modular monolith) the code lands in `backend/app/modules/vehicles/`
with the standard `routes.py` / `models.py` / `schemas.py` / `services.py` shape
plus `cli.py` (mirroring `app/modules/auth/cli.py`). Cross-cutting reuse:
`app/core/pagination.py` (`Page[T]`, `table_query`, `paginate_query`) for any
list endpoint shipped here.

## Summary

Add a `vehicles` module to the backend that (a) ingests the publisher's TP CSV
into a snapshot-keyed Postgres schema with auto-discovered lookup tables,
three derived analytical columns, and a materialized `soft_identity_hash` for
cross-snapshot vehicle tracking; (b) exposes a CLI command to run the
ingestion idempotently per snapshot; (c) ships an audit trail (`import_log`);
(d) exposes minimal read endpoints (snapshot list + latest-snapshot pointer +
lookup listings) so downstream dashboard specs have a foundation. No
frontend, no delta detection, no scheduling — those are separate specs.

## Requirements (EARS-lite)

### Schema & migration

- **REQ-1**: WHEN the Alembic migration `alembic upgrade head` is applied,
  THE SYSTEM SHALL create the `vehicle_snapshots`, `import_log`, and 13
  lookup tables.
  - **Acceptance**:
    - `vehicle_snapshots` has 69 source columns + `snapshot_date` (date) +
      `row_hash` (`bytea`, 32 bytes; SHA-256 raw) + 3 derived columns
      (`vehicle_age_years`, `years_on_lt_roads`, `imported_as_used`) + 3
      identity columns from REQ-13 (`soft_identity_hash` `bytea` 32 bytes,
      `is_anonymized` boolean NOT NULL, `soft_identity_collision_count`
      int nullable); PK is `(snapshot_date, row_hash)`.
    - 13 lookup tables exist: `apskritis`, `degalai`, `degalu_rezimas`,
      `kategorija_klase`, `vairas_desineje`, `dae_statusas`, `vald_tipas`,
      `pavaru_dezes_tipas`, `uzbaigtumo_pakopa`, `hibridines_tp_kategorija`,
      `elektrine_tp`, `spec_kodas`, `vald_gim_dat_int`. Each row has
      `id` (PK), `code` (unique, the literal CSV string e.g. `"VIL"`,
      `"Dyzelinas"`, `"M1"`), `description_en` (nullable), `description_lt`
      (nullable), `sort_order` (int, nullable).
    - `vehicle_snapshots` has FK columns (`*_id`) to each lookup table,
      indexed for join performance.
    - `import_log` has columns: `id` (PK), `snapshot_date`, `source_file_path`,
      `row_count_in`, `row_count_loaded`, `row_count_skipped`, `started_at`,
      `finished_at` (nullable), `status` (enum: `running` / `succeeded` /
      `failed`), `error_summary` (nullable text).
    - The Alembic migration is **HUMAN-GATED**: the orchestrator surfaces the
      `alembic upgrade head` command and does NOT auto-run it.

- **REQ-2**: WHEN `vehicle_snapshots` is created, THE SYSTEM SHALL ship the
  index set required by Level-1 dashboards.
  - **Acceptance**:
    - Indexes on: `(snapshot_date)`, `(snapshot_date, kategorija_klase_id)`,
      `(snapshot_date, apskritis_id)`, `(snapshot_date, degalai_id)`,
      `(snapshot_date, vald_tipas_id)`, `(gamybos_metai)`, `(pirm_reg_data_lt)`.
    - Index on `(soft_identity_hash, snapshot_date)` for cross-snapshot
      identity joins (used by worked-example query #4).
    - No additional speculative indexes (defer to dashboard specs).

### CLI ingestion

- **REQ-3**: WHEN an operator runs `python -m app.modules.vehicles.cli ingest
  --csv <path> --snapshot-date YYYY-MM-DD`, THE SYSTEM SHALL stream-load the
  CSV into `vehicle_snapshots`.
  - **Acceptance**:
    - The command streams the CSV row-by-row (does NOT load the full ~917 MB
      into memory; matches the stdlib-csv pattern from
      `backend/scripts/analyze_csv.py`).
    - Rows are inserted in batches (default 5,000 per `INSERT ... VALUES ...`).
    - Lookup-table FKs are resolved per row; unseen `code` values
      auto-create a lookup row (`description_en`/`description_lt`/`sort_order`
      left NULL — description backfill is a separate later spec).
    - The 3 derived columns are computed per row at ingest time (NULL when
      source dates are missing).
    - `row_hash` is SHA-256 raw (`bytea`, 32 bytes) over the 69 source
      columns concatenated in the order they appear in `docs/findings.md`,
      with a single `\x00` byte separator and the literal byte `\x01`
      representing NULL/empty (so "empty string" and "field absent" are
      distinguishable). Stable across re-runs of the same file.
    - The 3 identity columns from REQ-13 are populated at ingest (the
      `soft_identity_collision_count` second pass per REQ-13 runs after the
      stream completes, before the `import_log` is marked `succeeded`).
    - On a 2.4M-row snapshot against local Postgres the wall-time target is
      ≤10 minutes including the collision-count pass (acceptable to be
      slower on first run; iterate).

- **REQ-4**: WHEN the same `(snapshot_date, source_file)` is ingested twice,
  THE SYSTEM SHALL NOT duplicate rows or error.
  - **Acceptance**:
    - Inserts use `ON CONFLICT (snapshot_date, row_hash) DO NOTHING`.
    - A second run reports `row_count_skipped == row_count_in` and
      `row_count_loaded == 0` in `import_log`.
    - Exit code is 0; no exception is raised.

- **REQ-5**: WHEN ingestion starts and finishes, THE SYSTEM SHALL write an
  `import_log` row.
  - **Acceptance**:
    - A row with `status='running'` and `started_at=now()` is inserted before
      streaming begins.
    - On success the row is updated with `finished_at`, `status='succeeded'`,
      `row_count_in`, `row_count_loaded`, `row_count_skipped`.
    - On uncaught exception the row is updated with `status='failed'`,
      `error_summary` (single-line truncation of the exception), and the
      partial counters captured up to the failure point.

- **REQ-6**: WHEN a CSV row contains an un-parseable int / float / date,
  THE SYSTEM SHALL store `NULL` in that column and continue.
  - **Acceptance**:
    - The known dirty outliers (e.g. the ~18 M kg `MAKS_MASE` row, the
      year-`6074` `MODELIO_METAI` row) load with `NULL` in the offending
      typed columns, NOT with raw garbage.
    - The row is still counted in `row_count_loaded` and the un-affected
      columns retain their values.
    - A debug log line is emitted per parse-failure (column + raw value);
      no per-row warning is printed to stderr in the default verbosity.

- **REQ-7**: WHEN a CSV row contains the literal string `"Nuasmeninta"` in a
  text column, THE SYSTEM SHALL store the string verbatim.
  - **Acceptance**:
    - `MARKE = "Nuasmeninta"` rows are present in `vehicle_snapshots` with
      `MARKE = 'Nuasmeninta'` and a non-null FK to whichever lookup table
      the affected column belongs to (none of the 13 lookup-grade columns
      receive `Nuasmeninta`, per the analysis — but if the publisher ever
      changes that, the auto-discover lookup logic in REQ-3 covers it).
    - `Nuasmeninta` rows are counted in `row_count_loaded`.
    - `is_anonymized` is set to `true` on rows where `MARKE = 'Nuasmeninta'`
      (per REQ-13).

### Read API surface

- **REQ-8**: WHEN a client calls `GET /api/v1/vehicles/snapshots`, THE SYSTEM
  SHALL return paginated snapshot summaries.
  - **Acceptance**:
    - Response model is `Page[SnapshotSummary]` (uses
      `app/core/pagination.py`'s `Page[T]`).
    - Each `SnapshotSummary` includes: `snapshot_date`, `row_count`,
      `imported_at` (the corresponding `import_log.finished_at`), `status`.
    - Default page size 25, max 100 (inherited from `TableQuery`).
    - Sort whitelist: `snapshot_date`, `row_count`. Filter whitelist: empty.

- **REQ-9**: WHEN a client calls `GET /api/v1/vehicles/lookups/{table}`,
  THE SYSTEM SHALL return paginated lookup contents.
  - **Acceptance**:
    - `{table}` is whitelisted to one of the 13 lookup-table names; an
      unknown name returns 404.
    - Response model is `Page[LookupRow]` with fields `code`, `description_en`,
      `description_lt`, `sort_order`.
    - Sort whitelist: `code`, `sort_order`. Filter whitelist: empty.

### Snapshot-default semantics

- **REQ-11**: WHEN a client calls `GET /api/v1/vehicles/snapshots/latest`,
  THE SYSTEM SHALL return a pointer to the most-recent successfully-ingested
  snapshot; AND every read endpoint shipped in this module that exposes
  per-row data SHALL accept an optional `snapshot_date=YYYY-MM-DD` query
  parameter and default to the latest snapshot when omitted.
  - **Acceptance**:
    - `GET /api/v1/vehicles/snapshots/latest` returns
      `{ "snapshot_date": "<YYYY-MM-DD>", "row_count": <int>,
      "imported_at": "<ISO-8601>" }` for the snapshot with the maximum
      `snapshot_date` whose `import_log.status = 'succeeded'`. Returns 404
      with body `{ "detail": "no snapshots ingested yet" }` when none exist.
    - When no per-row read endpoints are shipped in this spec (only
      `snapshots`, `snapshots/latest`, and `lookups/{table}` exist here),
      the contract is documented for downstream specs: any list/detail
      endpoint added later that returns rows from `vehicle_snapshots` MUST
      default to the latest snapshot when `snapshot_date` is omitted, MUST
      accept an explicit `snapshot_date=YYYY-MM-DD` to pin to a specific
      snapshot, and MUST accept `from_snapshot_date` / `to_snapshot_date`
      for trend / multi-snapshot ranges.
    - The default-to-latest contract is captured in a docstring on the
      shared resolver helper (e.g. `services.resolve_snapshot_date`) so
      downstream specs reuse it instead of re-implementing.

### Cross-snapshot identity columns

- **REQ-13**: WHEN a row is ingested into `vehicle_snapshots`, THE SYSTEM
  SHALL materialize `soft_identity_hash`, `is_anonymized`, and (post-ingest)
  `soft_identity_collision_count`.
  - **Acceptance**:
    - `soft_identity_hash` is SHA-256 raw (`bytea`, 32 bytes) over the
      concatenation of these nine source columns, in this exact order, with
      a single `\x00` byte separator between fields, and the literal byte
      `\x01` representing NULL/empty values (so "empty string" and "field
      absent" are distinguishable):
      1. `MARKE`
      2. `KOMERCINIS_PAV`
      3. `TIPAS`
      4. `VARIANTAS`
      5. `VERSIJA`
      6. `GAMYBOS_METAI` (rendered as a decimal string, e.g. `2018`; `\x01`
         when source is empty / NULL)
      7. `PIRM_REG_DATA` (rendered as ISO-8601 `YYYY-MM-DD`; `\x01` when
         source is empty / NULL)
      8. `KILMES_SALIS`
      9. `ES_TIPO_PATVIRTINIMO_NR`
    - `is_anonymized` (boolean NOT NULL) is `true` iff the source `MARKE`
      column equals the literal string `"Nuasmeninta"`; otherwise `false`.
    - `soft_identity_collision_count` (int, nullable until the second pass
      runs) is the count of rows in the SAME snapshot sharing this row's
      `soft_identity_hash`. It is populated in a single SQL statement after
      the stream completes:
      ```sql
      UPDATE vehicle_snapshots
      SET soft_identity_collision_count = sub.cnt
      FROM (
        SELECT snapshot_date, soft_identity_hash, count(*) AS cnt
        FROM vehicle_snapshots
        WHERE snapshot_date = :snapshot_date
        GROUP BY snapshot_date, soft_identity_hash
      ) sub
      WHERE vehicle_snapshots.snapshot_date = sub.snapshot_date
        AND vehicle_snapshots.soft_identity_hash = sub.soft_identity_hash
        AND vehicle_snapshots.snapshot_date = :snapshot_date;
      ```
    - The `(soft_identity_hash, snapshot_date)` index from REQ-2 supports
      this update plus the worked-example query #4.
    - Unit test asserts that two rows with identical nine-tuples produce
      identical `soft_identity_hash` bytes; differing in any one of the
      nine columns produces different bytes; the empty-string vs NULL
      distinction in `GAMYBOS_METAI` produces different bytes.

### Tests

- **REQ-10**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  ingestion test matrix.
  - **Acceptance**:
    - Unit tests cover the type-coercion helpers (CSV string → int / float /
      date / `None`) including the dirty-data outliers from the analysis.
    - Unit tests cover lookup-table auto-creation (new code → new row;
      existing code → existing FK).
    - Unit tests cover `soft_identity_hash` composition (REQ-13) — same
      nine-tuple → same bytes; differing tuple → different bytes;
      empty-string vs NULL distinction.
    - Integration test (testcontainer Postgres) ingests a hand-crafted
      ~50-row fixture covering: one normal M1 row, one `Nuasmeninta` row,
      one bad-data outlier (un-parseable `MAKS_MASE`), one row with all
      dates missing, one L-class motorcycle row, AND at least three rows
      sharing a single `soft_identity_hash` to exercise
      `soft_identity_collision_count`.
    - Integration test re-ingests the same fixture and asserts
      `row_count_loaded == 0`, `row_count_skipped == 50`.
    - Integration test hits `GET /api/v1/vehicles/snapshots`,
      `GET /api/v1/vehicles/snapshots/latest`, and
      `GET /api/v1/vehicles/lookups/{table}` and asserts shape + pagination
      + the latest-snapshot pointer matches the fixture's `snapshot_date`.

## Non-goals

- Real-time / scheduled ETL (Airflow, Prefect, cron). Manual CLI is fine for
  MVP — scheduling is a later spec.
- Other CSVs (corporate 1212, traffic 1249, EV charging 1854, drivers, JTP).
  Each is a separate spec.
- Frontend / UI. DB-1, DB-3, DB-4 dashboards are separate specs.
- Cross-snapshot row-level delta detection (`delta-tracker` is a separate
  spec; the storage shape here — including `soft_identity_hash` — is the
  foundation it builds on).
- Re-validation against `data.gov.lt` upstream. The CSVs in `src/data/` are
  the authoritative inputs for this spec.
- Per-vehicle (`/vehicles/{id}`) endpoints — there is no stable per-vehicle
  PK (decision 4 above). Cross-snapshot tracking goes through
  `soft_identity_hash` (REQ-13), not a synthetic vehicle ID.

## Out of scope (deferred to follow-up specs)

- **Lookup-table description backfill** (English / Lithuanian / sort_order)
  for the well-known sets (LT counties, fuel types, vehicle categories).
  Auto-discovered rows ship with NULL descriptions; a follow-up spec will
  populate them once the dashboards tell us which descriptions are
  user-facing first.
- **Materialized cross-snapshot identity table.** A future optimization
  (with 8+ snapshots) is a separate `vehicle_identity` table mapping
  `soft_identity_hash` → `first_seen_snapshot` + `last_seen_snapshot` +
  presence-array. Not in this spec; the `(soft_identity_hash, snapshot_date)`
  index here is the migration path — the materialized table can be built
  from the existing data by `INSERT ... SELECT ... GROUP BY`.
- **Hardening for collision-pair disambiguation** (e.g., adding the holder's
  birth-year-bucket as a tiebreaker). Not needed for the user's current
  questions; revisit only if precision becomes an issue with real
  dashboard usage.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001, ADR-0005).
  Module shape per ADR-0003. CLI mirrors `app/modules/auth/cli.py`.
- **Performance**: full-snapshot ingest target ≤10 min on local Postgres
  (including the `soft_identity_collision_count` second pass).
  Streaming row-by-row from CSV (no full-file slurp). Batched inserts.
- **Data**: 13 lookup tables auto-discover from CSV. Three derived columns
  computed at ingest. Three identity columns (REQ-13) computed at ingest.
  `Nuasmeninta` and known dirty outliers tolerated.
  `(snapshot_date, row_hash)` is the only non-temporal uniqueness invariant;
  `(soft_identity_hash, snapshot_date)` is indexed for cross-snapshot joins
  but is NOT a uniqueness constraint (collisions are expected and tracked).
- **Migration safety**: `alembic upgrade head` is HUMAN-GATED per CLAUDE.md
  autonomous-loop policy.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy + vulture
  + deptry + pytest) MUST be green before any task in `tasks.md` flips to ✅.
- **Pagination**: list endpoints reuse `app/core/pagination.py`'s `Page[T]`,
  `TableQuery`, `table_query`, `paginate_query` (table-foundation T01).
- **Snapshot defaulting**: any read endpoint touching `vehicle_snapshots`
  rows defaults to the latest snapshot when `snapshot_date` is omitted
  (REQ-11). Implemented via a single shared resolver so downstream specs
  inherit the contract.

## Open questions

All resolved 2026-04-26.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DL-1, DL-2 — feature backlog
- `docs/findings.md` — frozen 69-column schema
- `docs/data-analysis/tp-parko-report.md` — empirical column analysis
- `docs/decisions/0001-*.md`, `0003-*.md`, `0005-*.md` — stack + module-shape ADRs
- `backend/app/core/pagination.py` — `Page[T]` envelope reused by REQ-8 / REQ-9
- `backend/app/modules/auth/cli.py` — CLI shape mirrored by REQ-3
- `backend/scripts/analyze_csv.py` — streaming-CSV pattern referenced by REQ-3

## Change log

- 2026-04-25 — initial draft (10 REQs, 2 open questions).
- 2026-04-26 — major refinement: resolved both open questions (lookup-description
  backfill deferred to follow-up spec; `row_hash` locked to SHA-256 raw
  `bytea`); added REQ-11 (latest-snapshot-default API + `snapshots/latest`
  endpoint) and REQ-13 (`soft_identity_hash` + `is_anonymized` +
  `soft_identity_collision_count` columns + nine-field hash composition);
  documented the four canonical worked-example queries, the no-cross-snapshot-
  dedup storage model, and the "keep all 69 columns" rationale in Background;
  added Out-of-scope entries for materialized cross-snapshot identity table
  and collision-pair hardening. REQ count 10 → 12. Open questions: 0.
