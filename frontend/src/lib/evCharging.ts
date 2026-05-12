// Hand-rolled fetch carve-out + react-query `queryOptions` factories for
// the EV Charging Infrastructure dashboard.
//
// Mirrors `lib/dashboard.ts` / `lib/regional.ts` / `lib/brand-model.ts`:
// hand-rolled `fetch` (per the AUTH-1 transport convention) with
// `credentials: "include"`; 401 raises the SHARED `AuthUnauthorizedError`
// class; network errors raise the SHARED `AuthNetworkError`. Re-using
// the shared symbols (no new local subclasses) keeps `instanceof`
// checks uniform across route guards / retry predicates / dashboards.
//
// Wire format: snake_case is preserved verbatim across the boundary
// (`site_id`, `operator_name`, `connector_count`, `available_count`,
// `latest_status_observed_at`, ...) — same convention as
// `lib/dashboard.ts`. No rename = no codec drift.
//
// Endpoint family (mounted at `/api/v1/ev/*`):
//
//   - GET /stations                          (paginated + filters + bbox)
//   - GET /stations/{station_id}             (detail + recent_history)
//   - GET /stats/summary                     (KPI summary)
//   - GET /stats/by-operator                 (bucket breakdown)
//   - GET /stats/by-municipality             (bucket breakdown)
//   - GET /stats/by-connector-type           (bucket breakdown)
//
// All endpoints are auth-gated (`Depends(current_active_user)`).
// `lib/evCharging.ts` is a hand-rolled fetch carve-out for the same
// reason the sibling dashboards use one: the project's openapi-ts
// codegen path is currently red against this generator version (see
// `docs/specs/ev-charging-infrastructure/notes.md` § T10), and even
// once it's fixed every other dashboard surface in the codebase uses
// the hand-rolled `fetch` pattern — staying consistent with that
// precedent keeps `instanceof` checks across the codebase uniform.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"

// -- Types: response shapes (mirror backend Pydantic models verbatim) -------

/** `GET /api/v1/ev/stations` items row — REQ-6 acceptance. */
export interface StationSummary {
  id: number
  site_id: string
  operator_name: string | null
  address: string | null
  municipality: string | null
  county: string | null
  latitude: number | null
  longitude: number | null
  connector_count: number
  available_count: number
  /** ISO-8601 timestamp string — null when no status snapshots have landed. */
  latest_status_observed_at: string | null
}

/** `Page[StationSummary]` envelope from `GET /api/v1/ev/stations`. */
export interface StationsPage {
  items: StationSummary[]
  total: number
  page: number
  page_size: number
}

/** One row inside a connector's `recent_history` array — REQ-7. */
export interface RecentStatusItem {
  status: string
  /** ISO-8601 timestamp string. */
  observed_at: string
}

/** One connector inside a `StationDetail` response — REQ-7. */
export interface ConnectorDetail {
  id: number
  connector_index: number
  connector_type: string | null
  power_kw: number | null
  current_type: string | null
  voltage: number | null
  amperage: number | null
  latest_status: string | null
  /** ISO-8601 timestamp string — null when no status snapshots exist. */
  latest_status_observed_at: string | null
  /** Up to 20 most-recent snapshots in `observed_at DESC` order. */
  recent_history: RecentStatusItem[]
}

/** `GET /api/v1/ev/stations/{id}` 200 body — REQ-7. */
export interface StationDetail {
  id: number
  site_id: string
  station_id: string
  operator_name: string | null
  operator_phone: string | null
  operator_url: string | null
  address: string | null
  municipality: string | null
  county: string | null
  latitude: number | null
  longitude: number | null
  /** ISO-8601 timestamp string of the publisher's last-updated marker. */
  last_updated: string | null
  /** Connectors ordered by `connector_index` ascending. */
  connectors: ConnectorDetail[]
}

/** Row inside `EvStatsSummary.top_operators` — REQ-8. */
export interface EvTopOperator {
  operator_name: string
  station_count: number
}

/** `GET /api/v1/ev/stats/summary` 200 body — REQ-8. */
export interface EvStatsSummary {
  station_count: number
  connector_count: number
  /** Percentage in `[0, 100]` rounded to one decimal. `0.0` when no status rows. */
  pct_available: number
  ac_count: number
  dc_count: number
  /** Maximum `power_kw` across all connectors — `null` when none populated. */
  fastest_charger_kw: number | null
  /** Up to 10 operators sorted by `station_count desc`. */
  top_operators: EvTopOperator[]
}

