// Tests for `useBrandModelFilters` (dashboard-brand-model T09).
//
// The hook is a typed accessor over TanStack Router's URL search params for
// the `/brand-model` route. It exposes `{filters, setFilter, resetFilters}`
// and writes via `useNavigate({ search: (prev) => ({...prev, ...patch}) })`.
//
// Because the production route file (T11 — `/_layout/brand-model.tsx`) does
// NOT exist yet, the registered `routeTree.gen.ts` does not know about
// `/brand-model`. The hook therefore uses `useSearch({strict: false})`
// internally (canonical TanStack Router escape hatch — same pattern
// fleet.explore.tsx uses for the test-harness flow). These tests build a
// synthetic router harness with a single `/brand-model` route that owns the
// `validateSearch` schema.
//
// Coverage matrix (per tasks.md T09 acceptance bullets):
//   1. Round-trip: `setFilter({brand: ["BMW"]})` -> URL `?brand=BMW`; reading
//      back returns `{brand: ["BMW"]}`.
//   2. Multi-value: `{brand: ["BMW", "AUDI"]}` round-trips through
//      `?brand=BMW&brand=AUDI`.
//   3. Numeric: `{year_from: 2015}` round-trips through `?year_from=2015`
//      (NOT a string).
//   4. `resetFilters()` clears all 7 filter fields AND resets pagination
//      (`cursor`, `page_size`, `sort`) to defaults.
//   5. Setting a non-pagination filter resets `cursor` to undefined
//      (mitigates the cursor/URL-sync trap from design.md § Risks).

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
  parseSearchWith,
} from "@tanstack/react-router"
// `qss` is the URL-encoder TanStack Router ships internally for its
// `defaultParseSearch` / `defaultStringifySearch`. The default stringify
// wraps array values in JSON (`?brand=%5B%22BMW%22%5D`) which is INCOMPATIBLE
// with the wire format `lib/brand-model.ts` produces (repeated keys via
// `URLSearchParams.append` -> `?brand=BMW&brand=AUDI`) and what FastAPI
// consumes via `list[str]`. We swap in `qss.encode` (which renders arrays
// as repeated keys) so the URL-write side stays format-compatible with
// the lib URL-emit side and the backend's expected input shape.
import { encode as qssEncode } from "@tanstack/react-router"
import { act, render, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import {
  type BrandModelSearch,
  brandModelSearchSchema,
  useBrandModelFilters,
} from "./useBrandModelFilters"

// ---------------------------------------------------------------------------
// Test harness
// ---------------------------------------------------------------------------

function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

// Captures the hook's last return value AND the current URL search string
// after each render so tests can assert both axes (state side AND URL side)
// from a single hook mount.
interface HookCapture {
  filters: ReturnType<typeof useBrandModelFilters>["filters"]
  setFilter: ReturnType<typeof useBrandModelFilters>["setFilter"]
  resetFilters: ReturnType<typeof useBrandModelFilters>["resetFilters"]
}

function renderHookOnRoute(initialPath: string) {
  const captured: { current: HookCapture | null; lastUrl: string } = {
    current: null,
    lastUrl: initialPath,
  }

  function HookProbe() {
    const result = useBrandModelFilters()
    captured.current = result
    return null
  }

  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })

  const brandModelRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/brand-model",
    validateSearch: brandModelSearchSchema,
    component: HookProbe,
  })

  const routeTree = rootRoute.addChildren([brandModelRoute])
  const queryClient = makeQueryClient()
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
    // Use qss for both parse + stringify so arrays serialise as repeated keys
    // (?brand=BMW&brand=AUDI) — the format the lib + backend expect. Without
    // this override, the default `stringifySearchWith(JSON.stringify)` would
    // render `?brand=%5B%22BMW%22%5D` (a JSON-encoded array literal) and
    // the test assertions would fail.
    parseSearch: parseSearchWith((s) => {
      // Try JSON first (numbers, booleans, escaped strings); fall through
      // to the bare string when JSON.parse rejects.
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

  // Subscribe to history changes so tests can assert the URL writeback after
  // each `setFilter` / `resetFilters` call.
  router.history.subscribe(() => {
    captured.lastUrl = router.history.location.pathname + (router.history.location.search ?? "")
  })

  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )

  // Wait for the router to flush its initial render so the HookProbe component
  // mounts and the hook's first invocation captures into `captured.current`.
  // RouterProvider's first render is async (route resolution + lazy loaders).
  return { captured, router, ready: () => waitFor(() => expect(captured.current).not.toBeNull()) }
}

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Round-trip tests (REQ — task spec acceptance bullets)
// ---------------------------------------------------------------------------

