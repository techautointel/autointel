// Route-level integration test for the AI-1 Parts Forecast dashboard (T13 + T14).
//
// Test file is prefixed with `-` so TanStack Router's vite plugin
// (`routeFileIgnorePrefix: "-"`) skips it during route generation
// (matches `-regional.test.tsx` convention).
//
// Coverage:
//   - Empty branch: pointer 404 → byte-exact empty-state copy + no
//     `/api/v1/parts/*` fetches fired.
//   - Populated branch: pointer 200 + summary 200 + demand 200 → all 5
//     widgets mounted via testids.
//   - Forecast-window toggle: clicking 6mo / 12mo re-renders without error
//     (Phase 1 columns are equal).

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { CustomProvider } from "@/components/ui/provider"

import {
  PARTS_FORECAST_EMPTY_COPY,
  PARTS_FORECAST_HEADER,
  PartsForecastPage,
} from "./parts-forecast"

// ---------------------------------------------------------------------------
// Recharts polyfills (mirrors `-regional.test.tsx`).
// ---------------------------------------------------------------------------

class ResizeObserverPolyfill {
  observe() {}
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

// react-leaflet mock so PartsRegionalMap renders deterministically.
vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="mock-map-container">{children}</div>
  ),
  TileLayer: () => <div data-testid="mock-tile-layer" />,
  GeoJSON: () => <div data-testid="mock-geojson-layer" />,
}))

// ---------------------------------------------------------------------------
// Fetch-mock helpers
// ---------------------------------------------------------------------------

interface MockResponseSpec {
  status: number
  body?: unknown
}

let routes: { match: (url: string) => boolean; spec: MockResponseSpec }[] = []
let fetchSpy: MockInstance | null = null
let fetchedUrls: string[] = []

function buildResponse(spec: MockResponseSpec): Response {
  if (spec.body === undefined) return new Response(null, { status: spec.status })
  return new Response(JSON.stringify(spec.body), {
    status: spec.status,
    headers: { "Content-Type": "application/json" },
  })
}

function installFetchMock() {
  routes = []
  fetchedUrls = []
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    fetchedUrls.push(url)
    const route = routes.find((r) => r.match(url))
    if (!route) {
      throw new Error(`Unexpected fetch ${url}`)
    }
    return buildResponse(route.spec)
  })
}

function mockUrl(suffix: string, spec: MockResponseSpec) {
  routes.push({ match: (url: string) => url.includes(suffix), spec })
}

function mountRoute(queryClient: QueryClient) {
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })
  const partsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/parts-forecast",
    component: PartsForecastPage,
  })
  const router = createRouter({
    routeTree: rootRoute.addChildren([partsRoute]),
    history: createMemoryHistory({ initialEntries: ["/parts-forecast"] }),
    context: { queryClient },
  })
  render(
    <QueryClientProvider client={queryClient}>
      <CustomProvider>
        <RouterProvider router={router} />
      </CustomProvider>
    </QueryClientProvider>,
  )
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
// Payloads
// ---------------------------------------------------------------------------

const SNAPSHOT_PAYLOAD = {
  snapshot_date: "2026-04-01",
  row_count: 100,
  imported_at: "2026-04-01T00:00:00Z",
}

const SUMMARY_PAYLOAD = {
  snapshot_date: "2026-04-01",
  total_fleet_count: 100,
  total_vehicles_overdue: 60,
  top_part: { part_id: 1, code: "oil_filter", name_en: "Oil filter", count: 40 },
  top_region: { region_code: "VIL", region_name: "Vilnius", count: 25 },
}

