# Design: Fleet Database Polish (Wave 2)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Three coordinated, additive deltas to the existing Fleet Database surface — no new abstractions and no schema migrations.
**Backend**: extend `FilterSpec` (in `backend/app/modules/vehicles/filters.py`) with one optional `q: str | None`
field; teach `build_where_clause` to emit a single `(MARKE ILIKE :pattern OR KOMERCINIS_PAV ILIKE :pattern)` predicate
when `q` is set, AND-composed with the existing 14-dimension predicate set; add 5 new columns to the row
projection in `_build_row_page_query` and to `VehicleRow` (`kilmes_salis`, `keb_pavadinimas`, `vehicle_age_years`,
`fuel_category` confirmed already present, `rida` confirmed already present) plus the 2 inherited from Wave 1
(`production_year_derived`, `vehicle_age_years_source`). Special-character escaping (`%`, `_`, `\`) is handled
inside the SQL emission via a small `_escape_ilike_literal` helper that mirrors Postgres' default ILIKE escape
character (`\`); the helper is unit-tested in isolation. **Frontend**: introduce `<SearchBar>` between the
filter chips row and the row table, with TanStack Router URL state via `?q=…`, a 300ms debounce hook, and the
empty-state copy embedded in the existing table card; replace `<AggregatePanel>` with an inline summary line
`Showing {N} of {M} matching vehicles` byte-exact above the table; rebuild the row table to render the 8 columns
in the canonical order (Make · Model · Year · Mileage · Body · Age · Fuel · Origin), with the Year cell
rendering `production_year_derived` plus a `*` provenance suffix when `vehicle_age_years_source !=
'gamybos_metai'` and a frozen footer note (per Wave 1 ADR-0028 / REQ-3). The FilterModal popup is untouched
(ADR-0026 canonical). Sequencing: this spec **MUST** land after Wave 1 `polish-data-quality` because the
Year column rename and the `vehicle_age_years` integer field both consume `production_year_derived` +
`vehicle_age_years_source` from Wave 1's row projection.

## Architecture

```mermaid
flowchart LR
    A[Browser]
    A -- "URL ?q=bmw + filters" --> R["/fleet/explore route"]
    R -- "300ms debounce → POST" --> Q["POST /api/v1/vehicles/query"]
    Q --> S["FilterSpec (with q)"]
    S --> W["build_where_clause<br/>(emit ILIKE predicate when q set,<br/>escape % _ \\)"]
    W --> P["_build_row_page_query<br/>(8 + Wave1 column projection)"]
    P --> DB[(Postgres<br/>vehicle_snapshots)]
    DB --> RES["VehiclesQueryResponse<br/>+ items: VehicleRow[]"]
    RES --> R
    R --> SB["<SearchBar /> + summary line<br/>+ rebuilt row table"]
```

## File plan

Files this feature will create or modify. Grouped by module.

### Create

- `frontend/src/components/FleetDatabase/SearchBar.tsx` — Chakra `<Input>` wrapper that owns the search input
  surface (placeholder `Search by make or model…`, theme tokens, 300ms debounce signalling). Emits a
  `(value: string) => void` callback to the route on every debounced commit.
- `frontend/src/components/FleetDatabase/SearchBar.test.tsx` — vitest: placeholder byte-exact, debounce timing
  with fake timers, URL-driven initial value.
- `frontend/src/lib/useDebouncedValue.ts` — tiny generic `useDebouncedValue<T>(value: T, delay: number): T`
  hook (vitest-tested separately so the route only consumes a value, not a setter).
- `frontend/src/lib/useDebouncedValue.test.tsx` — vitest with fake timers.
- `backend/tests/vehicles/test_query_search.py` — endpoint + service tests for the new `q` axis (REQ-1, REQ-2,
  REQ-3, REQ-5).
- `backend/tests/vehicles/test_query_row_projection.py` — endpoint test asserting every row carries the 5
  new (+ 2 Wave-1) fields by key (REQ-4).

### Modify

- `backend/app/modules/vehicles/filters.py` — add `q: str | None = None` to `FilterSpec`; add module-level
  `_escape_ilike_literal(s: str) -> str` helper; teach `build_where_clause` to emit
  `(VehicleSnapshot.marke.ilike(pattern, escape="\\")) | (VehicleSnapshot.komercinis_pav.ilike(pattern,
  escape="\\"))` AND-composed with the existing predicate set when `q` is non-empty after `.strip()`.
- `backend/app/modules/vehicles/queries.py` — extend `_build_row_page_query` to project the 5 new (+ 2 Wave-1)
  columns; orchestrator unchanged otherwise.
- `backend/app/modules/vehicles/schemas.py` — add 5 fields (`kilmes_salis: str | None`, `keb_pavadinimas: str | None`,
  `vehicle_age_years: int | None`, plus reconfirm `rida` already present, plus already-derived
  `fuel_category`) to `VehicleRow`. (Wave 1 lands `production_year_derived` + `vehicle_age_years_source` —
  this spec only consumes them; do NOT redeclare in this spec's tasks.)
- `frontend/src/lib/fleet.ts` — extend `FilterSpec` TS interface with `q?: string`; extend `VehicleRow` TS
  interface with the 5 (+ 2 Wave-1) fields. (Regenerated client supersedes hand edits — but during the
  TDD red-step and pre-`make generate-client` window the edits are necessary; `make generate-client` runs
  in the final wiring task.)
- `frontend/src/lib/fleetSearchParams.ts` — add `q?: string` to `FleetSearchParams`; add codec entries that
  pass `q` through verbatim (no CSV / range parsing) and decode whitespace-only as undefined.
- `frontend/src/routes/_layout/fleet.explore.tsx` — mount `<SearchBar>`; remove `<AggregatePanel>` import +
  render; replace with inline summary `<Text>` line; rebuild the row table to render the 8 canonical
  columns in order; render footer note `* estimated from first registration date when production year is
  missing in source data` (frozen string per Wave 1 REQ-3); render no-match copy
  `No vehicles match your search.`.
- `frontend/src/routes/_layout/fleet.explore.test.tsx` (or co-located `*.test.tsx`) — extend the integration
  test with: search-then-filter compose flow (REQ-3 / REQ-9), summary line text (REQ-7), no-match render
  (REQ-10), 8-column header order (REQ-6).

### Delete

- `frontend/src/components/FleetDatabase/AggregatePanel.tsx` — REQ-11.
- `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx` (if present — implementer to verify with
  `git ls-files`).

## Data model

No schema migration. Existing columns on `vehicle_snapshots` already carry every value referenced:

| Field on `VehicleRow` (snake_case) | Source column / derivation |
|---|---|
| `kilmes_salis` | `vehicle_snapshots.kilmes_salis` (text, nullable) |
| `keb_pavadinimas` | `vehicle_snapshots.keb_pavadinimas` (text, nullable) |
| `rida` | `vehicle_snapshots.rida` (BigInteger, nullable) — already present in v1 row projection |
| `vehicle_age_years` | `vehicle_snapshots.vehicle_age_years` (Integer, nullable; landed by `vehicle-age-fallback` spec) |
| `fuel_category` | `vehicle_snapshots.fuel_category` (text, derived; already in v1 row projection) |
| `production_year_derived` | Wave 1 `polish-data-quality` REQ-2 — `snapshot_date.year - vehicle_age_years` |
| `vehicle_age_years_source` | Wave 1 `polish-data-quality` REQ-2 — `vehicle_snapshots.vehicle_age_years_source` |

`FilterSpec.q` is a single `str | None` field (Optional, default `None`). Empty string and whitespace-only
collapse to "unset" inside `build_where_clause` (NOT inside the Pydantic validator — the wire shape stays
honest about what the client sent; the SQL layer drops the predicate). Special characters `%`, `_`, `\` are
escaped to literals via a `_escape_ilike_literal` helper that backslash-escapes each, with the resulting
predicate using SQLAlchemy's `column.ilike(pattern, escape="\\")` form so Postgres recognises the escape
character.

## API contract

| Method | Path | Request body delta | Response body delta | Auth |
|---|---|---|---|---|
| POST | `/api/v1/vehicles/query` | `filters.q?: string` (optional) | `items[*]` gains 5 new fields (`kilmes_salis`, `keb_pavadinimas`, `vehicle_age_years`, plus Wave-1 `production_year_derived`, `vehicle_age_years_source`); `rida` + `fuel_category` already present | session cookie |

OpenAPI delta is auto-generated; frontend client regenerates via `make generate-client`. Implementer
runs that command exactly once after the backend tasks complete (T03 boundary explicitly includes the
generated client diff).

## Test strategy

- **Unit (backend, pytest)**:
  - `_escape_ilike_literal` — `%`, `_`, `\` round-trip; bare alphanumerics untouched; empty string passthrough.
  - `build_where_clause` — `q="bmw"` produces an OR of two ILIKE predicates AND-composed with existing
    dimensions; `q=""` / `q="   "` / unset produces no extra predicate; `q="100%"` produces a pattern with
    the `%` literal escaped.
- **Integration (backend, pytest)**:
  - `POST /vehicles/query` with `filters.q="bmw"` returns rows whose `MARKE` or `KOMERCINIS_PAV` contains
    "bmw" case-insensitively (REQ-1); pagination metadata reflects post-search count.
  - `q=""`, `q="   "`, missing `q` all yield identical row sets (REQ-2).
  - `q="bmw"` + `filters.fuel_category={"in": ["Dyzelinas"]}` returns only rows matching both (REQ-3).
  - Disjoint search + filter returns HTTP 200 with `items=[]`, `total=0` (REQ-3).
  - `q="100%"` does not match every row (REQ-5); `q="a_b"` does not match `axb` (REQ-5).
  - Every returned row carries all 5 new (+ 2 Wave-1) keys with `null` allowed but key presence mandatory
    (REQ-4); existing fields unchanged.
- **Frontend (vitest + RTL + MSW)**:
  - `useDebouncedValue` hook — fake timers; rapid changes settle to the last value 300ms after the final
    update (REQ-8 timing acceptance).
  - `<SearchBar>` — placeholder byte-exact `Search by make or model…`; controlled value drives the input
    box; debounced commit fires once after rapid keystrokes.
  - `fleet.explore.test.tsx` extension:
    - Header row renders the 8 column names in canonical left-to-right order (REQ-6).
    - Year cell renders `2018*` when `vehicle_age_years_source != "gamybos_metai"`; `2018` when equal;
      `—` when null (REQ-6 + Wave 1 REQ-3).
    - Summary line is byte-exact `Showing 50 of 12,453 matching vehicles` for `total=12453, page_size=50`
      (REQ-7).
    - Navigating to `/fleet/explore?q=bmw` populates the input and issues `q="bmw"` to the API (REQ-8).
    - Clearing input removes `?q` from URL (REQ-8).
    - `total=0` renders the byte-exact empty-state copy `No vehicles match your search.` and zero data
      `<tr>`s (REQ-10).
    - Filter modal Apply preserves `?q=bmw` (REQ-9); modal Reset does NOT clear search (REQ-9).
  - Knip / TypeScript / lint pass after `<AggregatePanel>` deletion (REQ-11).
- **E2E**: out of scope per ADR-0002 (browser E2E is not a `/loop` gate).

## Risks & rollback

- **Risk**: ILIKE special-character escaping is easy to forget — a naive `column.ilike(f"%{q}%")` lets
  user-supplied `%` and `_` act as wildcards, breaking the substring contract and surfacing as a
  hard-to-diagnose UX bug ("why does typing `100%` match every row?").
  - **Mitigation**: dedicated unit test for `_escape_ilike_literal`, dedicated endpoint test for `q="100%"`
    + `q="a_b"`. Both are pinned in T01 (the failing-test step) so the implementation cannot ship without
    them.
- **Risk**: `ILIKE %q%` p95 regression on the 2.4M-row table without a trigram index.
  - **Mitigation**: out of scope for this spec per Constraints. Implementer runs an `EXPLAIN ANALYZE` on
    `q="bmw"` against the dev DB; if p95 > 1.5s, surface as a follow-up spec rather than block.
- **Risk**: AggregatePanel deletion orphans an import in the route or a re-export elsewhere, surfaced
  late by `knip`.
  - **Mitigation**: T05 boundary forces `make check-frontend` to be green (ESLint + Knip + tsc + vitest)
    before flipping ✅.
- **Risk**: OpenAPI client regeneration drifts the frontend `FilterSpec` / `VehicleRow` types away from
  the hand-rolled edits in T03/T04, causing stale fixtures in T06 frontend tests.
  - **Mitigation**: T03 commits the `make generate-client` diff in the same task as the backend changes;
    frontend tasks (T06+) start from a clean regenerated client.
- **Rollback**: `git revert <commit-range>` is safe — no DB schema changes, no Alembic migrations. The
  `q` field is additive on `FilterSpec`, the row projection columns are additive on `VehicleRow`, and
  `<AggregatePanel>` deletion is reversible by `git revert`.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/polish-data-quality/spec.md` — Wave 1 (provides `production_year_derived` +
  `vehicle_age_years_source` on the row projection; provides the Year column rename + asterisk convention
  consumed by REQ-6 of this spec). **Hard sequencing constraint** — this spec MUST NOT start until Wave 1
  is fully ✅. The implementer is responsible for re-checking that Wave 1's tasks are all green before
  picking up T01 here.

## Decisions recorded

- `docs/decisions/0026-*.md` — FilterModal canonical (untouched by this spec).
- ADR-0028 (production-year asterisk convention) and ADR-0025 (Domestic-bucket rule) — owned by Wave 1
  but consumed by REQ-6 (Year column rendering).
- No new ADR is required for this spec; all decisions are local to the request envelope shape and the UI
  layout.
