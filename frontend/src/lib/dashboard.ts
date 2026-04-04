// Hand-rolled fetch carve-out + react-query `queryOptions` factories for the
// Fleet Overview dashboard.
//
// Mirrors `lib/auth.ts` / `lib/settings.ts` / `lib/table.ts`: hand-rolled
// `fetch` (per the AUTH-1 transport convention) with `credentials: "include"`;
// 401 raises a SHARED error class (the same object as `AuthUnauthorizedError`,
// re-exported under the local alias `DashboardUnauthorizedError`) so route
// guards / react-query retry predicates can `instanceof`-check either name;
// network errors extend `AuthNetworkError` so callers don't import from two
// places.
//
// Empty-DB sentinel: per `data-ingestion-tp` REQ-11 (and this spec's REQ-7),
// `/snapshots/latest` and the 6 `/stats/*` endpoints all return
// `404 {"detail": "no snapshots ingested yet"}` against an empty DB. The
// dashboard component (T05) treats this as a benign empty-state signal,
// NOT a transient failure. We model it as a typed sentinel error
// (`DashboardEmptyError`) rather than a `null` return so the queryFn
// signature stays uniform (always throws or returns `T`) and the retry
// predicate can short-circuit cleanly.
//
// Wire format: snake_case is preserved verbatim across the boundary
// (`snapshot_date`, `total_active`, `kategorija_klase_code`, ...) — same
// convention as `lib/table.ts`'s `Page<TRow>` keeping `page_size`. No
// rename = no codec drift.
//
// All endpoints are mounted at `/api/v1/vehicles/*`; this client deliberately
// uses hand-rolled fetch instead of the openapi-ts generated client. The
// carve-out matches the precedent established by `lib/auth.ts` / `lib/settings.ts`
// / `lib/table.ts` — see `docs/specs/fleet-overview-dashboard/design.md`.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"

// -- Types: response shapes (mirror backend Pydantic models verbatim) -------

/** `GET /api/v1/vehicles/snapshots/latest` 200 body. */
export interface LatestSnapshotPointer {
  snapshot_date: string // ISO YYYY-MM-DD
  row_count: number
  imported_at: string // ISO-8601 timestamp
}

/** `GET /api/v1/vehicles/stats/total` 200 body. */
export interface StatsTotal {
  snapshot_date: string
  total_active: number
  total_deregistered: number
  total: number
}

/** Row in `StatsByCategory.items`. */
export interface CategoryStatItem {
  kategorija_klase_code: string
  kategorija_klase_description_en: string | null
  count: number
}

/** `GET /api/v1/vehicles/stats/by-category` 200 body. */
export interface StatsByCategory {
  snapshot_date: string
  items: CategoryStatItem[]
}

/**
 * Row in `StatsByFuel.items`. fuel-category-derivation REQ-5 reshape:
 * fields renamed from raw-`DEGALAI`-keyed (`degalai_code` /
 * `degalai_description_en`) to derived 8-bucket `fuel_category` (one of
 * `no_engine`, `electric`, `hybrid`, `diesel`, `petrol`, `petrol_gas`,
 * `ice_unspecified`, `unknown`). `fuel_category_description_en` is now
 * `string` (non-nullable) — every bucket has a canonical English-prose
 * description sourced from the backend's `_FUEL_CATEGORY_DESCRIPTIONS`
 * map. Mirrors the backend Pydantic `FuelStatItem` shape.
 */
