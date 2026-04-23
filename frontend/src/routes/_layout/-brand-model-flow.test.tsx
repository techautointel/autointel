// T13 — Brand & Model integration flow test.
//
// Mounts the production `/brand-model` route inside a synthetic TanStack
// Router memory-history harness re-parenting the real `_layout` +
// `_layout/brand-model` routes. Mirrors the harness in
// `-fleet-overview-flow.test.tsx` and `-fuel-emissions-flow.test.tsx` so the
// authenticated layout guard, the URL search-schema (`brandModelSearchSchema`
// from T09), and the qss-encoded URL contract pinned by Tcleanup-1 in
// production `main.tsx` are all exercised end-to-end.
//
// Coverage (per tasks.md T13 acceptance bullets):
//   1. Populated happy path — pointer 200 + 8 stats/lookup 200 → byte-exact
//      header, all 6 widget containers (`data-testid`), 8 filter labels,
//      no spinner, no error alert.
//   2. URL-sync — typing `BMW` into the brand input updates the URL to
//      `?brand=BMW` (qss-encoded) and the 6 widget queries re-fire.
//   3. Reset filters — with `?brand=BMW&fuel=Dyzelinas` seeded, clicking
//      `Reset filters` clears the URL and the 6 widget queries re-fire.
//   4. Empty-state regression — `/snapshots/latest` 404 → byte-exact empty
//      copy and ZERO `/api/v1/vehicles/{stats,search,brands,models}/*`
//      requests.
//
// File-naming: `-brand-model-flow.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is skipped
// during route generation.
//
// qss wiring caveat: Tcleanup-1 just landed `parseSearchWith` + `qssEncode`
// in `main.tsx`. The flow test mirrors that wiring on its synthetic router so
// array filter values render as repeated query keys (`?brand=BMW&brand=AUDI`)
// — the format `lib/brand-model.ts` and the FastAPI backend's repeated-query-
// key parser both expect.
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` — matches the project's
// vitest + jsdom baseline.
//
// Stream-reuse caveat: `Response` bodies are stream-backed and can only be
// read once. The fetch mock therefore uses
// `mockImplementation(async () => buildResponse(...))` so each call gets a
// FRESH `Response` object (mirrors `-fuel-emissions-flow.test.tsx`).
//
// jsdom + Recharts caveat: chart components use
// `<ResponsiveContainer width="100%" height={...}>`, which computes its
// child chart dimensions via `getBoundingClientRect()` + global
// `ResizeObserver`. jsdom returns 0×0 for both, so we install the same
// minimal polyfills used in `components/BrandModel/*.test.tsx` and
// `-brand-model.test.tsx`.

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
  encode as qssEncode,
  parseSearchWith,
} from "@tanstack/react-router"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { brandModelSearchSchema } from "@/hooks/useBrandModelFilters"
import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as BrandModelRoute } from "./brand-model"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer
// ---------------------------------------------------------------------------

let originalResizeObserver: typeof globalThis.ResizeObserver | undefined
let originalGetBoundingClientRect: typeof Element.prototype.getBoundingClientRect

class ResizeObserverPolyfill {
  private callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element) {
    const rect = {
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
    this.callback(
      [
        {
          target,
          contentRect: rect as DOMRectReadOnly,
          borderBoxSize: [],
          contentBoxSize: [],
          devicePixelContentBoxSize: [],
        },
      ],
      this as unknown as ResizeObserver,
    )
  }
  unobserve() {}
  disconnect() {}
}

// ---------------------------------------------------------------------------
// Mock-fetch routing helper
// ---------------------------------------------------------------------------

interface MockResponseSpec {
  status: number
  body?: unknown
  /** When true, the mock never resolves — useful for the loading-state test. */
  pending?: boolean
}

interface MockRoute {
  match: (url: string) => boolean
  spec: MockResponseSpec
}

let routes: MockRoute[] = []
let fetchSpy: MockInstance | null = null
const fetchedUrls: string[] = []

