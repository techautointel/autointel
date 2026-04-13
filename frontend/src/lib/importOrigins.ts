// Hand-rolled fetch carve-out + react-query `queryOptions` factories for the
// Import Origins dashboard.
//
// Mirrors `lib/dashboard.ts` / `lib/regional.ts` verbatim: hand-rolled `fetch`
// (per the AUTH-1 transport convention) with `credentials: "include"`; 401
// raises the SHARED `AuthUnauthorizedError` class; 404 raises the SHARED
// `DashboardEmptyError` empty-DB sentinel (re-exported from `lib/dashboard.ts`
// so `instanceof` checks across route guards / retry predicates remain
// uniform with the rest of the dashboard surface); network errors raise the
// SHARED `AuthNetworkError`. Re-importing those three symbols (no new local
// subclasses) keeps the cross-dashboard error contract single-sourced.
//
// Wire format: snake_case is preserved verbatim across the boundary
// (`snapshot_date`, `kilmes_salis_code`, `apskritis_code`, `marke_code`,
// `avg_age_years`, ...) — same convention as `lib/dashboard.ts`. No rename =
// no codec drift.
//
// Endpoint family (mounted at `/api/v1/vehicles/*`, all owned by this spec):
//
//   - GET /stats/by-origin              (REQ-1)
//   - GET /stats/origin-by-year         (REQ-2)
//   - GET /stats/origin-by-county       (REQ-3)
//   - GET /stats/brand-by-origin        (REQ-4)
//   - GET /stats/avg-age-by-origin      (REQ-5)
//   - GET /stats/origin-bloc-breakdown  (REQ-6)
//
// The `/snapshots/latest` factory is NOT redefined here — callers should
// import `dashboardSnapshotPointerQueryOptions` from `lib/dashboard.ts`
// directly. Same shape, same cache slot.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import { DashboardEmptyError } from "./dashboard"

// ---------------------------------------------------------------------------
// Types — response shapes (mirror backend Pydantic models verbatim)
// ---------------------------------------------------------------------------

/**
 * Row in `StatsByOrigin.items` (REQ-1). `kilmes_salis_code` is normally an
 * ISO-3 code (`"DEU"`, `"USA"`); it is the literal `"Other"` for the
 * rolled-up 16th bucket and `"Unknown"` for the trailing NULL/empty
 * `KILMES_SALIS` bucket.
 */