describe("useBrandModelFilters", () => {
  it("round-trips a single brand filter through the URL", async () => {
    const { captured, router, ready } = renderHookOnRoute("/brand-model")
    await ready()

    expect(captured.current).not.toBeNull()
    expect(captured.current!.filters.brand).toBeUndefined()

    await act(async () => {
      captured.current!.setFilter({ brand: ["BMW"] })
      await router.invalidate()
    })

    // URL side: ?brand=BMW
    expect(router.history.location.search).toContain("brand=BMW")
    // State side: reading back the same array.
    expect(captured.current!.filters.brand).toEqual(["BMW"])
  })

  it("round-trips multi-value brand filter through repeated query keys", async () => {
    const { captured, router, ready } = renderHookOnRoute("/brand-model")
    await ready()

    await act(async () => {
      captured.current!.setFilter({ brand: ["BMW", "AUDI"] })
      await router.invalidate()
    })

    // The URL must use repeated keys (?brand=BMW&brand=AUDI), NOT comma-joined
    // and NOT bracketed (?brand[]=...). TanStack Router's default search
    // serialiser emits repeated keys for array values.
    const search = router.history.location.search
    // Must contain two `brand=` occurrences.
    const brandOccurrences = (search.match(/brand=/g) ?? []).length
    expect(brandOccurrences).toBe(2)
    expect(search).toContain("brand=BMW")
    expect(search).toContain("brand=AUDI")

    // State side: reading back preserves order.
    expect(captured.current!.filters.brand).toEqual(["BMW", "AUDI"])
  })

  it("round-trips a numeric year_from as a number, not a string", async () => {
    const { captured, router, ready } = renderHookOnRoute("/brand-model")
    await ready()

    await act(async () => {
      captured.current!.setFilter({ year_from: 2015 })
      await router.invalidate()
    })

    expect(router.history.location.search).toContain("year_from=2015")
    // Critical: the validator must coerce the URL string back to a number.
    expect(captured.current!.filters.year_from).toBe(2015)
    expect(typeof captured.current!.filters.year_from).toBe("number")
  })

  it("resetFilters clears all 7 filter fields AND resets pagination to defaults", async () => {
    // Seed every axis + pagination via initial URL so the reset is meaningful.
    const seeded =
      "/brand-model?brand=BMW&model=320&year_from=2015&year_to=2020" +
      "&region=KAU&fuel=Dyzelinas&owner_type=PRIVATUS&status=T" +
      "&cursor=42&page_size=10&sort=-gamybos_metai"
    const { captured, router, ready } = renderHookOnRoute(seeded)
    await ready()

    // Sanity: every axis hydrated from URL.
    expect(captured.current!.filters.brand).toEqual(["BMW"])
    expect(captured.current!.filters.year_from).toBe(2015)
    expect(captured.current!.filters.status).toBe("T")

    await act(async () => {
      captured.current!.resetFilters()
      await router.invalidate()
    })

    // URL side: every axis cleared.
    const search = router.history.location.search
    expect(search).not.toContain("brand=")
    expect(search).not.toContain("model=")
    expect(search).not.toContain("year_from=")
    expect(search).not.toContain("year_to=")
    expect(search).not.toContain("region=")
    expect(search).not.toContain("fuel=")
    expect(search).not.toContain("owner_type=")
    expect(search).not.toContain("status=")
    // Pagination cleared too (cursor/page_size/sort revert to defaults =
    // undefined — the spec uses URL-default-omission semantics).
    expect(search).not.toContain("cursor=")
    expect(search).not.toContain("page_size=")
    expect(search).not.toContain("sort=")

    // State side: every axis is undefined / default.
    const f = captured.current!.filters
    expect(f.brand).toBeUndefined()
    expect(f.model).toBeUndefined()
    expect(f.year_from).toBeUndefined()
    expect(f.year_to).toBeUndefined()
    expect(f.region).toBeUndefined()
    expect(f.fuel).toBeUndefined()
    expect(f.owner_type).toBeUndefined()
    expect(f.status).toBeUndefined()
  })

  it("setting a non-pagination filter resets cursor to undefined", async () => {
    // Seed a non-default cursor so the reset behaviour is observable.
    const seeded = "/brand-model?cursor=42&page_size=10&sort=-gamybos_metai"
    const { captured, router, ready } = renderHookOnRoute(seeded)
    await ready()

    expect((captured.current!.filters as BrandModelSearch).cursor).toBe(42)

    await act(async () => {
      captured.current!.setFilter({ brand: ["BMW"] })
      await router.invalidate()
    })

    // The brand filter landed AND cursor was reset (URL-side: no cursor= key
    // remains). Avoiding the cursor/URL-sync trap from design.md § Risks.
    const search = router.history.location.search
    expect(search).toContain("brand=BMW")
    expect(search).not.toContain("cursor=")

    // State side: cursor reverts to undefined; brand applied.
    expect((captured.current!.filters as BrandModelSearch).cursor).toBeUndefined()
    expect(captured.current!.filters.brand).toEqual(["BMW"])
  })

  it("setting a pagination field (cursor) does NOT reset the cursor itself", async () => {
    // Pagination-only updates must NOT trigger the reset (otherwise paging
    // through results would be impossible).
    const { captured, router, ready } = renderHookOnRoute("/brand-model?brand=BMW")
    await ready()

    await act(async () => {
      captured.current!.setFilter({ cursor: 2 })
      await router.invalidate()
    })

    const search = router.history.location.search
    expect(search).toContain("cursor=2")
    expect(search).toContain("brand=BMW")
    expect((captured.current!.filters as BrandModelSearch).cursor).toBe(2)
    expect(captured.current!.filters.brand).toEqual(["BMW"])
  })
})
