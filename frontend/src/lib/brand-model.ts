// Hand-rolled fetch carve-out + react-query `queryOptions` factories for the
// Brand & Model dashboard.
//
// Mirrors `lib/dashboard.ts` verbatim: hand-rolled `fetch` with
// `credentials: "include"`; 401 raises the SHARED `AuthUnauthorizedError`
// class; 404 raises the SHARED `DashboardEmptyError` empty-DB sentinel;
// network errors raise the SHARED `AuthNetworkError`. Re-importing those
// three symbols (no new local subclasses) keeps `instanceof` checks across
// route guards / retry predicates uniform with the Fleet Overview surface.
//
// Filter contract (per `dashboard-brand-model` REQ-1 + REQ-9):
//
// * The 7-axis `BrandModelFilters` shape mirrors the backend Pydantic
//   `BrandModelFilters` model verbatim (snake_case preserved).
// * Multi-value lists (`brand`, `model`, `region`, `fuel`, `owner_type`)
//   serialise as REPEATED query keys via `URLSearchParams.append` — NOT
//   comma-joined, NOT `?brand[]=...`. Pinned by tests.
// * Each factory's queryKey carries a stable serialisation of the filter
//   object so react-query auto-invalidates on filter change.
//
// `dashboardStatsByFuelFilteredQueryOptions` (NOT `dashboardStatsByFuelQueryOptions`):
// the Fleet Overview dashboard already owns `dashboardStatsByFuelQueryOptions`
// in `lib/dashboard.ts` (no-filter call site against the canonical 8-bucket
// envelope). Brand & Model needs a filter-aware variant that hits the same
// backend route. To avoid duplicating fetcher logic + re-entering knip's
// "lib/dashboard.ts is sibling-owned, append-only" hot-spot rule, we ship a
// SEPARATE factory here under a distinct name. Both call sites coexist.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import { DashboardEmptyError, type FuelStatItem } from "./dashboard"

// -- Re-export the empty-DB sentinel so callers can import everything from
//    one module (mirrors `lib/dashboard.ts` re-exporting `AuthUnauthorizedError`
//    under the local alias `DashboardUnauthorizedError`).
export { DashboardEmptyError } from "./dashboard"

// ---------------------------------------------------------------------------
// Types — filter input + response shapes (mirror backend Pydantic verbatim)
// ---------------------------------------------------------------------------

/**
 * 7-axis filter envelope shared by every brand-model endpoint (mirrors
 * the backend Pydantic `BrandModelFilters` model in
 * `backend/app/modules/vehicles/filters.py`).
 *
 * Field-key parity with the backend is load-bearing: the queryFn URL
 * serialiser passes these key names through verbatim
 * (`brand` → `?brand=...`, `year_from` → `?year_from=...`, etc).
 *
 * Every field is OPTIONAL — an empty filter object yields a no-query-string
 * URL (the no-filter Fleet Overview-style call site). Multi-value lists
 * default to `undefined` (NOT `[]`) so the codec can distinguish "axis not
 * supplied" from "axis explicitly empty".
 */
export interface BrandModelFilters {
  /** Optional explicit snapshot pin — defaults server-side to "latest". */
  snapshot_date?: string
  brand?: string[]
  model?: string[]
  year_from?: number
  year_to?: number
  region?: string[]
  fuel?: string[]
  /**
   * Direct-column filter against `VehicleSnapshot.fuel_category` — the 8
   * derived buckets from `fuel-category-derivation` (`diesel`, `petrol`,
   * `hybrid`, `electric`, `no_engine`, `petrol_gas`, `ice_unspecified`,
   * `unknown`). Distinct from `fuel` above (legacy FK axis against
   * `Degalai.code`). The `FilterModal` flow uses this axis so derived
   * bucket codes hit a column that actually carries them.
   */
  fuel_category?: string[]
  owner_type?: string[]
  /** Single-valued literal: "T" (active) or "N" (deregistered). */
  status?: "T" | "N"
  // polish-brand-model REQ-2 widening (additive optional axes).
  /** Opt into anonymized rows (`MARKE='Nuasmeninta'`). Default false. */
  include_unknown?: boolean
  kategorija_klase_code?: string[]
  kilmes_salis?: string[]
  gamybos_metai_gte?: number
  gamybos_metai_lte?: number
  rida_gte?: number
  rida_lte?: number
}

/** Row in `BrandLookupResponse.items` — `GET /api/v1/vehicles/brands`. */
export interface BrandLookupRow {
  brand: string
  count: number
}

/** `GET /api/v1/vehicles/brands` 200 body. */
export interface BrandLookupResponse {
  snapshot_date: string
  items: BrandLookupRow[]
}

/** Row in `ModelLookupResponse.items` — `GET /api/v1/vehicles/models`. */
export interface ModelLookupRow {
  brand: string
  model: string
  count: number
}