export interface FuelStatItem {
  fuel_category: string
  fuel_category_description_en: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-fuel` 200 body. `items` is ALWAYS 8
 * elements long, in the FIXED bucket order `no_engine`, `electric`,
 * `hybrid`, `diesel`, `petrol`, `petrol_gas`, `ice_unspecified`,
 * `unknown`, including zero-count buckets — same convention as
 * `StatsByAge` / `StatsByPowertrain` / `StatsByEmissionStandard`.
 */
export interface StatsByFuel {
  snapshot_date: string
  items: FuelStatItem[]
}

/**
 * Row in `StatsByOwnerType.items`. Per backend REQ-4, `description_en` is
 * INTENTIONALLY OMITTED — only `vald_tipas_code` + `count`.
 */
export interface OwnerTypeStatItem {
  vald_tipas_code: string
  count: number
}

/** `GET /api/v1/vehicles/stats/by-owner-type` 200 body. */
export interface StatsByOwnerType {
  snapshot_date: string
  items: OwnerTypeStatItem[]
}

/** Row in `StatsByCounty.items`. */
export interface CountyStatItem {
  apskritis_code: string
  apskritis_description_en: string | null
  count: number
}

/** `GET /api/v1/vehicles/stats/by-county` 200 body. */
export interface StatsByCounty {
  snapshot_date: string
  items: CountyStatItem[]
}

/**
 * Row in `StatsByAge.items`. The `age_bucket` label IS the semantic
 * identifier — no separate code/description axis. Always one of the FIXED
 * 7 labels: `<3 yrs`, `3-5`, `6-10`, `11-15`, `16-20`, `>20`, `unknown`.
 */
export interface AgeStatItem {
  age_bucket: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-age` 200 body. `items` is ALWAYS 7
 * elements long, in the FIXED REQ-6 order, including zero-count buckets.
 */
export interface StatsByAge {
  snapshot_date: string
  items: AgeStatItem[]
}

/**
 * Row in `StatsByPowertrain.items`. The `powertrain` label IS the
 * semantic identifier — no separate code/description axis. Always one of
 * the FIXED 4 labels: `BEV`, `Hybrid`, `ICE`, `Unknown`.
 */
export interface PowertrainStatItem {
  powertrain: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-powertrain` 200 body. `items` is ALWAYS
 * 4 elements long, in the FIXED order `BEV`, `Hybrid`, `ICE`, `Unknown`,
 * including zero-count buckets — same convention as `StatsByAge`.
 */
export interface StatsByPowertrain {
  snapshot_date: string
  items: PowertrainStatItem[]
}

/**
 * Row in `StatsByEmissionStandard.items`. The `emission_standard` label
 * IS the semantic identifier — no separate code/description axis. Always
 * one of the FIXED 8 labels: `Euro 1`..`Euro 6`, `Other`, `Unknown`.
 */
export interface EmissionStandardStatItem {
  emission_standard: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-emission-standard` 200 body. `items` is
 * ALWAYS 8 elements long, in the FIXED order `Euro 1`, `Euro 2`, `Euro 3`,
 * `Euro 4`, `Euro 5`, `Euro 6`, `Other`, `Unknown`, including zero-count
 * buckets — same convention as `StatsByAge`.
 */
export interface StatsByEmissionStandard {
  snapshot_date: string
  items: EmissionStandardStatItem[]
}

// -- Error classes -----------------------------------------------------------

// Shared 401 token — same class object as `AuthUnauthorizedError`. Tests
// can assert `instanceof DashboardUnauthorizedError` *or*
// `instanceof AuthUnauthorizedError` and both pass. Mirrors the
// `lib/settings.ts` / `lib/table.ts` convention.
export const DashboardUnauthorizedError = AuthUnauthorizedError
export type DashboardUnauthorizedError = AuthUnauthorizedError

// Network errors extend the auth-side wrapper so callers don't have to
// import from two places. Mirrors `SettingsNetworkError` / `TableNetworkError`.
export class DashboardNetworkError extends AuthNetworkError {
  constructor(message = "Network error.") {
    super(message)
    this.name = "DashboardNetworkError"
  }
}

/**
 * Empty-DB sentinel — raised on HTTP 404 from `/snapshots/latest` (and from
 * the 6 `/stats/*` endpoints, defense-in-depth). The dashboard component
 * `instanceof`-checks this to render the friendly empty-state copy
 * (`No vehicle data has been imported yet. Contact your administrator.`)
 * instead of treating 404 as a transient failure. The retry predicate on
 * each `*QueryOptions()` factory excludes this class so react-query does
 * NOT loop on an empty DB.
 */
export class DashboardEmptyError extends Error {
  readonly status = 404
  constructor(message = "No snapshots ingested yet.") {
    super(message)
    this.name = "DashboardEmptyError"
  }
}

// -- Internal fetch helper ---------------------------------------------------

/**
 * Generic GET-and-parse-JSON helper shared by all 7 endpoints. Maps:
 *
 * - 200 → parsed `T`
 * - 401 → throw `DashboardUnauthorizedError`
 * - 404 → throw `DashboardEmptyError` (empty-DB sentinel)
 * - network / fetch rejection → throw `DashboardNetworkError`
 * - any other status → throw a generic `Error` so the unexpected case is
 *   visible (and the retry predicate's `failureCount < 3` cap still applies)
 */
async function fetchJson<T>(url: string): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
    })
  } catch (cause) {
    throw new DashboardNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as T
  }
  if (response.status === 401) throw new DashboardUnauthorizedError()
  if (response.status === 404) throw new DashboardEmptyError()

  throw new Error(`Unexpected ${url} GET response status: ${response.status}`)
}

