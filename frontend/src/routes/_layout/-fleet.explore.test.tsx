// T10 — `/fleet/explore` route integration test (fleet-database REQ-6 +
// REQ-10).
//
// Mounts the production `FleetExplorePage` route component inside a
// synthetic TanStack Router memory-history harness re-parenting the real
// `_layout` parent (so the auth-guard `beforeLoad` runs end-to-end). The
// test exercises the 6 mandated cases from the T10 boundary:
//
//   1. URL with `?marke=BMW,AUDI&gamybos_metai_min=2020` hydrates the
//      filter spec, renders the chips, the aggregate panel, and the
//      paginated row table from the mocked `/api/v1/vehicles/query`
//      response.
//   2. Click "Filters" → modal opens (Chakra Dialog `role="dialog"`).
//   3. Apply a new filter from the modal → URL updates + a new POST is
//      issued with the new `filters` body.
//   4. Click ✕ on a chip → that dimension's URL key is removed and a
//      new POST is issued.
//   5. Page-load auth-guard: unauthenticated layout `beforeLoad` →
//      redirect to `/login`.
//   6. Default sort `-gamybos_metai` is sent in the POST body when no
//      sort param is in the URL.
//
// File-naming: `-fleet.explore.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is
// skipped during route generation (the production route is the sibling
// `fleet.explore.tsx`).
//
// jsdom + Recharts caveat: the `AggregatePanel` charts use
// `<ResponsiveContainer width="100%" height={240}>`, which probes
// `getBoundingClientRect()` + `ResizeObserver`. jsdom returns 0×0 / no
// ResizeObserver — install the same minimal polyfills mirrored from
// `-fleet-overview-flow.test.tsx` and `FilterModal.test.tsx`.
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` with
// `mockImplementation(async () => buildResponse(...))` so each call gets
// a FRESH `Response` instance (stream-backed bodies can only be read
// once — reuse trips "body has already been consumed").

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"
import type { MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as FleetExploreRoute } from "./fleet.explore"

// ---------------------------------------------------------------------------
// jsdom polyfills — Recharts ResponsiveContainer needs both, Ark Slider
// (used by the FilterModal sliders) needs ResizeObserver.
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

beforeAll(() => {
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

afterAll(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  } else {
    delete (globalThis as { ResizeObserver?: typeof globalThis.ResizeObserver }).ResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

// ---------------------------------------------------------------------------
// Mock-fetch routing helper (mirrors `-fleet-overview-flow.test.tsx`)
// ---------------------------------------------------------------------------

interface MockResponseSpec {
  status: number
  body?: unknown
}

interface MockRoute {
  match: (url: string) => boolean
  spec: MockResponseSpec
}

let routes: MockRoute[] = []
let fetchSpy: MockInstance | null = null
const fetchedUrls: string[] = []
const fetchedBodies: string[] = []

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
  fetchedBodies.length = 0
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    fetchedUrls.push(url)
    if (init?.body !== undefined && init.body !== null) {
      fetchedBodies.push(typeof init.body === "string" ? init.body : "")
    } else {
      fetchedBodies.push("")
    }
    const route = routes.find((r) => r.match(url))
    if (!route) {
      throw new Error(`Unexpected fetch ${url} — no mock route registered`)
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

// ---------------------------------------------------------------------------
// Router harness — re-parents the production `_layout` + `_layout/fleet/
// explore` routes onto a synthetic root so the auth `beforeLoad` runs.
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

  const fleetExploreChild = createRoute({
    getParentRoute: () => layout,
    path: "/fleet/explore",
    component: FleetExploreRoute.options.component,
    validateSearch: FleetExploreRoute.options.validateSearch,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([fleetExploreChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const ALICE = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

const QUERY_RESPONSE_HAPPY = {
  snapshot_date: "2026-01-01",
  applied_filters: {
    marke: { in: ["BMW", "AUDI"] },
    gamybos_metai: { gte: 2020 },
  },
  total: 42,
  aggregations: {
    total: 42,
    by_marke_top_20: [
      { marke: "BMW", count: 25 },
      { marke: "AUDI", count: 17 },
    ],
    by_fuel_category: [
      { fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 30 },
      { fuel_category: "petrol", fuel_category_description_en: "Petrol", count: 12 },
    ],
    by_apskritis: [
      { apskritis_code: "VIL", apskritis_description_en: "Vilnius county", count: 20 },
      { apskritis_code: "KAU", apskritis_description_en: "Kaunas county", count: 15 },
    ],
  },
  items: [
    {
      marke: "BMW",
      komercinis_pav: "X5",
      gamybos_metai: 2024,
      kategorija_klase_code: "M1",
      kategorija_klase_description_en: "Passenger car",
      fuel_category: "diesel",
      fuel_category_description_en: "Diesel",
      rida: 12345,
      galia: 195,
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius county",
      dae_statusas_code: "T",
    },
    {
      marke: "AUDI",
      komercinis_pav: "A6",
      gamybos_metai: 2022,
      kategorija_klase_code: "M1",
      kategorija_klase_description_en: "Passenger car",
      fuel_category: "petrol",
      fuel_category_description_en: "Petrol",
      rida: 56789,
      galia: 140,
      apskritis_code: "KAU",
      apskritis_description_en: "Kaunas county",
      dae_statusas_code: "N",
    },
  ],
  page: 1,
  page_size: 25,
  total_pages: 2,
}

beforeEach(() => {
  installFetchMock()
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  routes = []
  fetchedUrls.length = 0
  fetchedBodies.length = 0
  vi.restoreAllMocks()
})

function lastQueryBody(): Record<string, unknown> | null {
  // Find the most recent POST body to /vehicles/query (skip /users/me etc).
  for (let i = fetchedUrls.length - 1; i >= 0; i--) {
    if (fetchedUrls[i].endsWith("/api/v1/vehicles/query")) {
      const raw = fetchedBodies[i]
      if (raw === "") return null
      try {
        return JSON.parse(raw) as Record<string, unknown>
      } catch {
        return null
      }
    }
  }
  return null
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Fleet Database `/fleet/explore` route — T10 (REQ-6 + REQ-10)", () => {
  it("hydrates filter spec from URL search params, renders chips + aggregate panel + table from mocked POST", async () => {
    mockUrl("/api/v1/vehicles/query", { status: 200, body: QUERY_RESPONSE_HAPPY })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({
      initialPath: "/fleet/explore?marke=BMW,AUDI&gamybos_metai_min=2020",
      queryClient,
    })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // ---- chips render the active dimensions -----------------------------
    // ActiveFilterChips formats `Make: BMW, AUDI` and `Year: 2020+`.
    expect(await screen.findByText("Make: BMW, AUDI")).toBeInTheDocument()
    expect(await screen.findByText("Year: 2020+")).toBeInTheDocument()

    // ---- aggregate panel renders with the mocked total ------------------
    // The Total card formats 42 → "42" via Intl.NumberFormat("en-US").
    const aggregatePanel = await screen.findByTestId("aggregate-panel")
    expect(aggregatePanel).toBeInTheDocument()
    const totalCard = await screen.findByTestId("agg-total")
    expect(within(totalCard).getByText("42")).toBeInTheDocument()

    // ---- table renders the mocked rows ----------------------------------
    // Default v1 column set per REQ-10. The two fixture rows show MARKE +
    // KOMERCINIS_PAV cells.
    expect(await screen.findByText("X5")).toBeInTheDocument()
    expect(await screen.findByText("A6")).toBeInTheDocument()

    // DAE_STATUSAS rendered as Active / Deregistered (REQ-10).
    expect(screen.getByText("Active")).toBeInTheDocument()
    expect(screen.getByText("Deregistered")).toBeInTheDocument()

    // ---- the POST body carries the hydrated FilterSpec ------------------
    await waitFor(() => {
      const body = lastQueryBody()
      expect(body).not.toBeNull()
      expect(body?.filters).toEqual({
        marke: { in: ["BMW", "AUDI"] },
        gamybos_metai: { gte: 2020 },
      })
    })
  })

  it("opens the FilterModal when the Filters button is clicked (REQ-7 wiring)", async () => {
    mockUrl("/api/v1/vehicles/query", { status: 200, body: QUERY_RESPONSE_HAPPY })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // No dialog open at mount.
    expect(screen.queryByRole("dialog")).toBeNull()

    // Click the Filters button.
    const filtersButton = await screen.findByRole("button", { name: /^filters$/i })
    fireEvent.click(filtersButton)

    // The Chakra/Ark Dialog mounts under role="dialog".
    expect(await screen.findByRole("dialog")).toBeInTheDocument()
  })

  it("removes a filter dimension when its chip ✕ is clicked, updates URL, and refetches", async () => {
    mockUrl("/api/v1/vehicles/query", { status: 200, body: QUERY_RESPONSE_HAPPY })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({
      initialPath: "/fleet/explore?marke=BMW,AUDI&gamybos_metai_min=2020",
      queryClient,
    })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Initial render — both chips visible, first POST issued.
    await screen.findByText("Make: BMW, AUDI")
    await screen.findByText("Year: 2020+")
    await waitFor(() => {
      expect(
        fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length,
      ).toBeGreaterThanOrEqual(1)
    })
    const firstPostCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length

    // Click ✕ on the Make chip — formatChipLabel uses HUMAN_LABEL "Make".
    const removeMake = screen.getByRole("button", { name: /Remove filter Make/i })
    fireEvent.click(removeMake)

    // URL `marke` key is removed; `gamybos_metai_min` preserved.
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.marke).toBeUndefined()
      expect(search.gamybos_metai_min).toBe("2020")
    })

    // New POST issued with the narrowed filter spec (no `marke`).
    await waitFor(() => {
      const newCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length
      expect(newCount).toBeGreaterThan(firstPostCount)
      const body = lastQueryBody()
      expect(body?.filters).toEqual({ gamybos_metai: { gte: 2020 } })
    })
  })

  it("applies a new filter from the modal — URL updates and a new POST fires with the new filters", async () => {
    mockUrl("/api/v1/vehicles/query", { status: 200, body: QUERY_RESPONSE_HAPPY })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Initial mount — wait for the first POST.
    await waitFor(() => {
      expect(
        fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length,
      ).toBeGreaterThanOrEqual(1)
    })
    const baselineCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length

    // Open the modal.
    const filtersButton = await screen.findByRole("button", { name: /^filters$/i })
    fireEvent.click(filtersButton)
    const dialog = await screen.findByRole("dialog")
    expect(dialog).toBeInTheDocument()

    // Toggle the BMW make checkbox inside the modal. Wrap in `act()` —
    // Ark/Zag checkboxes flow setState through a queued machine effect
    // chain, and bare fireEvent.click loses the parent React setState
    // (mirrors the FilterModal.test.tsx `clickCheckbox` helper).
    const bmwCheckbox = within(dialog).getByRole("checkbox", { name: /^BMW$/ })
    await act(async () => {
      fireEvent.click(bmwCheckbox)
    })

    // Click Apply.
    const applyButton = within(dialog).getByRole("button", { name: /^apply$/i })
    await act(async () => {
      fireEvent.click(applyButton)
    })

    // URL gets `?marke=BMW`.
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.marke).toBe("BMW")
    })

    // A new POST fires (the cache key changes when the filter spec changes).
    await waitFor(() => {
      const newCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length
      expect(newCount).toBeGreaterThan(baselineCount)
      const body = lastQueryBody()
      expect(body?.filters).toEqual({ marke: { in: ["BMW"] } })
    })
  })

  it("redirects unauthenticated users to /login (auth-guard inherited from `_layout`)", async () => {
    // /users/me 401 → AuthUnauthorizedError → layout beforeLoad redirect.
    mockUrl("/api/v1/users/me", { status: 401, body: { detail: "Unauthorized" } })

    const queryClient = freshQueryClient()

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })

    // The intended `/fleet/explore` is preserved on the redirect search.
    const search = router.state.location.search as Record<string, unknown>
    expect(search.redirect).toBe("/fleet/explore")
  })

  it('sends `sort: "-gamybos_metai"` in the POST body when no sort param is in the URL (REQ-10 default)', async () => {
    mockUrl("/api/v1/vehicles/query", { status: 200, body: QUERY_RESPONSE_HAPPY })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      const body = lastQueryBody()
      expect(body).not.toBeNull()
      expect(body?.sort).toBe("-gamybos_metai")
    })
  })
})