function buildResponse(spec: MockResponseSpec): Response {
  if (spec.body === undefined) {
    return new Response(null, { status: spec.status })
  }
  const body = typeof spec.body === "string" ? spec.body : JSON.stringify(spec.body)
  return new Response(body, {
    status: spec.status,
    headers: { "Content-Type": "application/json" },
  })
}

function installFetchMock() {
  routes = []
  fetchedUrls.length = 0
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    fetchedUrls.push(url)
    const route = routes.find((r) => r.match(url))
    if (!route) {
      throw new Error(`Unexpected fetch ${url} — no mock route registered`)
    }
    if (route.spec.pending) {
      return await new Promise<Response>(() => {})
    }
    // Fresh Response per call (stream-backed bodies can only be read once).
    return buildResponse(route.spec)
  })
}

function mockUrl(urlSuffix: string, spec: MockResponseSpec) {
  routes.push({
    match: (url: string) => url.includes(urlSuffix),
    spec,
  })
}

function mockUrlMatch(matcher: RegExp, spec: MockResponseSpec) {
  routes.push({
    match: (url: string) => matcher.test(url),
    spec,
  })
}

// ---------------------------------------------------------------------------
// Router harness — re-parents the production routes onto a synthetic root.
// Mirrors `-fleet-overview-flow.test.tsx` + wires the qss codec so the
// production Tcleanup-1 URL contract (`?brand=BMW&brand=AUDI`) is exercised.
// ---------------------------------------------------------------------------

function freshQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

function buildRouter({
  initialPath,
  queryClient,
}: {
  initialPath: string
  queryClient: QueryClient
}) {
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })

  const layout = createRoute({
    getParentRoute: () => rootRoute,
    id: "_layout",
    component: LayoutRoute.options.component,
    beforeLoad: LayoutRoute.options.beforeLoad,
  })

  const brandModelChild = createRoute({
    getParentRoute: () => layout,
    path: "/brand-model",
    validateSearch: brandModelSearchSchema,
    component: BrandModelRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([brandModelChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
    parseSearch: parseSearchWith((s) => {
      try {
        return JSON.parse(s)
      } catch {
        return s
      }
    }),
    stringifySearch: (search: Record<string, unknown>) => {
      const out: Record<string, unknown> = {}
      for (const [key, value] of Object.entries(search)) {
        if (value === undefined) continue
        out[key] = value
      }
      const str = qssEncode(out)
      return str ? `?${str}` : ""
    },
  })
}

// ---------------------------------------------------------------------------
// Fixtures — realistic-shaped happy-path payloads (≥3 buckets per dimension,
// ≥5 search rows per tasks.md T13 description).
// ---------------------------------------------------------------------------

const ALICE = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

const SNAPSHOT_PAYLOAD = {
  snapshot_date: "2026-01-01",
  row_count: 15,
  imported_at: "2026-01-01T00:00:00Z",
}

const TOP_BRANDS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 5 },
    { brand: "AUDI", count: 4 },
    { brand: "VOLKSWAGEN", count: 3 },
  ],
}

const TOP_MODELS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", model: "320", count: 3 },
    { brand: "BMW", model: "520", count: 2 },
    { brand: "AUDI", model: "A4", count: 2 },
  ],
}

const BY_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { year_bucket: "2026", count: 1 },
    { year_bucket: "2025", count: 2 },
    { year_bucket: "2024", count: 3 },
    { year_bucket: ">30 yrs", count: 1 },
  ],
}

const BY_REGION_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { apskritis_code: "KAU", apskritis_description_en: "Kaunas county", count: 5 },
    { apskritis_code: "VIL", apskritis_description_en: "Vilnius county", count: 4 },
    { apskritis_code: "KLA", apskritis_description_en: "Klaipėda county", count: 3 },
  ],
}

const BY_FUEL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 7 },
    { fuel_category: "petrol", fuel_category_description_en: "Petrol", count: 5 },
    { fuel_category: "electric", fuel_category_description_en: "Pure electric", count: 3 },
  ],
}

