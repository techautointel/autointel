// T11 — Fuel & Emissions integration flow test.
//
// Mounts the production Fuel & Emissions dashboard inside a synthetic
// TanStack Router memory-history harness re-parenting the real `_layout`
// + `_layout/fuel-emissions` routes. Exercises the spec's two end-to-end
// user-visible flows in one file:
//
//   1. Populated happy path — pointer 200 + 7 stats 200 (6 owned + sibling
//      `/by-emission-standard`) → byte-exact header, Total CO₂ card, all 6
//      chart containers, no spinner, no error alert. Sibling fetch URL +
//      8 byte-exact Euro labels asserted.
//   2. Empty path — pointer 404 → byte-exact empty-state copy and ZERO
//      `/stats/*` requests (including the sibling `/by-emission-standard`).
//
// File-naming: `-fuel-emissions-flow.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is skipped
// during route generation (same convention `-fleet-overview-flow.test.tsx`
// uses).
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` — matches the project's
// vitest + jsdom baseline (the `globalThis.fetch` spy is the convention
// adopted across the existing flow tests).
//
// Stream-reuse caveat: `Response` bodies are stream-backed and can only be
// read once, so reusing the same instance across multiple fetches surfaces
// as "body has already been consumed". The fetch mock therefore uses
// `mockImplementation(async () => buildResponse(...))` so each call gets
// a FRESH `Response` object (mirrors `-fleet-overview-flow.test.tsx`).
//
// jsdom + Recharts caveat: chart components use
// `<ResponsiveContainer width="100%" height={...}>`, which computes its
// child chart dimensions via `getBoundingClientRect()` + global
// `ResizeObserver`. jsdom returns 0×0 for both, so we install the same
// minimal polyfills used in `components/FuelEmissions/*.test.tsx` and
// `-fleet-overview-flow.test.tsx`.

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as FuelEmissionsRoute } from "./fuel-emissions"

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

// ---------------------------------------------------------------------------
// Router harness — re-parents the production routes onto a synthetic root.
// Mirrors `-fleet-overview-flow.test.tsx`'s pattern.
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

  const fuelEmissionsChild = createRoute({
    getParentRoute: () => layout,
    path: "/fuel-emissions",
    component: FuelEmissionsRoute.options.component,
    validateSearch: FuelEmissionsRoute.options.validateSearch,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([fuelEmissionsChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures — realistic-shaped happy-path payloads. The 22-bin CO₂ histogram
// + 8-Euro-per-fuel pivot are pinned byte-exact (the chart components rely
// on the fixed bucket order to render stable axes).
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

// Sibling-owned 8-bucket Euro payload — fixed order, byte-exact labels.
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

// 22-bin fixed-order CO₂ histogram payload (matches the backend's
// `CO2_BIN_LABELS` tuple — see `backend/app/modules/vehicles/stats.py`).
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

// 8-Euro x 2-fuel = 16-cell Euro × Fuel pivot in fixed sibling-owned order.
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
  total_co2_tonnes_per_km: 1.52,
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
  vi.restoreAllMocks()

  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Fuel & Emissions integration flow — T11", () => {
  it("renders header + Total CO₂ card + all 6 chart containers + 8 byte-exact Euro labels on a happy-path mount", async () => {
    // REQ-9 + REQ-10 + REQ-11: pointer 200 + 7 stats 200 → success branch.
    // The 7 stats fan-out = 6 owned by this spec + 1 sibling-owned
    // /by-emission-standard.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    // Prime the currentUser cache so the layout guard's `ensureQueryData` is
    // a no-op (cached fresh data, staleTime=30s) and `useAuth` doesn't fire
    // a `/users/me` fetch — we only want to assert on dashboard-side fetches.
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fuel-emissions", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Header byte-exact (REQ-10): the em-dash U+2014 is the byte-frozen
    // separator between "Fuel & emissions" and "data as of …".
    expect(await screen.findByText("Fuel & emissions — data as of 2026-01-01")).toBeInTheDocument()

    // TotalCo2Card present (REQ-6): byte-exact title + value formatted
    // `{x.xx} t/km` + byte-exact disclaimer + coverage subtext.
    expect(await screen.findByTestId("card-total-co2")).toBeInTheDocument()
    expect(await screen.findByText("Total fleet CO₂ proxy")).toBeInTheDocument()
    expect(await screen.findByText("1.52 t/km")).toBeInTheDocument()
    expect(
      await screen.findByText(
        "Per-km proxy only — sum of catalogue CO₂ across active vehicles. Not actual emitted CO₂; we do not have annual mileage data.",
      ),
    ).toBeInTheDocument()
    expect(
      await screen.findByText("Based on 8 of 11 active vehicles with catalogue CO₂."),
    ).toBeInTheDocument()

    // All 6 chart containers present (REQ-10): each chart's `Card.Root`
    // carries a `data-testid="chart-<dim>"` attribute.
    expect(await screen.findByTestId("chart-fuel-detail")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-ev-adoption")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-emission-standard")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-co2-distribution")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-co2-by-county")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-euro-by-fuel")).toBeInTheDocument()

    // Widget #3 (REQ-11): the sibling-owned `/by-emission-standard` URL
    // was fetched, and the rendered DOM contains all 8 byte-exact Euro
    // labels. Recharts renders bar names on `<path name=...>` elements
    // (jsdom-portable approach used by the per-component test in T08).
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-emission-standard"))).toBe(
      true,
    )

    const expectedEuroLabels = [
      "Euro 1",
      "Euro 2",
      "Euro 3",
      "Euro 4",
      "Euro 5",
      "Euro 6",
      "Other",
      "Unknown",
    ]
    await waitFor(() => {
      const card = screen.getByTestId("chart-emission-standard")
      const barPaths = Array.from(card.querySelectorAll<SVGPathElement>("path[name]"))
      const names = barPaths.map((p) => p.getAttribute("name"))
      for (const label of expectedEuroLabels) {
        expect(names).toContain(label)
      }
    })

    // No spinner: the loading branch is gone after fetches resolve.
    expect(screen.queryByLabelText("Loading dashboard data")).toBeNull()

    // No error alert: the error branch is not active.
    expect(screen.queryByText("Failed to load dashboard data.")).toBeNull()
  })

  it("renders the byte-exact empty-state copy and DOES NOT issue any /stats/* requests when /snapshots/latest returns 404", async () => {
    // REQ-9: pointer 404 → empty state. NONE of the 7 stats endpoints
    // (6 owned + sibling /by-emission-standard) must be called.
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any /stats/* fetch trips a 500 mock — the assertion at
    // the end re-checks `fetchedUrls`, so even if the implementation
    // regresses we'd see a clear failure (not a "no mock route" throw).
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, {
      status: 500,
      body: { detail: "stats endpoint should not have been called" },
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fuel-emissions", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Empty-state copy is byte-exact (frozen UI string per spec).
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No /stats/* fetch was ever issued — pointer 404 short-circuits the
    // 7-query fan-out (REQ-9 acceptance), INCLUDING the sibling-owned
    // /by-emission-standard.
    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-emission-standard"))).toBe(
      false,
    )
  })

  // -------------------------------------------------------------------------
  // polish-fuel-emissions REQ-1 / REQ-2 / REQ-7 — Unknown toggle flow.
  //
  // Asserts in one shot:
  //   * Default mount (no search): toggle visible with byte-exact label
  //     "Include unknown buckets", unchecked, and FuelDetail's `Unknown`
  //     bar is NOT rendered.
  //   * Hard-load with `?include_unknown=true`: toggle starts checked and
  //     the FuelDetail `Unknown` bar IS rendered (REQ-6 + REQ-7).
  //   * Click to toggle ON from default: toggle becomes checked and the
  //     FuelDetail `Unknown` bar appears (proves URL-driven filter wiring
  //     end-to-end without inspecting `window.location` directly).
  // -------------------------------------------------------------------------
  it("hides Unknown FuelDetail bar by default and reveals it after the toggle is turned ON", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fuel-emissions", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Toggle is rendered with the byte-exact label and starts unchecked.
    const toggle = (await screen.findByLabelText("Include unknown buckets")) as HTMLInputElement
    expect(toggle.checked).toBe(false)

    // Default state: FuelDetail's `Unknown` row is filtered out — the
    // chart's bars come from rows with `degalai_description_en` set
    // (`Diesel`, `Petrol`); the `Unknown` row in `BY_FUEL_DETAIL_PAYLOAD`
    // has `degalai_description_en: null` and `degalai_code: "Unknown"`,
    // so excluding it yields exactly 2 bars on the FuelDetail card.
    await waitFor(() => {
      const card = screen.getByTestId("chart-fuel-detail")
      const bars = card.querySelectorAll(".recharts-bar-rectangle")
      expect(bars.length).toBe(2)
    })

    // Click the toggle ON. The route navigates to
    // `/fuel-emissions?include_unknown=true`; the FuelDetail chart now
    // renders all 3 rows including the `Unknown` bar.
    fireEvent.click(toggle)

    await waitFor(() => {
      const card = screen.getByTestId("chart-fuel-detail")
      const bars = card.querySelectorAll(".recharts-bar-rectangle")
      expect(bars.length).toBe(3)
    })
    expect(toggle.checked).toBe(true)
  })

  it("starts the toggle checked and renders the Unknown bar on hard-load with ?include_unknown=true", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({
      initialPath: "/fuel-emissions?include_unknown=true",
      queryClient,
    })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const toggle = (await screen.findByLabelText("Include unknown buckets")) as HTMLInputElement
    await waitFor(() => {
      expect(toggle.checked).toBe(true)
    })

    // All 3 FuelDetail rows render (Diesel + Petrol + Unknown).
    await waitFor(() => {
      const card = screen.getByTestId("chart-fuel-detail")
      const bars = card.querySelectorAll(".recharts-bar-rectangle")
      expect(bars.length).toBe(3)
    })
  })
})