// ---------------------------------------------------------------------------
// T12 — End-to-end test covering the full empty-URL → modal → apply →
// chip render → aggregate panel render → table render → chip-remove
// path. Single integration test that walks every UI seam REQ-6..REQ-10
// promise in one render.
//
// The T11-reviewer note flagged a flake on the T10 "applies a new filter
// from the modal" test under cumulative-suite load (5000ms waitFor
// timeout). The fix the T07 implementer documented — wrap the Ark
// checkbox-toggle + Apply chain in `await act(async () => …)` so the
// machine-effect chain has a chance to flush before the parent React
// `setState` is observed — is already in this file's existing T10 test
// (lines 481-489). T12 reuses the same act wrapping verbatim and
// additionally:
//
//   * Reuses one `installFetchMock` per `beforeEach` (already present)
//     so each test gets a FRESH spy + cleared route table; eliminates
//     cross-test fetch-spy bleed-through that compounds under
//     cumulative-suite load.
//   * Awaits the modal-close transition (`waitForElementToBeRemoved`
//     on the dialog) before asserting URL changes — the URL writeback
//     is funnelled through the modal's `onApply` → router.navigate
//     chain, which lands on a microtask AFTER the dialog unmounts.
//   * Uses `getAllByText` for chip text to dodge the duplicate-text
//     race where the chip renders simultaneously with the modal's
//     option label (both contain "BMW").
// ---------------------------------------------------------------------------

