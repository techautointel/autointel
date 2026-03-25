// Hand-rolled fetch carve-out + URL/wire codec for the table-foundation
// list-endpoint contract.
//
// Mirrors the structure of `lib/auth.ts` + `lib/settings.ts`: hand-rolled
// `fetch` (per the AUTH-1 / settings-foundation transport convention) with
// `credentials: "include"`; 401 surfaces a shared error class that is the
// SAME object as `AuthUnauthorizedError` (route guards / react-query retry
// predicates can `instanceof`-check either name); network errors extend
// `AuthNetworkError` so callers don't have to import from two places.
//
// Two pure functions translate between the URL search-param shape and the
// canonical `TableQuery` consumed by the backend. The crucial subtlety
// (REQ-11): TanStack Router search-params do not natively support
// bracket-keyed names, so URLs use `filter_<col>=<v>` while the wire form
// the backend expects is `filter[<col>]=<v>` — see `app.core.pagination`.
//
// `dataTableQueryOptions(...)` is the consumer-facing factory that returns
// a `queryOptions(...)` object suitable for `useQuery` / `prefetchQuery`,
// matching the ergonomics of `currentUserQueryOptions` and
// `settingsQueryOptions`. The internal `fetchPage` helper is what actually
// hits the wire; it builds the URL by hand because `URLSearchParams`
// percent-encodes `[` / `]` (we want literal brackets so the backend's
// `request.query_params.multi_items()` parser sees `filter[<col>]`).

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"

/**
 * v1: page-size is fixed at 25 (no UI selector). The constant lives here so
 * components / route loaders can refer to one source of truth.
 */
export const PAGE_SIZE = 25 as const

/**
 * Canonical list-endpoint response envelope (mirrors backend
 * `app.core.pagination.Page[T]`). The wire keeps snake_case (`page_size`)
 * to match the Pydantic model — no rename on the boundary keeps the
 * contract honest at compile time.
 */
export interface Page<TRow> {
  items: TRow[]
  total: number
  page: number
  page_size: number
}

/**
 * Internal table state — what `<DataTable>` and `dataTableQueryOptions`
 * consume. Camel-case on the JS side; the codec converts to/from wire
 * snake_case (`pageSize` → `page_size`) and bracket-form filters.
 */
export interface TableQuery {
  /** 1-indexed. Defaults to 1 when read from a URL. */
  page: number
  /** Fixed at {@link PAGE_SIZE} in v1; the type carries it explicitly so future relaxation is non-breaking. */
  pageSize: number
  /** "col" (asc) or "-col" (desc); single-column only per REQ-1. */
  sort?: string
  /** Empty string is treated as absent on the wire. */
  search?: string
  /** Per-column equality filters. Empty object → no filter[...] params. */
  filters: Record<string, string>
}

/**
 * URL search-param shape (the `validateSearch` output for adopting routes).
 * Filter columns are keyed `filter_<col>` (no brackets — TanStack Router
 * does not handle bracket keys ergonomically; the codec converts to
 * `filter[<col>]` on the wire).
 */
export type TableSearch = {
  page?: number
  sort?: string
  search?: string
} & {
  [filterKey: `filter_${string}`]: string | undefined
}

// Shared 401 token — same class object as `AuthUnauthorizedError`. Tests
// can assert `instanceof TableUnauthorizedError` *or*
// `instanceof AuthUnauthorizedError` and both pass. Mirrors the
// `lib/settings.ts` convention.
export const TableUnauthorizedError = AuthUnauthorizedError
export type TableUnauthorizedError = AuthUnauthorizedError

// Network errors extend the auth-side wrapper so callers don't have to
// import from two places. Mirrors `SettingsNetworkError`.
export class TableNetworkError extends AuthNetworkError {
  constructor(message = "Network error.") {
    super(message)
    this.name = "TableNetworkError"
  }
}

const FILTER_URL_PREFIX = "filter_"

/**
 * Translate a TanStack Router search-param object into the internal
 * {@link TableQuery}. Defaults `page` to 1 and `pageSize` to {@link PAGE_SIZE};
 * collects every `filter_<col>` key into `filters[<col>]`.
 */
export function tableQueryFromSearch(search: TableSearch): TableQuery {
  const filters: Record<string, string> = {}
  for (const [key, value] of Object.entries(search)) {
    if (key.startsWith(FILTER_URL_PREFIX) && typeof value === "string") {
      filters[key.slice(FILTER_URL_PREFIX.length)] = value
    }
  }

  return {
    page: typeof search.page === "number" ? search.page : 1,
    pageSize: PAGE_SIZE,
    sort: search.sort,
    search: search.search,
    filters,
  }
}

