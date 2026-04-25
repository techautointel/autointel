// Hand-rolled fetch + react-query `queryOptions` factories for the AI-1
// Parts Forecast dashboard.
//
// Mirrors `lib/regional.ts` verbatim: `credentials: "include"`, shared
// `AuthUnauthorizedError` / `AuthNetworkError` / `DashboardEmptyError`
// (re-exported as `PartsEmptyError` for symmetry); snake_case wire types
// preserved across the boundary so the generated client is consulted
// only for path/method discovery, not type shape.
//
// Endpoint family (mounted at `/api/v1/parts/*`):
//
//   - GET /catalog
//   - GET /demand?part_id&snapshot_date&region&brand
//   - GET /demand/top-by-region?part_id&snapshot_date&limit
//   - GET /demand/top-by-brand?part_id&snapshot_date&region&limit
//   - GET /demand/summary?snapshot_date

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import { DashboardEmptyError } from "./dashboard"

// Re-export the empty-DB sentinel under the parts-namespaced alias.
// Both names resolve to the SAME class object (instanceof checks pass
// against either).
export const PartsEmptyError = DashboardEmptyError
export type PartsEmptyError = DashboardEmptyError

// ---------------------------------------------------------------------------
// Wire types — mirror backend Pydantic verbatim (snake_case).
// ---------------------------------------------------------------------------

type PartCategory = "consumable" | "wear"

interface PartItem {
  id: number
  code: string
  name_en: string
  category: PartCategory
  display_order: number
}

interface PartsCatalogResponse {
  items: PartItem[]
}

export interface DemandRow {
  snapshot_date: string
  marke: string
  komercinis_pav: string
  region_code: string
  part_id: number
  code: string
  name_en: string
  eligible_now: number
  projected_3mo: number
  projected_6mo: number
  projected_12mo: number
  mean_age_years: number | null
  mean_mileage_km: number | null
  // Legacy ±15% bands kept for backward-compat with Phase 1 / Phase 2
  // historical rows. Phase 3+ snapshots populate the per-window CI
  // columns below — UI prefers those when present (REQ-7).
  confidence_lower: number
  confidence_upper: number
  // Phase 3 (REQ-4): per-window 80% confidence intervals from cohort
  // p10 / p90 annual km. NULL on Phase 1 / Phase 2 historical rows.
  projected_3mo_lower: number | null
  projected_3mo_upper: number | null
  projected_6mo_lower: number | null
  projected_6mo_upper: number | null
  projected_12mo_lower: number | null
  projected_12mo_upper: number | null
}

interface DemandResponse {
  snapshot_date: string
  items: DemandRow[]
}

interface TopByRegionItem {
  region_code: string
  region_name: string | null
  eligible_now: number
  projected_3mo: number
  projected_6mo: number
  projected_12mo: number
  confidence_lower: number
  confidence_upper: number
}

interface TopByRegionResponse {
  snapshot_date: string
  part_id: number
  items: TopByRegionItem[]
}

interface TopByBrandItem {
  marke: string
  komercinis_pav: string
  eligible_now: number
  projected_3mo: number
  projected_6mo: number
  projected_12mo: number
  confidence_lower: number
  confidence_upper: number
}

interface TopByBrandResponse {
  snapshot_date: string
  part_id: number
  region: string | null
  items: TopByBrandItem[]
}

export interface KpiTopPart {
  part_id: number
  code: string
  name_en: string
  count: number
}

export interface KpiTopRegion {
  region_code: string
  region_name: string | null
  count: number
}

export interface DemandSummaryResponse {
  snapshot_date: string
  total_fleet_count: number
  total_vehicles_overdue: number
  top_part: KpiTopPart | null
  top_region: KpiTopRegion | null
}

// Phase 4 (ai-1-parts-demand-narrative): GET /api/v1/parts/narrative
//
// Mirrors the backend `PartsNarrativeResponse` Pydantic model. Three
// paragraph strings + metadata + a `cache_hit` boolean the panel
// surfaces subtly. The 503 friendly-fallback path raises
// `PartsNarrativeUnavailableError` so the panel can render the
// "narrative unavailable" copy without taking the rest of the
// dashboard down.
interface PartsNarrativeResponse {
  snapshot_date: string
  generated_at: string
  top_demand_paragraph: string
  anomalies_paragraph: string
  recommendations_paragraph: string
  model_id: string
  cache_hit: boolean
}