export interface OriginStatItem {
  kilmes_salis_code: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-origin` 200 body. The first ≤15 items are
 * real ISO-3 codes sorted by `count` desc; a 16th `Other` item appears when
 * rows beyond the top-15 exist; an `Unknown` item is appended at the END
 * only when rows with NULL/empty `KILMES_SALIS` exist.
 */
export interface StatsByOrigin {
  snapshot_date: string
  items: OriginStatItem[]
}

/**
 * Row in `StatsOriginByYear.items` (REQ-2). `year` is one of the 21 entries
 * in the inclusive 20-year window `[snapshot_year - 20, snapshot_year]`.
 * `counts` has a stable key set: the 5 globally top-origin codes plus the
 * literal key `"Other"` (which aggregates everything outside the top-5,
 * including NULL/empty `KILMES_SALIS`). Years with zero rows still appear
 * with an all-zero `counts` mapping so the stacked area renders stably.
 */
export interface OriginByYearItem {
  year: number
  counts: Record<string, number>
}

/**
 * `GET /api/v1/vehicles/stats/origin-by-year` 200 body. `top_origins` lists
 * the 5 globally top origin codes by total count over the 20-year window —
 * used by the frontend to drive a deterministic stacked-area series order.
 * `items` contains one entry per year in the window (21 entries total).
 */
export interface StatsOriginByYear {
  snapshot_date: string
  top_origins: string[]
  items: OriginByYearItem[]
}

/**
 * One county descriptor in `StatsOriginByCounty.counties` (REQ-3). Joined
 * from the `apskritis` lookup; `apskritis_description_en` is nullable (the
 * lookup row may be missing the EN translation).
 */
export interface OriginByCountyCounty {
  apskritis_code: string
  apskritis_description_en: string | null
}

/**
 * One non-zero (county, top-origin) cell in `StatsOriginByCounty.items`
 * (REQ-3). Cells with `count == 0` MAY be omitted; the frontend treats
 * absence as zero. Origins outside the top-10 are excluded entirely (no
 * `Other` column in the heatmap).
 */
export interface OriginByCountyItem {
  apskritis_code: string
  kilmes_salis_code: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/origin-by-county` 200 body. 100-cell origin x
 * county matrix shape: `top_origins` has up to 10 codes; `counties` has all
 * `APSKRITIS` codes present in the snapshot (≤10).
 */
export interface StatsOriginByCounty {
  snapshot_date: string
  top_origins: string[]
  counties: OriginByCountyCounty[]
  items: OriginByCountyItem[]
}

/**
 * Row in `StatsBrandByOrigin.items` (REQ-4). `counts` has a stable key set:
 * the 5 globally top origin codes plus the literal key `"Other"` (which
 * aggregates everything else, including NULL/empty `KILMES_SALIS`). The
 * values sum to `total`.
 */
export interface BrandByOriginItem {
  marke_code: string
  total: number
  counts: Record<string, number>
}

/**
 * `GET /api/v1/vehicles/stats/brand-by-origin` 200 body. The ≤10 items are
 * sorted by `total` desc; `top_origins` has up to 5 codes (globally top
 * across the snapshot).
 */
export interface StatsBrandByOrigin {
  snapshot_date: string
  top_origins: string[]
  items: BrandByOriginItem[]
}

/**
 * Row in `StatsAvgAgeByOrigin.items` (REQ-5). `avg_age_years` is
 * `AVG(vehicle_age_years)` rounded to 1 decimal place; rows with NULL
 * `vehicle_age_years` are excluded from the mean (but counted in `count`).
 * Returns `null` when every contributing row has NULL `vehicle_age_years`.
 */
export interface AvgAgeByOriginItem {
  kilmes_salis_code: string
  count: number
  avg_age_years: number | null
}

/**
 * `GET /api/v1/vehicles/stats/avg-age-by-origin` 200 body. The ≤10 items
 * are the top-10 origins by row count (NOT by avg-age — to keep the
 * cross-chart narrative consistent), sorted by `count` desc. NULL/empty
 * `KILMES_SALIS` is excluded from this endpoint (Unknown is meaningless
 * for an age-by-origin chart).
 */
export interface StatsAvgAgeByOrigin {
  snapshot_date: string
  items: AvgAgeByOriginItem[]
}

/**
 * Row in `StatsOriginBlocBreakdown.items` (REQ-6). Bucket assignment:
 * `LTU` -> `Domestic`; one of the 26 `EU_MEMBER_ISO3` codes -> `EU`;
 * NULL or empty `KILMES_SALIS` -> `Unknown`; everything else -> `Non-EU`.
 */
export interface BlocBreakdownItem {
  bloc: "Domestic" | "EU" | "Non-EU" | "Unknown"
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/origin-bloc-breakdown` 200 body. `items`
 * ALWAYS contains exactly 4 entries in the fixed order
 * `Domestic` -> `EU` -> `Non-EU` -> `Unknown`, even when a bucket has zero
 * rows. Stable shape lets the frontend donut render a deterministic
 * 4-slice layout.
 */
export interface StatsOriginBlocBreakdown {
  snapshot_date: string
  items: BlocBreakdownItem[]
}

// ---------------------------------------------------------------------------
// Internal fetch helper — same shape as `lib/dashboard.ts`'s fetchJson but
// imports the shared error symbols (no new local subclasses).
// ---------------------------------------------------------------------------

async function fetchJson<T>(url: string): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
    })
  } catch (cause) {
    throw new AuthNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as T
  }
  if (response.status === 401) throw new AuthUnauthorizedError()
  if (response.status === 404) throw new DashboardEmptyError()

  throw new Error(`Unexpected ${url} GET response status: ${response.status}`)
}

// ---------------------------------------------------------------------------
// Endpoint URL constants — module-level so tests + factories agree.
// ---------------------------------------------------------------------------

const URL_STATS_BY_ORIGIN = "/api/v1/vehicles/stats/by-origin"
const URL_STATS_ORIGIN_BY_YEAR = "/api/v1/vehicles/stats/origin-by-year"
const URL_STATS_ORIGIN_BY_COUNTY = "/api/v1/vehicles/stats/origin-by-county"
const URL_STATS_BRAND_BY_ORIGIN = "/api/v1/vehicles/stats/brand-by-origin"
const URL_STATS_AVG_AGE_BY_ORIGIN = "/api/v1/vehicles/stats/avg-age-by-origin"
const URL_STATS_ORIGIN_BLOC_BREAKDOWN = "/api/v1/vehicles/stats/origin-bloc-breakdown"

// ---------------------------------------------------------------------------
// Query-key prefix — one source of truth for invalidate-by-prefix.
// ---------------------------------------------------------------------------

/**
 * Prefix shared by every Import Origins query. The route's Retry button
 * calls `queryClient.invalidateQueries({ queryKey: importOriginsQueryKeyPrefix })`
 * to refetch the whole 6-endpoint family in one shot via prefix-match.
 *
 * NOTE: the `/snapshots/latest` query key (owned by `lib/dashboard.ts`)
 * does NOT share this prefix — invalidating the snapshot pointer is a
 * separate concern.
 */
export const importOriginsQueryKeyPrefix = ["vehicles", "stats", "import-origins"] as const

// ---------------------------------------------------------------------------
// Retry predicate — terminal on 401 + 404 (empty-DB sentinel), react-query
// default otherwise.
// ---------------------------------------------------------------------------

function importOriginsRetry(failureCount: number, error: Error): boolean {
  if (error instanceof AuthUnauthorizedError) return false
  if (error instanceof DashboardEmptyError) return false
  return failureCount < 3
}

// ---------------------------------------------------------------------------
// Factories — 6 total, one per endpoint.
// ---------------------------------------------------------------------------

/**
 * `GET /api/v1/vehicles/stats/by-origin` — top-15 origins + Other + Unknown
 * (REQ-1). Feeds the headline rank bar chart on the dashboard.
 */
export function byOriginQueryOptions() {
  return queryOptions<StatsByOrigin, Error>({
    queryKey: [...importOriginsQueryKeyPrefix, "by-origin"] as unknown as string[],
    queryFn: () => fetchJson<StatsByOrigin>(URL_STATS_BY_ORIGIN),
    staleTime: 30_000,
    retry: importOriginsRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/origin-by-year` — 21-year stacked-area series
 * keyed by the 5 globally top origins + Other (REQ-2).
 */
export function originByYearQueryOptions() {
  return queryOptions<StatsOriginByYear, Error>({
    queryKey: [...importOriginsQueryKeyPrefix, "origin-by-year"] as unknown as string[],
    queryFn: () => fetchJson<StatsOriginByYear>(URL_STATS_ORIGIN_BY_YEAR),
    staleTime: 30_000,
    retry: importOriginsRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/origin-by-county` — origin x county heatmap
 * cells (REQ-3). Top-10 origins x ≤10 counties, zero cells may be omitted.
 */
export function originByCountyQueryOptions() {
  return queryOptions<StatsOriginByCounty, Error>({
    queryKey: [...importOriginsQueryKeyPrefix, "origin-by-county"] as unknown as string[],
    queryFn: () => fetchJson<StatsOriginByCounty>(URL_STATS_ORIGIN_BY_COUNTY),
    staleTime: 30_000,
    retry: importOriginsRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/brand-by-origin` — stacked-bar of top-10
 * brands segmented by top-5 origins + Other (REQ-4).
 */
export function brandByOriginQueryOptions() {
  return queryOptions<StatsBrandByOrigin, Error>({
    queryKey: [...importOriginsQueryKeyPrefix, "brand-by-origin"] as unknown as string[],
    queryFn: () => fetchJson<StatsBrandByOrigin>(URL_STATS_BRAND_BY_ORIGIN),
    staleTime: 30_000,
    retry: importOriginsRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/avg-age-by-origin` — top-10 origins by row
 * count with mean fleet age per origin (REQ-5). NULL/empty `KILMES_SALIS`
 * is excluded from this endpoint.
 */
export function avgAgeByOriginQueryOptions() {
  return queryOptions<StatsAvgAgeByOrigin, Error>({
    queryKey: [...importOriginsQueryKeyPrefix, "avg-age-by-origin"] as unknown as string[],
    queryFn: () => fetchJson<StatsAvgAgeByOrigin>(URL_STATS_AVG_AGE_BY_ORIGIN),
    staleTime: 30_000,
    retry: importOriginsRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/origin-bloc-breakdown` — fixed 4-bucket
 * (`Domestic` / `EU` / `Non-EU` / `Unknown`) donut breakdown (REQ-6).
 */
export function originBlocBreakdownQueryOptions() {
  return queryOptions<StatsOriginBlocBreakdown, Error>({
    queryKey: [...importOriginsQueryKeyPrefix, "origin-bloc-breakdown"] as unknown as string[],
    queryFn: () => fetchJson<StatsOriginBlocBreakdown>(URL_STATS_ORIGIN_BLOC_BREAKDOWN),
    staleTime: 30_000,
    retry: importOriginsRetry,
  })
}
