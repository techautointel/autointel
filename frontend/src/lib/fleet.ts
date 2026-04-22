// Hand-rolled fetch carve-out + react-query `queryOptions` factory for the
// Fleet Database POST /api/v1/vehicles/query endpoint
// (fleet-database REQ-5).
//
// Mirrors the structure of `lib/dashboard.ts` / `lib/auth.ts` / `lib/table.ts`:
// hand-rolled `fetch` (per the AUTH-1 transport convention) with
// `credentials: "include"`; 401 raises a SHARED error class (the same
// object as `AuthUnauthorizedError`, re-exported under the local alias
// `FleetUnauthorizedError`) so route guards / react-query retry predicates
// can `instanceof`-check either name; network errors extend
// `AuthNetworkError` so callers don't have to import from two places.
//
// Empty-DB sentinel: per the existing `/snapshots/latest` + `/stats/*`
// contract (and `POST /vehicles/query` per fleet-database REQ-3), the
// backend returns `404 {"detail": "no snapshots ingested yet"}` against
// an empty DB when `snapshot_date` is unpinned. We model it as a typed
// sentinel error (`FleetEmptyError`) rather than a `null` return so the
// queryFn signature stays uniform (always throws or returns `T`) and the
// retry predicate can short-circuit cleanly. Mirrors `DashboardEmptyError`.
//
// POST (not GET): the request body carries a structured `filters` object
// + an `aggregations` array — these can exceed URL length limits. The
// operation remains idempotent and read-only; POST is purely a transport
// choice (per the spec § Constraints "Endpoint shape" entry).
//
// Wire format: snake_case is preserved verbatim across the boundary
// (`snapshot_date`, `gamybos_metai`, `fuel_category`, `apskritis_code`,
// ...) — same convention as `lib/dashboard.ts` and `lib/table.ts`'s
// `Page<TRow>` keeping `page_size`. No rename = no codec drift.
//
// The InFilter sub-shape uses the JSON wire key `"in"` (a TypeScript
// reserved word) — never `"in_"`. The backend's Pydantic alias
// (`Field(alias="in")` in `app/modules/vehicles/filters.py`) is the
// authoritative source; this client mirrors that alias literally so a
// future rename surfaces in the test suite immediately.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"

// ---------------------------------------------------------------------------
// Types — mirror the backend Pydantic models verbatim (snake_case keys).
// ---------------------------------------------------------------------------

/**
 * `in` operator payload — array membership. The JSON key is the
 * literal string `"in"` (TS-reserved-word; quoted at the type level
 * to avoid the `in_` Python alias from the backend's Pydantic side
 * leaking into the wire shape).
 */
export interface InFilter {
  in: string[]
}

/** `eq` operator payload — single-value equality. */
export interface EqFilter {
  eq: string
}

/** `contains` operator payload — case-insensitive substring (Postgres ILIKE). */
export interface ContainsFilter {
  contains: string
}

/**
 * `gte` / `lte` operator payload — numeric or ISO-date range. Either or
 * both bounds may be present. Date dimensions (`pirm_reg_data_lt`)
 * serialize as ISO-date strings (`"2024-01-01"`); year / mileage /
 * power dimensions use plain integers. The union mirrors the backend's
 * `int | date | None` range field on `RangeFilter` /
 * `GamybosMetaiRangeFilter`.
 */
export interface RangeFilter {
  gte?: number | string
  lte?: number | string
}

/**
 * Whitelist of supported filter dimensions for `POST /vehicles/query`
 * (fleet-database REQ-1). Every dimension is optional; only those
 * present in the request body are applied. The backend's `FilterSpec`
 * Pydantic model uses `extra="forbid"` so unknown keys raise HTTP 422 —
 * this TS interface keeps the wire shape locked at compile time on the
 * frontend side too (TypeScript will refuse an unknown key against a
 * declared interface literal in strict mode).
 *
 * Operator allowance per dimension follows
 * `OPERATOR_REGISTRY` in `backend/app/modules/vehicles/filters.py`:
 *
 * - `marke` / `kategorija_klase_code` / `apskritis_code` / `savivaldybe`
 *   / `fuel_category` / `kilmes_salis` / `spalva` — `in` only.
 * - `komercinis_pav` — `contains` only.
 * - `vald_tipas_code` — `in` or `eq`.
 * - `dae_statusas_code` — `eq` only.
 * - `gamybos_metai` / `rida` / `galia` / `pirm_reg_data_lt` — `gte` / `lte`.
 *
 * Adding a 15th dimension is a one-entry edit on both sides (here +
 * `OPERATOR_REGISTRY` + the route's request envelope). Per the spec
 * deploy-ordering rule (notes.md risk #2), the backend ships first
 * because `extra="forbid"` would 422 a frontend-only addition.
 */