export class PartsNarrativeUnavailableError extends Error {
  constructor() {
    super("AI narrative temporarily unavailable, dashboard data is still accurate")
    this.name = "PartsNarrativeUnavailableError"
  }
}

// ---------------------------------------------------------------------------
// Internal fetch helper — same shape as `lib/regional.ts`.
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
  if (response.status === 404) throw new PartsEmptyError()

  throw new Error(`Unexpected ${url} GET response status: ${response.status}`)
}

// Variant of `fetchJson` that maps the narrative-specific 503 to the typed
// `PartsNarrativeUnavailableError` so the panel can render its friendly
// fallback copy. 404 still surfaces as `PartsEmptyError` (consistent with
// the rest of the parts dashboard's empty-state copy).
async function fetchNarrativeJson<T>(url: string): Promise<T> {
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
  if (response.status === 404) throw new PartsEmptyError()
  if (response.status === 503) throw new PartsNarrativeUnavailableError()

  throw new Error(`Unexpected ${url} GET response status: ${response.status}`)
}

// ---------------------------------------------------------------------------
// Endpoint URL constants — module-level so tests + factories agree.
// ---------------------------------------------------------------------------

const URL_PARTS_CATALOG = "/api/v1/parts/catalog"
const URL_PARTS_DEMAND = "/api/v1/parts/demand"
const URL_PARTS_TOP_BY_REGION = "/api/v1/parts/demand/top-by-region"
const URL_PARTS_TOP_BY_BRAND = "/api/v1/parts/demand/top-by-brand"
const URL_PARTS_SUMMARY = "/api/v1/parts/demand/summary"
const URL_PARTS_NARRATIVE = "/api/v1/parts/narrative"
const URL_PARTS_LOW_CONFIDENCE = "/api/v1/parts/admin/low-confidence-schedules"

/**
 * Prefix shared by every parts query. The route's Retry button can
 * call `queryClient.invalidateQueries({ queryKey: partsQueryKeyPrefix })`
 * to refetch the whole family in one shot via prefix-match.
 */
export const partsQueryKeyPrefix = ["parts"] as const

function partsRetry(failureCount: number, error: Error): boolean {
  if (error instanceof AuthUnauthorizedError) return false
  if (error instanceof PartsEmptyError) return false
  return failureCount < 3
}

function narrativeRetry(failureCount: number, error: Error): boolean {
  if (error instanceof AuthUnauthorizedError) return false
  if (error instanceof PartsEmptyError) return false
  // 503 friendly-fallback — we render the "unavailable" panel copy and
  // let the user manually retry from the dashboard if they want.
  if (error instanceof PartsNarrativeUnavailableError) return false
  return failureCount < 3
}

function buildQuery(
  params: Readonly<Record<string, string | number | undefined>> | object,
): string {
  const entries = Object.entries(params as Record<string, unknown>).filter(
    ([, v]) => v !== undefined && v !== null && v !== "",
  )
  if (entries.length === 0) return ""
  return (
    "?" +
    entries.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&")
  )
}

// ---------------------------------------------------------------------------
// 5 query-option factories — one per endpoint.
// ---------------------------------------------------------------------------

export function partsCatalogQueryOptions() {
  return queryOptions<PartsCatalogResponse, Error>({
    queryKey: [...partsQueryKeyPrefix, "catalog"] as unknown as string[],
    queryFn: () => fetchJson<PartsCatalogResponse>(URL_PARTS_CATALOG),
    staleTime: 5 * 60_000,
    retry: partsRetry,
  })
}

interface PartsDemandParams {
  snapshot_date?: string
  part_id?: number
  region?: string
  brand?: string
}

export function partsDemandQueryOptions(params: PartsDemandParams = {}) {
  const url = `${URL_PARTS_DEMAND}${buildQuery(params)}`
  return queryOptions<DemandResponse, Error>({
    queryKey: [
      ...partsQueryKeyPrefix,
      "demand",
      params.snapshot_date ?? null,
      params.part_id ?? null,
      params.region ?? null,
      params.brand ?? null,
    ] as unknown as string[],
    queryFn: () => fetchJson<DemandResponse>(url),
    staleTime: 30_000,
    retry: partsRetry,
  })
}

interface TopByRegionParams {
  part_id: number | undefined
  snapshot_date?: string
  limit?: number
}