/** Row inside `EvOperatorBucketResponse.items` — REQ-9. */
export interface EvOperatorBucketRow {
  operator_name: string
  station_count: number
  connector_count: number
}

/** `GET /api/v1/ev/stats/by-operator` 200 body — REQ-9. */
export interface EvOperatorBucketResponse {
  /** Sorted by `connector_count desc`; NULL operator collapses to `"Unknown"`. */
  items: EvOperatorBucketRow[]
}

/** Row inside `EvMunicipalityBucketResponse.items` — REQ-9. */
export interface EvMunicipalityBucketRow {
  municipality: string
  station_count: number
  connector_count: number
}

/** `GET /api/v1/ev/stats/by-municipality` 200 body — REQ-9. */
export interface EvMunicipalityBucketResponse {
  items: EvMunicipalityBucketRow[]
}

/** Row inside `EvConnectorTypeBucketResponse.items` — REQ-9. */
export interface EvConnectorTypeBucketRow {
  connector_type: string
  station_count: number
  connector_count: number
}

/** `GET /api/v1/ev/stats/by-connector-type` 200 body — REQ-9. */
export interface EvConnectorTypeBucketResponse {
  items: EvConnectorTypeBucketRow[]
}

// -- Query-parameter envelope for `/stations` -------------------------------

/**
 * REQ-6: parsed `GET /api/v1/ev/stations` query parameters.
 *
 * Multi-value filters (`operator`, `municipality`, `county`,
 * `connector_type`, `current_type`, `status`) accept repeated keys
 * (`?operator=A&operator=B`). The empty array means "no filter".
 *
 * `bbox` is a 4-tuple `[minLng, minLat, maxLng, maxLat]` encoded as
 * a single comma-separated query value when set.
 *
 * `page` / `page_size` mirror the backend `Page[T]` bounds
 * (`page >= 1`, `page_size` in `[1, 100]`). The factory does NOT
 * defend against out-of-range values — the backend returns 422.
 */
export interface EvStationsListQuery {
  operator?: string[]
  municipality?: string[]
  county?: string[]
  connector_type?: string[]
  current_type?: string[]
  status?: string[]
  bbox?: [number, number, number, number]
  page?: number
  page_size?: number
}

// -- Internal fetch helper --------------------------------------------------
//
// Same shape as `lib/dashboard.ts`'s `fetchJson` but uses the shared
// `AuthUnauthorizedError` / `AuthNetworkError` directly. The EV
// dashboard does NOT need an empty-DB sentinel — EV endpoints return
// empty `items` arrays on an empty DB rather than a 404, so the
// dashboard component renders the same "no stations yet" empty-state
// without a separate error type.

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

  throw new Error(`Unexpected ${url} GET response status: ${response.status}`)
}

// -- Endpoint URL constants -------------------------------------------------

const URL_EV_STATIONS = "/api/v1/ev/stations"
const URL_EV_STATS_SUMMARY = "/api/v1/ev/stats/summary"
const URL_EV_STATS_BY_OPERATOR = "/api/v1/ev/stats/by-operator"
const URL_EV_STATS_BY_MUNICIPALITY = "/api/v1/ev/stats/by-municipality"
const URL_EV_STATS_BY_CONNECTOR_TYPE = "/api/v1/ev/stats/by-connector-type"

// -- Public fetch functions -------------------------------------------------

/**
 * Build the `/stations` query string from a typed envelope. Multi-value
 * filters expand to repeated keys (`?operator=A&operator=B`); `bbox`
 * encodes as a single comma-separated string. Empty result string
 * means "no params" — the caller omits the trailing `?`.
 */
function _stationsQueryString(query: EvStationsListQuery): string {
  const params = new URLSearchParams()
  for (const [key, values] of [
    ["operator", query.operator],
    ["municipality", query.municipality],
    ["county", query.county],
    ["connector_type", query.connector_type],
    ["current_type", query.current_type],
    ["status", query.status],
  ] as const) {
    if (values) {
      for (const value of values) params.append(key, value)
    }
  }
  if (query.bbox) {
    params.append("bbox", query.bbox.join(","))
  }
  if (query.page !== undefined) params.append("page", String(query.page))
  if (query.page_size !== undefined) params.append("page_size", String(query.page_size))
  return params.toString()
}

export async function fetchEvStations(query: EvStationsListQuery): Promise<StationsPage> {
  const qs = _stationsQueryString(query)
  const url = qs ? `${URL_EV_STATIONS}?${qs}` : URL_EV_STATIONS
  return fetchJson<StationsPage>(url)
}

