// T13 — Regional Distribution route shell state-machine tests.
//
// Test file is prefixed with `-` so TanStack Router's vite plugin (default
// `routeFileIgnorePrefix: "-"`) skips it during route generation (same
// convention `-fuel-emissions.test.tsx` and `-brand-model.test.tsx` use).
//
// Coverage (4 mandatory branches per tasks.md T13):
//   - Loading branch: pointer query pending -> single `<Spinner>` with the
//     byte-exact `aria-label="Loading regional distribution data"`. Header
//     + toggle still render.
//   - Empty branch: `/snapshots/latest` 404 -> byte-exact empty-state copy
//     AND no `/api/v1/vehicles/stats/regional/by-region*` or
//     `/api/v1/vehicles/stats/region/*` fetches fired.
//   - Error branch: `/snapshots/latest` 200 + a regional fetch rejects ->
//     byte-exact error copy + Retry button. Clicking Retry invokes
//     `queryClient.invalidateQueries({ queryKey: regionalQueryKeyPrefix })`.
//   - Populated branch: `/snapshots/latest` 200 + all base regional fetches
//     200 -> byte-exact header pattern + all 6 widgets mounted via testids.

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

import { RegionalPage, regionalSearchSchema } from "./regional"

// ---------------------------------------------------------------------------
// Recharts polyfills (mirrors `-brand-model.test.tsx`).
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
// Mock react-leaflet so RegionalMap renders deterministically in jsdom — the
// real Leaflet runtime requires a non-trivial DOM size + window globals that
// jsdom doesn't ship. The mock keeps the `<RegionalMap>` Card shell intact
// (data-testid="chart-regional-map" is set on the outer Box, not on the
// react-leaflet primitives) so the populated-branch assertion still passes.
// ---------------------------------------------------------------------------

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="mock-map-container">{children}</div>
  ),
  TileLayer: () => <div data-testid="mock-tile-layer" />,
  GeoJSON: () => <div data-testid="mock-geojson-layer" />,
}))

// ---------------------------------------------------------------------------
// Mock-fetch routing helper (cf. `-brand-model.test.tsx`).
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
// Router-mount helper — wraps RegionalPage in a synthetic router so the
// `useSearch` + URL navigation work in jsdom. Uses the qss encoder to
// match production wiring.
// ---------------------------------------------------------------------------

