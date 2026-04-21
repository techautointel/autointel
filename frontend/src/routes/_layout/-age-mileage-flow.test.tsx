// T16 — Age & Mileage integration flow test (REQ-15).
//
// Mounts the production Age & Mileage dashboard inside a synthetic TanStack
// Router memory-history harness re-parenting the real `_layout` +
// `_layout/age-mileage` routes. Exercises two end-to-end user-visible flows:
//
//   1. Happy-path render: pointer 200 + 7 stats 200 → byte-exact header,
//      every widget `data-testid`, the 7×6 = 42-cell matrix grid (each cell
//      tagged with `data-age-bucket` + `data-mileage-bucket` covering the
//      full Cartesian product exactly once), no spinner, no error alert.
//   2. Empty path: pointer 404 → byte-exact empty-state copy and ZERO
//      `/stats/*` requests.
//
// File-naming: `-age-mileage-flow.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is skipped
// during route generation (mirrors `-fleet-overview-flow.test.tsx`).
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
// jsdom + Recharts caveat: chart components use `<ResponsiveContainer
// width="100%" height={...}>` which computes dimensions via
// `getBoundingClientRect()` + global `ResizeObserver`. jsdom returns 0×0
// for both, so we install the same minimal polyfills used in
// `components/AgeMileage/*.test.tsx` and `-fleet-overview-flow.test.tsx`.
//
// Matrix wire-vs-render shape: backend emits the rectangular 7×7 = 49 cells
// Cartesian product (7 `AGE_BUCKETS_ORDER` × 7 `MILEAGE_BUCKETS_ORDER`,
// including the trailing `Unknown` mileage column). The frontend matrix
// component (`AgeMileageMatrix`) projects this onto a 7×6 = 42-cell grid by
// dropping the `Unknown` mileage column while keeping the `unknown` age row.

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as AgeMileageRoute } from "./age-mileage"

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

  const ageMileageChild = createRoute({
    getParentRoute: () => layout,
    path: "/age-mileage",
    component: AgeMileageRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([ageMileageChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures — realistic-shaped happy-path payloads matching backend wire
// shapes (REQ-1..REQ-7). Bucket counts pinned per the spec/tasks contract:
//   - production-year + first-LT-reg-year: 33 items each (31 individual
//     years from `Y-30..Y` for `Y = 2026` + `">30 yrs"` + `"Unknown"`).
//   - mileage: 7 items (one per `MILEAGE_BUCKETS_ORDER` label).
//   - matrix: 49 items (7 age × 7 mileage Cartesian product on the wire —
//     frontend renders 42 by dropping the `Unknown` mileage column).
//   - body-type: 8 + Other + Unknown = 10 items.
//   - avg-mileage-by-age: 7 items (one per `AGE_BUCKETS_ORDER` label).
//   - high-mileage-segments: 20 items (top-20 segments).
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
  row_count: 30,
  imported_at: "2026-01-01T00:00:00Z",
}

// 33-label production-year sequence: 1996..2026 (31 years) + ">30 yrs" +
// "Unknown" — chronological order (oldest first) per REQ-1.
const SNAPSHOT_YEAR = 2026
const PRODUCTION_YEAR_LABELS: readonly string[] = [
  ...Array.from({ length: 31 }, (_, i) => String(SNAPSHOT_YEAR - 30 + i)),
  ">30 yrs",
  "Unknown",
]

const PRODUCTION_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  // 33 items; mostly small counts so the chart axis is non-degenerate.
  items: PRODUCTION_YEAR_LABELS.map((bucket, i) => ({
    bucket,
    count: i % 5,
  })),
}

const FIRST_LT_REG_YEAR_PAYLOAD = {
  snapshot_date: "2026-01-01",
  // Same 33-label sequence (REQ-2), distinct counts.
  items: PRODUCTION_YEAR_LABELS.map((bucket, i) => ({
    bucket,
    count: (i * 2) % 7,
  })),
}

// Backend `MILEAGE_BUCKETS_ORDER` — 7 fixed labels (REQ-3).
const MILEAGE_BUCKETS_ORDER: readonly string[] = [
  "<50k",
  "50-100k",
  "100-200k",
  "200-300k",
  "300-500k",
  ">500k",
  "Unknown",
]

const BY_MILEAGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: MILEAGE_BUCKETS_ORDER.map((bucket, i) => ({
    bucket,
    count: i + 1,
  })),
}

// Backend `AGE_BUCKETS_ORDER` — 7 fixed labels (matches frontend
// AgeMileageMatrix's locally-mirrored constant).
const AGE_BUCKETS_ORDER: readonly string[] = [
  "<3 yrs",
  "3-5",
  "6-10",
  "11-15",
  "16-20",
  ">20",
  "unknown",
]

// 49-cell wire shape: full Cartesian product of 7 × 7 (including
// `Unknown` mileage column). Frontend drops `Unknown` mileage column so
// the rendered grid is 7×6 = 42.
const AGE_MILEAGE_MATRIX_ITEMS: { age_bucket: string; mileage_bucket: string; count: number }[] = []
for (const age of AGE_BUCKETS_ORDER) {
  for (const mileage of MILEAGE_BUCKETS_ORDER) {
    AGE_MILEAGE_MATRIX_ITEMS.push({
      age_bucket: age,
      mileage_bucket: mileage,
      count: (AGE_MILEAGE_MATRIX_ITEMS.length % 4) + 1,
    })
  }
}

const AGE_MILEAGE_MATRIX_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: AGE_MILEAGE_MATRIX_ITEMS,
}

