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

// ---------------------------------------------------------------------------
// dashboard-fuel-emissions T07 — 6 new owned endpoints. Append-only on this
// file per the parallel-edit hot-spot rule (see notes.md): never reorder or
// modify the sibling-owned exports above. Each new factory:
//
//   - reuses `dashboardStatsQueryKeyPrefix` (so the existing Retry button
//     invalidates them via prefix-match);
//   - pins `staleTime: 30_000` (matches the rest of the dashboard surface);
//   - uses `dashboardRetry` (no retry on 401 / 404).
//
// Throws `DashboardUnauthorizedError` on 401, `DashboardNetworkError` on
// network failure, `DashboardEmptyError` on 404 — reuses the helpers above.
// ---------------------------------------------------------------------------

// -- Types: response shapes (mirror backend Pydantic models verbatim) -------

/**
 * Row in `StatsByFuelDetail.items` (dashboard-fuel-emissions REQ-1).
 *
 * Lookup-keyed envelope: `degalai_code` (from the joined `degalai` lookup,
 * or the literal `"Unknown"` for rows whose `degalai_id` was NULL after
 * the ingest's `_str_or_none` collapse) + `degalai_description_en`
 * (nullable; `null` for the `Unknown` bucket and for any fuel code whose
 * lookup row carries a NULL English description).
 *
 * NOTE: distinct from `FuelStatItem` above, which groups by the derived
 * 8-bucket `fuel_category` enum on the Fleet Overview surface. The deep-
 * dive `/fuel-emissions` dashboard surfaces the raw lookup-keyed
 * breakdown (no top-N truncation).
 */
