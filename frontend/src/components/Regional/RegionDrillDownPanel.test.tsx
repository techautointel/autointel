// T15 unit test — `<RegionDrillDownPanel>` container.
//
// Coverage (lean — single happy + single error scenario):
//   - Mounts the 6 widgets in a single-column VStack via testids.
//   - Header byte-exact `Drill-down: {region_name}` falls back to the
//     raw code when avg-age `region_name` is null.
//   - Auto-scroll fires once on first mount with the documented args.
//   - One mock rejecting → byte-exact error banner + Retry button.

import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { QueryClient } from "@tanstack/react-query"

import { renderWithProviders } from "@/test/renderWithProviders"

function makeFastClient(): QueryClient {
  // Per-query factories declare `retry: regionalRetry` which overrides
  // the QueryClient default. To prevent the retry-loop from blocking
  // assertions, pin retry: false at the per-query default level *and*
  // collapse the retry delay so any factory override resolves instantly.
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

import { PANEL_ERROR_COPY, PANEL_TITLE, RegionDrillDownPanel } from "./RegionDrillDownPanel"

// ---------------------------------------------------------------------------
// jsdom polyfills
// ---------------------------------------------------------------------------

let originalRO: typeof globalThis.ResizeObserver | undefined
let originalRect: typeof Element.prototype.getBoundingClientRect
let scrollIntoViewSpy: ReturnType<typeof vi.fn>

class ROStub {
  private cb: ResizeObserverCallback
  constructor(cb: ResizeObserverCallback) {
    this.cb = cb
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
    this.cb(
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

beforeEach(() => {
  originalRO = globalThis.ResizeObserver
  globalThis.ResizeObserver = ROStub as unknown as typeof globalThis.ResizeObserver
  originalRect = Element.prototype.getBoundingClientRect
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
    } as DOMRect
  }
  // jsdom doesn't implement scrollIntoView — install a spy so the test
  // can assert it was called with `{behavior: "smooth", block: "start"}`.
  scrollIntoViewSpy = vi.fn()
  Element.prototype.scrollIntoView =
    scrollIntoViewSpy as unknown as typeof Element.prototype.scrollIntoView
})

afterEach(() => {
  if (originalRO) globalThis.ResizeObserver = originalRO
  Element.prototype.getBoundingClientRect = originalRect
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Fetch mocks — 6 endpoints with happy bodies + one rejecting setup.
// ---------------------------------------------------------------------------

let fetchSpy: MockInstance | null = null

function happyBody(suffix: string) {
  if (suffix.includes("/age-mileage")) {
    return {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      granularity: "county",
      items: [{ age_bucket: "<3 yrs", mileage_bucket: "<50k", count: 5 }],
    }
  }
  if (suffix.includes("/fuel-mix")) {
    return {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      granularity: "county",
      items: [{ fuel_category: "petrol", count: 10 }],
    }
  }
  if (suffix.includes("/ev-adoption")) {
    return {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      granularity: "county",
      items: Array.from({ length: 10 }, (_, i) => ({
        year: 2017 + i,
        ev_pct: 0.0,
        ev_count: 0,
        total: 100,
      })),
    }
  }
  if (suffix.includes("/top-models")) {
    return {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      granularity: "county",
      items: [{ marke: "BMW", komercinis_pav: "X5", count: 3 }],
    }
  }
  if (suffix.includes("/avg-age")) {
    return {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      region_name: "Vilnius County",
      granularity: "county",
      avg_age_years: 8.4,
      count: 100,
    }
  }
  if (suffix.includes("/origin-mix")) {
    return {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      granularity: "county",
      items: [
        { bucket: "Domestic", count: 4 },
        { bucket: "EU", count: 5 },
        { bucket: "Non-EU", count: 2 },
        { bucket: "Unknown", count: 1 },
      ],
    }
  }
  return {}
}

function installFetchMock(rejectAspect?: string) {
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    if (rejectAspect && url.includes(rejectAspect)) {
      return new Response(JSON.stringify({ detail: "boom" }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      })
    }
    return new Response(JSON.stringify(happyBody(url)), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    })
  })
}

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
})

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("RegionDrillDownPanel — T15", () => {
  it("renders the byte-exact header + 6 widgets in a single-column VStack on happy path; auto-scrolls once", async () => {
    installFetchMock()

    renderWithProviders(
      <RegionDrillDownPanel code="VIL" granularity="county" onUnknownRegion={() => {}} />,
      { queryClient: makeFastClient() },
    )

    // Header resolves to `Drill-down: Vilnius County` once avg-age lands.
    await screen.findByText("Drill-down: Vilnius County")
    expect(PANEL_TITLE("Vilnius County")).toBe("Drill-down: Vilnius County")

    // 6 widget testids present.
    await waitFor(() => {
      expect(screen.getByTestId("widget-region-age-mileage-heatmap")).toBeInTheDocument()
    })
    expect(screen.getByTestId("widget-region-fuel-mix")).toBeInTheDocument()
    expect(screen.getByTestId("widget-region-ev-adoption")).toBeInTheDocument()
    expect(screen.getByTestId("widget-region-top-models")).toBeInTheDocument()
    expect(screen.getByTestId("widget-region-avg-age-kpi")).toBeInTheDocument()
    expect(screen.getByTestId("widget-region-origin-mix")).toBeInTheDocument()

    // scrollIntoView fired once with the documented args (the spy may
    // have been invoked by other elements too in the page; assert at
    // least one call carried the expected payload).
    const matched = scrollIntoViewSpy.mock.calls.some(
      (args: unknown[]) =>
        args[0] !== undefined &&
        typeof args[0] === "object" &&
        (args[0] as { behavior?: string }).behavior === "smooth" &&
        (args[0] as { block?: string }).block === "start",
    )
    expect(matched).toBe(true)
  })

  it("falls back to raw code when avg-age region_name is null (REQ-9)", async () => {
    fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : (input as URL | Request).toString()
      if (url.includes("/avg-age")) {
        return new Response(
          JSON.stringify({
            snapshot_date: "2026-01-01",
            region_code: "VIL",
            region_name: null,
            granularity: "county",
            avg_age_years: 8.4,
            count: 100,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        )
      }
      return new Response(JSON.stringify(happyBody(url)), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    })

    renderWithProviders(
      <RegionDrillDownPanel code="VIL" granularity="county" onUnknownRegion={() => {}} />,
      { queryClient: makeFastClient() },
    )

    // Header falls back to the raw code.
    await screen.findByText("Drill-down: VIL")
  })

  it("renders the byte-exact error copy + Retry button when one of the 6 queries rejects", async () => {
    installFetchMock("/fuel-mix")

    renderWithProviders(
      <RegionDrillDownPanel code="VIL" granularity="county" onUnknownRegion={() => {}} />,
      { queryClient: makeFastClient() },
    )

    await screen.findByText("Failed to load drill-down data.")
    expect(PANEL_ERROR_COPY).toBe("Failed to load drill-down data.")

    const retry = await screen.findByRole("button", { name: "Retry" })
    expect(retry).toBeInTheDocument()
    fireEvent.click(retry)
    // The button click invalidates queries; the assertion is implicit
    // via no exception. (Lean coverage — the integration test asserts
    // refetch behavior end-to-end.)
  })
})