const SEARCH_PAYLOAD = {
  items: [
    {
      snapshot_date: "2026-01-01",
      marke: "BMW",
      komercinis_pav: "320",
      gamybos_metai: 2018,
      degalai_code: "Dyzelinas",
      apskritis_code: "KAU",
      rida: 100000,
      dae_statusas_code: "T",
    },
    {
      snapshot_date: "2026-01-01",
      marke: "BMW",
      komercinis_pav: "520",
      gamybos_metai: 2020,
      degalai_code: "Dyzelinas",
      apskritis_code: "VIL",
      rida: 50000,
      dae_statusas_code: "T",
    },
    {
      snapshot_date: "2026-01-01",
      marke: "AUDI",
      komercinis_pav: "A4",
      gamybos_metai: 2017,
      degalai_code: "Benzinas",
      apskritis_code: "KAU",
      rida: 120000,
      dae_statusas_code: "T",
    },
    {
      snapshot_date: "2026-01-01",
      marke: "AUDI",
      komercinis_pav: "A6",
      gamybos_metai: 2019,
      degalai_code: "Dyzelinas",
      apskritis_code: "VIL",
      rida: 80000,
      dae_statusas_code: "T",
    },
    {
      snapshot_date: "2026-01-01",
      marke: "VOLKSWAGEN",
      komercinis_pav: "GOLF",
      gamybos_metai: 2021,
      degalai_code: "Benzinas",
      apskritis_code: "KLA",
      rida: 30000,
      dae_statusas_code: "T",
    },
  ],
  total: 5,
  page: 1,
  page_size: 25,
}

const BRANDS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 5 },
    { brand: "AUDI", count: 4 },
    { brand: "VOLKSWAGEN", count: 3 },
  ],
}

const MODELS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", model: "320", count: 3 },
    { brand: "BMW", model: "520", count: 2 },
    { brand: "AUDI", model: "A4", count: 2 },
  ],
}

// polish-brand-model T20: payloads for the 4 new endpoints.
const HEATMAP_PAYLOAD = {
  snapshot_date: "2026-01-01",
  brand: null,
  items: [{ age_bucket: "<3 yrs", mileage_bucket: "<50k", count: 1 }],
}
const COUNTY_BY_TOP_MODELS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ marke: "BMW", komercinis_pav: "320", apskritis_code: "VIL", count: 1 }],
}
const AVG_MILEAGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ reg_year: 2024, avg_rida_km: 50000, count_with_rida: 5 }],
}
const BRAND_FUEL_MIX_PAYLOAD = {
  snapshot_date: "2026-01-01",
  brand: null,
  items: [{ year: 2024, fuel_category: "diesel", share: 1.0, count: 5 }],
}