/** `GET /api/v1/vehicles/models` 200 body. */
export interface ModelLookupResponse {
  snapshot_date: string
  items: ModelLookupRow[]
}

/**
 * `GET /api/v1/vehicles/stats/by-fuel` 200 body — filter-aware variant.
 *
 * Re-uses the `FuelStatItem` row shape from `lib/dashboard.ts` (the wire
 * row is byte-identical between the no-filter Fleet Overview call site
 * and the filter-aware Brand & Model call site). The Brand & Model
 * envelope adds the OPTIONAL `applied_filters` echo — emitted by the
 * backend only when the request supplied at least one filter axis (the
 * route ships `response_model_exclude_defaults=True` so the empty default
 * `{}` is OMITTED from JSON, preserving the Fleet Overview byte-exact
 * `{snapshot_date, items}` shape).
 */
export interface StatsByFuelFiltered {
  snapshot_date: string
  items: FuelStatItem[]
  applied_filters?: Record<string, unknown>
}

/** Row in `StatsTopBrands.items`. */
export interface TopBrandItem {
  brand: string
  count: number
}

/** `GET /api/v1/vehicles/stats/top-brands` 200 body. */
export interface StatsTopBrands {
  snapshot_date: string
  items: TopBrandItem[]
  applied_filters?: Record<string, unknown>
}

/** Row in `StatsTopModels.items`. */
export interface TopModelItem {
  brand: string
  model: string
  count: number
}

/** `GET /api/v1/vehicles/stats/top-models` 200 body. */
export interface StatsTopModels {
  snapshot_date: string
  items: TopModelItem[]
  applied_filters?: Record<string, unknown>
}

