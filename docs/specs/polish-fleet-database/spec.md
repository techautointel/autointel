# Spec: Fleet Database Polish (Wave 2)

> **Slug:** `polish-fleet-database`  **Priority:** P1  **Source:** user feedback 2026-04-29 — items 2.1, 2.3, 2.4 (Fleet Database polish), against `docs/features.md` QB-1 (Filter & Explore)

## Summary

The Fleet Database route at `/fleet/explore` is the analyst's primary tool for filtering and inspecting raw vehicle records. This Wave 2 polish spec sharpens that workflow in three coordinated changes: (2.1) extend the row projection with five additional columns analysts asked for (origin, body, mileage verification, age, fuel category); (2.3) drop the redundant aggregate panel above the table and replace it with a compact "Showing N of M matching vehicles" summary; (2.4) add a server-side, debounced search bar that narrows results across `MARKE` and `KOMERCINIS_PAV`. The filter modal popup (canonical per ADR-0026) is unchanged. This spec depends on the Wave 1 spec `polish-data-quality` for the `production_year_derived` and `vehicle_age_years_source` projection columns and MUST land after it.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1**: WHEN the client calls `POST /api/v1/vehicles/query` with a non-empty `q` value (e.g. `q="bmw"`), THE SYSTEM SHALL filter rows where `MARKE ILIKE '%bmw%' OR KOMERCINIS_PAV ILIKE '%bmw%'` (case-insensitive substring, two-column OR), then apply the existing modal filter set (logical AND), then sort, then paginate.
  - **Acceptance**:
    - Endpoint test: `q="bmw"` returns rows whose `MARKE` or `KOMERCINIS_PAV` contains the substring (case-insensitive); rows missing both are excluded.
    - Endpoint test: SQL emitted matches `ILIKE` (verifiable via SQLAlchemy compiled query or returned row inspection); pagination metadata (`total`, `page`, `page_size`) reflects the post-search count.

- **REQ-2**: WHEN the request `q` value is missing, an empty string, or whitespace-only, THE SYSTEM SHALL behave as if no search filter were applied.
  - **Acceptance**:
    - Endpoint test: `q=""`, `q="   "`, and request without `q` all yield identical row sets to a baseline call with no search.
    - The SQL `ILIKE` predicate is NOT emitted for empty/whitespace `q` (no `%%` no-op clause).

- **REQ-3**: WHEN search composes with one or more existing filters (e.g. `q="bmw"` + `filter.fuel=["Dyzelinas"]`), THE SYSTEM SHALL return rows matching BOTH conditions (logical AND).
  - **Acceptance**:
    - Endpoint test: combined search + fuel filter returns only rows that satisfy both predicates.
    - Endpoint test: a search whose result set is disjoint from the filter set returns an empty page (HTTP 200, `items=[]`, `total=0`), NOT 404.

- **REQ-4**: WHEN the client receives a row from `POST /api/v1/vehicles/query`, THE SYSTEM SHALL include the following fields in the row projection (in addition to existing fields): `kilmes_salis` (origin country code), `keb_pavadinimas` (body description), `rida` (mileage in km, integer or null), `vehicle_age_years` (integer derived from `production_year_derived`, or null), `fuel_category` (canonical bucket string).
  - **Acceptance**:
    - Endpoint test: every returned row exposes all five new fields by name (null-valued fields permitted; missing keys not permitted).
    - The Pydantic response model (`VehicleRow`) declares the five fields with appropriate optional types; OpenAPI schema reflects the additions.
    - Existing fields (`marke`, `komercinis_pav`, `production_year_derived`, etc.) remain unchanged in name and type.