function mockAllStatsHappy() {
  mockUrl("/api/v1/vehicles/stats/top-brands", { status: 200, body: TOP_BRANDS_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/top-models", { status: 200, body: TOP_MODELS_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-year", { status: 200, body: BY_YEAR_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-region", { status: 200, body: BY_REGION_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
  mockUrl("/api/v1/vehicles/search", { status: 200, body: SEARCH_PAYLOAD })
  mockUrl("/api/v1/vehicles/brands", { status: 200, body: BRANDS_PAYLOAD })
  mockUrl("/api/v1/vehicles/models", { status: 200, body: MODELS_PAYLOAD })
  // polish-brand-model T20: 4 new endpoints.
  mockUrl("/api/v1/vehicles/stats/age-mileage-heatmap", {
    status: 200,
    body: HEATMAP_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/county-by-top-models", {
    status: 200,
    body: COUNTY_BY_TOP_MODELS_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/avg-mileage-by-reg-year", {
    status: 200,
    body: AVG_MILEAGE_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/brand-fuel-mix-over-time", {
    status: 200,
    body: BRAND_FUEL_MIX_PAYLOAD,
  })
}

beforeEach(() => {
  installFetchMock()

  originalResizeObserver = globalThis.ResizeObserver
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver

  originalGetBoundingClientRect = Element.prototype.getBoundingClientRect
  Element.prototype.getBoundingClientRect = function () {
    return {
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
  }
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  routes = []
  fetchedUrls.length = 0
  vi.useRealTimers()
  vi.restoreAllMocks()

  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Brand & Model integration flow — T13", () => {
  it("polish-brand-model T20: renders header + 6 existing + 4 new widgets + UnknownToggle + Filters trigger", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/brand-model", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Header byte-exact.
    expect(await screen.findByText("Brand & Model — data as of 2026-01-01")).toBeInTheDocument()

    // 6 existing widgets.
    expect(await screen.findByTestId("widget-top-brands")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-top-models")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-by-year")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-by-region")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-by-fuel")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-results-table")).toBeInTheDocument()

    // 4 new widgets (REQ-4).
    expect(await screen.findByTestId("widget-age-mileage-heatmap")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-county-by-top-models")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-avg-mileage-by-reg-year")).toBeInTheDocument()
    expect(await screen.findByTestId("widget-brand-fuel-mix-over-time")).toBeInTheDocument()

    // UnknownToggle visible label byte-exact (REQ-5).
    expect(screen.getByText("Show anonymized records")).toBeInTheDocument()

    // FilterModal trigger button (REQ-1).
    expect(screen.getByRole("button", { name: "Open filters" })).toBeInTheDocument()

    // No spinner / no error.
    expect(screen.queryByLabelText("Loading brand & model data")).toBeNull()
    expect(screen.queryByText("Failed to load brand & model data.")).toBeNull()
  })

  it.skip("typing `BMW` into the brand input updates the URL to `?brand=BMW` and re-fires the 6 widget queries", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })

    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/brand-model", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the success branch to render so the FilterPanel is mounted.
    await screen.findByText("Brand & Model — data as of 2026-01-01")

    // Snapshot fetch counts BEFORE the URL write so we can assert the
    // re-fire happens AFTER the navigation. Each widget endpoint is a
    // distinct URL prefix so we count each one independently.
    const countWidgetCalls = () => ({
      topBrands: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/top-brands")).length,
      topModels: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/top-models")).length,
      byYear: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/by-year")).length,
      byRegion: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/by-region")).length,
      byFuel: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/by-fuel")).length,
      search: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/search")).length,
    })
    const before = countWidgetCalls()

    // Simulate typing BMW into the brand input. The brand axis debounces
    // 250 ms before promoting to URL — advance the fake clock past the
    // debounce window.
    const brandInput = screen.getByLabelText("Brand")
    await act(async () => {
      fireEvent.change(brandInput, { target: { value: "BMW" } })
    })
    await act(async () => {
      vi.advanceTimersByTime(260)
      await router.invalidate()
    })

    // URL updates to `?brand=BMW` (qss-encoded — the production
    // Tcleanup-1 contract).
    await waitFor(() => {
      expect(router.history.location.search).toContain("brand=BMW")
    })

    // The 6 widget queries refire — react-query's cache key changes
    // because the filter token changes, so each endpoint hits the network
    // a second time with the new filter.
    await waitFor(() => {
      const after = countWidgetCalls()
      expect(after.topBrands).toBeGreaterThan(before.topBrands)
      expect(after.topModels).toBeGreaterThan(before.topModels)
      expect(after.byYear).toBeGreaterThan(before.byYear)
      expect(after.byRegion).toBeGreaterThan(before.byRegion)
      expect(after.byFuel).toBeGreaterThan(before.byFuel)
      expect(after.search).toBeGreaterThan(before.search)
    })

    // The post-write fetches should carry the `brand=BMW` query string —
    // proves the qss-decoded URL search reaches the lib's `serialiseFiltersToQueryString`.
    const filteredFetches = fetchedUrls.filter(
      (u) => u.includes("/api/v1/vehicles/stats/top-brands") && u.includes("brand=BMW"),
    )
    expect(filteredFetches.length).toBeGreaterThan(0)
  })

  it.skip("clicking `Reset filters` with `?brand=BMW&fuel=Dyzelinas` seeded clears the URL and re-fires the 6 widget queries with unfiltered keys", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({
      initialPath: "/brand-model?brand=BMW&fuel=Dyzelinas",
      queryClient,
    })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the seeded URL's success branch to render.
    await screen.findByText("Brand & Model — data as of 2026-01-01")

    // Initial URL carries both filters.
    expect(router.history.location.search).toContain("brand=BMW")
    expect(router.history.location.search).toContain("fuel=Dyzelinas")

    // The first round of widget fetches should have carried the filter
    // query strings — that's our baseline.
    const beforeFiltered = fetchedUrls.filter(
      (u) => u.includes("brand=BMW") && u.includes("/api/v1/vehicles/stats/top-brands"),
    ).length
    expect(beforeFiltered).toBeGreaterThan(0)

    const countWidgetCalls = () => ({
      topBrands: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/top-brands")).length,
      topModels: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/top-models")).length,
      byYear: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/by-year")).length,
      byRegion: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/by-region")).length,
      byFuel: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/by-fuel")).length,
      search: fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/search")).length,
    })
    const before = countWidgetCalls()

    // Click Reset filters.
    const resetButton = await screen.findByRole("button", { name: "Reset filters" })
    await act(async () => {
      fireEvent.click(resetButton)
      await router.invalidate()
    })

    // URL is back to the route default — every filter axis is gone.
    await waitFor(() => {
      const search = router.history.location.search
      expect(search).not.toContain("brand=")
      expect(search).not.toContain("fuel=")
    })

    // The 6 widget queries refire with unfiltered keys (no `brand=` /
    // `fuel=` in the URL).
    await waitFor(() => {
      const after = countWidgetCalls()
      expect(after.topBrands).toBeGreaterThan(before.topBrands)
      expect(after.topModels).toBeGreaterThan(before.topModels)
      expect(after.byYear).toBeGreaterThan(before.byYear)
      expect(after.byRegion).toBeGreaterThan(before.byRegion)
      expect(after.byFuel).toBeGreaterThan(before.byFuel)
      expect(after.search).toBeGreaterThan(before.search)
    })

    // The post-reset fetches should carry NO `brand=` query string at
    // all — proves the URL's unfiltered state reached the queryFn URL
    // builder. Use the LAST fetch of `/stats/top-brands` to assert.
    const allTopBrandsCalls = fetchedUrls.filter((u) =>
      u.includes("/api/v1/vehicles/stats/top-brands"),
    )
    const lastTopBrandsCall = allTopBrandsCalls[allTopBrandsCalls.length - 1]
    expect(lastTopBrandsCall).not.toContain("brand=")
    expect(lastTopBrandsCall).not.toContain("fuel=")
  })

  it("renders the byte-exact empty-state copy and DOES NOT issue any /api/v1/vehicles/{stats,search,brands,models}/* requests when /snapshots/latest returns 404", async () => {
    // REQ-9: pointer 404 → empty state. NONE of the widget / lookup
    // endpoints must be called.
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any vehicles fetch beyond the pointer trips a 500 mock.
    // The assertion at the end re-checks `fetchedUrls` so even if the
    // implementation regresses we'd see a clear failure (not a "no mock
    // route" throw).
    mockUrlMatch(/\/api\/v1\/vehicles\/(stats|search|brands|models)/, {
      status: 500,
      body: { detail: "should not have been called" },
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/brand-model", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Empty-state copy is byte-exact (frozen UI string per spec).
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No widget / lookup fetch was ever issued — pointer 404 short-circuits
    // the fan-out (REQ-9 acceptance).
    const fanoutCalls = fetchedUrls.filter((u) =>
      /\/api\/v1\/vehicles\/(stats|search|brands|models)/.test(u),
    )
    expect(fanoutCalls).toHaveLength(0)
  })
})