export interface FilterSpec {
  // Vehicle Identity
  marke?: InFilter
  komercinis_pav?: ContainsFilter
  kategorija_klase_code?: InFilter
  spalva?: InFilter

  // Geography
  apskritis_code?: InFilter
  savivaldybe?: InFilter
  kilmes_salis?: InFilter

  // Engine + Fuel
  fuel_category?: InFilter

  // Owner / status
  vald_tipas_code?: InFilter | EqFilter
  dae_statusas_code?: EqFilter

  // Numeric / date ranges
  gamybos_metai?: RangeFilter
  rida?: RangeFilter
  galia?: RangeFilter
  pirm_reg_data_lt?: RangeFilter

  // polish-fleet-database REQ-1 / REQ-2 / REQ-5: free-text search axis.
  // Case-insensitive substring match against MARKE OR KOMERCINIS_PAV;
  // empty string / whitespace-only is normalised to "no predicate" by
  // the backend; ``%``, ``_``, ``\`` are escaped to literals server-
  // side so they do NOT act as ILIKE wildcards.
  q?: string
}

/**
 * One row in `VehiclesQueryResponse.items` — the v1 fixed display set
 * per fleet-database REQ-10. Mirrors the backend `VehicleRow` Pydantic
 * model byte-exact (snake_case keys; nullable fields where the source
 * column or lookup may be NULL).
 *
 * Columns surface raw publisher values for free-text dimensions
 * (`marke`, `komercinis_pav`) and joined-lookup `*_code` +
 * `*_description_en` pairs for FK-keyed dimensions (`kategorija_klase`,
 * `apskritis`). `dae_statusas_code` is `"T"` (Active) or `"N"`
 * (Deregistered); the route table component renders the human label.
 */
export interface VehicleRow {
  marke: string | null
  komercinis_pav: string | null
  gamybos_metai: number | null
  kategorija_klase_code: string | null
  kategorija_klase_description_en: string | null
  fuel_category: string | null
  fuel_category_description_en: string | null
  rida: number | null
  galia: number | null
  apskritis_code: string | null
  apskritis_description_en: string | null
  dae_statusas_code: string | null
  // polish-data-quality REQ-2 / ADR-0028: derived production year +
  // provenance source for the cell-level asterisk affordance (REQ-3).
  // Backend `VehicleRow` Pydantic model adds these as nullable fields
  // (T08). `production_year_derived` falls back through the 3-tier age
  // chain (`gamybos_metai` → `pirm_reg_data.year` → `dae_data.year`).
  // `vehicle_age_years_source` carries the tier label so the UI can
  // surface a `*` only when the value is NOT from the publisher's
  // `gamybos_metai` column.
  production_year_derived: number | null
  vehicle_age_years_source: string | null
  // polish-fleet-database REQ-4: 3 NEW row-projection fields the
  // rebuilt 8-column table consumes (Origin / Body / Age). Direct
  // ``vehicle_snapshots`` columns (no extra joins backend-side); null
  // values permitted on every one — the table cell renders an em-dash.
  kilmes_salis: string | null
  keb_pavadinimas: string | null
  vehicle_age_years: number | null
}

/** One row of the `by_marke_top_20` aggregation (REQ-4). */
export interface MarkeAggregateRow {
  marke: string
  count: number
}

/**
 * One row of the `by_fuel_category` aggregation (REQ-4). Mirrors
 * `FuelStatItem` from `lib/dashboard.ts` exactly (8-bucket canonical
 * fuel enum + non-nullable English description); the row schema is
 * cloned here rather than imported from `dashboard.ts` to keep the
 * fleet-database surface self-contained — both files are wire-shape
 * mirrors of distinct backend Pydantic models, even when those models
 * happen to share a column set today.
 */