- **REQ-5**: WHEN special characters appear in `q` (e.g. `%`, `_`, `\`), THE SYSTEM SHALL escape them so they are treated as literals in the `ILIKE` pattern, not wildcards.
  - **Acceptance**:
    - Endpoint test: `q="100%"` does NOT match every row; matches only rows whose `MARKE` or `KOMERCINIS_PAV` literally contains `100%`.
    - Endpoint test: `q="a_b"` does NOT match `axb`; matches only literal `a_b` substrings.

- **REQ-6**: WHEN the user opens `/fleet/explore`, THE SYSTEM SHALL render the table with the following columns in this left-to-right order: Make (`marke`), Model (`komercinis_pav`), Year (`production_year_derived`, per Wave 1), Mileage (`rida`, formatted with thousands separator), Body (`keb_pavadinimas`), Age (`vehicle_age_years`, integer), Fuel (`fuel_category`), Origin (`kilmes_salis`).
  - **Acceptance**:
    - Component test: column header row renders exactly these eight headers in this order.
    - Numeric cells (`Mileage`, `Year`, `Age`) use `Intl.NumberFormat("en-US")` and `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md numeric-UI rule.
    - Null/empty values render as an em dash (`—`), not the string "null" or empty cell.

- **REQ-7**: WHEN the user views `/fleet/explore`, THE SYSTEM SHALL NOT render the legacy `<AggregatePanel>` and SHALL render a compact summary line above the table with byte-exact text `Showing {N_formatted} of {M_formatted} matching vehicles`, where `N` is the count of rows currently displayed (page size or fewer on the last page) and `M` is the total matching count returned by the API; both values are formatted with `Intl.NumberFormat("en-US")` (e.g. `Showing 50 of 12,453 matching vehicles`).
  - **Acceptance**:
    - Component test: with `total=12453`, `page_size=50`, summary text is exactly `Showing 50 of 12,453 matching vehicles`.
    - Component test: on the last page with 23 remaining rows, summary text uses `23` for `N`.
    - Repo grep confirms `AggregatePanel` is neither imported nor mounted in `fleet.explore.tsx`.

- **REQ-8**: WHEN the user views `/fleet/explore`, THE SYSTEM SHALL render a search input above the table (positioned between the active-filter chips row and the table). Placeholder text SHALL be byte-exact `Search by make or model…`. The input SHALL be debounced 300ms before triggering a re-fetch, and the value SHALL persist in the URL via the `?q=…` query parameter.
  - **Acceptance**:
    - Component test: typing `b`, `m`, `w` in rapid succession triggers a single re-fetch ~300ms after the last keystroke (assert via fake timers + query-call count).
    - Component test: navigating to `/fleet/explore?q=bmw` populates the input with `bmw` and issues a query with `q="bmw"`.
    - Component test: clearing the input updates the URL to remove `?q` (or set empty) and re-fetches without `q`.

- **REQ-9**: WHEN the user applies or cancels the filter modal, THE SYSTEM SHALL preserve the current `?q=` search value (search is independent of the modal lifecycle).
  - **Acceptance**:
    - Component test: with `?q=bmw` active, opening the modal, changing fuel filter, and clicking Apply leaves `q=bmw` in the URL and in the search input.
    - Component test: clicking the modal's Reset/Clear control does NOT clear the search input.

- **REQ-10**: WHEN search and/or filters yield zero matches, THE SYSTEM SHALL render byte-exact text `No vehicles match your search.` in place of the table body (the table header row may remain visible or be hidden — implementer's call, but the empty-state copy is mandatory).
  - **Acceptance**:
    - Component test: a query returning `total=0` renders the exact string `No vehicles match your search.` and does NOT render any `<tr>` data rows.

- **REQ-11**: WHEN this spec is implemented, THE SYSTEM SHALL delete `frontend/src/components/FleetDatabase/AggregatePanel.tsx` and its co-located test file (if present), and SHALL remove all imports/references from the route. Other FleetDatabase components (`ActiveFilterChips`, the FilterModal) SHALL remain untouched.
  - **Acceptance**:
    - File no longer exists in repo (`git status` clean after deletion).
    - `cd frontend && npm run knip` reports no orphaned references.
    - `make check-frontend` passes.

## Non-goals

- Multi-column search beyond `MARKE` + `KOMERCINIS_PAV`. (Other columns may be added in a later spec if analyst feedback warrants.)
- Full-text search (Postgres `tsvector`, ranking, fuzzy matching). `ILIKE %q%` is sufficient for v1.
- Search history, autocomplete, or saved searches.
- Production-year column rename / `production_year_derived` derivation logic — owned by Wave 1 spec `polish-data-quality`. This spec only consumes those fields.
- Any change to the FilterModal popup contents, fields, or behavior (ADR-0026 canonical).
- Mobile-responsive layout changes (project is desktop-only per CLAUDE.md).
- Server-side index tuning for `ILIKE` performance — call out as future work if p95 regresses, but not in scope here.
- Browser-level E2E (Playwright) is explicitly NOT a `/loop` gate per ADR-0002; integration coverage at the React-Testing-Library + MSW layer is sufficient.

## Constraints

- **Performance**: `POST /vehicles/query` with `q` set SHALL maintain p95 < 1.5s on the full 2.4M-row dataset for typical queries (search + a few filters + page=1). Implementer should verify with an explain-plan check; if a trigram index is required, surface as a follow-up rather than blocking.
- **Stack**: backend uses existing FastAPI + SQLAlchemy 2.x + Pydantic v2 patterns (ADR-0005); frontend uses Chakra UI v3 + TanStack Router + TanStack Query + `openapi-ts` client (ADR-0021, ADR-0012).
- **Theme**: all new UI elements (search input, summary line, empty-state copy) MUST use Chakra components and theme tokens (`ui.text.primary`, `ui.surface`, `ui.border`, etc.) — no hardcoded hex, no raw HTML when a Chakra equivalent exists, no inline pixel values bypassing the theme. Body text uses `ui.text.primary` or `ui.text.secondary`; `ui.text.muted` is decorative-only.
- **Numeric formatting**: all numeric cells (Year, Mileage, Age) and the summary line use `Intl.NumberFormat("en-US")` + `style={{ fontVariantNumeric: "tabular-nums" }}` (CLAUDE.md hard rule).
- **A11y**: search input has an associated `<label>` (visually hidden if needed); empty-state copy is accessible to screen readers.
- **Null safety**: any new field may be null in the source data; UI renders `—` (em dash) for null values; backend serializes `null` (not empty string).
- **Sequencing**: this spec MUST land AFTER `polish-data-quality` (Wave 1). The Year column and `vehicle_age_years` field consume `production_year_derived` introduced there.
- **API shape**: `q` is added to the `FilterSpec` request body (or as an adjacent top-level body field) — pin the exact shape during `/plan` based on the existing endpoint's body schema; whichever is chosen, the OpenAPI client regenerates cleanly.
- **Tests**: backend 4–6 endpoint tests (search ON/OFF, search + filter compose, empty-string normalization, special-character escaping, no-match → empty page, projection includes new columns); frontend 4–6 tests (search debounce, URL persistence, no-match UI, filter+search compose, column rendering, summary text); integration test extends `fleet.explore.test.tsx` with a search-then-filter flow.
- **Gates**: `make check-backend` and `make check-frontend` must be green per ADR-0006.

## Open questions

(none — all decisions pinned below)

## Pinned decisions

These are recorded here so the planner and implementer do not re-litigate them:

1. **Search columns**: `MARKE` + `KOMERCINIS_PAV` only.
2. **Search semantics**: case-insensitive substring (`ILIKE %q%`), two-column OR.
3. **Search vs. filter compose**: logical AND.
4. **Debounce**: 300ms.
5. **Empty-string normalization**: empty / whitespace-only `q` ≡ unset (no predicate emitted).
6. **Special-character escaping**: `%`, `_`, `\` in `q` are escaped to literals.
7. **URL state**: search persists in URL via `?q=…`; survives filter modal apply/cancel.
8. **Column order (left → right)**: Make · Model · Year · Mileage · Body · Age · Fuel · Origin.
9. **Empty-state copy** (byte-exact): `No vehicles match your search.`
10. **Summary copy** (byte-exact): `Showing {N_formatted} of {M_formatted} matching vehicles`.
11. **Search-input placeholder** (byte-exact): `Search by make or model…`.
12. **Aggregate panel**: deleted (component file + test file + all imports).

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md#qb-1-filter--explore` — feature backlog source
- `docs/findings.md` — schema for `MARKE`, `KOMERCINIS_PAV`, `KILMES_SALIS`, `KEB_PAVADINIMAS`, `RIDA`, `GAMYBOS_METAI`, `DEGALAI`
- `docs/specs/polish-data-quality/spec.md` — Wave 1 dependency (provides `production_year_derived`, `vehicle_age_years_source`)
- `docs/decisions/0021-*.md` — Chakra UI v3 + theme tokens (ADR-0021)
- `docs/decisions/0026-*.md` — FilterModal canonical (ADR-0026)
- `docs/design-rubric.md` §10 (anti-patterns), §11 (proven patterns)
- Touchpoints (read-only refs for the planner):
  - `frontend/src/routes/_layout/fleet.explore.tsx`
  - `frontend/src/components/FleetDatabase/AggregatePanel.tsx` (to be deleted)
  - `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`
  - `backend/app/modules/vehicles/queries.py`
  - `backend/app/modules/vehicles/models.py`
  - `backend/app/modules/vehicles/schemas.py` (likely; planner confirms)

## Change log

- 2026-04-29 — initial spec; 11 REQs, 12 pinned decisions, 0 open questions; depends on Wave 1 `polish-data-quality`.