// -- Endpoint URL constants --------------------------------------------------
//
// Module-level constants so tests + callers + queryOptions factories all
// refer to one source of truth.

const URL_SNAPSHOT_LATEST = "/api/v1/vehicles/snapshots/latest"
const URL_STATS_TOTAL = "/api/v1/vehicles/stats/total"
const URL_STATS_BY_CATEGORY = "/api/v1/vehicles/stats/by-category"
const URL_STATS_BY_FUEL = "/api/v1/vehicles/stats/by-fuel"
const URL_STATS_BY_OWNER_TYPE = "/api/v1/vehicles/stats/by-owner-type"
const URL_STATS_BY_COUNTY = "/api/v1/vehicles/stats/by-county"
const URL_STATS_BY_AGE = "/api/v1/vehicles/stats/by-age"
const URL_STATS_BY_POWERTRAIN = "/api/v1/vehicles/stats/by-powertrain"
const URL_STATS_BY_EMISSION_STANDARD = "/api/v1/vehicles/stats/by-emission-standard"

// -- Public fetch functions --------------------------------------------------

export async function fetchSnapshotPointer(): Promise<LatestSnapshotPointer> {
  return fetchJson<LatestSnapshotPointer>(URL_SNAPSHOT_LATEST)
}

export async function fetchStatsTotal(): Promise<StatsTotal> {
  return fetchJson<StatsTotal>(URL_STATS_TOTAL)
}

export async function fetchStatsByCategory(): Promise<StatsByCategory> {
  return fetchJson<StatsByCategory>(URL_STATS_BY_CATEGORY)
}

export async function fetchStatsByFuel(): Promise<StatsByFuel> {
  return fetchJson<StatsByFuel>(URL_STATS_BY_FUEL)
}

export async function fetchStatsByOwnerType(): Promise<StatsByOwnerType> {
  return fetchJson<StatsByOwnerType>(URL_STATS_BY_OWNER_TYPE)
}

export async function fetchStatsByCounty(): Promise<StatsByCounty> {
  return fetchJson<StatsByCounty>(URL_STATS_BY_COUNTY)
}

export async function fetchStatsByAge(): Promise<StatsByAge> {
  return fetchJson<StatsByAge>(URL_STATS_BY_AGE)
}

export async function fetchStatsByPowertrain(): Promise<StatsByPowertrain> {
  return fetchJson<StatsByPowertrain>(URL_STATS_BY_POWERTRAIN)
}

export async function fetchStatsByEmissionStandard(): Promise<StatsByEmissionStandard> {
  return fetchJson<StatsByEmissionStandard>(URL_STATS_BY_EMISSION_STANDARD)
}

// -- Cache-key constants -----------------------------------------------------

/**
 * Prefix shared by all 6 stats query keys. T05's Retry button calls
 * `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`
 * to refetch ALL 6 stats queries in one shot via prefix-match.
 */
export const dashboardStatsQueryKeyPrefix = ["vehicles", "stats"] as const

