// T16 — Import Origins integration flow test (REQ-15).
//
// Mounts the production Import Origins dashboard inside a synthetic TanStack
// Router memory-history harness re-parenting the real `_layout` +
// `_layout/import-origins` routes. Exercises two end-to-end user-visible
// flows:
//
//   1. Happy-path render: pointer 200 + 6 stats 200 → byte-exact header,
//      every widget `data-testid`, the bloc donut renders 4 slices labelled
//      `Domestic` / `EU` / `Non-EU` / `Unknown`, no spinner, no error alert.
//   2. Empty path: pointer 404 → byte-exact empty-state copy and ZERO
//      `/api/v1/vehicles/stats/*` requests.
//
// File-naming: `-import-origins-flow.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is skipped
// during route generation (mirrors `-fleet-overview-flow.test.tsx` and
// `-age-mileage-flow.test.tsx`).
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` — matches the project's
// vitest + jsdom baseline (the `globalThis.fetch` spy is the convention
// adopted across the existing flow tests).
//
// Stream-reuse caveat: `Response` bodies are stream-backed and can only be
// read once, so reusing the same instance across multiple fetches surfaces
// as "body has already been consumed". The fetch mock therefore uses
// `mockImplementation(async () => buildResponse(...))` so each call gets
// a FRESH `Response` object (mirrors the sibling flow tests).
//
// jsdom + Recharts caveat: chart components use `<ResponsiveContainer
// width="100%" height={...}>` which computes dimensions via
// `getBoundingClientRect()` + global `ResizeObserver`. jsdom returns 0×0
// for both, so we install the same minimal polyfills used in
// `components/ImportOrigins/*.test.tsx` and `-fleet-overview-flow.test.tsx`.

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { screen, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as ImportOriginsRoute } from "./import-origins"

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

  const importOriginsChild = createRoute({
    getParentRoute: () => layout,
    path: "/import-origins",
    component: ImportOriginsRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([importOriginsChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures — realistic-shaped happy-path payloads matching backend wire
// shapes (REQ-1..REQ-6). Spec-T16 cardinality: ≥6 origins, ≥2 years,
// ≥3 counties × ≥3 origins, ≥4 brands, ≥4 origins for avg-age, all 4 bloc
// buckets.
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
  row_count: 20,
  imported_at: "2026-01-01T00:00:00Z",
}

// Top-5 globally-top origin codes, shared across the byYear / brand /
// county fixtures so the stable-key contract holds.
const TOP_ORIGINS_5: readonly string[] = ["DEU", "USA", "JPN", "GBR", "FRA"]

// ≥6 origins (REQ-1). Top-5 + LTU + Other + Unknown = 8.
const BY_ORIGIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { kilmes_salis_code: "DEU", count: 50 },
    { kilmes_salis_code: "USA", count: 30 },
    { kilmes_salis_code: "JPN", count: 20 },
    { kilmes_salis_code: "GBR", count: 15 },
    { kilmes_salis_code: "FRA", count: 10 },
    { kilmes_salis_code: "LTU", count: 8 },
    { kilmes_salis_code: "Other", count: 5 },
    { kilmes_salis_code: "Unknown", count: 2 },
  ],
}

// ≥2 years (REQ-2). 3 years × 6 stable keys (top-5 + Other).
const ORIGIN_BY_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  top_origins: [...TOP_ORIGINS_5],
  items: [
    { year: 2024, counts: { DEU: 10, USA: 5, JPN: 3, GBR: 2, FRA: 1, Other: 1 } },
    { year: 2025, counts: { DEU: 12, USA: 6, JPN: 4, GBR: 3, FRA: 2, Other: 2 } },
    { year: 2026, counts: { DEU: 15, USA: 8, JPN: 5, GBR: 4, FRA: 3, Other: 3 } },
  ],
}

// ≥3 counties × ≥3 origins (REQ-3). 3 counties × 3 origins = 9 cells; one
// (county, origin) pair is omitted to exercise the absence-as-zero path.
const ORIGIN_BY_COUNTY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU", "USA", "JPN"],
  counties: [
    { apskritis_code: "10", apskritis_description_en: "Vilnius County" },
    { apskritis_code: "20", apskritis_description_en: "Kaunas County" },
    { apskritis_code: "30", apskritis_description_en: "Klaipeda County" },
  ],
  items: [
    { apskritis_code: "10", kilmes_salis_code: "DEU", count: 12 },
    { apskritis_code: "10", kilmes_salis_code: "USA", count: 7 },
    { apskritis_code: "10", kilmes_salis_code: "JPN", count: 4 },
    { apskritis_code: "20", kilmes_salis_code: "DEU", count: 6 },
    { apskritis_code: "20", kilmes_salis_code: "USA", count: 3 },
    // (20, JPN) intentionally omitted — absence is zero.
    { apskritis_code: "30", kilmes_salis_code: "DEU", count: 2 },
    { apskritis_code: "30", kilmes_salis_code: "USA", count: 1 },
    { apskritis_code: "30", kilmes_salis_code: "JPN", count: 1 },
  ],
}