export async function fetchEvStation(stationId: number): Promise<StationDetail> {
  return fetchJson<StationDetail>(`${URL_EV_STATIONS}/${stationId}`)
}

export async function fetchEvStatsSummary(): Promise<EvStatsSummary> {
  return fetchJson<EvStatsSummary>(URL_EV_STATS_SUMMARY)
}

export async function fetchEvStatsByOperator(): Promise<EvOperatorBucketResponse> {
  return fetchJson<EvOperatorBucketResponse>(URL_EV_STATS_BY_OPERATOR)
}

export async function fetchEvStatsByMunicipality(): Promise<EvMunicipalityBucketResponse> {
  return fetchJson<EvMunicipalityBucketResponse>(URL_EV_STATS_BY_MUNICIPALITY)
}

export async function fetchEvStatsByConnectorType(): Promise<EvConnectorTypeBucketResponse> {
  return fetchJson<EvConnectorTypeBucketResponse>(URL_EV_STATS_BY_CONNECTOR_TYPE)
}

// -- Cache-key constants ----------------------------------------------------

/**
 * Prefix shared by every EV query key. The EV panel's Retry button
 * can call `queryClient.invalidateQueries({ queryKey: evQueryKeyPrefix })`
 * to refetch the whole family in one shot via prefix-match.
 */
export const evQueryKeyPrefix = ["ev"] as const

// -- Retry predicate --------------------------------------------------------

/**
 * Retry predicate per task spec: 401 is terminal (no retry — auth gate
 * redirects to login). Any other error retries with react-query's
 * default exponential backoff.
 */
function evRetry(_failureCount: number, error: Error): boolean {
  return !(error instanceof AuthUnauthorizedError)
}

// -- queryOptions factories -------------------------------------------------

/**
 * `GET /api/v1/ev/stations` — paginated + filtered stations list.
 *
 * Each unique `EvStationsListQuery` carries its own cache slot via the
 * query key, so filter changes surface as cache misses. `staleTime`
 * pinned at 30 s like the rest of the dashboard surface.
 */
export function evStationsQueryOptions(query: EvStationsListQuery) {
  // Normalise the query into a stable, hash-friendly key. We serialise
  // the underlying URL search string so two callers with the same
  // filters in different array orderings still hit the same cache
  // entry (the server's `_stations_cache_key` does the same on its
  // side). Empty string → just `["ev", "stations"]`.
  const qs = _stationsQueryString(query)
  return queryOptions<StationsPage, Error>({
    queryKey: ["ev", "stations", qs] as unknown as string[],
    queryFn: () => fetchEvStations(query),
    staleTime: 30_000,
    retry: evRetry,
  })
}

/**
 * `GET /api/v1/ev/stations/{id}` — station detail + recent_history.
 */
export function evStationQueryOptions(stationId: number) {
  return queryOptions<StationDetail, Error>({
    queryKey: ["ev", "station", stationId] as unknown as string[],
    queryFn: () => fetchEvStation(stationId),
    staleTime: 30_000,
    retry: evRetry,
  })
}

/** `GET /api/v1/ev/stats/summary` — REQ-8 KPI payload. */
export function evStatsSummaryQueryOptions() {
  return queryOptions<EvStatsSummary, Error>({
    queryKey: ["ev", "stats", "summary"] as unknown as string[],
    queryFn: fetchEvStatsSummary,
    staleTime: 30_000,
    retry: evRetry,
  })
}

/** `GET /api/v1/ev/stats/by-operator` — REQ-9. */
export function evStatsByOperatorQueryOptions() {
  return queryOptions<EvOperatorBucketResponse, Error>({
    queryKey: ["ev", "stats", "by-operator"] as unknown as string[],
    queryFn: fetchEvStatsByOperator,
    staleTime: 30_000,
    retry: evRetry,
  })
}

/** `GET /api/v1/ev/stats/by-municipality` — REQ-9. */
export function evStatsByMunicipalityQueryOptions() {
  return queryOptions<EvMunicipalityBucketResponse, Error>({
    queryKey: ["ev", "stats", "by-municipality"] as unknown as string[],
    queryFn: fetchEvStatsByMunicipality,
    staleTime: 30_000,
    retry: evRetry,
  })
}

/** `GET /api/v1/ev/stats/by-connector-type` — REQ-9. */
export function evStatsByConnectorTypeQueryOptions() {
  return queryOptions<EvConnectorTypeBucketResponse, Error>({
    queryKey: ["ev", "stats", "by-connector-type"] as unknown as string[],
    queryFn: fetchEvStatsByConnectorType,
    staleTime: 30_000,
    retry: evRetry,
  })
}