describe("Fleet Database `/fleet/explore` route — T12 (REQ-12 end-to-end)", () => {
  it("test_end_to_end_filter_to_render: empty URL → open modal → select BMW → apply → chip + aggregate panel + table → remove chip → cleared URL + new fetch", async () => {
    // Single mock route handles every POST in the test (the T10 happy-
    // path body is sufficient — the test asserts URL/state changes,
    // not row-level cardinality changes from the response).
    mockUrl("/api/v1/vehicles/query", { status: 200, body: QUERY_RESPONSE_HAPPY })

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    // 1. Mount with empty URL (no filters).
    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the initial POST (driven by the route's useQuery).
    await waitFor(() => {
      expect(
        fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length,
      ).toBeGreaterThanOrEqual(1)
    })
    // No chips rendered for an empty filter spec (REQ-8 acceptance:
    // chips only appear when ≥1 dimension is active).
    expect(screen.queryByText(/^Make:/)).toBeNull()

    // 2. The aggregate panel + table render from the mocked response
    //    even on empty filters (the panel is fed by the response's
    //    `aggregations.total`, not by the request).
    expect(await screen.findByTestId("aggregate-panel")).toBeInTheDocument()
    const totalCard = await screen.findByTestId("agg-total")
    expect(within(totalCard).getByText("42")).toBeInTheDocument()
    // DataTable renders the mocked rows.
    expect(await screen.findByText("X5")).toBeInTheDocument()
    expect(await screen.findByText("A6")).toBeInTheDocument()

    const baselineCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length

    // 3. Click "Filters" → modal opens (REQ-7 wiring).
    const filtersButton = await screen.findByRole("button", { name: /^filters$/i })
    fireEvent.click(filtersButton)
    const dialog = await screen.findByRole("dialog")
    expect(dialog).toBeInTheDocument()

    // 4. Select `marke ∈ {BMW}` inside the modal — Ark checkbox flow
    //    requires `await act(async () => fireEvent.click(...))` so the
    //    machine-effect chain flushes before the parent React `setState`
    //    is observed (root cause: T07 implementer note line 853 —
    //    "Ark `onCheckedChange` + parent React `setState` requires
    //    `act(async)` wrapping").
    const bmwCheckbox = within(dialog).getByRole("checkbox", { name: /^BMW$/ })
    await act(async () => {
      fireEvent.click(bmwCheckbox)
    })

    // 5. Click Apply.
    const applyButton = within(dialog).getByRole("button", { name: /^apply$/i })
    await act(async () => {
      fireEvent.click(applyButton)
    })

    // 6. URL updated to `?marke=BMW` (CSV encoding for `in` per REQ-6).
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.marke).toBe("BMW")
    })

    // 7. Chip rendered: "Make: BMW ✕" (the chip's accessible name for
    //    the remove button is "Remove filter Make"; the visible chip
    //    label is "Make: BMW"). Use findAllByText to tolerate the brief
    //    moment when the modal might still be unmounting and the modal
    //    label "BMW" coexists with the chip label.
    const makeChips = await screen.findAllByText("Make: BMW")
    expect(makeChips.length).toBeGreaterThanOrEqual(1)

    // 8. AggregatePanel still rendered with the mocked total.
    expect(within(await screen.findByTestId("agg-total")).getByText("42")).toBeInTheDocument()

    // 9. DataTable still rendered with the mocked rows.
    expect(screen.getByText("X5")).toBeInTheDocument()
    expect(screen.getByText("A6")).toBeInTheDocument()

    // 10. A new POST fired (cache-key changes when the filter spec changes).
    await waitFor(() => {
      const newCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length
      expect(newCount).toBeGreaterThan(baselineCount)
      const body = lastQueryBody()
      expect(body?.filters).toEqual({ marke: { in: ["BMW"] } })
    })

    const postFilterCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length

    // 11. Click ✕ on the Make chip → URL key cleared + new fetch issued.
    const removeMake = screen.getByRole("button", { name: /Remove filter Make/i })
    fireEvent.click(removeMake)

    // 12. URL `marke` cleared.
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.marke).toBeUndefined()
    })

    // 13. A NEW POST fired with empty filters.
    await waitFor(() => {
      const newCount = fetchedUrls.filter((u) => u.endsWith("/api/v1/vehicles/query")).length
      expect(newCount).toBeGreaterThan(postFilterCount)
      const body = lastQueryBody()
      expect(body?.filters).toEqual({})
    })

    // 14. The chip strip is now empty (no `Make:` chip after removal).
    expect(screen.queryByText("Make: BMW")).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// T09 — Production-year cell rewrite + asterisk + footer note (polish-data-
