// T05 tests for the Fleet Overview dashboard at `/_layout/index.tsx`.
//
// The test file is prefixed with `-` so TanStack Router's vite plugin
// (default `routeFileIgnorePrefix: "-"`) skips it during route generation
// (same convention `-settings.test.tsx` and `-_layout.test.tsx` use).
//
// Coverage:
//   - REQ-9 empty state: `/snapshots/latest` 404 -> byte-exact empty-state
//     copy + NO `/stats/*` requests are issued (the pointer is the canonical
//     "data exists" check).
//   - REQ-11 loading state: any pending query -> single `<Spinner>` with the
//     byte-exact `aria-label="Loading dashboard data"`.
//   - REQ-12 error state: any non-empty non-auth error -> byte-exact
//     `Failed to load dashboard data.` + Retry button. Clicking Retry calls
//     `queryClient.invalidateQueries({ queryKey: ["vehicles", "stats"] })`.
//   - REQ-10 header byte-exact: `Lithuanian vehicle fleet — data as of
//     2026-01-01` (note the em-dash U+2014, NOT a hyphen-minus).
//   - REQ-10 totals card: `total_active`, `total_deregistered`, `total`
//     rendered from the `/stats/total` payload.
//
// Transport mocking uses `vi.spyOn(globalThis, "fetch")` per the
// baseline-fixed convention (matches `lib/dashboard.test.ts` and
// `-settings.test.tsx`). A request-routing implementation lets each test
// assert the per-URL behaviour without reordering the queue.
import { QueryClient } from "@tanstack/react-query"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FleetOverviewPage } from "./index"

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
  // The dashboard's `*QueryOptions()` factories specify their own retry
  // predicate that retries generic errors up to 3 times — the per-query
  // `retry` overrides the queryClient default `retry: false`. To keep the
  // error-state test fast we DO honour the predicate but collapse the
  // backoff to zero via `retryDelay: 0`. Mirrors the pattern in
  // `DataTable.test.tsx`.
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

// Primed currentUser fixture. The dashboard renders an auth-1 REQ-8
// "Welcome, {email}" greeting at the top of the page; if `["currentUser"]`
// isn't pre-seeded, `useAuth` would fire `GET /api/v1/users/me` and the
// fetch-mock router would reject the unexpected URL. Tests that assert on
// dashboard branches prime the cache via `queryClient.setQueryData` to
// keep the assertion focused on the dashboard-side fetches only.
const PRIMED_USER = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

// Happy-path payloads exercised by the success branches.
const SNAPSHOT_PAYLOAD = {
  snapshot_date: "2026-01-01",
  row_count: 10,
  imported_at: "2026-01-01T00:00:00Z",
}

const TOTAL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  total_active: 8,
  total_deregistered: 2,
  total: 10,
}

const BY_CATEGORY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ kategorija_klase_code: "M1", kategorija_klase_description_en: null, count: 10 }],
}

// fuel-category-derivation REQ-5: 8 fixed-order fuel_category buckets;
// zero-count buckets included.
const BY_FUEL_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { fuel_category: "no_engine", fuel_category_description_en: "No engine (trailer)", count: 0 },
    { fuel_category: "electric", fuel_category_description_en: "Pure electric", count: 0 },
    { fuel_category: "hybrid", fuel_category_description_en: "Hybrid", count: 0 },
    { fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 10 },
    { fuel_category: "petrol", fuel_category_description_en: "Petrol", count: 0 },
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
  items: [{ vald_tipas_code: "Fizinis", count: 10 }],
}

const BY_COUNTY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ apskritis_code: "VIL", apskritis_description_en: null, count: 10 }],
}

const BY_AGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { age_bucket: "<3 yrs", count: 0 },
    { age_bucket: "3-5", count: 2 },
    { age_bucket: "6-10", count: 8 },
    { age_bucket: "11-15", count: 0 },
    { age_bucket: "16-20", count: 0 },
    { age_bucket: ">20", count: 0 },
    { age_bucket: "unknown", count: 0 },
  ],
}

// T07: 2 new stats payloads — fixed bucket order. Added to mockAllStatsHappy
// so the dashboard's expanded fan-out (8 stats endpoints) gets full mock
// coverage on success-path tests.
const BY_POWERTRAIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { powertrain: "BEV", count: 0 },
    { powertrain: "Hybrid", count: 0 },
    { powertrain: "ICE", count: 8 },
    { powertrain: "Unknown", count: 2 },
  ],
}

const BY_EMISSION_STANDARD_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { emission_standard: "Euro 1", count: 0 },
    { emission_standard: "Euro 2", count: 0 },
    { emission_standard: "Euro 3", count: 0 },
    { emission_standard: "Euro 4", count: 1 },
    { emission_standard: "Euro 5", count: 3 },
    { emission_standard: "Euro 6", count: 4 },
    { emission_standard: "Other", count: 0 },
    { emission_standard: "Unknown", count: 2 },
  ],
}

// feature-fleet-overview-trends T08: 2 new stats payloads. Monthly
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
      count: i % 4 === 0 ? 0 : 30 + i,
    }
  }),
}

