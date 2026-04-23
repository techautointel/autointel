// T08 — Fleet Overview integration flow test.
//
// Mounts the production Fleet Overview dashboard inside a synthetic TanStack
// Router memory-history harness re-parenting the real `_layout` + `_layout/`
// routes. Exercises the spec's three end-to-end user-visible flows in one
// file:
//
//   1. Happy-path render (REQ-9 / REQ-10 / REQ-11): pointer 200 + 6 stats
//      200 → header byte-exact + totals card + all 5 chart containers.
//   2. Empty-state path (REQ-9): pointer 404 → friendly empty-state copy and
//      ZERO `/stats/*` requests.
//   3. Loading-to-loaded transition (REQ-11): spinner with the byte-exact
//      `Loading dashboard data` aria-label is in the DOM until fetches
//      resolve, then disappears with the dashboard rendering.
//   4. Error-to-recovery via Retry (REQ-12): all stats fetches fail → byte-
//      exact error copy + Retry button. Click Retry → second attempt
//      succeeds → dashboard renders.
//
// File-naming: `-fleet-overview-flow.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is skipped
// during route generation (same convention `-settings-flow.test.tsx` and
// `-index.test.tsx` use). The `.test.tsx` suffix already means vitest
// discovers it.
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` (NOT `global.fetch`) — the
// project's vitest config + jsdom environment expose `fetch` on `globalThis`,
// matching the baseline-fix the orchestrator landed before T05.
//
// Stream-reuse caveat: `Response` bodies are stream-backed and can only be
// read once, so reusing the same instance across multiple fetches would
// surface as "body has already been consumed" → react-query treats it as a
// network error → the dashboard flips to its error state mid-flow. The
// fetch mock therefore uses `mockImplementation(async () => buildResponse(...))`
// so each call gets a FRESH `Response` object (mirrors
// `DataTable.flow.test.tsx`).
//
// jsdom + Recharts caveat: the chart components use
// `<ResponsiveContainer width="100%" height={300}>`, which computes its
// child chart dimensions via `getBoundingClientRect()` + global
// `ResizeObserver`. jsdom returns 0×0 for both, so we install the same
// minimal polyfills used in `components/FleetOverview/*.test.tsx`.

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
import { Route as IndexRoute } from "./index"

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
      // Never resolves — keeps the query in `isLoading` state forever.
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
// Mirrors `-settings-flow.test.tsx`'s pattern.
// ---------------------------------------------------------------------------

function freshQueryClient(): QueryClient {
  // The dashboard's `*QueryOptions()` factories specify their own retry
  // predicate that retries generic errors up to 3 times — the per-query
  // `retry` overrides the queryClient default. To keep the error-state
  // test fast we collapse the backoff to zero via `retryDelay: 0`.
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

  const indexChild = createRoute({
    getParentRoute: () => layout,
    path: "/",
    component: IndexRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([indexChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures — realistic-shaped happy-path payloads (≥3 buckets per dimension
// so charts render multiple bars).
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
  row_count: 50,
  imported_at: "2026-01-01T00:00:00Z",
}

const TOTAL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  total_active: 42,
  total_deregistered: 8,
  total: 50,
}

const BY_CATEGORY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { kategorija_klase_code: "M1", kategorija_klase_description_en: null, count: 30 },
    { kategorija_klase_code: "N1", kategorija_klase_description_en: null, count: 12 },
    { kategorija_klase_code: "L3", kategorija_klase_description_en: null, count: 8 },
  ],
}

// fuel-category-derivation REQ-5: backend now returns 8 fixed-order
// fuel_category buckets (NOT raw DEGALAI codes). Zero-count buckets are
// included so the chart renders a stable 8-slot layout.
const BY_FUEL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { fuel_category: "no_engine", fuel_category_description_en: "No engine (trailer)", count: 0 },
    { fuel_category: "electric", fuel_category_description_en: "Pure electric", count: 7 },
    { fuel_category: "hybrid", fuel_category_description_en: "Hybrid", count: 0 },
    { fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 28 },
    { fuel_category: "petrol", fuel_category_description_en: "Petrol", count: 15 },
    { fuel_category: "petrol_gas", fuel_category_description_en: "Petrol / gas", count: 0 },
    {
      fuel_category: "ice_unspecified",
      fuel_category_description_en: "ICE — fuel unspecified",
      count: 0,
    },
    { fuel_category: "unknown", fuel_category_description_en: "Unknown", count: 0 },
  ],
}

const BY_OWNER_TYPE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { vald_tipas_code: "Fizinis", count: 40 },
    { vald_tipas_code: "Juridinis", count: 10 },
  ],
}

const BY_COUNTY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { apskritis_code: "VIL", apskritis_description_en: null, count: 25 },
    { apskritis_code: "KAU", apskritis_description_en: null, count: 15 },
    { apskritis_code: "KLA", apskritis_description_en: null, count: 10 },
  ],
}

const BY_AGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { age_bucket: "<3 yrs", count: 5 },
    { age_bucket: "3-5", count: 12 },
    { age_bucket: "6-10", count: 20 },
    { age_bucket: "11-15", count: 8 },
    { age_bucket: "16-20", count: 3 },
    { age_bucket: ">20", count: 2 },
    { age_bucket: "unknown", count: 0 },
  ],
}

// T07: 2 new stats payloads — fixed bucket order with at least one non-zero
// per bucket OR explicit `count: 0` (mirrors the backend shape).
const BY_POWERTRAIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { powertrain: "BEV", count: 4 },
    { powertrain: "Hybrid", count: 6 },
    { powertrain: "ICE", count: 38 },
    { powertrain: "Unknown", count: 2 },
  ],
}

const BY_EMISSION_STANDARD_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { emission_standard: "Euro 1", count: 1 },
    { emission_standard: "Euro 2", count: 2 },
    { emission_standard: "Euro 3", count: 5 },
    { emission_standard: "Euro 4", count: 10 },
    { emission_standard: "Euro 5", count: 15 },
    { emission_standard: "Euro 6", count: 12 },
    { emission_standard: "Other", count: 3 },
    { emission_standard: "Unknown", count: 2 },
  ],
}

// feature-fleet-overview-trends T09: 2 new stats payloads. Monthly
// registrations is always 24 chronologically-ordered entries; top-brands
// KPI is up to 11 entries (top-10 + Other).
const REGISTRATIONS_BY_MONTH_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: Array.from({ length: 24 }, (_, i) => {
    const total = 2026 * 12 + (1 - 1) - 23 + i
    const y = Math.floor(total / 12)
    const m = (total % 12) + 1
    return {
      month: `${y.toString().padStart(4, "0")}-${m.toString().padStart(2, "0")}`,
      count: i % 4 === 0 ? 0 : 50 + i,
    }
  }),
}

const TOP_BRANDS_KPI_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 130 },
    { brand: "AUDI", count: 110 },
    { brand: "TOYOTA", count: 95 },
    { brand: "TESLA", count: 80 },
    { brand: "VOLVO", count: 70 },
    { brand: "MERCEDES", count: 65 },
    { brand: "PEUGEOT", count: 50 },
    { brand: "FORD", count: 40 },
    { brand: "RENAULT", count: 35 },
    { brand: "OPEL", count: 30 },
    { brand: "Other", count: 90 },
  ],
}

function mockAllStatsHappy() {
  mockUrl("/api/v1/vehicles/stats/total", { status: 200, body: TOTAL_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-category", { status: 200, body: BY_CATEGORY_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-owner-type", { status: 200, body: BY_OWNER_TYPE_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-county", { status: 200, body: BY_COUNTY_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-age", { status: 200, body: BY_AGE_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-powertrain", { status: 200, body: BY_POWERTRAIN_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/by-emission-standard", {
    status: 200,
    body: BY_EMISSION_STANDARD_PAYLOAD,
  })
  // T09: 2 new endpoints. Top-brands KPI uses `?limit=10` so we use a
  // regex matcher that accepts the query string variant.
  mockUrl("/api/v1/vehicles/stats/registrations-by-month", {
    status: 200,
    body: REGISTRATIONS_BY_MONTH_PAYLOAD,
  })
  mockUrlMatch(/\/api\/v1\/vehicles\/stats\/top-brands(\?.*)?$/, {
    status: 200,
    body: TOP_BRANDS_KPI_PAYLOAD,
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

describe("Fleet Overview integration flow — T08", () => {
  it("renders header + totals card + all 7 chart containers + sidebar entry on a happy-path mount", async () => {
    // REQ-9 + REQ-10 + REQ-11: pointer 200 + 8 stats 200 → success branch.
    // T07 expands the fan-out from 6 to 8 stats endpoints by adding
    // /stats/by-powertrain and /stats/by-emission-standard.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    // Prime the currentUser cache so the layout guard's `ensureQueryData` is
    // a no-op (cached fresh data, staleTime=30s) and `useAuth` doesn't fire
    // a `/users/me` fetch — we only want to assert on dashboard-side fetches.
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Header byte-exact (REQ-10) — the em-dash U+2014 is the byte-frozen
    // separator. Use `findByText` so we wait for the success branch.
    expect(
      await screen.findByText("Lithuanian vehicle fleet — data as of 2026-01-01"),
    ).toBeInTheDocument()

    // Totals card (REQ-10): `total_active` rendered prominently.
    expect(await screen.findByText("42")).toBeInTheDocument()
    expect(await screen.findByText(/Active/)).toBeInTheDocument()
    expect(await screen.findByText(/Deregistered/)).toBeInTheDocument()
    expect(await screen.findByText(/Total/)).toBeInTheDocument()

    // All 7 chart containers present (REQ-10 + T07 emissions widgets): each
    // chart's `Card.Root` carries a `data-testid="chart-<dim>"` attribute.
    expect(await screen.findByTestId("chart-category")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-fuel")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-owner-type")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-county")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-age")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-powertrain")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-emission-standard")).toBeInTheDocument()
    // T09 — 2 new trends widgets render full-width above the chart grid.
    expect(await screen.findByTestId("chart-monthly-registrations")).toBeInTheDocument()
    expect(await screen.findByTestId("chart-top-brands-kpi")).toBeInTheDocument()
    // Both new endpoints fired during the happy-path mount.
    expect(
      fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/registrations-by-month")),
    ).toBe(true)
    expect(
      fetchedUrls.some((u) => /\/api\/v1\/vehicles\/stats\/top-brands\?limit=10$/.test(u)),
    ).toBe(true)

    // No spinner (REQ-11): the loading branch is gone after fetches resolve.
    expect(screen.queryByLabelText("Loading dashboard data")).toBeNull()

    // No error alert (REQ-12): the error branch is not active.
    expect(screen.queryByText("Failed to load dashboard data.")).toBeNull()

    // Sidebar shows the renamed entry (T07). The Sidebar root uses
    // `display={{ base: 'none', md: 'flex' }}` which jsdom resolves to
    // `display: none`, removing descendants from the accessibility tree.
    // `{ hidden: true }` mirrors the convention `Sidebar.test.tsx` and
    // `-settings-flow.test.tsx` adopt.
    const fleetOverviewLink = await screen.findByRole("link", {
      name: "Fleet Overview",
      hidden: true,
    })
    expect(fleetOverviewLink.getAttribute("href")).toBe("/")
  })

  it("renders the byte-exact empty-state copy and DOES NOT issue any /stats/* requests when /snapshots/latest returns 404", async () => {
    // REQ-9: pointer 404 → empty state. The 6 stats endpoints must NOT
    // be called.
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any /stats/* fetch trips a 500 mock — the assertion at the
    // end re-checks `fetchedUrls`, so even if the implementation regresses
    // we'd still see the failed assertion (not a "body consumed" error).
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, {
      status: 500,
      body: { detail: "stats endpoint should not have been called" },
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Empty-state copy is byte-exact (REQ-9 frozen UI string).
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No /stats/* fetch was ever issued — REQ-9 acceptance: pointer 404
    // short-circuits the fan-out. T07: assert NEITHER of the 2 new
    // /stats/by-powertrain nor /stats/by-emission-standard endpoints is
    // fetched (in addition to the 6 pre-T07 endpoints). T09: assert the
    // 2 new trends endpoints (/stats/registrations-by-month + /stats/
    // top-brands) are also gated on the pointer.
    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-powertrain"))).toBe(false)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-emission-standard"))).toBe(
      false,
    )
    expect(
      fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/registrations-by-month")),
    ).toBe(false)
    expect(fetchedUrls.some((u) => u.includes("/api/v1/vehicles/stats/top-brands"))).toBe(false)
  })

  it("transitions from spinner (Loading dashboard data) to loaded dashboard once fetches resolve", async () => {
    // REQ-11: while any query is pending, the dashboard renders the byte-exact
    // `Loading dashboard data` aria-label. After all queries resolve, the
    // spinner disappears and the dashboard renders.
    //
    // To deterministically observe the spinner BEFORE queries settle, the
    // pointer fetch is deferred via an externally-resolvable Promise. Until
    // we call `resolvePointer()`, the dashboard sits in the loading branch
    // (the pointer gates the 8 stats fetches; while it's pending, only the
    // single pointer fetch is in-flight and the spinner renders). After
    // `resolvePointer()` fires, the pointer + 8 stats all settle 200 and
    // the success branch renders.
    type PointerResolver = (value: Response) => void
    const resolverHolder: { current: PointerResolver | null } = { current: null }
    fetchSpy?.mockRestore()
    fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : (input as URL | Request).toString()
      fetchedUrls.push(url)

      if (url.endsWith("/api/v1/vehicles/snapshots/latest")) {
        return await new Promise<Response>((resolve) => {
          resolverHolder.current = resolve
        })
      }

      if (url.endsWith("/api/v1/vehicles/stats/total"))
        return buildResponse({ status: 200, body: TOTAL_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-category"))
        return buildResponse({ status: 200, body: BY_CATEGORY_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-fuel"))
        return buildResponse({ status: 200, body: BY_FUEL_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-owner-type"))
        return buildResponse({ status: 200, body: BY_OWNER_TYPE_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-county"))
        return buildResponse({ status: 200, body: BY_COUNTY_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-age"))
        return buildResponse({ status: 200, body: BY_AGE_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-powertrain"))
        return buildResponse({ status: 200, body: BY_POWERTRAIN_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/by-emission-standard"))
        return buildResponse({ status: 200, body: BY_EMISSION_STANDARD_PAYLOAD })
      if (url.endsWith("/api/v1/vehicles/stats/registrations-by-month"))
        return buildResponse({ status: 200, body: REGISTRATIONS_BY_MONTH_PAYLOAD })
      if (/\/api\/v1\/vehicles\/stats\/top-brands(\?.*)?$/.test(url))
        return buildResponse({ status: 200, body: TOP_BRANDS_KPI_PAYLOAD })

      throw new Error(`Unexpected fetch ${url}`)
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Spinner is rendered while pointer is pending — async because the
    // RouterProvider mounts its routes via microtasks before the dashboard
    // component itself renders.
    expect(await screen.findByLabelText("Loading dashboard data")).toBeInTheDocument()

    // Header is NOT yet rendered — pending pointer keeps loading branch active.
    expect(screen.queryByText("Lithuanian vehicle fleet — data as of 2026-01-01")).toBeNull()

    // Wait for the resolver to be installed (the dashboard fires the pointer
    // fetch async). Once installed, release it → success branch renders.
    await waitFor(() => {
      expect(resolverHolder.current).not.toBeNull()
    })
    resolverHolder.current?.(buildResponse({ status: 200, body: SNAPSHOT_PAYLOAD }))

    expect(
      await screen.findByText("Lithuanian vehicle fleet — data as of 2026-01-01"),
    ).toBeInTheDocument()

    // Spinner gone.
    await waitFor(() => {
      expect(screen.queryByLabelText("Loading dashboard data")).toBeNull()
    })
  })

  it("keeps the byte-exact `Loading dashboard data` aria-label as the only loading indicator while the 2 new stats endpoints are pending", async () => {
    // REQ-11 + T07: the new /stats/by-powertrain and /stats/by-emission-standard
    // queries are appended to `statsQueries`, so the existing single-spinner
    // predicate (`statsQueries.some(q => q.isPending && fetchStatus !== "idle")`)
    // covers them too. Mock the 2 new endpoints as pending while pointer + 6
    // existing stats resolve — the spinner MUST still render and there must
    // be exactly ONE loading indicator (no extra spinner introduced by T07).
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/total", { status: 200, body: TOTAL_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-category", { status: 200, body: BY_CATEGORY_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-owner-type", { status: 200, body: BY_OWNER_TYPE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-county", { status: 200, body: BY_COUNTY_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-age", { status: 200, body: BY_AGE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-powertrain", { status: 200, pending: true })
    mockUrl("/api/v1/vehicles/stats/by-emission-standard", { status: 200, pending: true })
    // T09: 2 new endpoints settle 200 — pending state proven by the
    // /stats/by-powertrain mock above.
    mockUrl("/api/v1/vehicles/stats/registrations-by-month", {
      status: 200,
      body: REGISTRATIONS_BY_MONTH_PAYLOAD,
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/top-brands(\?.*)?$/, {
      status: 200,
      body: TOP_BRANDS_KPI_PAYLOAD,
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the byte-exact pending /stats/by-powertrain fetch to be issued
    // — proves the dashboard fanned out the new query AND the query is still
    // pending (the mock never resolves).
    await waitFor(() => {
      expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-powertrain"))).toBe(true)
      expect(
        fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-emission-standard")),
      ).toBe(true)
    })

    // Single byte-exact spinner is rendered while the 2 new stats are pending.
    const spinners = await screen.findAllByLabelText("Loading dashboard data")
    expect(spinners).toHaveLength(1)

    // Header is NOT rendered — the loading branch short-circuits before the
    // success branch (the 2 new queries keep `statsQueries.some(q => q.isPending …)`
    // true).
    expect(screen.queryByText("Lithuanian vehicle fleet — data as of 2026-01-01")).toBeNull()
  })

  it("renders byte-exact `Failed to load dashboard data.` when /stats/by-powertrain returns 500 and Retry re-fetches it", async () => {
    // REQ-12 + T07: the 2 new stats queries are appended to `statsQueries`,
    // so the existing `statsQueries.some(q => q.isError)` predicate covers
    // them. A 500 from /stats/by-powertrain MUST surface the byte-exact
    // error alert; clicking Retry MUST re-fire the powertrain query via the
    // shared ["vehicles", "stats"] prefix invalidation.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/total", { status: 200, body: TOTAL_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-category", { status: 200, body: BY_CATEGORY_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-owner-type", { status: 200, body: BY_OWNER_TYPE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-county", { status: 200, body: BY_COUNTY_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-age", { status: 200, body: BY_AGE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-powertrain", { status: 500, body: { detail: "boom" } })
    mockUrl("/api/v1/vehicles/stats/by-emission-standard", {
      status: 200,
      body: BY_EMISSION_STANDARD_PAYLOAD,
    })
    // T09: 2 new endpoints settle 200; the /stats/by-powertrain 500 above
    // is the lone failure so the shared error UI fires from a single source.
    mockUrl("/api/v1/vehicles/stats/registrations-by-month", {
      status: 200,
      body: REGISTRATIONS_BY_MONTH_PAYLOAD,
    })
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\/top-brands(\?.*)?$/, {
      status: 200,
      body: TOP_BRANDS_KPI_PAYLOAD,
    })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Byte-exact error copy renders.
    expect(await screen.findByText("Failed to load dashboard data.")).toBeInTheDocument()

    // Capture the count of /stats/by-powertrain requests issued so far.
    const beforeRetry = fetchedUrls.filter((u) =>
      u.endsWith("/api/v1/vehicles/stats/by-powertrain"),
    ).length

    // Click Retry — invalidates the shared prefix and re-fires the
    // powertrain query.
    const retryButton = await screen.findByRole("button", { name: "Retry" })
    fireEvent.click(retryButton)

    // /stats/by-powertrain MUST be re-fetched.
    await waitFor(() => {
      const afterRetry = fetchedUrls.filter((u) =>
        u.endsWith("/api/v1/vehicles/stats/by-powertrain"),
      ).length
      expect(afterRetry).toBeGreaterThan(beforeRetry)
    })
  })
})