export interface FuelDetailStatItem {
  degalai_code: string
  degalai_description_en: string | null
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-fuel-detail` 200 body. Per-`DEGALAI`
 * counts for the resolved snapshot, sorted desc by `count`. NO top-N
 * truncation — every distinct fuel code present in the snapshot appears
 * exactly once. Rows with NULL `degalai_id` collapse into a single
 * `"Unknown"` bucket only when its count > 0.
 */
export interface StatsByFuelDetail {
  snapshot_date: string
  items: FuelDetailStatItem[]
}

/** Row in `StatsEvAdoptionByYear.items` (REQ-2). */
export interface EvAdoptionItem {
  year: number
  bev_count: number
  hybrid_count: number
}

/**
 * `GET /api/v1/vehicles/stats/ev-adoption-by-year` 200 body. Per-year BEV
 * + Hybrid registration counts inside the 15-year window ending at the
 * snapshot's calendar year (`(snapshot_year - 14)..snapshot_year`,
 * inclusive). Items are sorted asc by `year`. Leading zero-years (where
 * BOTH `bev_count` and `hybrid_count` are 0 from the start of the window
 * until the first non-zero year) are SUPPRESSED; mid-window zero-years
 * are PRESERVED with both counts == 0 so the line chart keeps a stable
 * x-axis. Rows with NULL `pirm_reg_data_lt` are excluded entirely.
 */
export interface StatsEvAdoptionByYear {
  snapshot_date: string
  items: EvAdoptionItem[]
}

/**
 * Row in `StatsCo2Distribution.items` (REQ-3).
 *
 * `bin_label` is one of the 22 fixed labels in stable order; `bin_lower`
 * + `bin_upper` carry integer bounds for the 20 standard 20-g/km bins
 * (e.g. `0–19` -> lower=0, upper=19), `bin_lower=400, bin_upper=null` for
 * the `400+` overflow bucket, and both `null` for `Unknown`. The standard
 * bin labels use a U+2013 EN DASH separator (NOT hyphen-minus) — same
 * cross-stack invariant the backend asserts byte-exact.
 */
export interface Co2BinItem {
  bin_label: string
  bin_lower: number | null
  bin_upper: number | null
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/co2-distribution` 200 body. `items` is
 * ALWAYS 22 elements long, in the FIXED order
 * (`0–19`, `20–39`, ..., `380–399`, `400+`, `Unknown`) — 20 standard
 * 20-g/km bins covering 0..399, plus a `400+` overflow bucket and an
 * `Unknown` bucket — INCLUDING zero-count buckets. Same fixed-order
 * envelope precedent as `StatsByAge` / `StatsByPowertrain` /
 * `StatsByEmissionStandard`. Per-row CO₂ uses the
 * `COALESCE(co2_kiekis_wltp, co2_kiekis)` fallback; rows where both
 * columns are NULL bucket as `Unknown`.
 */
export interface StatsCo2Distribution {
  snapshot_date: string
  items: Co2BinItem[]
}

/**
 * Row in `StatsCo2ByCounty.items` (REQ-4).
 *
 * `apskritis_code` is the county code (`VIL`, `KAU`, ...) or `Unknown`
 * for rows whose `apskritis_id` is NULL. `avg_co2_g_per_km` is the
 * arithmetic mean of per-row CO₂ (after the WLTP -> NEDC fallback)
 * rounded to 2 dp server-side; `null` when zero rows are covered for
 * the county. `vehicle_count` counts only covered rows (per-row CO₂
 * non-null) — rows whose CO₂ is NULL after the fallback are excluded
 * from BOTH the numerator and denominator per REQ-4 acceptance.
 */
export interface Co2ByCountyItem {
  apskritis_code: string
  apskritis_description_en: string | null
  avg_co2_g_per_km: number | null
  vehicle_count: number
}

/**
 * `GET /api/v1/vehicles/stats/co2-by-county` 200 body. Mean per-row CO₂
 * per `APSKRITIS` for the resolved snapshot, sorted desc by
 * `avg_co2_g_per_km` with `null` values sorted last.
 */
export interface StatsCo2ByCounty {
  snapshot_date: string
  items: Co2ByCountyItem[]
}

/**
 * Row in `StatsEuroByFuel.items` (REQ-5).
 *
 * `emission_standard` uses the canonical sibling-owned 8-bucket scheme
 * byte-exact: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`, `Euro 6`,
 * `Other`, `Unknown` (regular ASCII space). `degalai_code` matches the
 * REQ-1 bucketing (`Unknown` collapses NULL `degalai_id`). `count` cells
 * with `0` are STILL emitted so every fuel carries all 8 Euro buckets.
 */
export interface EuroByFuelItem {
  emission_standard: string
  degalai_code: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/euro-by-fuel` 200 body. Per-(Euro × Fuel)
 * counts for the resolved snapshot. For EVERY fuel code present in the
 * snapshot, ALL 8 Euro buckets are emitted in the fixed sibling-owned
 * order (`Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`, `Euro 6`,
 * `Other`, `Unknown`) — INCLUDING zero-count cells — so the stacked bar
 * chart renders 8 stable stack layers per fuel.
 */
export interface StatsEuroByFuel {
  snapshot_date: string
  items: EuroByFuelItem[]
}

/**
 * `GET /api/v1/vehicles/stats/co2-total` 200 body. Flat scalar shape (no
 * `items` list) — distinct from the lookup-keyed envelopes above. The
 * tonnes conversion (`total_co2_g_per_km / 1_000_000`, rounded to 2 dp)
 * is server-side so the frontend renders the value verbatim.
 *
 * - `total_co2_g_per_km` — integer sum of per-row CO₂ across active rows
 *   (`dae_statusas.code == "T"`) with non-null per-row CO₂.
 * - `total_co2_tonnes_per_km` — same value converted to tonnes.
 * - `active_vehicle_count` — count of all active rows (denominator of
 *   the "Based on X of Y active vehicles" subtext).
 * - `covered_vehicle_count` — count of active rows with non-null per-row
 *   CO₂ (numerator of the same subtext).
 */
export interface StatsCo2Total {
  snapshot_date: string
  total_co2_g_per_km: number
  total_co2_tonnes_per_km: number
  active_vehicle_count: number
  covered_vehicle_count: number
}

// -- Endpoint URL constants --------------------------------------------------

const URL_STATS_BY_FUEL_DETAIL = "/api/v1/vehicles/stats/by-fuel-detail"
const URL_STATS_EV_ADOPTION_BY_YEAR = "/api/v1/vehicles/stats/ev-adoption-by-year"
const URL_STATS_CO2_DISTRIBUTION = "/api/v1/vehicles/stats/co2-distribution"
const URL_STATS_CO2_BY_COUNTY = "/api/v1/vehicles/stats/co2-by-county"
const URL_STATS_EURO_BY_FUEL = "/api/v1/vehicles/stats/euro-by-fuel"
const URL_STATS_CO2_TOTAL = "/api/v1/vehicles/stats/co2-total"

// -- Public fetch functions --------------------------------------------------

export async function fetchStatsByFuelDetail(): Promise<StatsByFuelDetail> {
  return fetchJson<StatsByFuelDetail>(URL_STATS_BY_FUEL_DETAIL)
}

export async function fetchStatsEvAdoptionByYear(): Promise<StatsEvAdoptionByYear> {
  return fetchJson<StatsEvAdoptionByYear>(URL_STATS_EV_ADOPTION_BY_YEAR)
}

export async function fetchStatsCo2Distribution(): Promise<StatsCo2Distribution> {
  return fetchJson<StatsCo2Distribution>(URL_STATS_CO2_DISTRIBUTION)
}

export async function fetchStatsCo2ByCounty(): Promise<StatsCo2ByCounty> {
  return fetchJson<StatsCo2ByCounty>(URL_STATS_CO2_BY_COUNTY)
}

export async function fetchStatsEuroByFuel(): Promise<StatsEuroByFuel> {
  return fetchJson<StatsEuroByFuel>(URL_STATS_EURO_BY_FUEL)
}

export async function fetchStatsCo2Total(): Promise<StatsCo2Total> {
  return fetchJson<StatsCo2Total>(URL_STATS_CO2_TOTAL)
}

// -- Cache-key constants -----------------------------------------------------

const dashboardStatsByFuelDetailQueryKey = ["vehicles", "stats", "by-fuel-detail"] as const
const dashboardStatsEvAdoptionByYearQueryKey = ["vehicles", "stats", "ev-adoption-by-year"] as const
const dashboardStatsCo2DistributionQueryKey = ["vehicles", "stats", "co2-distribution"] as const
const dashboardStatsCo2ByCountyQueryKey = ["vehicles", "stats", "co2-by-county"] as const
const dashboardStatsEuroByFuelQueryKey = ["vehicles", "stats", "euro-by-fuel"] as const
const dashboardStatsCo2TotalQueryKey = ["vehicles", "stats", "co2-total"] as const

// -- queryOptions factories --------------------------------------------------

export function dashboardStatsByFuelDetailQueryOptions() {
  return queryOptions<StatsByFuelDetail, Error>({
    queryKey: dashboardStatsByFuelDetailQueryKey as unknown as string[],
    queryFn: fetchStatsByFuelDetail,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsEvAdoptionByYearQueryOptions() {
  return queryOptions<StatsEvAdoptionByYear, Error>({
    queryKey: dashboardStatsEvAdoptionByYearQueryKey as unknown as string[],
    queryFn: fetchStatsEvAdoptionByYear,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsCo2DistributionQueryOptions() {
  return queryOptions<StatsCo2Distribution, Error>({
    queryKey: dashboardStatsCo2DistributionQueryKey as unknown as string[],
    queryFn: fetchStatsCo2Distribution,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsCo2ByCountyQueryOptions() {
  return queryOptions<StatsCo2ByCounty, Error>({
    queryKey: dashboardStatsCo2ByCountyQueryKey as unknown as string[],
    queryFn: fetchStatsCo2ByCounty,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsEuroByFuelQueryOptions() {
  return queryOptions<StatsEuroByFuel, Error>({
    queryKey: dashboardStatsEuroByFuelQueryKey as unknown as string[],
    queryFn: fetchStatsEuroByFuel,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsCo2TotalQueryOptions() {
  return queryOptions<StatsCo2Total, Error>({
    queryKey: dashboardStatsCo2TotalQueryKey as unknown as string[],
    queryFn: fetchStatsCo2Total,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

// ---------------------------------------------------------------------------
// dashboard-age-mileage T11 — 7 new owned endpoints. Append-only on this
// file per the parallel-edit hot-spot rule (see notes.md): never reorder or
// modify the sibling-owned exports above. Each new factory:
//
//   - reuses `dashboardStatsQueryKeyPrefix` (so the existing Retry button
//     invalidates them via prefix-match);
//   - pins `staleTime: 30_000` (matches the rest of the dashboard surface);
//   - uses `dashboardRetry` (no retry on 401 / 404).
//
// Throws `DashboardUnauthorizedError` on 401, `DashboardNetworkError` on
// network failure, `DashboardEmptyError` on 404 — reuses the helpers above.
//
// Backend Pydantic uses a single shared `BucketCountItem` (`{bucket, count}`)
// for the four single-axis envelopes (production-year, first-LT-reg-year,
// by-mileage, by-body-type). We expose four distinct TS interface names per
// the spec — they are structurally identical but carry per-domain semantics
// at the consumption site (T12 chart components).
// ---------------------------------------------------------------------------

// -- Types: response shapes (mirror backend Pydantic models verbatim) -------

/**
 * Row in `StatsByProductionYear.items` (REQ-1). The `bucket` string IS the
 * semantic identifier — one of 33 stable labels: 31 individual production-
 * year buckets within the 30-year cap window, plus `">30 yrs"` (rolling up
 * older vehicles) and `"Unknown"` (NULL `GAMYBOS_METAI`). Zero-count buckets
 * ARE included so the bar chart is deterministic.
 */
export interface ProductionYearItem {
  bucket: string
  count: number
}

/** `GET /api/v1/vehicles/stats/by-production-year` 200 body. */
export interface StatsByProductionYear {
  snapshot_date: string
  items: ProductionYearItem[]
}

/**
 * Row in `StatsByFirstLtRegYear.items` (REQ-2). Same 33-label sequence as
 * `ProductionYearItem`, but bucketing on `PIRM_REG_DATA_LT` (year of first
 * Lithuanian registration) instead of `GAMYBOS_METAI`. The two endpoints'
 * buckets diverge for re-registered vehicles (e.g. produced 2010, first
 * LT-registered 2024 → `"2010"` for REQ-1 vs `"2024"` here).
 */
export interface FirstLtRegYearItem {
  bucket: string
  count: number
}

/** `GET /api/v1/vehicles/stats/by-first-lt-reg-year` 200 body. */
export interface StatsByFirstLtRegYear {
  snapshot_date: string
  items: FirstLtRegYearItem[]
}

/**
 * Row in `StatsByMileage.items` (REQ-3). `bucket` is one of the FIXED 7
 * `MILEAGE_BUCKETS_ORDER` labels: `<50k`, `50-100k`, `100-200k`, `200-300k`,
 * `300-500k`, `>500k`, `Unknown`. Zero-count buckets ARE included.
 */
export interface MileageItem {
  bucket: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-mileage` 200 body. `items` is ALWAYS 7
 * elements in the FIXED `MILEAGE_BUCKETS_ORDER` order, including zero-count
 * buckets — same stability rule as `StatsByAge`.
 */
export interface StatsByMileage {
  snapshot_date: string
  items: MileageItem[]
}

/**
 * One cell in `StatsAgeMileageMatrix.items` (REQ-4). Two-axis aggregate:
 * `age_bucket` is one of the 7 `AGE_BUCKETS_ORDER` labels, `mileage_bucket`
 * is one of the 7 `MILEAGE_BUCKETS_ORDER` labels. Backend emits the
 * rectangular Cartesian product (7 × 7 = 49 cells on the wire) including
 * zero-count cells.
 */
export interface AgeMileageMatrixCell {
  age_bucket: string
  mileage_bucket: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/age-mileage-matrix` 200 body. The frontend
 * may project the 49-cell wire shape onto a 7×6 visual grid per spec REQ-4
 * (e.g. omitting an `Unknown × Unknown` cell) — that projection lives in
 * T13's `<AgeMileageMatrix>` component, NOT here.
 */
export interface StatsAgeMileageMatrix {
  snapshot_date: string
  items: AgeMileageMatrixCell[]
}

/**
 * Row in `StatsByBodyType.items` (REQ-5). Up to 10 items: top-8 body types
 * by count, an `"Other"` rollup of the remaining body types, and an
 * `"Unknown"` bucket for NULL `keb_pavadinimas_id` (only emitted when its
 * count > 0).
 */
export interface BodyTypeItem {
  bucket: string
  count: number
}

/** `GET /api/v1/vehicles/stats/by-body-type` 200 body. */
export interface StatsByBodyType {
  snapshot_date: string
  items: BodyTypeItem[]
}

/**
 * Row in `StatsAvgMileageByAge.items` (REQ-6). `avg_rida_km` is the SQL
 * `AVG(RIDA)` over rows in this age bucket with non-NULL `RIDA` — `null`
 * when `count_with_rida == 0`. `count_with_rida` lets clients flag
 * statistically thin buckets at the consumption site.
 */
export interface AvgMileageByAgeItem {
  age_bucket: string
  avg_rida_km: number | null
  count_with_rida: number
}

/**
 * `GET /api/v1/vehicles/stats/avg-mileage-by-age` 200 body. `items` is
 * ALWAYS 7 elements in the FIXED `AGE_BUCKETS_ORDER` order, including
 * zero-count buckets (`avg_rida_km=null`) — same stability rule as
 * `StatsByAge`.
 */
export interface StatsAvgMileageByAge {
  snapshot_date: string
  items: AvgMileageByAgeItem[]
}

/**
 * Row in `StatsHighMileageSegments.items` (REQ-7). Aggregate over rows
 * where `RIDA > HIGH_MILEAGE_THRESHOLD_KM` (200_000), grouped by `(marke,
 * komercinis_pav)`. `avg_*` fields are computed within the filtered subset
 * only; `avg_age_years` is `null` when every contributing row has NULL
 * `vehicle_age_years`.
 */
export interface HighMileageSegmentItem {
  marke: string
  komercinis_pav: string
  count_high_mileage: number
  avg_rida_km: number
  avg_age_years: number | null
}

/**
 * `GET /api/v1/vehicles/stats/high-mileage-segments` 200 body. Top-20
 * `(marke, komercinis_pav)` segments by `count_high_mileage` (descending),
 * tie-broken by `marke` then `komercinis_pav` ascending.
 */
export interface StatsHighMileageSegments {
  snapshot_date: string
  items: HighMileageSegmentItem[]
}

// -- Endpoint URL constants --------------------------------------------------

const URL_STATS_BY_PRODUCTION_YEAR = "/api/v1/vehicles/stats/by-production-year"
const URL_STATS_BY_FIRST_LT_REG_YEAR = "/api/v1/vehicles/stats/by-first-lt-reg-year"
const URL_STATS_BY_MILEAGE = "/api/v1/vehicles/stats/by-mileage"
const URL_STATS_AGE_MILEAGE_MATRIX = "/api/v1/vehicles/stats/age-mileage-matrix"
const URL_STATS_BY_BODY_TYPE = "/api/v1/vehicles/stats/by-body-type"
const URL_STATS_AVG_MILEAGE_BY_AGE = "/api/v1/vehicles/stats/avg-mileage-by-age"
const URL_STATS_HIGH_MILEAGE_SEGMENTS = "/api/v1/vehicles/stats/high-mileage-segments"

// -- Public fetch functions --------------------------------------------------

export async function fetchStatsByProductionYear(): Promise<StatsByProductionYear> {
  return fetchJson<StatsByProductionYear>(URL_STATS_BY_PRODUCTION_YEAR)
}

export async function fetchStatsByFirstLtRegYear(): Promise<StatsByFirstLtRegYear> {
  return fetchJson<StatsByFirstLtRegYear>(URL_STATS_BY_FIRST_LT_REG_YEAR)
}

export async function fetchStatsByMileage(): Promise<StatsByMileage> {
  return fetchJson<StatsByMileage>(URL_STATS_BY_MILEAGE)
}

export async function fetchStatsAgeMileageMatrix(): Promise<StatsAgeMileageMatrix> {
  return fetchJson<StatsAgeMileageMatrix>(URL_STATS_AGE_MILEAGE_MATRIX)
}

export async function fetchStatsByBodyType(): Promise<StatsByBodyType> {
  return fetchJson<StatsByBodyType>(URL_STATS_BY_BODY_TYPE)
}

export async function fetchStatsAvgMileageByAge(): Promise<StatsAvgMileageByAge> {
  return fetchJson<StatsAvgMileageByAge>(URL_STATS_AVG_MILEAGE_BY_AGE)
}

export async function fetchStatsHighMileageSegments(): Promise<StatsHighMileageSegments> {
  return fetchJson<StatsHighMileageSegments>(URL_STATS_HIGH_MILEAGE_SEGMENTS)
}

// -- Cache-key constants -----------------------------------------------------

const dashboardStatsByProductionYearQueryKey = ["vehicles", "stats", "by-production-year"] as const
const dashboardStatsByFirstLtRegYearQueryKey = [
  "vehicles",
  "stats",
  "by-first-lt-reg-year",
] as const
const dashboardStatsByMileageQueryKey = ["vehicles", "stats", "by-mileage"] as const
const dashboardStatsAgeMileageMatrixQueryKey = ["vehicles", "stats", "age-mileage-matrix"] as const
const dashboardStatsByBodyTypeQueryKey = ["vehicles", "stats", "by-body-type"] as const
const dashboardStatsAvgMileageByAgeQueryKey = ["vehicles", "stats", "avg-mileage-by-age"] as const
const dashboardStatsHighMileageSegmentsQueryKey = [
  "vehicles",
  "stats",
  "high-mileage-segments",
] as const

// -- queryOptions factories --------------------------------------------------

export function dashboardStatsByProductionYearQueryOptions() {
  return queryOptions<StatsByProductionYear, Error>({
    queryKey: dashboardStatsByProductionYearQueryKey as unknown as string[],
    queryFn: fetchStatsByProductionYear,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByFirstLtRegYearQueryOptions() {
  return queryOptions<StatsByFirstLtRegYear, Error>({
    queryKey: dashboardStatsByFirstLtRegYearQueryKey as unknown as string[],
    queryFn: fetchStatsByFirstLtRegYear,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByMileageQueryOptions() {
  return queryOptions<StatsByMileage, Error>({
    queryKey: dashboardStatsByMileageQueryKey as unknown as string[],
    queryFn: fetchStatsByMileage,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsAgeMileageMatrixQueryOptions() {
  return queryOptions<StatsAgeMileageMatrix, Error>({
    queryKey: dashboardStatsAgeMileageMatrixQueryKey as unknown as string[],
    queryFn: fetchStatsAgeMileageMatrix,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsByBodyTypeQueryOptions() {
  return queryOptions<StatsByBodyType, Error>({
    queryKey: dashboardStatsByBodyTypeQueryKey as unknown as string[],
    queryFn: fetchStatsByBodyType,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsAvgMileageByAgeQueryOptions() {
  return queryOptions<StatsAvgMileageByAge, Error>({
    queryKey: dashboardStatsAvgMileageByAgeQueryKey as unknown as string[],
    queryFn: fetchStatsAvgMileageByAge,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsHighMileageSegmentsQueryOptions() {
  return queryOptions<StatsHighMileageSegments, Error>({
    queryKey: dashboardStatsHighMileageSegmentsQueryKey as unknown as string[],
    queryFn: fetchStatsHighMileageSegments,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

// ---------------------------------------------------------------------------
// feature-fleet-overview-trends T05 — 2 new owned factories. Append-only on
// this file per the parallel-edit hot-spot rule (see notes.md): never reorder
// or modify the sibling-owned exports above. Both new factories:
//
//   - reuse `dashboardStatsQueryKeyPrefix` (`["vehicles", "stats", ...]`) so
//     the existing Retry button's
//     `invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`
//     invalidates them via prefix-match — NO Retry-button code change;
//   - pin `staleTime: 30_000` (matches the rest of the dashboard surface);
//   - use `dashboardRetry` (no retry on 401 / 404).
// ---------------------------------------------------------------------------

// -- Types: response shapes (mirror backend Pydantic models verbatim) -------

/** Row in `StatsRegistrationsByMonth.items`. */
export interface MonthlyRegistrationItem {
  month: string // `YYYY-MM`
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/registrations-by-month` 200 body. `items`
 * is ALWAYS 24 elements long, in chronological ASC order ending at the
 * resolved snapshot's month, including zero-fill months.
 */
interface StatsRegistrationsByMonth {
  snapshot_date: string
  items: MonthlyRegistrationItem[]
}

/** Row in `StatsTopBrands.items` (mirrors backend `TopBrandItem`). */
export interface TopBrandItem {
  brand: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/top-brands` 200 body. Top-N brands by row
 * count (default N=20; the Fleet Overview KPI fetch pins `?limit=10`)
 * plus an optional `Other` rollup row when more than N distinct brands
 * match. `applied_filters` is OMITTED from the JSON envelope when no
 * filters are populated — backward-compatible with `dashboard-brand-model`
 * REQ-3.
 *
 * Local-only — distinct name from the brand-model dashboard's
 * `StatsTopBrands` (in `lib/brand-model.ts`) to avoid namespace collision.
 */
interface StatsTopBrands {
  snapshot_date: string
  items: TopBrandItem[]
  applied_filters?: Record<string, unknown>
}

// -- Endpoint URL constants --------------------------------------------------

const URL_STATS_REGISTRATIONS_BY_MONTH = "/api/v1/vehicles/stats/registrations-by-month"
const URL_STATS_TOP_BRANDS_KPI = "/api/v1/vehicles/stats/top-brands?limit=10"

// -- Public fetch functions --------------------------------------------------

async function fetchStatsRegistrationsByMonth(): Promise<StatsRegistrationsByMonth> {
  return fetchJson<StatsRegistrationsByMonth>(URL_STATS_REGISTRATIONS_BY_MONTH)
}

async function fetchStatsTopBrandsKpi(): Promise<StatsTopBrands> {
  return fetchJson<StatsTopBrands>(URL_STATS_TOP_BRANDS_KPI)
}

// -- Cache-key constants -----------------------------------------------------

// `top-brands` query key carries an object suffix so this Fleet Overview
// KPI fetch is distinct from any future filter-aware top-brands fetch
// (e.g. on a brand-deep-dive page) — per spec REQ-5.
const dashboardStatsRegistrationsByMonthQueryKey = [
  "vehicles",
  "stats",
  "registrations-by-month",
] as const
const dashboardStatsTopBrandsKpiQueryKey = [
  "vehicles",
  "stats",
  "top-brands",
  { limit: 10 },
] as const

// -- queryOptions factories --------------------------------------------------

export function dashboardStatsRegistrationsByMonthQueryOptions() {
  return queryOptions<StatsRegistrationsByMonth, Error>({
    queryKey: dashboardStatsRegistrationsByMonthQueryKey as unknown as string[],
    queryFn: fetchStatsRegistrationsByMonth,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}

export function dashboardStatsTopBrandsKpiQueryOptions() {
  return queryOptions<StatsTopBrands, Error>({
    queryKey: dashboardStatsTopBrandsKpiQueryKey as unknown as string[],
    queryFn: fetchStatsTopBrandsKpi,
    staleTime: 30_000,
    retry: dashboardRetry,
  })
}