// ≥4 brands (REQ-4). 4 brands × 6 stable keys (top-5 + Other).
const BRAND_BY_ORIGIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  top_origins: [...TOP_ORIGINS_5],
  items: [
    {
      marke_code: "TOYOTA",
      total: 14,
      counts: { DEU: 0, USA: 4, JPN: 8, GBR: 1, FRA: 0, Other: 1 },
    },
    {
      marke_code: "VOLKSWAGEN",
      total: 12,
      counts: { DEU: 9, USA: 1, JPN: 0, GBR: 0, FRA: 1, Other: 1 },
    },
    {
      marke_code: "FORD",
      total: 9,
      counts: { DEU: 1, USA: 6, JPN: 0, GBR: 1, FRA: 0, Other: 1 },
    },
    {
      marke_code: "BMW",
      total: 7,
      counts: { DEU: 5, USA: 1, JPN: 0, GBR: 0, FRA: 0, Other: 1 },
    },
  ],
}

// ≥4 origins for avg-age (REQ-5). 5 origins, including a NULL avg-age to
// exercise the nullable-mean branch.
const AVG_AGE_BY_ORIGIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { kilmes_salis_code: "DEU", count: 50, avg_age_years: 12.4 },
    { kilmes_salis_code: "USA", count: 30, avg_age_years: 9.8 },
    { kilmes_salis_code: "JPN", count: 20, avg_age_years: 14.1 },
    { kilmes_salis_code: "GBR", count: 15, avg_age_years: 11.0 },
    { kilmes_salis_code: "FRA", count: 10, avg_age_years: null },
  ],
}

// All 4 bloc buckets in fixed order (REQ-6).
const ORIGIN_BLOC_BREAKDOWN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { bloc: "Domestic", count: 8 },
    { bloc: "EU", count: 60 },
    { bloc: "Non-EU", count: 50 },
    { bloc: "Unknown", count: 2 },
  ],
}

const BLOC_LABELS: readonly string[] = ["Domestic", "EU", "Non-EU", "Unknown"]

function mockAllStatsHappy() {
  mockUrl("/api/v1/vehicles/stats/by-origin", { status: 200, body: BY_ORIGIN_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/origin-by-year", {
    status: 200,
    body: ORIGIN_BY_YEAR_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/origin-by-county", {
    status: 200,
    body: ORIGIN_BY_COUNTY_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/brand-by-origin", {
    status: 200,
    body: BRAND_BY_ORIGIN_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/avg-age-by-origin", {
    status: 200,
    body: AVG_AGE_BY_ORIGIN_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/origin-bloc-breakdown", {
    status: 200,
    body: ORIGIN_BLOC_BREAKDOWN_PAYLOAD,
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

describe("Import Origins integration flow — T16", () => {
  it("renders byte-exact header, all 6 widget testids, and a 4-slice bloc donut with byte-exact slice labels on a happy-path mount", async () => {
    // REQ-15 happy-path: pointer 200 + 6 stats 200 → success branch.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/import-origins", queryClient })
    const { container } = renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Header byte-exact (REQ-10) — em-dash U+2014, NOT hyphen-minus.
    expect(
      await screen.findByText("Vehicle import origins — data as of 2026-01-01"),
    ).toBeInTheDocument()

    // All 6 chart wrapper data-testids present (T14 contract).
    for (const testId of [
      "chart-origin-bloc",
      "chart-origin-bar",
      "chart-origin-year",
      "chart-origin-county",
      "chart-brand-origin",
      "chart-avg-age",
    ]) {
      expect(await screen.findByTestId(testId)).toBeInTheDocument()
    }

    // Bloc donut renders exactly 4 slices (REQ-6: fixed Domestic / EU /
    // Non-EU / Unknown).
    const sectors = container.querySelectorAll(".recharts-pie-sector")
    expect(sectors).toHaveLength(4)

    // Byte-exact slice labels surface in the DOM (legend below the pie).
    // Scope the lookup to the bloc-donut container — `Unknown` ALSO appears
    // as a `<XAxis>` tick on the OriginBar chart (REQ-1's `Unknown` rollup),
    // so a global `getByText` would trip on the duplicate. The spec asks
    // that the labels be PRESENT in the DOM — we just narrow the search
    // surface to the bloc widget so the assertion stays unambiguous.
    const blocChartWrapper = screen.getByTestId("chart-origin-bloc")
    for (const label of BLOC_LABELS) {
      expect(within(blocChartWrapper).getByText(label)).toBeInTheDocument()
    }

    // No spinner: the loading branch is gone after fetches resolve.
    expect(screen.queryByLabelText("Loading import-origins dashboard")).toBeNull()

    // No error alert: the error branch is not active.
    expect(screen.queryByText("Failed to load import-origins data.")).toBeNull()
  })

  it("renders the byte-exact empty-state copy and DOES NOT issue any /stats/* requests when /snapshots/latest returns 404", async () => {
    // REQ-9: pointer 404 → empty state. The 6 stats endpoints must NOT be
    // called.
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any /stats/* fetch trips a 500 mock — the assertion at
    // the end re-checks `fetchedUrls`, so even if the implementation
    // regresses we'd still see the failed assertion (not a "body
    // consumed" error).
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, {
      status: 500,
      body: { detail: "stats endpoint should not have been called" },
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/import-origins", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Empty-state copy is byte-exact (REQ-9 frozen UI string).
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No /stats/* fetch was ever issued — REQ-9 acceptance: pointer 404
    // short-circuits the fan-out across all 6 endpoints.
    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
  })
})
