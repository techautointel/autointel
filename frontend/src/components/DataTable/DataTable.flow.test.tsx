// T06 — End-to-end DataTable flow integration test (REQ-11, REQ-12, REQ-13).
//
// Mounts the production `<DataTable>` (from T05) inside a synthetic TanStack
// Router memory-history harness so REQ-11's URL → state → wire round-trip is
// exercised end-to-end. The test walks five axes:
//
//   1. Initial mount  (REQ-11 — URL hydrates page / sort / search / filter).
//   2. Sort axis      (REQ-7 — header click replaces single-column sort).
//   3. Filter axis    (REQ-9 — typing into a filter input debounces 300ms).
//   4. Search axis    (REQ-8 — typing into the search input debounces 300ms).
//   5. Pagination     (REQ-6 — Next preserves the other axes).
//
// Each transition asserts BOTH the wire-side `fetchSpy.mock.calls[i][0]` URL
// AND the URL-writeback into `router.history.location.search`, confirming the
// codec from `lib/table.ts` (URL `filter_<col>` ↔ wire `filter[<col>]`) lines
// up in both directions.
//
// All mocked responses are typed as `Page<TRow>` to keep the contract honest
// at compile time (REQ-13 acceptance bullet).
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` (NOT `global.fetch`) — the
// project's vitest config + jsdom environment expose `fetch` on `globalThis`,
// matching the baseline-fix the orchestrator landed before T05.

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
  useNavigate,
  useSearch,
} from "@tanstack/react-router"
import { type ColumnDef, createColumnHelper } from "@tanstack/react-table"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import {
  type Page,
  type TableSearch,
  searchFromTableQuery,
  tableQueryFromSearch,
  tableSearchSchema,
} from "@/lib/table"
import { renderWithProviders } from "@/test/renderWithProviders"

import { DataTable } from "./index"

// ---------------------------------------------------------------------------
// Fixture row + columns
// ---------------------------------------------------------------------------

interface ThingRow {
  id: string
  name: string
  region: string
  brand: string
}

const helper = createColumnHelper<ThingRow>()

function makeColumns(): ColumnDef<ThingRow, string>[] {
  return [
    helper.accessor("name", {
      id: "name",
      header: "Name",
      enableSorting: true,
    }),
    helper.accessor("region", {
      id: "region",
      header: "Region",
      enableSorting: false,
      meta: { filterable: true },
    }),
    helper.accessor("brand", {
      id: "brand",
      header: "Brand",
      enableSorting: true,
      meta: { filterable: true },
    }),
  ] as ColumnDef<ThingRow, string>[]
}

// `Page<ThingRow>` everywhere — REQ-13 contract honesty.
const FIXTURE_PAGE: Page<ThingRow> = {
  items: [
    { id: "1", name: "Foo", region: "Vilnius", brand: "BMW" },
    { id: "2", name: "Bar", region: "Vilnius", brand: "BMW" },
  ],
  total: 100, // > 25 so pagination is meaningful (totalPages == 4).
  page: 2,
  page_size: 25,
}

function jsonResponse(payload: Page<ThingRow>, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  })
}

// Read the URL string from the most recent fetch call. Avoids `.at(-1)` so the
// test compiles under the project's ES2020 target (mirrors DataTable.test.tsx).
function lastFetchUrl(spy: MockInstance): string {
  const calls = spy.mock.calls
  if (calls.length === 0) return ""
  const last = calls[calls.length - 1]
  return String(last[0] ?? "")
}

// ---------------------------------------------------------------------------
// Router harness — synthetic root + a single `/things` child wired to the
// table. Mirrors the `-settings-flow.test.tsx` re-parenting pattern but builds
// the consumer route inline since the table-foundation spec does NOT ship a
// production route file (REQ-11 is exercised through this harness, per
// design.md test-strategy).
// ---------------------------------------------------------------------------

function freshQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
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

  const thingsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/things",
    validateSearch: tableSearchSchema(["region", "brand"]),
    component: ThingsPage,
  })

  const routeTree = rootRoute.addChildren([thingsRoute])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// The route component — wires `useSearch` + `useNavigate` to the DataTable's
// `initialState` + `onQueryChange` props. This is the bridge T05 deliberately
// kept out of `<DataTable>` itself so unit tests don't need router context.
//
// `strict: false` on `useSearch` bypasses the registered-routeTree type guard
// (the synthetic `/things` route in this harness is intentionally NOT in the
// generated `routeTree.gen.ts` — table-foundation ships zero production
// routes per design.md). Likewise the `useNavigate` call casts through
// `as never` because TanStack Router's `to` parameter is typed against the
// registered tree.
function ThingsPage() {
  const search = useSearch({ strict: false }) as unknown as TableSearch
  const navigate = useNavigate()

  return (
    <DataTable<ThingRow>
      columns={makeColumns()}
      endpoint="/api/v1/things"
      queryKey={["things"]}
      initialState={tableQueryFromSearch(search)}
      onQueryChange={(q) => {
        // Cast to `Record<string, unknown>` so TanStack Router accepts the
        // dynamic `filter_<col>` keys we emit from `searchFromTableQuery`.
        const next = searchFromTableQuery(q) as unknown as Record<string, unknown>
        void navigate({
          to: "/things" as never,
          search: () => next,
          replace: true,
        })
      }}
    />
  )
}

// ---------------------------------------------------------------------------
// Test lifecycle
// ---------------------------------------------------------------------------

let fetchSpy: MockInstance

beforeEach(() => {
  // `mockImplementation` (not `mockResolvedValue`) so each call gets a FRESH
  // `Response` object — `Response` bodies are stream-backed and can only be
  // read once, so reusing the same instance across multiple fetches would
  // surface as "body has already been consumed" → react-query treats it as
  // a network error → table flips to its error state mid-flow.
  fetchSpy = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async () => jsonResponse(FIXTURE_PAGE))
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// REQ-11: full end-to-end flow — initial URL hydrates state -> fetch URL.
//
// Five axes asserted in one ordered walk so the harness only mounts once
// (keeps the suite fast — Accept criterion: < 5 seconds).
// ---------------------------------------------------------------------------

describe("DataTable flow — URL ↔ state ↔ wire round-trip (REQ-11/12/13)", () => {
  it("hydrates initial state from the URL and fires exactly one fetch on mount", async () => {
    const queryClient = freshQueryClient()
    const router = buildRouter({
      initialPath: "/things?page=2&sort=-name&search=BMW&filter_region=Vilnius",
      queryClient,
    })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the first fetch to fire.
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled()
    })

    // The initial-mount fetch URL contains every axis from the URL.
    const url0 = String(fetchSpy.mock.calls[0][0])
    expect(url0).toContain("/api/v1/things?")
    expect(url0).toContain("page=2")
    expect(url0).toContain("page_size=25")
    expect(url0).toContain("sort=-name")
    expect(url0).toContain("search=BMW")
    // Wire form uses bracket keys (NOT URL form `filter_region`).
    expect(url0).toContain("filter[region]=Vilnius")

    // Exactly one fetch on mount (no double-mount, no extra refetch).
    expect(fetchSpy.mock.calls).toHaveLength(1)
  })

  it("walks sort / filter / search / paginate axes and writes each back to the URL", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })

    const queryClient = freshQueryClient()
    const router = buildRouter({
      initialPath: "/things?page=2&sort=-name&search=BMW&filter_region=Vilnius",
      queryClient,
    })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // ---- 0. Initial mount fetch (REQ-11 hydration) -----------------------
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled()
    })
    expect(String(fetchSpy.mock.calls[0][0])).toContain("filter[region]=Vilnius")

    // Wait for the table to render its rows so subsequent interactions land
    // on a fully-mounted UI (Next button needs `result.data` to enable, and
    // the search/filter inputs need their initial defaultValues painted).
    await screen.findByText("Foo")

    // ---- 1. Sort axis (REQ-7) -------------------------------------------
    // Click the "Brand" header — replaces the active `-name` sort with `brand`.
    const brandHeader = screen.getByRole("columnheader", { name: /Brand/i })
    fireEvent.click(brandHeader)

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toContain("sort=brand")
      expect(url).not.toContain("sort=-name")
    })
    // URL writeback: `sort=brand` replaces `sort=-name`. Page resets to 1
    // because sort changes reset pagination (matches REQ-7 semantics in the
    // component).
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.sort).toBe("brand")
    })

    // ---- 2. Filter axis (REQ-9) ------------------------------------------
    // Type "BMW" into the brand filter input. The pre-existing `filter_region`
    // must be preserved alongside the new `filter_brand`.
    const brandFilterInput = screen.getByLabelText("Filter brand")
    fireEvent.change(brandFilterInput, { target: { value: "BMW" } })

    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toContain("filter[brand]=BMW")
      expect(url).toContain("filter[region]=Vilnius")
    })
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.filter_brand).toBe("BMW")
      expect(search.filter_region).toBe("Vilnius")
    })

    // ---- 3. Search axis (REQ-8) ------------------------------------------
    // Replace "BMW" with "Audi". Debounce 300ms.
    const searchInput = screen.getByLabelText("Search")
    fireEvent.change(searchInput, { target: { value: "Audi" } })

    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toContain("search=Audi")
      expect(url).not.toContain("search=BMW")
      // Other axes preserved (filter_region from the URL, filter_brand from
      // the previous interaction, sort from earlier in this walk).
      expect(url).toContain("filter[region]=Vilnius")
      expect(url).toContain("filter[brand]=BMW")
      expect(url).toContain("sort=brand")
    })
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.search).toBe("Audi")
    })

    // Wait for the rows to repaint after the search refetch so the Next
    // button has fresh totalPages data (and is enabled for the next step).
    await screen.findByText("Foo")

    // ---- 4. Pagination axis (REQ-6) --------------------------------------
    // Search/filter changes reset page to 1 in the component; total=100 →
    // totalPages=4 → Next is enabled. Click it to advance to page=2.
    const nextButton = screen.getByRole("button", { name: /next/i })
    fireEvent.click(nextButton)

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toContain("page=2")
      // Other axes preserved.
      expect(url).toContain("sort=brand")
      expect(url).toContain("search=Audi")
      expect(url).toContain("filter[region]=Vilnius")
      expect(url).toContain("filter[brand]=BMW")
    })
    await waitFor(() => {
      const search = router.state.location.search as Record<string, unknown>
      expect(search.page).toBe(2)
    })
  })
})
