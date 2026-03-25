// Component-level tests for the `<DataTable>` primitive (T05 — table-foundation).
//
// These tests cover REQ-5 (mount + types), REQ-6 (paginate + disable-while-fetching),
// REQ-7 (sort toggle + non-sortable opt-out), REQ-8 (search debounce),
// REQ-9 (filter row + per-column inputs), and REQ-10 (loading / error / empty).
//
// The component is router-agnostic by design (REQ-11's URL bridge lives in T07's
// flow test); the unit tests here drive state via the optional `onQueryChange`
// callback and observe the wire URL on the mocked `fetch` spy.
//
// Mock convention: `vi.spyOn(globalThis, "fetch")` (NOT `global.fetch`) — the
// project's vitest config + jsdom environment expose `fetch` on `globalThis`.

import { QueryClient } from "@tanstack/react-query"
import { type ColumnDef, createColumnHelper } from "@tanstack/react-table"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { type Page, TableNetworkError } from "@/lib/table"
import { renderWithProviders } from "@/test/renderWithProviders"

import { DataTable, type DataTableProps } from "./index"

// Fixture row shape used across the tests.
interface FixtureRow {
  id: string
  col1: string
  col2: string
  region: string
}

const helper = createColumnHelper<FixtureRow>()

function makeColumns(opts?: {
  col1Sortable?: boolean
  col2Sortable?: boolean
  regionFilterable?: boolean
  col1Filterable?: boolean
}): ColumnDef<FixtureRow, string>[] {
  const {
    col1Sortable = true,
    col2Sortable = true,
    regionFilterable = false,
    col1Filterable = false,
  } = opts ?? {}
  return [
    helper.accessor("col1", {
      id: "col1",
      header: "Col 1",
      enableSorting: col1Sortable,
      meta: { filterable: col1Filterable },
    }),
    helper.accessor("col2", {
      id: "col2",
      header: "Col 2",
      enableSorting: col2Sortable,
    }),
    helper.accessor("region", {
      id: "region",
      header: "Region",
      enableSorting: false,
      meta: { filterable: regionFilterable },
    }),
  ] as ColumnDef<FixtureRow, string>[]
}

function makePage(items: FixtureRow[], total = items.length, page = 1): Page<FixtureRow> {
  return { items, total, page, page_size: 25 }
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  })
}

// Read the URL string from the last fetch invocation tracked by the spy.
// Avoids `.at(-1)` so the test compiles under the project's ES2020 target.
function lastFetchUrl(spy: {
  mock: { calls: ReadonlyArray<readonly [unknown, ...unknown[]]> }
}): string {
  const calls = spy.mock.calls
  if (calls.length === 0) return ""
  const last = calls[calls.length - 1]
  return String(last[0] ?? "")
}

const FIXTURE_ROWS: FixtureRow[] = [
  { id: "1", col1: "alpha", col2: "first", region: "Vilnius" },
  { id: "2", col1: "bravo", col2: "second", region: "Kaunas" },
  { id: "3", col1: "charlie", col2: "third", region: "Klaipeda" },
]

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function renderDataTable(props: Partial<DataTableProps<FixtureRow>> = {}) {
  const merged: DataTableProps<FixtureRow> = {
    columns: props.columns ?? makeColumns(),
    endpoint: props.endpoint ?? "/api/v1/things",
    queryKey: props.queryKey ?? ["things"],
    initialState: props.initialState,
    onQueryChange: props.onQueryChange,
  }
  return renderWithProviders(<DataTable<FixtureRow> {...merged} />)
}

describe("<DataTable> — mount (REQ-5)", () => {
  it("renders three rows in the body and column headers in the header after fetch resolves", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable()

    // Column headers from the columns array.
    expect(await screen.findByRole("columnheader", { name: "Col 1" })).toBeInTheDocument()
    expect(screen.getByRole("columnheader", { name: "Col 2" })).toBeInTheDocument()
    expect(screen.getByRole("columnheader", { name: "Region" })).toBeInTheDocument()

    // After the fetch resolves, the three fixture rows are rendered.
    await waitFor(() => {
      expect(screen.getByText("alpha")).toBeInTheDocument()
    })
    expect(screen.getByText("bravo")).toBeInTheDocument()
    expect(screen.getByText("charlie")).toBeInTheDocument()

    expect(fetchSpy).toHaveBeenCalled()
  })
})

