// dashboard-age-mileage T14 — tests for the route shell at
// `/_layout/age-mileage`.
//
// The test file is prefixed with `-` so TanStack Router's vite plugin
// (default `routeFileIgnorePrefix: "-"`) skips it during route generation
// (mirrors `-index.test.tsx` and the rest of the dashboard test files).
//
// Coverage:
//   - Loading: `/snapshots/latest` pending → byte-exact aria-label
//     `Loading age and mileage data` is rendered on a Spinner.
//   - Empty: `/snapshots/latest` 404 → byte-exact empty-state copy AND no
//     `/api/v1/vehicles/stats/*` request issued (the pointer is the
//     canonical "data exists" check).
//   - Error: `/snapshots/latest` 200 + first stats endpoint 500 → byte-exact
//     error copy + Retry button. Clicking Retry calls
//     `queryClient.invalidateQueries({ queryKey: ["vehicles", "stats"] })`.
//   - Header byte-exact: all 8 fetches happy → `Vehicle age and mileage —
//     data as of 2026-01-01` (em-dash U+2014, NOT a hyphen-minus).
import { QueryClient } from "@tanstack/react-query"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AgeMileagePage } from "./age-mileage"

// ---------------------------------------------------------------------------
// Mock-fetch routing helper (mirrors `-index.test.tsx`)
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

const PRODUCTION_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ bucket: "2020", count: 5 }],
}

const FIRST_LT_REG_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ bucket: "2020", count: 5 }],
}

const BY_MILEAGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { bucket: "<50k", count: 0 },
    { bucket: "50-100k", count: 1 },
    { bucket: "100-200k", count: 2 },
    { bucket: "200-300k", count: 3 },
    { bucket: "300-500k", count: 2 },
    { bucket: ">500k", count: 1 },
    { bucket: "Unknown", count: 1 },
  ],
}

const AGE_MILEAGE_MATRIX_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ age_bucket: "<3 yrs", mileage_bucket: "<50k", count: 1 }],
}

const BY_BODY_TYPE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ bucket: "Sedan", count: 5 }],
}

const AVG_MILEAGE_BY_AGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [{ age_bucket: "<3 yrs", avg_rida_km: 20000, count_with_rida: 3 }],
}

const HIGH_MILEAGE_SEGMENTS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    {
      marke: "TOYOTA",
      komercinis_pav: "COROLLA",
      count_high_mileage: 5,
      avg_rida_km: 250000,
      avg_age_years: 12.5,
    },
  ],
}

function mockAllStatsHappy() {
  mockUrl("/api/v1/vehicles/stats/by-production-year", {
    status: 200,
    body: PRODUCTION_YEAR_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/by-first-lt-reg-year", {
    status: 200,
    body: FIRST_LT_REG_YEAR_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/by-mileage", { status: 200, body: BY_MILEAGE_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/age-mileage-matrix", {
    status: 200,
    body: AGE_MILEAGE_MATRIX_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/by-body-type", { status: 200, body: BY_BODY_TYPE_PAYLOAD })
  mockUrl("/api/v1/vehicles/stats/avg-mileage-by-age", {
    status: 200,
    body: AVG_MILEAGE_BY_AGE_PAYLOAD,
  })
  mockUrl("/api/v1/vehicles/stats/high-mileage-segments", {
    status: 200,
    body: HIGH_MILEAGE_SEGMENTS_PAYLOAD,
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

describe("AgeMileagePage (/_layout/age-mileage) — T14 shell", () => {
  it("renders a Spinner with byte-exact aria-label `Loading age and mileage data` while the pointer is pending", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, pending: true })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<AgeMileagePage />, { queryClient })

    expect(await screen.findByLabelText("Loading age and mileage data")).toBeInTheDocument()
  })

  it("renders the byte-exact empty-state copy when /snapshots/latest returns 404 and does NOT fan out /stats/*", async () => {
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
    renderWithProviders(<AgeMileagePage />, { queryClient })

    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
  })

  it("renders the byte-exact error copy + Retry button when the first stats endpoint fails, and Retry invalidates the ['vehicles','stats'] prefix", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    // First stats endpoint fails — keep the rest happy so the failure is
    // attributable.
    mockUrl("/api/v1/vehicles/stats/by-production-year", { status: 500, body: { detail: "boom" } })
    mockUrl("/api/v1/vehicles/stats/by-first-lt-reg-year", {
      status: 200,
      body: FIRST_LT_REG_YEAR_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/by-mileage", { status: 200, body: BY_MILEAGE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/age-mileage-matrix", {
      status: 200,
      body: AGE_MILEAGE_MATRIX_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/by-body-type", { status: 200, body: BY_BODY_TYPE_PAYLOAD })
    mockUrl("/api/v1/vehicles/stats/avg-mileage-by-age", {
      status: 200,
      body: AVG_MILEAGE_BY_AGE_PAYLOAD,
    })
    mockUrl("/api/v1/vehicles/stats/high-mileage-segments", {
      status: 200,
      body: HIGH_MILEAGE_SEGMENTS_PAYLOAD,
    })

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries")

    renderWithProviders(<AgeMileagePage />, { queryClient })

    expect(await screen.findByText("Failed to load age and mileage data.")).toBeInTheDocument()

    const retryButton = await screen.findByRole("button", { name: "Retry" })
    fireEvent.click(retryButton)

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled()
    })

    const matchingCalls = invalidateSpy.mock.calls.filter((call) => {
      const arg = call[0] as { queryKey?: readonly unknown[] } | undefined
      const key = arg?.queryKey
      return Array.isArray(key) && key[0] === "vehicles" && key[1] === "stats"
    })
    expect(matchingCalls.length).toBeGreaterThanOrEqual(1)
  })

  it("renders the byte-exact header `Vehicle age and mileage — data as of 2026-01-01` (em-dash U+2014) on success", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<AgeMileagePage />, { queryClient })

    expect(
      await screen.findByText("Vehicle age and mileage — data as of 2026-01-01"),
    ).toBeInTheDocument()
  })
})

describe("AgeMileagePage (/_layout/age-mileage) — T15 populated grid", () => {
  it("renders all 7 widgets by data-testid when every fetch resolves happy-path", async () => {
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    renderWithProviders(<AgeMileagePage />, { queryClient })

    // Wait for the header to confirm we're past the loading branch, then
    // assert each of the 7 widget data-testids is present in the DOM.
    expect(
      await screen.findByText("Vehicle age and mileage — data as of 2026-01-01"),
    ).toBeInTheDocument()

    await waitFor(() => {
      for (const testId of [
        "prod-year-chart",
        "first-lt-reg-chart",
        "mileage-chart",
        "age-mileage-matrix",
        "body-type-chart",
        "avg-mileage-line",
        "high-mileage-segments-table",
      ]) {
        expect(screen.getByTestId(testId)).toBeInTheDocument()
      }
    })
  })
})
