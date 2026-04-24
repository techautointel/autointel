// Hand-rolled fetch carve-out + react-query `queryOptions` factories for
// the Regional Distribution dashboard.
//
// Mirrors `lib/dashboard.ts` / `lib/brand-model.ts` verbatim:
// hand-rolled `fetch` (per the AUTH-1 transport convention) with
// `credentials: "include"`; 401 raises the SHARED `AuthUnauthorizedError`
// class; 404 raises the SHARED `DashboardEmptyError` empty-DB sentinel
// (re-exported here under the local alias `RegionalEmptyError` so callers
// that prefer the regional-namespaced name can `instanceof`-check either);
// network errors raise the SHARED `AuthNetworkError`. Re-importing those
// three symbols (no new local subclasses) keeps `instanceof` checks across
// route guards / retry predicates uniform with the Fleet Overview surface.
//
// Wire format: snake_case is preserved verbatim across the boundary
// (`snapshot_date`, `region_code`, `region_description_en`, `juridinis_pct`,
// `vald_tipas_*`, ...) — same convention as `lib/dashboard.ts` /
// `lib/brand-model.ts`. No rename = no codec drift.
//
// Endpoint family (mounted at `/api/v1/vehicles/*`):
//
//   - GET /stats/regional/by-region?granularity=county|municipality
//   - GET /stats/regional/composition?granularity=county|municipality
//   - GET /stats/region/{region_code}/brands
//   - GET /stats/region/{region_code}/composition
//
// `regionBrandsQueryOptions(undefined)` is the drill-down "no region
// selected" case: react-query's `enabled: false` short-circuits the
// fetch entirely so the URL parameter never carries the literal string
// "undefined". Callers (T13 route assembly) pass the `?region=` search
// param straight through; the factory does the right thing on absence.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import { DashboardEmptyError } from "./dashboard"

// -- Re-export the empty-DB sentinel under the regional-namespaced alias.
// Callers can import `RegionalEmptyError` for symmetry with the rest of
// the regional surface OR the canonical `DashboardEmptyError` from
// `lib/dashboard.ts` — both resolve to the SAME class object, so
// `instanceof` checks against either name pass.
export const RegionalEmptyError = DashboardEmptyError
export type RegionalEmptyError = DashboardEmptyError

// ---------------------------------------------------------------------------
// Junk-region client-side filter (rubric §11 #10).
//
// The publisher's vehicle registry surfaces five single-letter sentinel
// county codes (`- B`, `- Č`, `- J`, `- K`, `- L`) plus an `Unknown`
// bucket whose total is 1–3 vehicles each — they are not real counties
// and aren't useful in any chart / KPI on the regional dashboard. The
// design-review iter 1 finding §11 #10 ("filter junk data client-side")
// is the headline miss, especially on the average-age ranking where
// `- B` (one ancient vehicle) ranks #1. Backend keeps shipping them
// faithfully (they're real bytes in the upstream payload); the
// presentation layer drops them.
// ---------------------------------------------------------------------------

/**
 * Returns true when `region_code` is a real county/municipality bucket
 * the user actually cares about. Filters out the `Unknown` rollup and
 * the publisher's `- L` / `- Č` / `- J` / `- K` / `- B` sentinels (codes
 * that start with the literal `"- "` prefix).
 */
export function isRealRegion(code: string): boolean {
  return code !== "Unknown" && !code.startsWith("- ")
}

// ---------------------------------------------------------------------------
// Types — granularity + response shapes (mirror backend Pydantic verbatim)
// ---------------------------------------------------------------------------

/**
 * Granularity discriminator — used by every Regional endpoint query
 * param (and echoed in the response body). Same `Literal["county",
 * "municipality"]` set as the backend pydantic alias.
 */
export type Granularity = "county" | "municipality"

/**
 * Row in `StatsRegionalByRegion.items` (REQ-1 / REQ-2). Granularity-neutral
 * shape — `region_code` + `region_description_en` carry either the county
 * code+description (when `granularity === "county"`) or the municipality
 * name+description (when `granularity === "municipality"`).
 */