// Per-endpoint cache keys. Not exported because external callers can read the
// effective key via `dashboardXxxQueryOptions().queryKey` or invalidate the
// whole prefix via `dashboardStatsQueryKeyPrefix`. Keeping them module-local
// keeps the public surface tight (one prefix + 7 factory functions).
const dashboardSnapshotPointerQueryKey = ["vehicles", "snapshots", "latest"] as const
const dashboardStatsTotalQueryKey = ["vehicles", "stats", "total"] as const
const dashboardStatsByCategoryQueryKey = ["vehicles", "stats", "by-category"] as const
const dashboardStatsByFuelQueryKey = ["vehicles", "stats", "by-fuel"] as const
const dashboardStatsByOwnerTypeQueryKey = ["vehicles", "stats", "by-owner-type"] as const
const dashboardStatsByCountyQueryKey = ["vehicles", "stats", "by-county"] as const
const dashboardStatsByAgeQueryKey = ["vehicles", "stats", "by-age"] as const
const dashboardStatsByPowertrainQueryKey = ["vehicles", "stats", "by-powertrain"] as const
const dashboardStatsByEmissionStandardQueryKey = [
  "vehicles",
  "stats",
  "by-emission-standard",
] as const

// -- Retry predicate ---------------------------------------------------------

/**
 * Shared retry predicate. 401 + 404 are TERMINAL (no retry loop — the
 * dashboard renders the redirect / empty state directly). Any other error
 * (network, 5xx, parse) gets react-query's default exponential backoff
 * capped at 3 attempts — same shape as `lib/table.ts`.
 */
function dashboardRetry(failureCount: number, error: Error): boolean {
  if (error instanceof DashboardUnauthorizedError) return false
  if (error instanceof DashboardEmptyError) return false
  return failureCount < 3
}

// -- queryOptions factories --------------------------------------------------
//
// One factory per endpoint (7 total). Each pins `staleTime: 30_000`
// (matches `currentUserQueryOptions` / `settingsQueryOptions`) so route
// navigation doesn't re-issue the request on every mount; T05's Retry
// button explicitly invalidates the prefix to force refetch.

export function dashboardSnapshotPointerQueryOptions() {
  return queryOptions<LatestSnapshotPointer, Error>({
    queryKey: dashboardSnapshotPointerQueryKey as unknown as string[],
    queryFn: fetchSnapshotPointer,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsTotalQueryOptions() {
  return queryOptions<StatsTotal, Error>({
    queryKey: dashboardStatsTotalQueryKey as unknown as string[],
    queryFn: fetchStatsTotal,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByCategoryQueryOptions() {
  return queryOptions<StatsByCategory, Error>({
    queryKey: dashboardStatsByCategoryQueryKey as unknown as string[],
    queryFn: fetchStatsByCategory,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByFuelQueryOptions() {
  return queryOptions<StatsByFuel, Error>({
    queryKey: dashboardStatsByFuelQueryKey as unknown as string[],
    queryFn: fetchStatsByFuel,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByOwnerTypeQueryOptions() {
  return queryOptions<StatsByOwnerType, Error>({
    queryKey: dashboardStatsByOwnerTypeQueryKey as unknown as string[],
    queryFn: fetchStatsByOwnerType,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByCountyQueryOptions() {
  return queryOptions<StatsByCounty, Error>({
    queryKey: dashboardStatsByCountyQueryKey as unknown as string[],
    queryFn: fetchStatsByCounty,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByAgeQueryOptions() {
  return queryOptions<StatsByAge, Error>({
    queryKey: dashboardStatsByAgeQueryKey as unknown as string[],
    queryFn: fetchStatsByAge,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByPowertrainQueryOptions() {
  return queryOptions<StatsByPowertrain, Error>({
    queryKey: dashboardStatsByPowertrainQueryKey as unknown as string[],
    queryFn: fetchStatsByPowertrain,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByEmissionStandardQueryOptions() {
  return queryOptions<StatsByEmissionStandard, Error>({
    queryKey: dashboardStatsByEmissionStandardQueryKey as unknown as string[],
    queryFn: fetchStatsByEmissionStandard,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}
