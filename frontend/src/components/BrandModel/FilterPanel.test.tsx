// Tests for `<FilterPanel />` (dashboard-brand-model T11).
//
// The FilterPanel is the sidebar-style filter form for the `/brand-model`
// route. Inputs write through the URL via `useBrandModelFilters().setFilter`
// (T09 hook) — which routes through TanStack Router's `useNavigate`. These
// tests build a synthetic router harness (mirroring `useBrandModelFilters.test.tsx`)
// with `stringifySearch: qss.encode` overridden so array values render as
// repeated query keys (`?brand=BMW&brand=AUDI`) — the wire format the lib +
// backend expect.
//
// Coverage matrix (per tasks.md T11 acceptance bullets for FilterPanel):
//   1. Selecting a brand updates the URL to `?brand=<X>`.
//   2. Model autocomplete is `disabled` until at least one brand is selected.
//   3. No `/models` request fires while the model autocomplete is disabled.
//   4. `Reset filters` button click clears all filter params.
//   5. Brand input debounces input by 250 ms.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
  encode as qssEncode,
  parseSearchWith,
} from "@tanstack/react-router"
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import { brandModelSearchSchema } from "@/hooks/useBrandModelFilters"

import { FilterPanel } from "./FilterPanel"

// ---------------------------------------------------------------------------
// jsdom polyfill — Chakra's Select / Combobox-like primitives may use
// `matchMedia` indirectly via next-themes; mirrors `renderWithProviders`.
// ---------------------------------------------------------------------------

if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  })
}

// ---------------------------------------------------------------------------
// Router test harness — same shape as `useBrandModelFilters.test.tsx`.
// ---------------------------------------------------------------------------

function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

function renderFilterPanelOnRoute(initialPath: string) {
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })

  const brandModelRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/brand-model",
    validateSearch: brandModelSearchSchema,
    component: FilterPanel,
  })

  const routeTree = rootRoute.addChildren([brandModelRoute])
  const queryClient = makeQueryClient()
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
    parseSearch: parseSearchWith((s) => {
      try {
        return JSON.parse(s)
      } catch {
        return s
      }
    }),
    stringifySearch: (search: Record<string, unknown>) => {
      const out: Record<string, unknown> = {}
      for (const [key, value] of Object.entries(search)) {
        if (value === undefined) continue
        out[key] = value
      }
      const str = qssEncode(out)
      return str ? `?${str}` : ""
    },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <CustomProvider>
        <RouterProvider router={router} />
      </CustomProvider>
    </QueryClientProvider>,
  )

  return { router, queryClient }
}

// ---------------------------------------------------------------------------
// Fetch-spy installer — assert the FilterPanel does NOT fire `/models` while
// the brand axis is empty (the spec's REQ-14 "model autocomplete disabled
// until brand is selected" UX guard).
// ---------------------------------------------------------------------------

let fetchSpy: MockInstance | null = null
let fetchedUrls: string[] = []

function installFetchSpy() {
  fetchedUrls = []
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    fetchedUrls.push(url)
    // Default: empty 200 — none of the FilterPanel tests rely on response shape.
    return new Response("{}", {
      status: 200,
      headers: { "Content-Type": "application/json" },
    })
  })
}

beforeEach(() => {
  installFetchSpy()
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  fetchedUrls = []
  vi.useRealTimers()
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("FilterPanel", () => {
  it("renders the 8 frozen filter labels", async () => {
    renderFilterPanelOnRoute("/brand-model")

    expect(await screen.findByText("Brand")).toBeInTheDocument()
    expect(screen.getByText("Model")).toBeInTheDocument()
    expect(screen.getByText("Year from")).toBeInTheDocument()
    expect(screen.getByText("Year to")).toBeInTheDocument()
    expect(screen.getByText("Region")).toBeInTheDocument()
    expect(screen.getByText("Fuel")).toBeInTheDocument()
    expect(screen.getByText("Owner type")).toBeInTheDocument()
    expect(screen.getByText("Status")).toBeInTheDocument()
  })

  it("renders the byte-exact `Reset filters` button label", async () => {
    renderFilterPanelOnRoute("/brand-model")
    expect(await screen.findByRole("button", { name: "Reset filters" })).toBeInTheDocument()
  })

  it("typing a brand into the input updates the URL to `?brand=<X>` (after debounce)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { router } = renderFilterPanelOnRoute("/brand-model")

    const brandInput = await screen.findByLabelText("Brand")
    await act(async () => {
      fireEvent.change(brandInput, { target: { value: "BMW" } })
    })
    // Before debounce window elapses, URL is unchanged.
    expect(router.history.location.search).not.toContain("brand=BMW")

    // Advance the fake-time clock past the 250 ms debounce window.
    await act(async () => {
      vi.advanceTimersByTime(260)
      await router.invalidate()
    })
    await waitFor(() => {
      expect(router.history.location.search).toContain("brand=BMW")
    })
  })

  it("model input is disabled when brand axis is empty", async () => {
    renderFilterPanelOnRoute("/brand-model")
    const modelInput = await screen.findByLabelText("Model")
    expect(modelInput).toBeDisabled()
    expect(modelInput).toHaveAttribute("aria-disabled", "true")
  })

  it("model input is enabled when at least one brand is in the URL", async () => {
    renderFilterPanelOnRoute("/brand-model?brand=BMW")
    const modelInput = await screen.findByLabelText("Model")
    expect(modelInput).not.toBeDisabled()
  })

  it("does NOT fire any `/models` request while the model input is disabled", async () => {
    renderFilterPanelOnRoute("/brand-model")
    // Wait for the FilterPanel to mount and any initial effects to flush.
    await screen.findByLabelText("Model")
    // Give react-query / fetch a tick to fan out anything if it would.
    await act(async () => {
      await Promise.resolve()
    })
    const modelsCalls = fetchedUrls.filter((u) => u.includes("/api/v1/vehicles/models"))
    expect(modelsCalls).toHaveLength(0)
  })

  it("clicking `Reset filters` clears all filter params", async () => {
    const seeded =
      "/brand-model?brand=BMW&model=320&year_from=2015&year_to=2020" +
      "&region=KAU&fuel=Dyzelinas&owner_type=PRIVATUS&status=T"
    const { router } = renderFilterPanelOnRoute(seeded)

    const resetButton = await screen.findByRole("button", { name: "Reset filters" })
    await act(async () => {
      fireEvent.click(resetButton)
      await router.invalidate()
    })

    const search = router.history.location.search
    expect(search).not.toContain("brand=")
    expect(search).not.toContain("model=")
    expect(search).not.toContain("year_from=")
    expect(search).not.toContain("year_to=")
    expect(search).not.toContain("region=")
    expect(search).not.toContain("fuel=")
    expect(search).not.toContain("owner_type=")
    expect(search).not.toContain("status=")
  })
})