export function topByRegionQueryOptions(params: TopByRegionParams) {
  const enabled = params.part_id !== undefined
  const safeId = params.part_id ?? 0
  const url = `${URL_PARTS_TOP_BY_REGION}${buildQuery({
    part_id: safeId,
    snapshot_date: params.snapshot_date,
    limit: params.limit,
  })}`
  return queryOptions<TopByRegionResponse, Error>({
    queryKey: [
      ...partsQueryKeyPrefix,
      "top-by-region",
      safeId,
      params.snapshot_date ?? null,
      params.limit ?? null,
    ] as unknown as string[],
    queryFn: () => {
      if (params.part_id === undefined) {
        return Promise.reject(new Error("topByRegionQueryOptions called without part_id"))
      }
      return fetchJson<TopByRegionResponse>(url)
    },
    staleTime: 30_000,
    retry: partsRetry,
    enabled,
  })
}

interface TopByBrandParams {
  part_id: number | undefined
  snapshot_date?: string
  region?: string
  limit?: number
}

export function topByBrandQueryOptions(params: TopByBrandParams) {
  const enabled = params.part_id !== undefined
  const safeId = params.part_id ?? 0
  const url = `${URL_PARTS_TOP_BY_BRAND}${buildQuery({
    part_id: safeId,
    snapshot_date: params.snapshot_date,
    region: params.region,
    limit: params.limit,
  })}`
  return queryOptions<TopByBrandResponse, Error>({
    queryKey: [
      ...partsQueryKeyPrefix,
      "top-by-brand",
      safeId,
      params.snapshot_date ?? null,
      params.region ?? null,
      params.limit ?? null,
    ] as unknown as string[],
    queryFn: () => {
      if (params.part_id === undefined) {
        return Promise.reject(new Error("topByBrandQueryOptions called without part_id"))
      }
      return fetchJson<TopByBrandResponse>(url)
    },
    staleTime: 30_000,
    retry: partsRetry,
    enabled,
  })
}

export function demandSummaryQueryOptions(snapshot_date?: string) {
  const url = `${URL_PARTS_SUMMARY}${buildQuery({ snapshot_date })}`
  return queryOptions<DemandSummaryResponse, Error>({
    queryKey: [...partsQueryKeyPrefix, "summary", snapshot_date ?? null] as unknown as string[],
    queryFn: () => fetchJson<DemandSummaryResponse>(url),
    staleTime: 30_000,
    retry: partsRetry,
  })
}

// Phase 4 — narrative query factory.
//
// staleTime mirrors the backend's 24h Redis TTL so react-query caches the
// payload aggressively (the LLM call is expensive). The narrative is
// keyed by snapshot_date only — frontend filter axes (region, brand)
// don't fan into the query key yet (Wave 3 global-filters will revisit).
export function partsNarrativeQueryOptions(snapshot_date?: string) {
  const url = `${URL_PARTS_NARRATIVE}${buildQuery({ snapshot_date })}`
  return queryOptions<PartsNarrativeResponse, Error>({
    queryKey: [...partsQueryKeyPrefix, "narrative", snapshot_date ?? null] as unknown as string[],
    queryFn: () => fetchNarrativeJson<PartsNarrativeResponse>(url),
    // 24h staleTime matches the backend Redis TTL — the panel's data is
    // only ever invalidated by the snapshot rolling forward.
    staleTime: 24 * 60 * 60_000,
    retry: narrativeRetry,
  })
}

// Phase 5 — admin: low-confidence service-schedule entries for review.
interface LowConfidenceScheduleItem {
  marke: string
  komercinis_pav: string
  year_band_start: number
  year_band_end: number
  part_code: string
  part_name_en: string
  interval_km: number | null
  interval_years: number | null
  source: "manual" | "gemini" | "manual_override"
  source_confidence: "high" | "medium" | "low"
}

interface LowConfidenceScheduleResponse {
  total: number
  items: LowConfidenceScheduleItem[]
}

export function lowConfidenceSchedulesQueryOptions(limit = 200) {
  const url = `${URL_PARTS_LOW_CONFIDENCE}${buildQuery({ limit })}`
  return queryOptions<LowConfidenceScheduleResponse, Error>({
    queryKey: [...partsQueryKeyPrefix, "admin", "low-confidence", limit] as unknown as string[],
    queryFn: () => fetchJson<LowConfidenceScheduleResponse>(url),
    staleTime: 60_000,
    retry: partsRetry,
  })
}