export interface FuelAggregateRow {
  fuel_category: string
  fuel_category_description_en: string
  count: number
}

/** One row of the `by_apskritis` aggregation (REQ-4). */
export interface ApskritisAggregateRow {
  apskritis_code: string
  apskritis_description_en: string | null
  count: number
}

/**
 * Envelope of the four named aggregations (REQ-4). Each field is
 * optional because the backend only populates the keys the request
 * asked for (`response_model_exclude_none=True` on the route handler
 * drops the unset fields). A response carrying `aggregations: ["total"]`
 * yields exactly `{ total: 7 }` — never `null` placeholders for the
 * other three.
 */
export interface FleetAggregates {
  total?: number
  by_marke_top_20?: MarkeAggregateRow[]
  by_fuel_category?: FuelAggregateRow[]
  by_apskritis?: ApskritisAggregateRow[]
}

/**
 * Request body of `POST /api/v1/vehicles/query` (REQ-3). Mirrors the
 * backend `VehiclesQueryRequest` Pydantic model. `snapshot_date` is
 * optional; the backend resolves to the latest snapshot when omitted.
 * `page_size` is capped at 100 server-side; the v1 default is 25.
 * `sort` defaults to `-gamybos_metai` (descending production year).
 *
 * Module-private at v1: the only producer is `fleetQueryOptions` below.
 * If a future caller needs to construct the request envelope by hand
 * (e.g. for a server-side render or a typed mock fixture), promote
 * to `export` then.
 */
interface VehiclesQueryRequest {
  snapshot_date?: string
  filters: FilterSpec
  aggregations: string[]
  page: number
  page_size: number
  sort: string
}

/**
 * Response body of `POST /api/v1/vehicles/query` (REQ-3). Mirrors the
 * backend `VehiclesQueryResponse` Pydantic model.
 */
export interface VehiclesQueryResponse {
  snapshot_date: string
  applied_filters: FilterSpec
  total: number
  aggregations: FleetAggregates
  items: VehicleRow[]
  page: number
  page_size: number
  total_pages: number
}

// ---------------------------------------------------------------------------
// Error classes — mirror the dashboard pattern.
// ---------------------------------------------------------------------------

// Shared 401 token — same class object as `AuthUnauthorizedError`. Tests
// can assert `instanceof FleetUnauthorizedError` *or*
// `instanceof AuthUnauthorizedError` and both pass. Mirrors the
// `lib/dashboard.ts` / `lib/settings.ts` / `lib/table.ts` convention.
export const FleetUnauthorizedError = AuthUnauthorizedError
export type FleetUnauthorizedError = AuthUnauthorizedError

// Network errors extend the auth-side wrapper so callers don't have to
// import from two places. Mirrors `DashboardNetworkError` /
// `SettingsNetworkError` / `TableNetworkError`.
export class FleetNetworkError extends AuthNetworkError {
  constructor(message = "Network error.") {
    super(message)
    this.name = "FleetNetworkError"
  }
}

/**
 * Empty-DB sentinel — raised on HTTP 404 from `POST /vehicles/query` when
 * the backend has no snapshots ingested AND the request did not pin
 * `snapshot_date`. The Fleet Database route component (T10)
 * `instanceof`-checks this to render the friendly empty-state copy
 * (matches the dashboard's "No vehicle data has been imported yet."
 * message) instead of treating 404 as a transient failure. The retry
 * predicate excludes this class so react-query does NOT loop on an
 * empty DB.
 */
export class FleetEmptyError extends Error {
  readonly status = 404
  constructor(message = "No snapshots ingested yet.") {
    super(message)
    this.name = "FleetEmptyError"
  }
}

// ---------------------------------------------------------------------------
// Internal: hand-rolled POST helper.
// ---------------------------------------------------------------------------

const URL_VEHICLES_QUERY = "/api/v1/vehicles/query"

/**
 * POST a `VehiclesQueryRequest` body to `/api/v1/vehicles/query` and
 * parse the response. Maps the same status-code surface as the
 * dashboard's GET helper:
 *
 * - 200 → parsed `VehiclesQueryResponse`
 * - 401 → throw `FleetUnauthorizedError`
 * - 404 → throw `FleetEmptyError` (empty-DB sentinel)
 * - network / fetch rejection → throw `FleetNetworkError`
 * - any other status → throw a generic `Error` so the unexpected case is
 *   visible (and the retry predicate's `failureCount < 3` cap still applies)
 */