describe("<DataTable> — loading state (REQ-10)", () => {
  it("renders the Loading table data spinner while the fetch is in flight", async () => {
    // Hold the promise unresolved so the loading state stays mounted.
    let resolveFetch: ((value: Response) => void) | undefined
    const pending = new Promise<Response>((resolve) => {
      resolveFetch = resolve
    })
    vi.spyOn(globalThis, "fetch").mockReturnValueOnce(pending as unknown as Promise<Response>)

    renderDataTable()

    expect(await screen.findByLabelText("Loading table data")).toBeInTheDocument()

    // Resolve cleanly so the test doesn't leak unresolved promises.
    resolveFetch?.(jsonResponse(makePage([])))
  })
})

describe("<DataTable> — empty state (REQ-10)", () => {
  it("renders 'No results.' when items.length === 0", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(makePage([], 0)))

    renderDataTable()

    expect(await screen.findByText("No results.")).toBeInTheDocument()
  })
})

describe("<DataTable> — error state (REQ-10)", () => {
  it("renders 'Failed to load data.' + a retry button on error; clicking retry refetches", async () => {
    // `dataTableQueryOptions` now retries non-401 errors up to 3 times
    // (failureCount cap mirrors `lib/auth.ts` / `lib/settings.ts`). To surface
    // the error UI within a unit test, the fetch must reject for the initial
    // attempt + all 3 automatic retries (4 total). Set `retryDelay: 0` on the
    // injected QueryClient so the auto-retries fire back-to-back without
    // exponential backoff (otherwise the test would take ~7 seconds).
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new TableNetworkError("boom"))
      .mockRejectedValueOnce(new TableNetworkError("boom"))
      .mockRejectedValueOnce(new TableNetworkError("boom"))
      .mockRejectedValueOnce(new TableNetworkError("boom"))
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    const queryClient = new QueryClient({
      defaultOptions: {
        queries: { retryDelay: 0, gcTime: 0 },
        mutations: { retry: false },
      },
    })

    renderWithProviders(
      <DataTable<FixtureRow>
        columns={makeColumns()}
        endpoint="/api/v1/things"
        queryKey={["things"]}
      />,
      { queryClient },
    )

    expect(await screen.findByText("Failed to load data.")).toBeInTheDocument()
    const retry = screen.getByRole("button", { name: /retry/i })
    expect(retry).toBeInTheDocument()

    const callsBefore = fetchSpy.mock.calls.length
    fireEvent.click(retry)

    await waitFor(() => {
      expect(fetchSpy.mock.calls.length).toBeGreaterThan(callsBefore)
    })

    // After the retry-button-driven refetch resolves, rows render.
    expect(await screen.findByText("alpha")).toBeInTheDocument()
  })
})

describe("<DataTable> — sort toggle (REQ-7)", () => {
  it("cycles a sortable column header through asc -> desc -> none and replaces sort on a different column", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable()

    // Wait for the initial fetch to settle.
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled()
    })

    const col1Header = screen.getByRole("columnheader", { name: "Col 1" })

    // Click 1: asc on col1.
    fireEvent.click(col1Header)
    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toMatch(/(?:^|[?&])sort=col1(?:&|$)/)
    })

    // Click 2: desc on col1.
    fireEvent.click(col1Header)
    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toMatch(/(?:^|[?&])sort=-col1(?:&|$)/)
    })

    // Click 3: clear sort.
    fireEvent.click(col1Header)
    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).not.toContain("sort=")
    })

    // Click on col2: replaces (single-column invariant) — no col1 in URL.
    const col2Header = screen.getByRole("columnheader", { name: "Col 2" })
    fireEvent.click(col2Header)
    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toMatch(/(?:^|[?&])sort=col2(?:&|$)/)
      expect(url).not.toContain("col1")
    })
  })
})

describe("<DataTable> — non-sortable column (REQ-7)", () => {
  it("does not issue a new fetch when a non-sortable column header is clicked", async () => {
    const columns = makeColumns({ col1Sortable: false })
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable({ columns })

    // Wait for initial fetch.
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled()
    })
    const callsBefore = fetchSpy.mock.calls.length

    // Click the non-sortable header — no new fetch should fire.
    const col1Header = screen.getByRole("columnheader", { name: "Col 1" })
    fireEvent.click(col1Header)

    // Give react-query a tick to (not) refetch.
    await new Promise((r) => setTimeout(r, 50))
    expect(fetchSpy.mock.calls.length).toBe(callsBefore)
  })
})