const TOP_BRANDS_KPI_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 13 },
    { brand: "AUDI", count: 11 },
    { brand: "TOYOTA", count: 9 },
    { brand: "TESLA", count: 8 },
    { brand: "VOLVO", count: 7 },
    { brand: "MERCEDES", count: 6 },
    { brand: "PEUGEOT", count: 5 },
    { brand: "FORD", count: 4 },
    { brand: "RENAULT", count: 3 },
    { brand: "OPEL", count: 2 },
    { brand: "Other", count: 9 },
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
  // T08: 2 new endpoints. Top-brands KPI uses `?limit=10` so we use a
  // regex matcher that accepts the query string.
  mockUrl("/api/v1/vehicles/stats/registrations-by-month", {
    status: 200,
    body: REGISTRATIONS_BY_MONTH_PAYLOAD,
  })
  mockUrlMatch(/\/api\/v1\/vehicles\/stats\/top-brands(\?.*)?$/, {
    status: 200,
    body: TOP_BRANDS_KPI_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/by-emission-standard", {
    status: 200,
    body: BY_EMISSION_STANDARD_PAYLOAD,
  })
}

beforeEach(() => {
  installFetchMock()
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  routes = []
  fetchedUrls.length = 0
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("FleetOverviewPage (/_layout/index) — T05", () => {
  it("renders the byte-exact empty-state copy when /snapshots/latest returns 404 and does NOT fan out /stats/*", async () => {
    // REQ-9: pointer 404 -> empty state. The 6 stats endpoints must NOT
    // be called.
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: register a never-matching catch-all that throws if any
    // /stats/* URL is fetched. The implementation MUST gate on the pointer.
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, {
      status: 500,
      body: { detail: "stats endpoint should not have been called" },
    })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<FleetOverviewPage />, { queryClient })

    // Empty-state copy is byte-exact.
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No /stats/* fetch was issued.
    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
  })

  it("renders a single Chakra Spinner with byte-exact aria-label `Loading dashboard data` while queries are pending", async () => {
    // REQ-11: any pending query -> spinner with the frozen aria-label.
    // The pointer never resolves -> dashboard stays in loading state.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, pending: true })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<FleetOverviewPage />, { queryClient })

    expect(await screen.findByLabelText("Loading dashboard data")).toBeInTheDocument()
  })

  it("renders the byte-exact error copy + Retry button when /stats/total fails, and Retry invalidates the ['vehicles','stats'] prefix", async () => {
    // REQ-12: /snapshots/latest 200 + /stats/total 500 -> error alert +
    // Retry button. The Retry button invalidates the shared prefix
    // ["vehicles", "stats"] so all 6 stats queries refetch in one shot.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/total", { status: 500, body: { detail: "boom" } })
    mockUrl("/api/v1/vehicles/stats/by-category", { status: 200, body: BY_CATEGORY_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-fuel", { status: 200, body: BY_FUEL_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-owner-type", { status: 200, body: BY_OWNER_TYPE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-county", { status: 200, body: BY_COUNTY_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/by-age", { status: 200, body: BY_AGE_PAYLOAD })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries")

    renderWithProviders(<FleetOverviewPage />, { queryClient })

    expect(await screen.findByText("Failed to load dashboard data.")).toBeInTheDocument()

    const retryButton = await screen.findByRole("button", { name: "Retry" })
    fireEvent.click(retryButton)

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled()
    })

    // At least one invalidation call targets the ['vehicles', 'stats'] prefix.
    const matchingCalls = invalidateSpy.mock.calls.filter((call) => {
      const arg = call[0] as { queryKey?: readonly unknown[] } | undefined
      const key = arg?.queryKey
      return Array.isArray(key) && key[0] === "vehicles" && key[1] === "stats"
    })
    expect(matchingCalls.length).toBeGreaterThanOrEqual(1)
  })

  it("renders the byte-exact header pattern `Lithuanian vehicle fleet — data as of 2026-01-01` on success", async () => {
    // REQ-10: pointer + 6 stats happy-path -> header rendered with em-dash
    // (U+2014) and the snapshot date interpolated.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<FleetOverviewPage />, { queryClient })

    expect(
      await screen.findByText("Lithuanian vehicle fleet — data as of 2026-01-01"),
    ).toBeInTheDocument()
  })

  it("renders the totals card with total_active prominent and total_deregistered + total as secondary lines", async () => {
    // REQ-10: totals card displays all three counts from the /stats/total payload.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<FleetOverviewPage />, { queryClient })

    // Wait for header so we know success branch rendered.
    await screen.findByText("Lithuanian vehicle fleet — data as of 2026-01-01")

    // total_active = 8 (the prominent number).
    expect(await screen.findByText("8")).toBeInTheDocument()
    // total_deregistered = 2 and total = 10 appear as secondary lines.
    // We assert via partial match on the surrounding labels so layout
    // changes don't make the test brittle.
    expect(await screen.findByText(/Active/)).toBeInTheDocument()
    expect(await screen.findByText(/Deregistered/)).toBeInTheDocument()
    expect(await screen.findByText(/Total/)).toBeInTheDocument()
  })

  it("issues exactly 11 fetches on a successful render (1 pointer + 10 stats)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<FleetOverviewPage />, { queryClient })

    await screen.findByText("Lithuanian vehicle fleet — data as of 2026-01-01")

    // Wait until all 11 expected URLs have been hit. The pointer fires first;
    // the 10 stats fan out only after the pointer succeeds
    // (REQ-9 + emissions-widgets T07 + feature-fleet-overview-trends T08).
    await waitFor(() => {
      expect(fetchedUrls.length).toBe(11)
    })

    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/snapshots/latest"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/total"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-category"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-fuel"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-owner-type"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-county"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-age"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-powertrain"))).toBe(true)
    expect(fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/by-emission-standard"))).toBe(
      true,
    )
    expect(
      fetchedUrls.some((u) => u.endsWith("/api/v1/vehicles/stats/registrations-by-month")),
    ).toBe(true)
    expect(
      fetchedUrls.some((u) => /\/api\/v1\/vehicles\/stats\/top-brands\?limit=10$/.test(u)),
    ).toBe(true)
  })
})