async function postVehiclesQuery(body: VehiclesQueryRequest): Promise<VehiclesQueryResponse> {
  let response: Response
  try {
    response = await fetch(URL_VEHICLES_QUERY, {
      method: "POST",
      credentials: "include",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    })
  } catch (cause) {
    throw new FleetNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as VehiclesQueryResponse
  }
  if (response.status === 401) throw new FleetUnauthorizedError()
  if (response.status === 404) throw new FleetEmptyError()

  throw new Error(`Unexpected ${URL_VEHICLES_QUERY} POST response status: ${response.status}`)
}

// ---------------------------------------------------------------------------
// Retry predicate — mirrors `lib/dashboard.ts`.
// ---------------------------------------------------------------------------

/**
 * Shared retry predicate. 401 + 404 are TERMINAL (no retry loop — the
 * layout guard handles 401 redirect; 404 renders the empty state
 * directly). Any other error (network, 5xx, parse) gets react-query's
 * default exponential backoff capped at 3 attempts — same shape as
 * `dashboardRetry`.
 */
function fleetRetry(failureCount: number, error: Error): boolean {
  if (error instanceof FleetUnauthorizedError) return false
  if (error instanceof FleetEmptyError) return false
  return failureCount < 3
}

// ---------------------------------------------------------------------------
// Public: queryOptions factory (REQ-5).
// ---------------------------------------------------------------------------

/**
 * Default page size for the v1 Fleet Database row table. Capped at 100
 * by the backend's Pydantic-level `Field(le=100)` on
 * `VehiclesQueryRequest.page_size`. Mirrors the `PAGE_SIZE` constant
 * from `lib/table.ts`. Module-private at v1; promote to `export` when a
 * caller (T10 route) imports it.
 */
const FLEET_PAGE_SIZE = 25 as const

/**
 * Factory returning a `useQuery`-compatible `queryOptions` object for a
 * single Fleet Database POST query (fleet-database REQ-5).
 *
 * QueryKey shape (REQ-5 acceptance): `["vehicles", "query", filterSpec,
 * aggregations, page, sort]` (with `snapshot_date` appended as a 7th
 * element when provided). React-query hashes the key structurally, so
 * deep-equal inputs across renders produce a cache HIT (no network
 * roundtrip) — verified by `fleet.test.ts`.
 *
 * The queryFn POSTs the canonical `VehiclesQueryRequest` envelope to
 * `/api/v1/vehicles/query` with `credentials: "include"`. Auth is
 * handled by the layout guard: 401 raises `FleetUnauthorizedError`
 * (terminal — no retry); the route's auth guard above this layer
 * redirects to login. Empty-DB 404 raises `FleetEmptyError` (terminal
 * — the route component renders the empty-state copy).
 */
export function fleetQueryOptions(
  spec: FilterSpec,
  aggregations: string[],
  page: number,
  sort: string,
  snapshot_date?: string,
) {
  // Build the queryKey deterministically: include `snapshot_date` only
  // when caller pinned a value, so an unpinned request and a pinned-to-
  // latest request remain distinct cache entries (the backend resolves
  // unpinned to the latest snapshot — but if the latest changes between
  // requests, the cache should NOT serve the stale resolution).
  const queryKey: readonly unknown[] =
    snapshot_date === undefined
      ? ["vehicles", "query", spec, aggregations, page, sort]
      : ["vehicles", "query", spec, aggregations, page, sort, snapshot_date]

  // Build the request body in canonical key order — `snapshot_date` is
  // omitted entirely when unpinned (the JSON wire shape carries no
  // `null` placeholder; the backend's Pydantic model uses
  // `Optional[date] = None` and treats absence and explicit `None`
  // identically).
  const body: VehiclesQueryRequest = {
    filters: spec,
    aggregations,
    page,
    page_size: FLEET_PAGE_SIZE,
    sort,
  }
  if (snapshot_date !== undefined) {
    body.snapshot_date = snapshot_date
  }

  return queryOptions<VehiclesQueryResponse, Error>({
    queryKey: queryKey as unknown as string[],
    queryFn: () => postVehiclesQuery(body),
    staleTime: 30_000,
    retry: fleetRetry,
  })
}