/** Row in `StatsByYear.items` — `year_bucket` is "YYYY" or the literal ">30 yrs". */
export interface YearBucketItem {
  year_bucket: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/by-year` 200 body. Items list is ALWAYS
 * exactly 31 entries: 30 individual years from `[snapshot_year-29 ..
 * snapshot_year]` (most-recent first) plus a final ">30 yrs" catch-all.
 * Zero-count buckets ARE included.
 */
export interface StatsByYear {
  snapshot_date: string
  items: YearBucketItem[]
  applied_filters?: Record<string, unknown>
}

/** Row in `StatsByRegion.items` — lookup-FK shape (mirrors `CountyStatItem`). */
export interface RegionStatItem {
  apskritis_code: string
  apskritis_description_en: string | null
  count: number
}

/** `GET /api/v1/vehicles/stats/by-region` 200 body. */
export interface StatsByRegion {
  snapshot_date: string
  items: RegionStatItem[]
  applied_filters?: Record<string, unknown>
}

/**
 * Row in `Page<VehicleSearchRow>` for `GET /api/v1/vehicles/search`.
 *
 * 8 fields per backend REQ-8 — 7 result-table columns + the resolved
 * `snapshot_date` (kept on the row so the table renderer doesn't need to
 * thread it separately).
 */
export interface VehicleSearchRow {
  snapshot_date: string
  marke: string
  komercinis_pav: string | null
  gamybos_metai: number | null
  degalai_code: string | null
  apskritis_code: string | null
  rida: number | null
  dae_statusas_code: string | null
}

/**
 * `GET /api/v1/vehicles/search` 200 body — offset-keyed `Page[T]` envelope
 * (NOT cursor-keyed, despite spec wording — see notes.md T07: backend
 * `app.core.pagination.Page[T]` ships offset-keyed `page` + `page_size`
 * + `total`).
 */
export interface VehicleSearchPage {
  items: VehicleSearchRow[]
  total: number
  page: number
  page_size: number
}

// ---------------------------------------------------------------------------
// Internal fetch helper — same shape as `lib/dashboard.ts`'s fetchJson but
// imports the shared error symbols instead of declaring local subclasses.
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
// Filter codec — URL serialisation + queryKey serialisation.
//
// One source of truth for the multi-value-list behaviour: `URLSearchParams`
// with `.append()` per element renders `?brand=BMW&brand=AUDI` (the contract
// the backend expects via FastAPI's `list[str]` query-param shape).
// ---------------------------------------------------------------------------

// Multi-value list axes — these serialise as repeated query keys.
const LIST_AXES = [
  "brand",
  "model",
  "region",
  "fuel",
  "fuel_category",
  "owner_type",
  "kategorija_klase_code",
  "kilmes_salis",
] as const
type ListAxis = (typeof LIST_AXES)[number]

// Scalar axes — single key, single value.
const SCALAR_AXES = [
  "snapshot_date",
  "year_from",
  "year_to",
  "status",
  "include_unknown",
  "gamybos_metai_gte",
  "gamybos_metai_lte",
  "rida_gte",
  "rida_lte",
] as const
type ScalarAxis = (typeof SCALAR_AXES)[number]

/**
 * Serialise a `BrandModelFilters` object into a URL query-string suffix
 * (the leading `?` is included when non-empty; empty filter → `""`).
 *
 * Multi-value lists use `URLSearchParams.append(key, value)` per element,
 * yielding repeated keys (`?brand=BMW&brand=AUDI`). Scalars are written
 * once. Undefined / null / empty-list axes are SKIPPED.
 *
 * Iteration order is fixed (LIST_AXES then SCALAR_AXES) so the resulting
 * URL is stable across calls — the test suite asserts byte-exact URLs.
 */
function serialiseFiltersToQueryString(filters: BrandModelFilters): string {
  const params = new URLSearchParams()

  for (const axis of LIST_AXES) {
    const value = filters[axis as ListAxis]
    if (!value || value.length === 0) continue
    for (const v of value) {
      params.append(axis, v)
    }
  }

  for (const axis of SCALAR_AXES) {
    const value = filters[axis as ScalarAxis]
    if (value === undefined || value === null) continue
    if (typeof value === "string" && value.length === 0) continue
    // Default `include_unknown=false` is implicit on the backend, no need
    // to send it over the wire — keeps URLs short for the common case.
    if (axis === "include_unknown" && value === false) continue
    params.append(axis, String(value))
  }

  const qs = params.toString()
  return qs.length > 0 ? `?${qs}` : ""
}

/**
 * Stable JSON-shaped serialisation of a `BrandModelFilters` object for
 * react-query's `queryKey`. Keys are emitted in a fixed order (LIST_AXES
 * then SCALAR_AXES) so two equivalent filter objects (regardless of their
 * Object.assign order) produce deeply-equal keys.
 *
 * Empty / undefined axes are dropped so `{brand: undefined}` and `{}` yield
 * the same token (avoids spurious cache misses on filter resets).
 */
function serialiseFiltersToToken(filters: BrandModelFilters): Record<string, unknown> {
  const out: Record<string, unknown> = {}

  for (const axis of LIST_AXES) {
    const value = filters[axis as ListAxis]
    if (!value || value.length === 0) continue
    out[axis] = [...value]
  }

  for (const axis of SCALAR_AXES) {
    const value = filters[axis as ScalarAxis]
    if (value === undefined || value === null) continue
    if (typeof value === "string" && value.length === 0) continue
    out[axis] = value
  }

  return out
}

// ---------------------------------------------------------------------------
// Endpoint URL constants — module-level so tests + factories agree.
// ---------------------------------------------------------------------------

const URL_BRANDS = "/api/v1/vehicles/brands"
const URL_MODELS = "/api/v1/vehicles/models"
const URL_STATS_BY_FUEL = "/api/v1/vehicles/stats/by-fuel"
const URL_STATS_TOP_BRANDS = "/api/v1/vehicles/stats/top-brands"
const URL_STATS_TOP_MODELS = "/api/v1/vehicles/stats/top-models"
const URL_STATS_BY_YEAR = "/api/v1/vehicles/stats/by-year"
const URL_STATS_BY_REGION = "/api/v1/vehicles/stats/by-region"
const URL_SEARCH = "/api/v1/vehicles/search"

// ---------------------------------------------------------------------------
// Query-key prefix — one source of truth for invalidation.
// ---------------------------------------------------------------------------

/**
 * Prefix shared by every brand-model query. The route's per-widget Retry
 * button can call
 * `queryClient.invalidateQueries({ queryKey: brandModelQueryKeyPrefix })`
 * to refetch the whole family in one shot via prefix-match.
 */
export const brandModelQueryKeyPrefix = ["vehicles", "brand-model"] as const

// ---------------------------------------------------------------------------
// Retry predicate — terminal on 401 + 404, react-query default otherwise.
// ---------------------------------------------------------------------------

function brandModelRetry(failureCount: number, error: Error): boolean {
  if (error instanceof AuthUnauthorizedError) return false
  if (error instanceof DashboardEmptyError) return false
  return failureCount < 3
}

// ---------------------------------------------------------------------------
// Factories — 8 total, one per endpoint.
//
// Each factory:
//   * builds the URL via `${URL_*}${serialiseFiltersToQueryString(filters)}`
//   * carries a queryKey of the shape
//     `[...brandModelQueryKeyPrefix, "<endpoint>", serialiseFiltersToToken(filters)]`
//   * pins `staleTime: 30_000`
//   * uses `brandModelRetry`
// ---------------------------------------------------------------------------

export function dashboardListBrandsQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_BRANDS}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<BrandLookupResponse, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "brands",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<BrandLookupResponse>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardListModelsQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_MODELS}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<ModelLookupResponse, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "models",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<ModelLookupResponse>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsByFuelFilteredQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_BY_FUEL}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsByFuelFiltered, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "by-fuel",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsByFuelFiltered>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsTopBrandsQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_TOP_BRANDS}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsTopBrands, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "top-brands",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsTopBrands>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsTopModelsQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_TOP_MODELS}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsTopModels, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "top-models",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsTopModels>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsByYearQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_BY_YEAR}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsByYear, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "by-year",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsByYear>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsByRegionQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_BY_REGION}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsByRegion, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "by-region",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsByRegion>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardSearchVehiclesQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_SEARCH}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<VehicleSearchPage, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "search",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<VehicleSearchPage>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

// ---------------------------------------------------------------------------
// polish-brand-model T16 — 4 new endpoint factories + response types
// ---------------------------------------------------------------------------

const URL_STATS_AGE_MILEAGE_HEATMAP = "/api/v1/vehicles/stats/age-mileage-heatmap"
const URL_STATS_COUNTY_BY_TOP_MODELS = "/api/v1/vehicles/stats/county-by-top-models"
const URL_STATS_AVG_MILEAGE_BY_REG_YEAR = "/api/v1/vehicles/stats/avg-mileage-by-reg-year"
const URL_STATS_BRAND_FUEL_MIX_OVER_TIME = "/api/v1/vehicles/stats/brand-fuel-mix-over-time"

export interface HeatmapCellItem {
  age_bucket: string
  mileage_bucket: string
  count: number
}

export interface StatsAgeMileageHeatmapPerBrand {
  snapshot_date: string
  brand: string | null
  items: HeatmapCellItem[]
  applied_filters?: Record<string, unknown>
}

export interface CountyByTopModelItem {
  marke: string
  komercinis_pav: string
  apskritis_code: string
  count: number
}

export interface StatsCountyByTopModels {
  snapshot_date: string
  items: CountyByTopModelItem[]
  applied_filters?: Record<string, unknown>
}

export interface AvgMileageByRegYearItem {
  reg_year: number
  avg_rida_km: number | null
  count_with_rida: number
}

export interface StatsAvgMileageByRegYear {
  snapshot_date: string
  items: AvgMileageByRegYearItem[]
  applied_filters?: Record<string, unknown>
}

export interface BrandFuelMixOverTimeItem {
  year: number
  fuel_category: string
  share: number
  count: number
}

export interface StatsBrandFuelMixOverTime {
  snapshot_date: string
  brand: string | null
  items: BrandFuelMixOverTimeItem[]
  applied_filters?: Record<string, unknown>
}

export function dashboardStatsAgeMileageHeatmapQueryOptions(
  filters: BrandModelFilters,
  brand?: string,
) {
  const params = serialiseFiltersToQueryString(filters)
  const sep = params.length > 0 ? "&" : "?"
  const url = brand
    ? `${URL_STATS_AGE_MILEAGE_HEATMAP}${params}${sep}brand=${encodeURIComponent(brand)}`
    : `${URL_STATS_AGE_MILEAGE_HEATMAP}${params}`
  return queryOptions<StatsAgeMileageHeatmapPerBrand, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "age-mileage-heatmap",
      serialiseFiltersToToken(filters),
      brand ?? null,
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsAgeMileageHeatmapPerBrand>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsCountyByTopModelsQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_COUNTY_BY_TOP_MODELS}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsCountyByTopModels, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "county-by-top-models",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsCountyByTopModels>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsAvgMileageByRegYearQueryOptions(filters: BrandModelFilters) {
  const url = `${URL_STATS_AVG_MILEAGE_BY_REG_YEAR}${serialiseFiltersToQueryString(filters)}`
  return queryOptions<StatsAvgMileageByRegYear, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "avg-mileage-by-reg-year",
      serialiseFiltersToToken(filters),
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsAvgMileageByRegYear>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}

export function dashboardStatsBrandFuelMixOverTimeQueryOptions(
  filters: BrandModelFilters,
  brand?: string,
) {
  const params = serialiseFiltersToQueryString(filters)
  const sep = params.length > 0 ? "&" : "?"
  const url = brand
    ? `${URL_STATS_BRAND_FUEL_MIX_OVER_TIME}${params}${sep}brand=${encodeURIComponent(brand)}`
    : `${URL_STATS_BRAND_FUEL_MIX_OVER_TIME}${params}`
  return queryOptions<StatsBrandFuelMixOverTime, Error>({
    queryKey: [
      ...brandModelQueryKeyPrefix,
      "brand-fuel-mix-over-time",
      serialiseFiltersToToken(filters),
      brand ?? null,
    ] as unknown as string[],
    queryFn: () => fetchJson<StatsBrandFuelMixOverTime>(url),
    staleTime: 30_000,
    retry: brandModelRetry,
  })
}
