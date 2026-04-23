// T11 — Brand & Model route shell state-machine tests.
//
// Test file is prefixed with `-` so TanStack Router's vite plugin (default
// `routeFileIgnorePrefix: "-"`) skips it during route generation (same
// convention `-fuel-emissions.test.tsx` and `-index.test.tsx` use).
//
// Coverage:
//   - Loading state: 9 fetches pending -> single `<Spinner>` with byte-exact
//     `aria-label="Loading brand & model data"`.
//   - Empty state: `/snapshots/latest` 404 -> byte-exact empty-state copy
//     AND no `/api/v1/vehicles/{stats,search,brands,models}/*` fetches.
//   - Error state: `/snapshots/latest` 200 + `/stats/*` 500 -> byte-exact
//     error copy + Retry button. Clicking Retry calls
//     `queryClient.invalidateQueries({queryKey: brandModelQueryKeyPrefix})`.
//   - Empty result: `/snapshots/latest` 200 + `/search` `total: 0` -> byte-
//     exact empty-result copy; charts still render (zero-count bars).
//   - Header byte-exact: `Brand & Model — data as of 2026-01-01` (em-dash).
//   - 8 filter labels rendered.
//
// Mock convention: `vi.spyOn(globalThis, "fetch")`.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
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
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import { brandModelSearchSchema } from "@/hooks/useBrandModelFilters"

import { BrandModelPage } from "./brand-model"

// ---------------------------------------------------------------------------
// Recharts polyfills (mirrors `-fuel-emissions.test.tsx`).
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

if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  })
}

// ---------------------------------------------------------------------------
// Mock-fetch routing helper (cf. `-fuel-emissions.test.tsx`).
// ---------------------------------------------------------------------------

interface MockResponseSpec {
  status: number
  body?: unknown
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
// Router-mount helper — wraps BrandModelPage in a synthetic router so the
// `useSearch({strict: false})` hook + URL navigation work in jsdom. Uses the
// `qss.encode` stringifier so array values render as repeated keys.
// ---------------------------------------------------------------------------

function mountRoute(initialPath: string, queryClient: QueryClient) {
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })

  const brandModelRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/brand-model",
    validateSearch: brandModelSearchSchema,
    component: BrandModelPage,
  })

  const routeTree = rootRoute.addChildren([brandModelRoute])
  const router = createRouter({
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

  render(
    <QueryClientProvider client={queryClient}>
      <CustomProvider>
        <RouterProvider router={router} />
      </CustomProvider>
    </QueryClientProvider>,
  )

  return router
}

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

// ---------------------------------------------------------------------------
// Happy-path payloads
// ---------------------------------------------------------------------------

const SNAPSHOT_PAYLOAD = {
  snapshot_date: "2026-01-01",
  row_count: 15,
  imported_at: "2026-01-01T00:00:00Z",
}

const TOP_BRANDS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 5 },
    { brand: "AUDI", count: 3 },
  ],
}

const TOP_MODELS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", model: "320", count: 3 },
    { brand: "BMW", model: "520", count: 2 },
  ],
}

const BY_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { year_bucket: "2026", count: 1 },
    { year_bucket: "2025", count: 2 },
    { year_bucket: ">30 yrs", count: 1 },
  ],
}

const BY_REGION_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { apskritis_code: "KAU", apskritis_description_en: "Kaunas county", count: 4 },
    { apskritis_code: "VIL", apskritis_description_en: "Vilnius county", count: 3 },
  ],
}

const BY_FUEL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 5 },
    { fuel_category: "petrol", fuel_category_description_en: "Petrol", count: 3 },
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
  ],
  total: 1,
  page: 1,
  page_size: 25,
}

const BRANDS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ brand: "BMW", count: 5 }],
}

const MODELS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ brand: "BMW", model: "320", count: 3 }],
}