// 8 top body types + "Other" rollup + "Unknown" — 10 items per REQ-5.
const BY_BODY_TYPE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: [
    { bucket: "Sedan", count: 8 },
    { bucket: "Hatchback", count: 6 },
    { bucket: "Wagon", count: 5 },
    { bucket: "SUV", count: 4 },
    { bucket: "Coupe", count: 3 },
    { bucket: "Convertible", count: 2 },
    { bucket: "Pickup", count: 1 },
    { bucket: "Van", count: 1 },
    { bucket: "Other", count: 2 },
    { bucket: "Unknown", count: 1 },
  ],
}

// 7 entries — one per `AGE_BUCKETS_ORDER` (REQ-6).
const AVG_MILEAGE_BY_AGE_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: AGE_BUCKETS_ORDER.map((age, i) => ({
    age_bucket: age,
    avg_rida_km: i === AGE_BUCKETS_ORDER.length - 1 ? null : 20000 + i * 15000,
    count_with_rida: i === AGE_BUCKETS_ORDER.length - 1 ? 0 : i + 2,
  })),
}

// 20-segment top-N table (REQ-7).
const HIGH_MILEAGE_SEGMENTS_PAYLOAD = {
  snapshot_date: "2026-01-01",
  items: Array.from({ length: 20 }, (_, i) => ({
    marke: `MARKE${String(i + 1).padStart(2, "0")}`,
    komercinis_pav: `MODEL${String(i + 1).padStart(2, "0")}`,
    count_high_mileage: 100 - i,
    avg_rida_km: 220000 + i * 1000,
    avg_age_years: 10 + i * 0.25,
  })),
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
  mockUrl("/api/v1/vehicles/stats/by-body-type", {
    status: 200,
    body: BY_BODY_TYPE_PAYLOAD,
  })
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

describe("Age & Mileage integration flow — T16", () => {
  it("renders byte-exact header + every widget testid + a 42-cell matrix grid covering the full age × mileage Cartesian product on a happy-path mount", async () => {
    // REQ-15 happy-path: pointer 200 + 7 stats 200 → success branch.
    mockUrl("/api/v1/vehicles/snapshots/latest", { status: 200, body: SNAPSHOT_PAYLOAD })
    mockAllStatsHappy()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/age-mileage", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Header byte-exact (REQ-10) — em-dash U+2014, NOT hyphen-minus.
    expect(
      await screen.findByText("Vehicle age and mileage — data as of 2026-01-01"),
    ).toBeInTheDocument()

    // All 7 widget data-testids present (T15 contract).
    for (const testId of [
      "prod-year-chart",
      "first-lt-reg-chart",
      "mileage-chart",
      "age-mileage-matrix",
      "body-type-chart",
      "avg-mileage-line",
      "high-mileage-segments-table",
    ]) {
      expect(await screen.findByTestId(testId)).toBeInTheDocument()
    }

    // The matrix renders 7 × 6 = 42 cells (drops the `Unknown` mileage
    // column from the 49-cell wire shape but keeps the `unknown` age row).
    // Each cell carries `data-age-bucket` + `data-mileage-bucket` so we can
    // assert the FULL Cartesian product is covered exactly once.
    const matrix = await screen.findByTestId("age-mileage-matrix")
    const cells = matrix.querySelectorAll<HTMLElement>("[data-age-bucket][data-mileage-bucket]")
    expect(cells).toHaveLength(42)

    const VISIBLE_MILEAGE: readonly string[] = MILEAGE_BUCKETS_ORDER.filter((m) => m !== "Unknown")
    expect(VISIBLE_MILEAGE).toHaveLength(6)

    const seen = new Set<string>()
    for (const cell of cells) {
      const age = cell.getAttribute("data-age-bucket")
      const mileage = cell.getAttribute("data-mileage-bucket")
      expect(age).not.toBeNull()
      expect(mileage).not.toBeNull()
      expect(AGE_BUCKETS_ORDER).toContain(age)
      expect(VISIBLE_MILEAGE).toContain(mileage)
      const key = `${age}|${mileage}`
      expect(seen.has(key)).toBe(false)
      seen.add(key)
    }
    // Exactly the full visible Cartesian product (7 × 6 = 42).
    expect(seen.size).toBe(42)
    for (const age of AGE_BUCKETS_ORDER) {
      for (const mileage of VISIBLE_MILEAGE) {
        expect(seen.has(`${age}|${mileage}`)).toBe(true)
      }
    }

    // No spinner (REQ-11): the loading branch is gone after fetches resolve.
    expect(screen.queryByLabelText("Loading age and mileage data")).toBeNull()

    // No error alert (REQ-12): the error branch is not active.
    expect(screen.queryByText("Failed to load age and mileage data.")).toBeNull()

    // ---- polish-age-mileage REQ-1 (single-column VStack, no SimpleGrid) ----
    // No SimpleGrid wrapper between the `widgets-grid` container and any of
    // the 5 chart widgets. Checks every ancestor of each chart widget up to
    // (and excluding) `widgets-grid` itself: none may have computed
    // `display: grid` (that signature would indicate a Chakra SimpleGrid
    // wrapper sneaking back in). The age×mileage matrix is allowed to use
    // CSS grid internally — that lives BELOW its `data-testid` so it is
    // outside the walked path.
    const widgetsGrid = await screen.findByTestId("widgets-grid")
    const widgetIdsToCheckAncestry = [
      "prod-year-chart",
      "first-lt-reg-chart",
      "mileage-chart",
      "body-type-chart",
      "avg-mileage-line",
      "age-mileage-matrix",
      "high-mileage-segments-table",
    ] as const
    for (const id of widgetIdsToCheckAncestry) {
      const widget = screen.getByTestId(id)
      let cur: HTMLElement | null = widget.parentElement
      while (cur && cur !== widgetsGrid) {
        expect(window.getComputedStyle(cur).display).not.toBe("grid")
        cur = cur.parentElement
      }
    }

    // ---- polish-age-mileage REQ-7 (vertical order of all 7 widgets) ----
    // The widgets render in a strict top-to-bottom order: production-year
    // → first-LT-reg-year → mileage → body-type → avg-mileage-line →
    // age×mileage matrix → high-mileage-segments table.
    const orderedTestIds = [
      "prod-year-chart",
      "first-lt-reg-chart",
      "mileage-chart",
      "body-type-chart",
      "avg-mileage-line",
      "age-mileage-matrix",
      "high-mileage-segments-table",
    ] as const
    const widgetEls = orderedTestIds.map((id) => screen.getByTestId(id))
    for (let i = 0; i < widgetEls.length - 1; i++) {
      const a = widgetEls[i]
      const b = widgetEls[i + 1]
      // Node.compareDocumentPosition: 4 = b follows a in document order.
      expect(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    }

    // ---- polish-age-mileage REQ-4 + REQ-5 (high-mileage table copy) ----
    expect(
      screen.getByText("Most common high-mileage models (RIDA > 200,000 km)"),
    ).toBeInTheDocument()
    expect(
      screen.getByText(
        /Top 20 \(make, model\) combinations by count.*parts-trader segment identification\./,
      ),
    ).toBeInTheDocument()
  })

  it("renders the byte-exact empty-state copy and DOES NOT issue any /stats/* requests when /snapshots/latest returns 404", async () => {
    // REQ-9: pointer 404 → empty state. The 7 stats endpoints must NOT be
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

    const router = buildRouter({ initialPath: "/age-mileage", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Empty-state copy is byte-exact (REQ-9 frozen UI string).
    expect(
      await screen.findByText("No vehicle data has been imported yet. Contact your administrator."),
    ).toBeInTheDocument()

    // No /stats/* fetch was ever issued — REQ-9 acceptance: pointer 404
    // short-circuits the fan-out across all 7 endpoints.
    const statsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/stats/"))
    expect(statsCalls).toHaveLength(0)
  })
})