/**
 * Reverse of {@link tableQueryFromSearch}. Translates `filters[<col>]` back
 * to `filter_<col>` URL keys; OMITS `pageSize` from the URL (it's fixed
 * at {@link PAGE_SIZE} so emitting it just adds noise to the address bar).
 */
export function searchFromTableQuery(query: TableQuery): TableSearch {
  const out: Record<string, string | number | undefined> = {}
  if (query.page !== undefined) out.page = query.page
  if (query.sort !== undefined) out.sort = query.sort
  if (query.search !== undefined) out.search = query.search
  for (const [column, value] of Object.entries(query.filters)) {
    out[`${FILTER_URL_PREFIX}${column}`] = value
  }
  return out as TableSearch
}

/**
 * Build the canonical wire URL for a given endpoint + query. Uses
 * manual concatenation rather than `URLSearchParams` because the latter
 * percent-encodes `[` / `]` (e.g. `filter%5Bregion%5D`) — we want the
 * literal bracket form so the backend's
 * `request.query_params.multi_items()` parser in
 * `app.core.pagination.table_query` sees the expected key shape.
 */
function buildWireUrl(endpoint: string, query: TableQuery): string {
  const parts: string[] = []
  // Order matches the spec / integration-test expected URL string:
  //   page → page_size → sort → search → filter[col]=v
  parts.push(`page=${encodeURIComponent(String(query.page))}`)
  parts.push(`page_size=${encodeURIComponent(String(query.pageSize))}`)
  if (query.sort !== undefined && query.sort !== "") {
    parts.push(`sort=${encodeURIComponent(query.sort)}`)
  }
  if (query.search !== undefined && query.search !== "") {
    parts.push(`search=${encodeURIComponent(query.search)}`)
  }
  for (const [column, value] of Object.entries(query.filters)) {
    // `filter[<col>]=<value>` — brackets MUST stay literal.
    parts.push(`filter[${column}]=${encodeURIComponent(value)}`)
  }
  return `${endpoint}?${parts.join("&")}`
}

async function fetchPage<TRow>(endpoint: string, query: TableQuery): Promise<Page<TRow>> {
  const url = buildWireUrl(endpoint, query)

  let response: Response
  try {
    response = await fetch(url, {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
    })
  } catch (cause) {
    throw new TableNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as Page<TRow>
  }
  if (response.status === 401) throw new TableUnauthorizedError()

  throw new Error(`Unexpected ${endpoint} GET response status: ${response.status}`)
}

/**
 * Build a `queryOptions(...)` object for a {@link TableQuery}-driven list
 * endpoint. Mirrors `currentUserQueryOptions` / `settingsQueryOptions` —
 * 401 is terminal (no retry loop), and the queryFn is the hand-rolled
 * {@link fetchPage} above.
 *
 * The `queryKey` is the consumer's responsibility (e.g. `["vehicles", q]`
 * if cache-by-query is desired); this factory just forwards it.
 */
export function dataTableQueryOptions<TRow>(args: {
  endpoint: string
  query: TableQuery
  queryKey: readonly unknown[]
}) {
  const { endpoint, query, queryKey } = args
  return queryOptions<Page<TRow>, Error>({
    queryKey: queryKey as unknown as string[],
    queryFn: () => fetchPage<TRow>(endpoint, query),
    // 401 is terminal — let the layout guard handle the redirect.
    // Other errors (network / 5xx) get react-query's default exponential
    // backoff capped at 3 retries — mirrors `lib/auth.ts` and `lib/settings.ts`
    // shape but with an explicit failureCount cap so consumers don't have to
    // override `retry: 0` to avoid infinite loops on persistent transient
    // failures.
    retry: (failureCount, error) => {
      if (error instanceof TableUnauthorizedError) return false
      return failureCount < 3
    },
  })
}

/**
 * Build a `validateSearch` callable for a TanStack Router route. Pass the
 * filterable column names (those with `meta.filterable === true` on the
 * column-def array); the returned callable narrows an arbitrary record to
 * the typed {@link TableSearch} shape, stripping unknown keys (including
 * `filter_<col>` keys whose `<col>` is not in the filterable list).
 */
export function tableSearchSchema(
  filterableColumns: readonly string[],
): (raw: Record<string, unknown>) => TableSearch {
  const allowed = new Set(filterableColumns)
  return (raw) => {
    const out: Record<string, unknown> = {}
    if (typeof raw.page === "number") out.page = raw.page
    if (typeof raw.sort === "string") out.sort = raw.sort
    if (typeof raw.search === "string") out.search = raw.search
    for (const [key, value] of Object.entries(raw)) {
      if (!key.startsWith(FILTER_URL_PREFIX)) continue
      if (typeof value !== "string") continue
      const column = key.slice(FILTER_URL_PREFIX.length)
      if (allowed.has(column)) {
        out[key] = value
      }
    }
    return out as TableSearch
  }
}