export interface RegionalCountItem {
  region_code: string
  region_description_en: string | null
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/regional/by-region` 200 body. Per-region
 * counts for the resolved snapshot, sorted desc by `count`. NULL FK rows
 * collapse into a single `"Unknown"` bucket only when its count > 0.
 */
export interface StatsRegionalByRegion {
  snapshot_date: string
  granularity: Granularity
  items: RegionalCountItem[]
}

/**
 * Row in `StatsRegionalComposition.items` (REQ-5). Carries `total` +
 * `juridinis` raw counts so the client could re-derive the ratio at
 * higher precision; `juridinis_pct` is the server-rounded display value
 * (4 decimals; 0.0 when total == 0). `avg_vehicle_age_years` is null
 * when the bucket has no rows with non-null `vehicle_age_years`.
 */
export interface RegionalCompositionItem {
  region_code: string
  region_description_en: string | null
  total: number
  juridinis: number
  juridinis_pct: number
  avg_vehicle_age_years: number | null
}

/**
 * `GET /api/v1/vehicles/stats/regional/composition` 200 body. Per-region
 * composition aggregates for the resolved snapshot, items sorted by
 * `region_code` ascending. One round-trip feeds the two ranking widgets
 * (corporate-concentration + avg-age) — no N+1 fan-out.
 */
export interface StatsRegionalComposition {
  snapshot_date: string
  granularity: Granularity
  items: RegionalCompositionItem[]
}

/**
 * Row in `StatsRegionBrands.items` (REQ-3). Compact per-brand envelope:
 * the `MARKE` free-text column + count. No `description_en` field —
 * `MARKE` has no lookup table to source descriptions from. `Nuasmeninta`
 * rows are pass-through and may appear in the top-10 if they rank that
 * high.
 */
export interface RegionBrandItem {
  marke: string
  count: number
}

/**
 * `GET /api/v1/vehicles/stats/region/{region_code}/brands` 200 body.
 * Top-10 `MARKE` counts within the selected region, sorted desc.
 * `granularity` is inferred server-side from `region_code` (county wins
 * on ambiguous ties) and echoed back so the client can render the
 * drill-down chart title byte-exact.
 */
export interface StatsRegionBrands {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  items: RegionBrandItem[]
}

/**
 * Urban / rural row counts for a single region (REQ-4). Urban = vehicles
 * whose holder municipality is a member of the canonical 5-entry
 * `URBAN_MUNICIPALITIES` frozenset (`Vilniaus m. sav.`, `Kauno m. sav.`,
 * `Klaipėdos m. sav.`, `Šiaulių m. sav.`, `Panevėžio m. sav.`); rural =
 * everything else. For a county region, `urban` sums across the urban
 * municipalities that fall inside that county.
 */
export interface UrbanRuralSplit {
  urban: number
  rural: number
}

/**
 * Owner-type row counts for a single region (REQ-4). `fizinis` = rows
 * whose `vald_tipas.code` is the literal string `"Fizinis"`; `juridinis`
 * = `"Juridinis"`; `unknown` = rows with NULL `vald_tipas_id`. Each
 * field defaults to 0 on the backend; the route's
 * `response_model_exclude_defaults=True` strips zero-valued fields from
 * the JSON, so all three fields are OPTIONAL on the wire — clients
 * should treat absent-or-zero identically.
 */
export interface OwnerTypeSplit {
  fizinis?: number
  juridinis?: number
  unknown?: number
}

/**
 * `GET /api/v1/vehicles/stats/region/{region_code}/composition` 200
 * body. Per-region composition envelope: urban/rural counts, owner-type
 * split, and average vehicle age. `granularity` is inferred server-side
 * from `region_code` (county wins on ambiguous ties) and echoed back.
 * `avg_vehicle_age_years` is null when no rows in the region carry a
 * non-null `vehicle_age_years`.
 */
export interface StatsRegionComposition {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  urban_rural: UrbanRuralSplit
  owner_type: OwnerTypeSplit
  avg_vehicle_age_years: number | null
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
  if (response.status === 404) throw new RegionalEmptyError()

  throw new Error(`Unexpected ${url} GET response status: ${response.status}`)
}

// ---------------------------------------------------------------------------
// Endpoint URL constants — module-level so tests + factories agree.
// ---------------------------------------------------------------------------

const URL_STATS_REGIONAL_BY_REGION = "/api/v1/vehicles/stats/regional/by-region"
const URL_STATS_REGIONAL_COMPOSITION = "/api/v1/vehicles/stats/regional/composition"
const URL_STATS_REGION_PREFIX = "/api/v1/vehicles/stats/region"

// ---------------------------------------------------------------------------
// Query-key prefix — one source of truth for invalidate-by-prefix.
// ---------------------------------------------------------------------------

/**
 * Prefix shared by every regional query. The route's Retry button can
 * call `queryClient.invalidateQueries({ queryKey: regionalQueryKeyPrefix })`
 * to refetch the whole family in one shot via prefix-match.
 */
export const regionalQueryKeyPrefix = ["vehicles", "regional"] as const

// ---------------------------------------------------------------------------
// Retry predicate — terminal on 401 + 404, react-query default otherwise.
// ---------------------------------------------------------------------------

function regionalRetry(failureCount: number, error: Error): boolean {
  if (error instanceof AuthUnauthorizedError) return false
  if (error instanceof RegionalEmptyError) return false
  return failureCount < 3
}

// ---------------------------------------------------------------------------
// Factories — 4 total, one per endpoint.
// ---------------------------------------------------------------------------

/**
 * `GET /api/v1/vehicles/stats/regional/by-region?granularity=...`
 *
 * Per-region counts feed the by-region bar chart + map heatmap fill.
 * Items are sorted desc by `count` server-side; NULL FK rows collapse
 * into a single `"Unknown"` bucket only when its count > 0.
 */
export function byRegionQueryOptions(granularity: Granularity) {
  const url = `${URL_STATS_REGIONAL_BY_REGION}?granularity=${granularity}`
  return queryOptions<StatsRegionalByRegion, Error>({
    queryKey: [...regionalQueryKeyPrefix, "by-region", granularity] as unknown as string[],
    queryFn: () => fetchJson<StatsRegionalByRegion>(url),
    staleTime: 30_000,
    retry: regionalRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/regional/composition?granularity=...`
 *
 * Per-region composition aggregates feed the two ranking widgets
 * (corporate-concentration + avg-age) — one round-trip, no N+1
 * fan-out across regions.
 */
export function byRegionCompositionQueryOptions(granularity: Granularity) {
  const url = `${URL_STATS_REGIONAL_COMPOSITION}?granularity=${granularity}`
  return queryOptions<StatsRegionalComposition, Error>({
    queryKey: [...regionalQueryKeyPrefix, "composition", granularity] as unknown as string[],
    queryFn: () => fetchJson<StatsRegionalComposition>(url),
    staleTime: 30_000,
    retry: regionalRetry,
  })
}

/**
 * `GET /api/v1/vehicles/stats/region/{region_code}/brands`
 *
 * Drill-down: top-10 `MARKE` counts within the selected region. When
 * `regionCode === undefined` the factory returns options with
 * `enabled: false` so react-query short-circuits the fetch — the
 * "no region selected" case never produces a URL with the literal
 * string `"undefined"`.
 */
export function regionBrandsQueryOptions(regionCode: string | undefined) {
  // Drill-down skip: no region → no fetch. The `enabled: false` flag
  // tells react-query NOT to invoke `queryFn` at all; the queryFn body
  // additionally short-circuits if a caller bypasses `enabled` and
  // invokes it directly (defensive — the test suite asserts both).
  const enabled = regionCode !== undefined
  const safeCode = regionCode ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/brands`
  return queryOptions<StatsRegionBrands, Error>({
    queryKey: [...regionalQueryKeyPrefix, "region", safeCode, "brands"] as unknown as string[],
    queryFn: () => {
      if (regionCode === undefined) {
        return Promise.reject(new Error("regionBrandsQueryOptions called without a regionCode"))
      }
      return fetchJson<StatsRegionBrands>(url)
    },
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

/**
 * `GET /api/v1/vehicles/stats/region/{region_code}/composition`
 *
 * Drill-down: urban/rural classification + owner-type split + avg
 * vehicle age for the selected region. Granularity is inferred
 * server-side from `region_code`.
 */
export function regionCompositionQueryOptions(regionCode: string | undefined) {
  const enabled = regionCode !== undefined
  const safeCode = regionCode ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/composition`
  return queryOptions<StatsRegionComposition, Error>({
    queryKey: [...regionalQueryKeyPrefix, "region", safeCode, "composition"] as unknown as string[],
    queryFn: () => fetchJson<StatsRegionComposition>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

// ---------------------------------------------------------------------------
// feature-regional-drilldown — 6 region-scoped drill-down query factories
// ---------------------------------------------------------------------------
//
// Each factory keys under
//   `[...regionalQueryKeyPrefix, "drill-down", aspect, code, granularity]`
// so a granularity flip surfaces a fresh cache miss (and the panel's
// Retry button can `invalidateQueries({ queryKey: REGION_DRILL_DOWN_KEY })`
// to refetch all 6 in one shot via prefix-match).
//
// Each factory accepts `(code: string | undefined, granularity: Granularity)`
// and sets `enabled: code !== undefined` so a missing region short-
// circuits the fetch entirely.

/**
 * Shared prefix for the 6 drill-down queries — used by the panel's
 * Retry button to invalidate all 6 in a single
 * `queryClient.invalidateQueries({ queryKey: REGION_DRILL_DOWN_KEY })`
 * call (prefix-match across the 6 distinct query keys).
 */
export const REGION_DRILL_DOWN_KEY = [...regionalQueryKeyPrefix, "drill-down"] as const

// -- Drill-down response types — mirror backend Pydantic verbatim.

export interface RegionAgeMileageCell {
  age_bucket: string
  mileage_bucket: string
  count: number
}

export interface StatsRegionAgeMileage {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  items: RegionAgeMileageCell[]
}

export interface RegionFuelMixItem {
  fuel_category: string
  count: number
}

export interface StatsRegionFuelMix {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  items: RegionFuelMixItem[]
}

export interface RegionEvAdoptionItem {
  year: number
  ev_pct: number
  ev_count: number
  total: number
}

export interface StatsRegionEvAdoption {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  items: RegionEvAdoptionItem[]
}

export interface RegionTopModelItem {
  marke: string
  komercinis_pav: string
  count: number
}

export interface StatsRegionTopModels {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  items: RegionTopModelItem[]
}

export interface StatsRegionAvgAge {
  snapshot_date: string
  region_code: string
  region_name: string | null
  granularity: Granularity
  avg_age_years: number | null
  count: number
}

export interface RegionOriginMixItem {
  bucket: "Domestic" | "EU" | "Non-EU" | "Unknown"
  count: number
}

export interface StatsRegionOriginMix {
  snapshot_date: string
  region_code: string
  granularity: Granularity
  items: RegionOriginMixItem[]
}

// -- The 6 factories --------------------------------------------------------

function drillDownKey(aspect: string, code: string, granularity: Granularity): string[] {
  return [...REGION_DRILL_DOWN_KEY, aspect, code, granularity] as unknown as string[]
}

export function regionAgeMileageQueryOptions(code: string | undefined, granularity: Granularity) {
  const enabled = code !== undefined
  const safeCode = code ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/age-mileage`
  return queryOptions<StatsRegionAgeMileage, Error>({
    queryKey: drillDownKey("age-mileage", safeCode, granularity),
    queryFn: () => fetchJson<StatsRegionAgeMileage>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

export function regionFuelMixQueryOptions(code: string | undefined, granularity: Granularity) {
  const enabled = code !== undefined
  const safeCode = code ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/fuel-mix`
  return queryOptions<StatsRegionFuelMix, Error>({
    queryKey: drillDownKey("fuel-mix", safeCode, granularity),
    queryFn: () => fetchJson<StatsRegionFuelMix>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

export function regionEvAdoptionQueryOptions(code: string | undefined, granularity: Granularity) {
  const enabled = code !== undefined
  const safeCode = code ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/ev-adoption`
  return queryOptions<StatsRegionEvAdoption, Error>({
    queryKey: drillDownKey("ev-adoption", safeCode, granularity),
    queryFn: () => fetchJson<StatsRegionEvAdoption>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

export function regionTopModelsQueryOptions(code: string | undefined, granularity: Granularity) {
  const enabled = code !== undefined
  const safeCode = code ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/top-models`
  return queryOptions<StatsRegionTopModels, Error>({
    queryKey: drillDownKey("top-models", safeCode, granularity),
    queryFn: () => fetchJson<StatsRegionTopModels>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

export function regionAvgAgeQueryOptions(code: string | undefined, granularity: Granularity) {
  const enabled = code !== undefined
  const safeCode = code ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/avg-age`
  return queryOptions<StatsRegionAvgAge, Error>({
    queryKey: drillDownKey("avg-age", safeCode, granularity),
    queryFn: () => fetchJson<StatsRegionAvgAge>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}

export function regionOriginMixQueryOptions(code: string | undefined, granularity: Granularity) {
  const enabled = code !== undefined
  const safeCode = code ?? "_no_region"
  const url = `${URL_STATS_REGION_PREFIX}/${encodeURIComponent(safeCode)}/origin-mix`
  return queryOptions<StatsRegionOriginMix, Error>({
    queryKey: drillDownKey("origin-mix", safeCode, granularity),
    queryFn: () => fetchJson<StatsRegionOriginMix>(url),
    staleTime: 30_000,
    retry: regionalRetry,
    enabled,
  })
}