const DEMAND_PAYLOAD = {
  snapshot_date: "2026-04-01",
  items: [
    {
      snapshot_date: "2026-04-01",
      marke: "TOYOTA",
      komercinis_pav: "COROLLA",
      region_code: "VIL",
      part_id: 1,
      code: "oil_filter",
      name_en: "Oil filter",
      eligible_now: 40,
      projected_3mo: 40,
      projected_6mo: 40,
      projected_12mo: 40,
      mean_age_years: 10,
      mean_mileage_km: 200_000,
      confidence_lower: 34,
      confidence_upper: 46,
    },
    {
      snapshot_date: "2026-04-01",
      marke: "VOLKSWAGEN",
      komercinis_pav: "GOLF",
      region_code: "KAU",
      part_id: 1,
      code: "oil_filter",
      name_en: "Oil filter",
      eligible_now: 20,
      projected_3mo: 20,
      projected_6mo: 20,
      projected_12mo: 20,
      mean_age_years: 12,
      mean_mileage_km: 220_000,
      confidence_lower: 17,
      confidence_upper: 23,
    },
  ],
}

beforeEach(() => {
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver
  installFetchMock()
})

afterEach(() => {
  fetchSpy?.mockRestore()
  vi.restoreAllMocks()
})

describe("Parts Forecast route — empty branch", () => {
  it("renders the byte-exact empty-state copy when /snapshots/latest 404s", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 404 })
    mountRoute(makeClient())
    await waitFor(() => {
      expect(screen.getByTestId("parts-empty-copy").textContent).toBe(PARTS_FORECAST_EMPTY_COPY)
    })
    // No /api/v1/parts/* fetches should have fired.
    expect(fetchedUrls.some((u) => u.includes("/api/v1/parts/"))).toBe(false)
  })
})

describe("Parts Forecast route — populated branch", () => {
  beforeEach(() => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockUrl("/api/v1/parts/demand/summary", { status: 200, body: SUMMARY_PAYLOAD })
    mockUrl("/api/v1/parts/demand", { status: 200, body: DEMAND_PAYLOAD })
    // Phase 4: the AI narrative panel fires its own fetch when the
    // dashboard mounts. Provide a friendly-fallback (503) by default so
    // the panel renders without needing a real Gemini fixture per test.
    mockUrl("/api/v1/parts/narrative", {
      status: 503,
      body: {
        detail: "AI narrative temporarily unavailable, dashboard data is still accurate",
      },
    })
  })

  it("renders the byte-exact header pattern when data is loaded", async () => {
    mountRoute(makeClient())
    await waitFor(() => {
      expect(screen.getByText(PARTS_FORECAST_HEADER("2026-04-01"))).toBeInTheDocument()
    })
  })

  it("mounts all 5 widgets (KPI tiles, top-15 bars, regional map, heatmap, AI panel)", async () => {
    mountRoute(makeClient())
    await waitFor(() => {
      expect(screen.getByTestId("kpi-total-fleet")).toBeInTheDocument()
    })
    expect(screen.getByTestId("widget-top15-parts")).toBeInTheDocument()
    expect(screen.getByTestId("widget-parts-regional-map")).toBeInTheDocument()
    expect(screen.getByTestId("widget-brand-part-heatmap")).toBeInTheDocument()
    expect(screen.getByTestId("widget-ai-narrative")).toBeInTheDocument()
  })

  it("supports the 3/6/12-month forecast-window toggle (REQ-13)", async () => {
    mountRoute(makeClient())
    await waitFor(() => {
      expect(screen.getByTestId("forecast-window-3mo")).toBeInTheDocument()
    })
    // Initial: 3mo selected.
    expect(screen.getByTestId("forecast-window-3mo").getAttribute("aria-selected")).toBe("true")
    // Click 6mo.
    fireEvent.click(screen.getByTestId("forecast-window-6mo"))
    await waitFor(() => {
      expect(screen.getByTestId("forecast-window-6mo").getAttribute("aria-selected")).toBe("true")
    })
    // Click 12mo.
    fireEvent.click(screen.getByTestId("forecast-window-12mo"))
    await waitFor(() => {
      expect(screen.getByTestId("forecast-window-12mo").getAttribute("aria-selected")).toBe("true")
    })
    // Phase 1: all three windows render the same data — chart is still mounted.
    expect(screen.getByTestId("widget-top15-parts")).toBeInTheDocument()
  })
})