// polish-brand-model T19: 4 new endpoints mocked on the happy-path.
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
  // polish-brand-model T19: 4 new widgets.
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
    } as DOMRect
  }
  installFetchMock()
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  routes = []
  fetchedUrls.length = 0
  vi.restoreAllMocks()
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("BrandModelPage (/_layout/brand-model) — T11", () => {
  it("renders a single Spinner with byte-exact `Loading brand & model data` aria-label while pointer query is pending", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, pending: true })
    const queryClient = makeClient()
    mountRoute("/brand-model", queryClient)

    expect(await screen.findByLabelText("Loading brand & model data")).toBeInTheDocument()
  })

  it("renders the byte-exact empty-state copy when /snapshots/latest returns 404, and does NOT fan out /stats/*, /search/*, /brands, /models", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any vehicles fetch beyond the pointer is unexpected.
    mockUrlMatch(/\/api\/v1\/vehicles\/(stats|search|brands|models)/, {
      status: 500,
      body: { detail: "should not have been called" },
    })

    const queryClient = makeClient()
    mountRoute("/brand-model", queryClient)

    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    const fanoutCalls = fetchedUrls.filter((u) =>
      /\/api\/v1\/vehicles\/(stats|search|brands|models)/.test(u),
    )
    expect(fanoutCalls).toHaveLength(0)
  })

  it("renders byte-exact error copy + Retry; Retry invalidates the brand-model queryKey prefix", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    // top-brands intentionally 500s; rest happy
    mockUrl("/api/v1/vehicles/stats/top-brands", { status: 500, body: { detail: "boom" } })
    mockUrl("/api/v1/vehicles/stats/top-models", { status: 200, body: TOP_MODELS_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-year", { status: 200, body: BY_YEAR_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-region", { status: 200, body: BY_REGION_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
    mockUrl("/api/v1/vehicles/search", { status: 200, body: SEARCH_PAYLOAD })
    // polish-brand-model T19: new endpoints happy on this test path.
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

    const queryClient = makeClient()
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries")

    mountRoute("/brand-model", queryClient)

    expect(await screen.findByText("Failed to load brand & model data.")).toBeInTheDocument()

    const retryButton = await screen.findByRole("button", { name: "Retry" })
    fireEvent.click(retryButton)

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled()
    })

    // At least one invalidate call uses the brand-model prefix.
    const matchingCalls = invalidateSpy.mock.calls.filter((call) => {
      const arg = call[0] as { queryKey?: readonly unknown[] } | undefined
      const key = arg?.queryKey
      return Array.isArray(key) && key[0] === "vehicles" && key[1] === "brand-model"
    })
    expect(matchingCalls.length).toBeGreaterThanOrEqual(1)
  })

  it("renders byte-exact empty-result copy when /search returns total: 0 (charts still render)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/top-brands", { status: 200, body: TOP_BRANDS_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/top-models", { status: 200, body: TOP_MODELS_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-year", { status: 200, body: BY_YEAR_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-region", { status: 200, body: BY_REGION_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
    // search returns total: 0
    mockUrl("/api/v1/vehicles/search", {
      status: 200,
      body: { items: [], total: 0, page: 1, page_size: 25 },
    })
    // polish-brand-model T19: new endpoints happy on this test path.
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

    const queryClient = makeClient()
    mountRoute("/brand-model", queryClient)

    expect(await screen.findByText("No vehicles match the selected filters.")).toBeInTheDocument()
    // Charts still render — assert by widget testids that the chart cards are mounted.
    expect(screen.getByTestId("widget-top-brands")).toBeInTheDocument()
    expect(screen.getByTestId("widget-top-models")).toBeInTheDocument()
    expect(screen.getByTestId("widget-by-year")).toBeInTheDocument()
    expect(screen.getByTestId("widget-by-region")).toBeInTheDocument()
    expect(screen.getByTestId("widget-by-fuel")).toBeInTheDocument()
  })

  it("renders the byte-exact header pattern `Brand & Model — data as of 2026-01-01` on success", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    mountRoute("/brand-model", queryClient)

    expect(await screen.findByText("Brand & Model — data as of 2026-01-01")).toBeInTheDocument()
  })

  it("polish-brand-model T19: mounts UnknownToggle + Filters trigger + 4 new widgets", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    mountRoute("/brand-model", queryClient)

    // Wait for header.
    await screen.findByText("Brand & Model — data as of 2026-01-01")

    // UnknownToggle visible label is byte-exact.
    expect(screen.getByText("Show anonymized records")).toBeInTheDocument()

    // FilterModal trigger button.
    expect(screen.getByRole("button", { name: "Open filters" })).toBeInTheDocument()

    // 4 new widgets render in their declared order.
    expect(screen.getByTestId("widget-age-mileage-heatmap")).toBeInTheDocument()
    expect(screen.getByTestId("widget-county-by-top-models")).toBeInTheDocument()
    expect(screen.getByTestId("widget-avg-mileage-by-reg-year")).toBeInTheDocument()
    expect(screen.getByTestId("widget-brand-fuel-mix-over-time")).toBeInTheDocument()
  })

  it("polish-brand-model T20: integration — toggling include_unknown re-issues queries", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    mountRoute("/brand-model", queryClient)
    await screen.findByText("Brand & Model — data as of 2026-01-01")

    // Initial fetches did NOT include `include_unknown=true`.
    expect(fetchedUrls.some((u) => u.includes("include_unknown=true"))).toBe(false)

    // Click the toggle — the URL should pick up `include_unknown=true`.
    const labelEl = screen.getByText("Show anonymized records")
    const root = labelEl.closest("label")
    expect(root).not.toBeNull()
    fireEvent.click(root as Element)

    // Wait until at least one fetch carries `include_unknown=true`.
    await waitFor(() => {
      const onCalls = fetchedUrls.filter((u) => u.includes("include_unknown=true"))
      expect(onCalls.length).toBeGreaterThanOrEqual(1)
    })
  })
})