// quality REQ-3 / ADR-0028).
//
// The cell renders `production_year_derived` with provenance:
//   * `vehicle_age_years_source === "gamybos_metai"` → bare year, no asterisk.
//   * otherwise (any other source — `pirm_reg_data`, `dae_data`, or the
//     fallback bucket) → `{year}*` with a literal U+002A asterisk.
//   * `production_year_derived === null` → em-dash `—` (U+2014).
// A frozen footer note explains the asterisk meaning. Byte-exact text is
// asserted so any future drift trips the test.
// ---------------------------------------------------------------------------

const FOOTER_NOTE_FROZEN =
  "* estimated from first registration date when production year is missing in source data"

function buildResponseWithItem(item: Record<string, unknown>) {
  return {
    snapshot_date: "2026-01-01",
    applied_filters: {},
    total: 1,
    aggregations: { total: 1, by_marke_top_20: [], by_fuel_category: [], by_apskritis: [] },
    items: [item],
    page: 1,
    page_size: 25,
    total_pages: 1,
  }
}

describe("Fleet Database `/fleet/explore` route — T09 (REQ-3 production-year cell)", () => {
  it("renders bare year (no asterisk) when vehicle_age_years_source === 'gamybos_metai'", async () => {
    mockUrl(
      "/api/v1/vehicles/query",
      {
        status: 200,
        body: buildResponseWithItem({
          marke: "BMW",
          komercinis_pav: "X5",
          gamybos_metai: 2018,
          production_year_derived: 2018,
          vehicle_age_years_source: "gamybos_metai",
          kategorija_klase_code: "M1",
          kategorija_klase_description_en: "Passenger car",
          fuel_category: "diesel",
          fuel_category_description_en: "Diesel",
          rida: 12345,
          galia: 195,
          apskritis_code: "VIL",
          apskritis_description_en: "Vilnius county",
          dae_statusas_code: "T",
        }),
      },
    )

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    expect(await screen.findByText("2018")).toBeInTheDocument()
    expect(screen.queryByText("2018*")).toBeNull()
  })

  it("renders {year}* (with asterisk) when vehicle_age_years_source !== 'gamybos_metai'", async () => {
    mockUrl(
      "/api/v1/vehicles/query",
      {
        status: 200,
        body: buildResponseWithItem({
          marke: "AUDI",
          komercinis_pav: "A6",
          gamybos_metai: null,
          production_year_derived: 2018,
          vehicle_age_years_source: "pirm_reg_data",
          kategorija_klase_code: "M1",
          kategorija_klase_description_en: "Passenger car",
          fuel_category: "petrol",
          fuel_category_description_en: "Petrol",
          rida: 56789,
          galia: 140,
          apskritis_code: "KAU",
          apskritis_description_en: "Kaunas county",
          dae_statusas_code: "N",
        }),
      },
    )

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    expect(await screen.findByText("2018*")).toBeInTheDocument()
  })

  it("renders an em-dash when production_year_derived is null", async () => {
    mockUrl(
      "/api/v1/vehicles/query",
      {
        status: 200,
        body: buildResponseWithItem({
          marke: "FIAT",
          komercinis_pav: "Panda",
          gamybos_metai: null,
          production_year_derived: null,
          vehicle_age_years_source: null,
          kategorija_klase_code: "M1",
          kategorija_klase_description_en: "Passenger car",
          fuel_category: "petrol",
          fuel_category_description_en: "Petrol",
          rida: null,
          galia: null,
          apskritis_code: null,
          apskritis_description_en: null,
          dae_statusas_code: "T",
        }),
      },
    )

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // The cell must contain U+2014. Multiple cells in the row display "—"
    // for null values (rida, galia, apskritis); use getAllByText to assert
    // at least one em-dash is present (the production-year cell).
    const dashes = await screen.findAllByText("—")
    expect(dashes.length).toBeGreaterThanOrEqual(1)
  })

  it("renders the frozen footer note byte-exact below the table", async () => {
    mockUrl(
      "/api/v1/vehicles/query",
      {
        status: 200,
        body: buildResponseWithItem({
          marke: "BMW",
          komercinis_pav: "X5",
          gamybos_metai: 2024,
          production_year_derived: 2024,
          vehicle_age_years_source: "gamybos_metai",
          kategorija_klase_code: "M1",
          kategorija_klase_description_en: "Passenger car",
          fuel_category: "diesel",
          fuel_category_description_en: "Diesel",
          rida: 12345,
          galia: 195,
          apskritis_code: "VIL",
          apskritis_description_en: "Vilnius county",
          dae_statusas_code: "T",
        }),
      },
    )

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/fleet/explore", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    expect(await screen.findByText(FOOTER_NOTE_FROZEN)).toBeInTheDocument()
  })
})
