// T09 — Fuel & Emissions route shell state-machine tests.
//
// Test file is prefixed with `-` so TanStack Router's vite plugin (default
// `routeFileIgnorePrefix: "-"`) skips it during route generation (same
// convention `-index.test.tsx` and `-settings.test.tsx` use).
//
// Coverage:
//   - REQ-9 empty state: `/snapshots/latest` 404 -> byte-exact empty-state
//     copy + NO `/stats/*` requests are issued (including the sibling-owned
//     `/by-emission-standard`).
//   - REQ-12 loading state: any pending query -> single `<Spinner>` with the
//     byte-exact `aria-label="Loading dashboard data"`.
//   - REQ-13 error state: any non-empty error -> byte-exact
//     `Failed to load dashboard data.` + Retry button. Clicking Retry calls
//     `queryClient.invalidateQueries({ queryKey: ["vehicles", "stats"] })`.
//   - REQ-10 header byte-exact: `Fuel & emissions — data as of 2026-01-01`
//     (em-dash U+2014, NOT a hyphen-minus).
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` — the project's vitest
// config + jsdom environment expose `fetch` on `globalThis` (matches the
// convention used by `-index.test.tsx`).

import { QueryClient } from "@tanstack/react-query"
import {
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import type { ReactElement } from "react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FuelEmissionsPage } from "./fuel-emissions"

// ---------------------------------------------------------------------------
// Router shim — wraps a child node in a minimal memory router so the
// production component (which now calls `useSearch({strict: false})` +
// `useNavigate()` for the `?include_unknown=true` toggle wiring) can be
// rendered in isolation without spinning up the full `_layout` harness.
// ---------------------------------------------------------------------------

function withRouter(node: ReactElement): ReactElement {
  const rootRoute = createRootRoute({ component: () => node })
  const indexRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/",
    component: () => node,
  })
  const router = createRouter({
    routeTree: rootRoute.addChildren([indexRoute]),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  })
  return <RouterProvider router={router} />
}

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer (charts render inside the
// happy-path test so we need the same polyfill set used by the per-component
// FuelEmissions tests).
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
      // Never resolves — keeps the query in `isLoading` state forever.
      return await new Promise<Response>(() => {})
    }
    return buildResponse(route.spec)
  })
}

function mockUrl(urlSuffix: string, spec: MockResponseSpec) {
  routes.push({
    match: (url: string) => url.endsWith(urlSuffix),
    spec,
  })
}

function mockUrlMatch(matcher: RegExp, spec: MockResponseSpec) {
  routes.push({
    match: (url: string) => matcher.test(url),
    spec,
  })
}

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

// Primed currentUser fixture — auth-1 keeps the layout's `useAuth`
// happy without firing `/users/me` mid-test.
const PRIMED_USER = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

// ---------------------------------------------------------------------------
// Happy-path payloads — each covers ≥3 buckets per dimension where applicable.
// ---------------------------------------------------------------------------

const SNAPSHOT_PAYLOAD = {
  snapshot_date: "2026-01-01",
  row_count: 12,
  imported_at: "2026-01-01T00:00:00Z",
}

const BY_FUEL_DETAIL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { degalai_code: "Dyzelinas", degalai_description_en: "Diesel", count: 5 },
    { degalai_code: "Benzinas", degalai_description_en: "Petrol", count: 4 },
    { degalai_code: "Unknown", degalai_description_en: null, count: 3 },
  ],
}

const EV_ADOPTION_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { year: 2018, bev_count: 0, hybrid_count: 1 },
    { year: 2019, bev_count: 0, hybrid_count: 0 },
    { year: 2020, bev_count: 1, hybrid_count: 0 },
    { year: 2021, bev_count: 1, hybrid_count: 1 },
  ],
}

const BY_EMISSION_STANDARD_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { emission_standard: "Euro 1", count: 0 },
    { emission_standard: "Euro 2", count: 0 },
    { emission_standard: "Euro 3", count: 1 },
    { emission_standard: "Euro 4", count: 2 },
    { emission_standard: "Euro 5", count: 4 },
    { emission_standard: "Euro 6", count: 3 },
    { emission_standard: "Other", count: 0 },
    { emission_standard: "Unknown", count: 2 },
  ],
}

const CO2_DISTRIBUTION_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { bin_label: "0–19", bin_lower: 0, bin_upper: 19, count: 0 },
    { bin_label: "20–39", bin_lower: 20, bin_upper: 39, count: 0 },
    { bin_label: "40–59", bin_lower: 40, bin_upper: 59, count: 0 },
    { bin_label: "60–79", bin_lower: 60, bin_upper: 79, count: 0 },
    { bin_label: "80–99", bin_lower: 80, bin_upper: 99, count: 1 },
    { bin_label: "100–119", bin_lower: 100, bin_upper: 119, count: 0 },
    { bin_label: "120–139", bin_lower: 120, bin_upper: 139, count: 2 },
    { bin_label: "140–159", bin_lower: 140, bin_upper: 159, count: 1 },
    { bin_label: "160–179", bin_lower: 160, bin_upper: 179, count: 2 },
    { bin_label: "180–199", bin_lower: 180, bin_upper: 199, count: 0 },
    { bin_label: "200–219", bin_lower: 200, bin_upper: 219, count: 1 },
    { bin_label: "220–239", bin_lower: 220, bin_upper: 239, count: 0 },
    { bin_label: "240–259", bin_lower: 240, bin_upper: 259, count: 1 },
    { bin_label: "260–279", bin_lower: 260, bin_upper: 279, count: 0 },
    { bin_label: "280–299", bin_lower: 280, bin_upper: 299, count: 0 },
    { bin_label: "300–319", bin_lower: 300, bin_upper: 319, count: 0 },
    { bin_label: "320–339", bin_lower: 320, bin_upper: 339, count: 0 },
    { bin_label: "340–359", bin_lower: 340, bin_upper: 359, count: 0 },
    { bin_label: "360–379", bin_lower: 360, bin_upper: 379, count: 0 },
    { bin_label: "380–399", bin_lower: 380, bin_upper: 399, count: 0 },
    { bin_label: "400+", bin_lower: 400, bin_upper: null, count: 1 },
    { bin_label: "Unknown", bin_lower: null, bin_upper: null, count: 3 },
  ],
}

const CO2_BY_COUNTY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    {
      apskritis_code: "KAU",
      apskritis_description_en: "Kaunas county",
      avg_co2_g_per_km: 211.25,
      vehicle_count: 4,
    },
    {
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius county",
      avg_co2_g_per_km: 168.0,
      vehicle_count: 5,
    },
  ],
}

const EURO_BY_FUEL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { emission_standard: "Euro 1", degalai_code: "Dyzelinas", count: 0 },
    { emission_standard: "Euro 2", degalai_code: "Dyzelinas", count: 0 },
    { emission_standard: "Euro 3", degalai_code: "Dyzelinas", count: 1 },
    { emission_standard: "Euro 4", degalai_code: "Dyzelinas", count: 1 },
    { emission_standard: "Euro 5", degalai_code: "Dyzelinas", count: 2 },
    { emission_standard: "Euro 6", degalai_code: "Dyzelinas", count: 1 },
    { emission_standard: "Other", degalai_code: "Dyzelinas", count: 0 },
    { emission_standard: "Unknown", degalai_code: "Dyzelinas", count: 0 },
    { emission_standard: "Euro 1", degalai_code: "Benzinas", count: 0 },
    { emission_standard: "Euro 2", degalai_code: "Benzinas", count: 0 },
    { emission_standard: "Euro 3", degalai_code: "Benzinas", count: 0 },
    { emission_standard: "Euro 4", degalai_code: "Benzinas", count: 1 },
    { emission_standard: "Euro 5", degalai_code: "Benzinas", count: 2 },
    { emission_standard: "Euro 6", degalai_code: "Benzinas", count: 1 },
    { emission_standard: "Other", degalai_code: "Benzinas", count: 0 },
    { emission_standard: "Unknown", degalai_code: "Benzinas", count: 0 },
  ],
}

const CO2_TOTAL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  total_co2_g_per_km: 1520,
  total_co2_tonnes_per_km: 0.0,
  active_vehicle_count: 11,
  covered_vehicle_count: 8,
}

function mockAllStatsHappy() {
  mockUrl("/api/v1/vehicles/stats/by-fuel-detail", {
    status: 200,
    body: BY_FUEL_DETAIL_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/ev-adoption-by-year", {
    status: 200,
    body: EV_ADOPTION_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/by-emission-standard", {
    status: 200,
    body: BY_EMISSION_STANDARD_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/co2-distribution", {
    status: 200,
    body: CO2_DISTRIBUTION_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/co2-by-county", {
    status: 200,
    body: CO2_BY_COUNTY_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/euro-by-fuel", {
    status: 200,
    body: EURO_BY_FUEL_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/co2-total", {
    status: 200,
    body: CO2_TOTAL_PAYLOAD,
  })
}

beforeEach(() => {
  // Recharts polyfills (only matter for the happy-path test, but installing
  // unconditionally keeps the test fixture uniform).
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

describe("FuelEmissionsPage (/_layout/fuel-emissions) — T09", () => {
  it("renders the byte-exact empty-state copy when /snapshots/latest returns 404 and does NOT fan out /stats/*", async () => {
    // REQ-9: pointer 404 -> empty state. The 7 stats endpoints (6 owned +
    // sibling /by-emission-standard) must NOT be called.
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any /stats/* fetch is unexpected and would throw.
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, {
      status: 500,
      body: { detail: "stats endpoint should not have been called" },
    })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(withRouter(<FuelEmissionsPage />), { queryClient })

    // Empty-state copy is byte-exact.
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No /stats/* fetch was issued — including the sibling-owned
    // /by-emission-standard.
    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
  })

  it("renders a single Chakra Spinner with byte-exact aria-label `Loading dashboard data` while queries are pending", async () => {
    // REQ-12: pointer pending -> spinner with the frozen aria-label.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, pending: true })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(withRouter(<FuelEmissionsPage />), { queryClient })

    expect(await screen.findByLabelText("Loading dashboard data")).toBeInTheDocument()
  })

  it("renders the byte-exact error copy + Retry button when a /stats/* fetch fails, and Retry invalidates the ['vehicles','stats'] prefix", async () => {
    // REQ-13: /snapshots/latest 200 + one /stats/* 500 -> error alert +
    // Retry button. The Retry button invalidates the shared prefix
    // ["vehicles", "stats"] so all 7 stats queries refetch in one shot.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    // by-fuel-detail intentionally 500s; rest happy
    mockUrl("/api/v1/vehicles/stats/by-fuel-detail", { status: 500, body: { detail: "boom" } })
    mockUrl("/api/v1/vehicles/stats/ev-adoption-by-year", {
      status: 200,
      body: EV_ADOPTION_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/by-emission-standard", {
      status: 200,
      body: BY_EMISSION_STANDARD_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/co2-distribution", {
      status: 200,
      body: CO2_DISTRIBUTION_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/co2-by-county", {
      status: 200,
      body: CO2_BY_COUNTY_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/euro-by-fuel", {
      status: 200,
      body: EURO_BY_FUEL_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/co2-total", { status: 200, body: CO2_TOTAL_PAYLOAD })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries")

    renderWithProviders(withRouter(<FuelEmissionsPage />), { queryClient })

    expect(await screen.findByText("Failed to load dashboard data.")).toBeInTheDocument()

    const retryButton = await screen.findByRole("button", { name: "Retry" })

    // Reset URL trace so we can assert all 6 owned + sibling get re-fetched.
    const urlsBeforeRetry = fetchedUrls.length
    fireEvent.click(retryButton)

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled()
    })

    // At least one invalidate call uses the prefix ['vehicles', 'stats'].
    const matchingCalls = invalidateSpy.mock.calls.filter((call) => {
      const arg = call[0] as { queryKey?: readonly unknown[] } | undefined
      const key = arg?.queryKey
      return Array.isArray(key) && key[0] === "vehicles" && key[1] === "stats"
    })
    expect(matchingCalls.length).toBeGreaterThanOrEqual(1)

    // Retry should have re-fired the 6 owned + sibling /stats/* queries.
    await waitFor(() => {
      const after = fetchedUrls.slice(urlsBeforeRetry)
      const ownedAndSibling = [
        "/api/v1/vehicles/stats/by-fuel-detail",
        "/api/v1/vehicles/stats/ev-adoption-by-year",
        "/api/v1/vehicles/stats/by-emission-standard",
        "/api/v1/vehicles/stats/co2-distribution",
        "/api/v1/vehicles/stats/co2-by-county",
        "/api/v1/vehicles/stats/euro-by-fuel",
        "/api/v1/vehicles/stats/co2-total",
      ]
      for (const suffix of ownedAndSibling) {
        expect(after.some((u) => u.endsWith(suffix))).toBe(true)
      }
    })
  })

  it("renders the byte-exact header pattern `Fuel & emissions — data as of 2026-01-01` on success", async () => {
    // REQ-10: pointer + 7 stats happy-path -> header rendered with em-dash
    // (U+2014) and the snapshot date interpolated.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(withRouter(<FuelEmissionsPage />), { queryClient })

    expect(await screen.findByText("Fuel & emissions — data as of 2026-01-01")).toBeInTheDocument()
  })

  it("issues exactly 8 fetches on a successful render (1 pointer + 7 stats)", async () => {
    // The 7 stats fan-out = 6 owned by this spec + 1 sibling-owned
    // /by-emission-standard.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(withRouter(<FuelEmissionsPage />), { queryClient })

    await screen.findByText("Fuel & emissions — data as of 2026-01-01")

    await waitFor(() => {
      expect(fetchedUrls.length).toBe(8)
    })

    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/snapshots/latest"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-fuel-detail"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/ev-adoption-by-year"))).toBe(
      true,
    )
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-emission-standard"))).toBe(
      true,
    )
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/co2-distribution"))).toBe(
      true,
    )
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/co2-by-county"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/euro-by-fuel"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/co2-total"))).toBe(true)
  })

  it("renders the Total CO₂ card and all 6 chart containers on a successful happy-path render", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(withRouter(<FuelEmissionsPage />), { queryClient })

    // Wait for header to know success branch rendered.
    await screen.findByText("Fuel & emissions — data as of 2026-01-01")

    expect(await screen.findByTestId("card-total-co2")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-fuel-detail")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-ev-adoption")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-emission-standard")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-co2-distribution")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-co2-by-county")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-euro-by-fuel")).toBeInTheDocument()
  })
})