function mountRoute(initialPath: string, queryClient: QueryClient) {
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })

  const regionalRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/regional",
    validateSearch: regionalSearchSchema,
    component: RegionalPage,
  })

  const routeTree = rootRoute.addChildren([regionalRoute])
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

  // Prime the currentUser query so the `_layout` beforeLoad equivalent
  // (when present in production) treats the session as authenticated. The
  // test harness mounts RegionalPage directly so this is not strictly
  // required, but priming keeps parity with `-brand-model.test.tsx`.
  queryClient.setQueryData(["currentUser"], {
    id: 1,
    email: "tester@example.com",
    is_active: true,
    is_superuser: false,
    is_verified: true,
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

const BY_REGION_PAYLOAD = {
  snapshot_date: "2026-01-01",
  granularity: "county",
  items: [
    { region_code: "VIL", region_description_en: "Vilnius county", count: 9 },
    { region_code: "KAU", region_description_en: "Kaunas county", count: 5 },
  ],
}

const BY_REGION_COMPOSITION_PAYLOAD = {
  snapshot_date: "2026-01-01",
  granularity: "county",
  items: [
    {
      region_code: "VIL",
      region_description_en: "Vilnius county",
      total: 9,
      juridinis: 4,
      juridinis_pct: 0.4444,
      avg_vehicle_age_years: 8.2,
    },
    {
      region_code: "KAU",
      region_description_en: "Kaunas county",
      total: 5,
      juridinis: 1,
      juridinis_pct: 0.2,
      avg_vehicle_age_years: 12.5,
    },
  ],
}

function mockAllRegionalHappy() {
  mockUrl("/api/v1/vehicles/stats/regional/by-region", {
    status: 200,
    body: BY_REGION_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/regional/composition", {
    status: 200,
    body: BY_REGION_COMPOSITION_PAYLOAD,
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

describe("RegionalPage (/_layout/regional) — T13", () => {
  it("renders a single Spinner with byte-exact `Loading regional distribution data` aria-label while pointer query is pending", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, pending: true })
    const queryClient = makeClient()
    mountRoute("/regional", queryClient)

    expect(await screen.findByLabelText("Loading regional distribution data")).toBeInTheDocument()
  })

  it("renders the byte-exact empty-state copy when /snapshots/latest returns 404 AND does NOT fan out /stats/regional/* or /stats/region/* fetches", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any regional fetch beyond the pointer is unexpected.
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/(regional|region)/, {
      status: 500,
      body: { detail: "should not have been called" },
    })

    const queryClient = makeClient()
    mountRoute("/regional", queryClient)

    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    const fanoutCalls = fetchedUrls.filter((u) =>
      /\/api\/v1\/vehicles\/stats\/(regional|region)/.test(u),
    )
    expect(fanoutCalls).toHaveLength(0)
  })

  it("renders byte-exact error copy + Retry; Retry invalidates the regional queryKey prefix", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    // by-region 500s; composition happy
    mockUrl("/api/v1/vehicles/stats/regional/by-region", {
      status: 500,
      body: { detail: "boom" },
    })
    mockUrl("/api/v1/vehicles/stats/regional/composition", {
      status: 200,
      body: BY_REGION_COMPOSITION_PAYLOAD,
    })

    const queryClient = makeClient()
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries")

    mountRoute("/regional", queryClient)

    expect(
      await screen.findByText("Failed to load regional distribution data."),
    ).toBeInTheDocument()

    const retryButton = await screen.findByRole("button", { name: "Retry" })
    fireEvent.click(retryButton)

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled()
    })

    // At least one invalidate call uses the regional prefix.
    const matchingCalls = invalidateSpy.mock.calls.filter((call) => {
      const arg = call[0] as { queryKey?: readonly unknown[] } | undefined
      const key = arg?.queryKey
      return Array.isArray(key) && key[0] === "vehicles" && key[1] === "regional"
    })
    expect(matchingCalls.length).toBeGreaterThanOrEqual(1)
  })

  it("renders the byte-exact header + all 6 widgets (via data-testid) when populated", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllRegionalHappy()

    const queryClient = makeClient()
    mountRoute("/regional", queryClient)

    expect(
      await screen.findByText("Regional distribution — data as of 2026-01-01"),
    ).toBeInTheDocument()

    // 6 widgets — testids declared by the Regional/* components.
    expect(screen.getByTestId("chart-regional-map")).toBeInTheDocument()
    expect(screen.getByTestId("widget-region-bar")).toBeInTheDocument()
    expect(screen.getByTestId("widget-urban-rural-donut")).toBeInTheDocument()
    expect(screen.getByTestId("widget-corporate-concentration")).toBeInTheDocument()
    expect(screen.getByTestId("widget-avg-age-ranking")).toBeInTheDocument()
    // top-brands widget is mounted only when a region is selected (REQ-11
    // drill-down loop). For the populated/no-region case the dashboard
    // surfaces a 6th widget by mounting the top-brands chart with a
    // country-wide placeholder OR a separate placeholder card. The route
    // implementation owns this composition; the test asserts the widget
    // testid is present in the populated branch.
    expect(screen.getByTestId("widget-top-brands-region")).toBeInTheDocument()
  })

  // -------------------------------------------------------------------
  // feature-regional-drilldown T16 — drill-down panel mount + URL state
  // -------------------------------------------------------------------

  function mockDrillDownHappy() {
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/age-mileage/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        items: [],
      },
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/fuel-mix/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        items: [],
      },
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/ev-adoption/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        items: Array.from({ length: 10 }, (_, i) => ({
          year: 2017 + i,
          ev_pct: 0.0,
          ev_count: 0,
          total: 0,
        })),
      },
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/top-models/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        items: [],
      },
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/avg-age/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        region_name: "Vilnius County",
        granularity: "county",
        avg_age_years: 8.4,
        count: 100,
      },
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/origin-mix/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        items: [
          { bucket: "Domestic", count: 4 },
          { bucket: "EU", count: 5 },
          { bucket: "Non-EU", count: 2 },
          { bucket: "Unknown", count: 1 },
        ],
      },
    })
  }

  it("mounts <RegionDrillDownPanel> when ?region=VIL is set + fires the 6 drill-down fetches (REQ-8)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllRegionalHappy()
    // Existing region-scoped endpoints already mocked alongside happy.
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/brands/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        items: [],
      },
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/region\/[^/]+\/composition/, {
      status: 200,
      body: {
        snapshot_date: "2026-01-01",
        region_code: "VIL",
        granularity: "county",
        urban_rural: { urban: 4, rural: 2 },
        owner_type: { fizinis: 5, juridinis: 1 },
        avg_vehicle_age_years: 8.4,
      },
    })
    mockDrillDownHappy()

    const queryClient = makeClient()
    mountRoute("/regional?region=VIL", queryClient)

    expect(await screen.findByTestId("region-drill-down-panel")).toBeInTheDocument()

    // 6 drill-down fetches fired (one per aspect).
    const aspects = [
      "age-mileage",
      "fuel-mix",
      "ev-adoption",
      "top-models",
      "avg-age",
      "origin-mix",
    ]
    for (const aspect of aspects) {
      const calls = fetchedUrls.filter((u) =>
        new RegExp(`/stats/region/[^/]+/${aspect}\\b`).test(u),
      )
      expect(calls.length).toBeGreaterThan(0)
    }
  })

  it("does NOT mount <RegionDrillDownPanel> when ?region= is absent + fires zero drill-down fetches (REQ-10)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllRegionalHappy()
    // Defensive: any drill-down fetch is unexpected.
    mockUrlMatch(
      /\/api\/v1\/vehicles\/stats\/region\/[^/]+\/(age-mileage|fuel-mix|ev-adoption|top-models|avg-age|origin-mix)/,
      { status: 500, body: { detail: "should not be called" } },
    )

    const queryClient = makeClient()
    mountRoute("/regional", queryClient)

    await screen.findByText("Regional distribution — data as of 2026-01-01")
    expect(screen.queryByTestId("region-drill-down-panel")).toBeNull()

    const drilldownCalls = fetchedUrls.filter((u) =>
      /\/stats\/region\/[^/]+\/(age-mileage|fuel-mix|ev-adoption|top-models|avg-age|origin-mix)/.test(
        u,
      ),
    )
    expect(drilldownCalls).toHaveLength(0)
  })
})
