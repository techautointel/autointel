// dashboard-import-origins T13 — tests for the route shell at
// `/_layout/import-origins`.
//
// The test file is prefixed with `-` so TanStack Router's vite plugin
// (default `routeFileIgnorePrefix: "-"`) skips it during route generation
// (mirrors `-age-mileage.test.tsx` and the rest of the dashboard test files).
//
// Coverage:
//   - Loading: `/snapshots/latest` pending → byte-exact aria-label
//     `Loading import-origins dashboard` is rendered on a Spinner.
//   - Empty: `/snapshots/latest` 404 → byte-exact empty-state copy AND no
//     fetch issued for any of the 6 import-origins stats endpoints.
//   - Error: `/snapshots/latest` 200 + `/stats/by-origin` 500 → byte-exact
//     error copy + Retry button. Clicking Retry calls
//     `queryClient.invalidateQueries({ queryKey: ["vehicles", "stats",
//     "import-origins"] })`.
//   - Header byte-exact: all 7 fetches happy → `Vehicle import origins —
//     data as of 2026-01-01` (em-dash U+2014, NOT a hyphen-minus).
import { QueryClient } from "@tanstack/react-query"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { ImportOriginsPage } from "./import-origins"

// ---------------------------------------------------------------------------
// Mock-fetch routing helper (mirrors `-age-mileage.test.tsx`)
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

// Primed currentUser fixture so `useAuth` doesn't fire `GET /api/v1/users/me`.
const PRIMED_USER = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

const SNAPSHOT_PAYLOAD = {
  snapshot_date: "2026-01-01",
  row_count: 10,
  imported_at: "2026-01-01T00:00:00Z",
}

const BY_ORIGIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ kilmes_salis_code: "DEU", count: 5 }],
}

const ORIGIN_BY_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU", "USA", "JPN", "GBR", "FRA"],
  items: [{ year: 2026, counts: { DEU: 1, USA: 1, JPN: 0, GBR: 0, FRA: 0, Other: 0 } }],
}

const ORIGIN_BY_COUNTY_PAYLOAD = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU"],
  counties: [{ apskritis_code: "10", apskritis_description_en: "Vilnius County" }],
  items: [{ apskritis_code: "10", kilmes_salis_code: "DEU", count: 3 }],
}

const BRAND_BY_ORIGIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU", "USA", "JPN", "GBR", "FRA"],
  items: [
    {
      marke_code: "TOYOTA",
      total: 5,
      counts: { DEU: 1, USA: 1, JPN: 2, GBR: 0, FRA: 0, Other: 1 },
    },
  ],
}

const AVG_AGE_BY_ORIGIN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ kilmes_salis_code: "DEU", count: 5, avg_age_years: 10.0 }],
}

const ORIGIN_BLOC_BREAKDOWN_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { bloc: "Domestic", count: 1 },
    { bloc: "EU", count: 10 },
    { bloc: "Non-EU", count: 8 },
    { bloc: "Unknown", count: 1 },
  ],
}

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

describe("ImportOriginsPage (/_layout/import-origins) — T13 shell", () => {
  it("renders a Spinner with byte-exact aria-label `Loading import-origins dashboard` while the pointer is pending", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, pending: true })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<ImportOriginsPage />, { queryClient })

    expect(await screen.findByLabelText("Loading import-origins dashboard")).toBeInTheDocument()
  })

  it("renders the byte-exact empty-state copy when /snapshots/latest returns 404 and does NOT fan out /stats/* (any of the 6 import-origins endpoints)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", {
      status: 404,
      body: { detail: "no snapshots ingested yet" },
    })
    // Defensive: any stats fetch should NOT happen — register a catch-all
    // that would 500 if called, so the "no stats fetch" assertion below has
    // belt-and-braces coverage.
    mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, {
      status: 500,
      body: { detail: "stats endpoint should not have been called" },
    })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<ImportOriginsPage />, { queryClient })

    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    const importOriginsStatsRegex =
      /\/api\/v1\/vehicles\/stats\/(by-origin|origin-by-year|origin-by-county|brand-by-origin|avg-age-by-origin|origin-bloc-breakdown)/
    const statsCalls = fetchedUrls.filter((u) => importOriginsStatsRegex.test(u))
    expect(statsCalls).toHaveLength(0)
  })

  it("renders the byte-exact error copy + Retry button when /stats/by-origin fails, and Retry invalidates the ['vehicles','stats','import-origins'] prefix", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    // First stats endpoint fails — keep the rest happy so the failure is
    // attributable.
    mockUrl("/api/v1/vehicles/stats/by-origin", { status: 500, body: { detail: "boom" } })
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

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries")

    renderWithProviders(<ImportOriginsPage />, { queryClient })

    expect(await screen.findByText("Failed to load import-origins data.")).toBeInTheDocument()

    const retryButton = await screen.findByRole("button", { name: "Retry" })
    fireEvent.click(retryButton)

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled()
    })

    const matchingCalls = invalidateSpy.mock.calls.filter((call) => {
      const arg = call[0] as { queryKey?: readonly unknown[] } | undefined
      const key = arg?.queryKey
      return (
        Array.isArray(key) &&
        key[0] === "vehicles" &&
        key[1] === "stats" &&
        key[2] === "import-origins"
      )
    })
    expect(matchingCalls.length).toBeGreaterThanOrEqual(1)
  })

  it("renders the byte-exact header `Vehicle import origins — data as of 2026-01-01` (em-dash U+2014) on success", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<ImportOriginsPage />, { queryClient })

    expect(
      await screen.findByText("Vehicle import origins — data as of 2026-01-01"),
    ).toBeInTheDocument()
  })

  it("renders the charts-grid placeholder on success (T14 will fill it)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<ImportOriginsPage />, { queryClient })

    await waitFor(() => {
      expect(screen.getByTestId("charts-grid")).toBeInTheDocument()
    })
  })

  // -------------------------------------------------------------------------
  // T14 — wire 6 widgets into the grid
  // -------------------------------------------------------------------------
  it("renders all 6 chart widget wrappers on success (T14)", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<ImportOriginsPage />, { queryClient })

    const expectedTestIds = [
      "chart-origin-bloc",
      "chart-origin-bar",
      "chart-origin-year",
      "chart-origin-county",
      "chart-brand-origin",
      "chart-avg-age",
    ] as const

    for (const id of expectedTestIds) {
      await waitFor(() => {
        expect(screen.getByTestId(id)).toBeInTheDocument()
      })
    }
  })
})