describe("<DataTable> — paginate (REQ-6)", () => {
  it("clicking Next advances page=2 and preserves sort/search/filter", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 100)))

    renderDataTable({
      columns: makeColumns({ regionFilterable: true }),
      initialState: {
        sort: "-col1",
        search: "BMW",
        filters: { region: "Vilnius" },
      },
    })

    // Wait for data to land so totalPages > 1 and Next is enabled.
    expect(await screen.findByText("alpha")).toBeInTheDocument()

    const next = screen.getByRole("button", { name: /next/i })
    fireEvent.click(next)

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toContain("page=2")
      expect(url).toContain("page_size=25")
      expect(url).toContain("sort=-col1")
      expect(url).toContain("search=BMW")
      expect(url).toContain("filter[region]=Vilnius")
    })
  })

  it("disables pagination buttons while a fetch is in flight", async () => {
    // Hold the fetch promise so isFetching stays true.
    let resolveFetch: ((value: Response) => void) | undefined
    const pending = new Promise<Response>((resolve) => {
      resolveFetch = resolve
    })
    vi.spyOn(globalThis, "fetch").mockReturnValue(pending as unknown as Promise<Response>)

    renderDataTable({ initialState: { page: 2 } })

    const next = await screen.findByRole("button", { name: /next/i })
    const prev = screen.getByRole("button", { name: /prev/i })

    // Either `disabled` attr or `aria-disabled="true"` qualifies.
    function isDisabled(el: HTMLElement) {
      return (
        (el as HTMLButtonElement).disabled === true || el.getAttribute("aria-disabled") === "true"
      )
    }
    expect(isDisabled(next)).toBe(true)
    expect(isDisabled(prev)).toBe(true)

    // Resolve cleanly to prevent leaks.
    resolveFetch?.(jsonResponse(makePage([], 0)))
  })
})

describe("<DataTable> — search debounce (REQ-8)", () => {
  it("collapses three rapid keystrokes into one fetch with the final search value", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable()

    // Allow the initial fetch to fire.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled()
    })

    const callsBefore = fetchSpy.mock.calls.length
    const searchInput = screen.getByLabelText("Search")

    // Three keystrokes within the 300ms window.
    fireEvent.change(searchInput, { target: { value: "B" } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50)
    })
    fireEvent.change(searchInput, { target: { value: "BM" } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50)
    })
    fireEvent.change(searchInput, { target: { value: "BMW" } })

    // Cross the debounce boundary.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })

    await waitFor(() => {
      expect(fetchSpy.mock.calls.length).toBe(callsBefore + 1)
    })
    const url = lastFetchUrl(fetchSpy)
    expect(url).toContain("search=BMW")
  })
})

describe("<DataTable> — filter row presence (REQ-9)", () => {
  it("renders exactly one filter input when one column is filterable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable({ columns: makeColumns({ regionFilterable: true }) })

    const filterInput = await screen.findByLabelText("Filter region")
    expect(filterInput).toBeInTheDocument()
    // Only one filter input is rendered; non-filterable columns produce empty cells.
    const allFilterInputs = screen.queryAllByLabelText(/^Filter /)
    expect(allFilterInputs).toHaveLength(1)
  })

  it("renders no filter row when no column is filterable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable({ columns: makeColumns() })

    // Wait for the table to mount/render so the lack of filter inputs is meaningful.
    await screen.findByRole("columnheader", { name: "Col 1" })
    expect(screen.queryAllByLabelText(/^Filter /)).toHaveLength(0)
  })
})

describe("<DataTable> — filter input wire (REQ-9)", () => {
  it("typing into the filter input issues a fetch with filter[region]=...; clearing removes the param", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(makePage(FIXTURE_ROWS, 3)))

    renderDataTable({ columns: makeColumns({ regionFilterable: true }) })

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled()
    })

    const filterInput = screen.getByLabelText("Filter region")

    fireEvent.change(filterInput, { target: { value: "Vilnius" } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).toContain("filter[region]=Vilnius")
    })

    // Clear the filter — next fetch must omit filter[region].
    fireEvent.change(filterInput, { target: { value: "" } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })

    await waitFor(() => {
      const url = lastFetchUrl(fetchSpy)
      expect(url).not.toContain("filter[region]")
    })
  })
})

describe("<DataTable> — type compile smoke (REQ-5)", () => {
  it("imports DataTable + DataTableProps<TRow> from the public barrel", () => {
    // The mere fact that this test file imports `DataTable` and the
    // `DataTableProps<FixtureRow>` type from `@/components/DataTable` and
    // that `npx tsc --noEmit` is clean satisfies the compile-time gate.
    const props: DataTableProps<FixtureRow> = {
      columns: makeColumns(),
      endpoint: "/api/v1/things",
      queryKey: ["things"],
    }
    expect(typeof DataTable).toBe("function")
    expect(props.endpoint).toBe("/api/v1/things")
  })
})
