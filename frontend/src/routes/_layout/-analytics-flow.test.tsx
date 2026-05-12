// T17 — `/analytics` tabbed-refactor integration flow test (REQ-19).
//
// Mounts the production `/analytics` route inside a synthetic TanStack
// Router memory-history harness re-parenting the real `_layout` +
// `_layout/analytics` routes. Mirrors `-regional-flow.test.tsx` /
// `-fleet-overview-flow.test.tsx`: `vi.spyOn(globalThis, "fetch")` mock,
// ALICE `["currentUser"]` priming, jsdom polyfills for Recharts'
// `<ResponsiveContainer>`, and `react-leaflet` + `react-leaflet-cluster`
// module mocks so leaflet's DOM/runtime contract does not need to be
// re-instantiated in jsdom for this flow test.
//
// File-naming: `-analytics-flow.test.tsx` — the leading `-` matches
// TanStack Router's default `routeFileIgnorePrefix` so this file is
// skipped during route generation (same convention `-settings-flow.test.tsx`
// and `-regional-flow.test.tsx` use). The `.test.tsx` suffix already
// means vitest discovers it.
//
// Coverage (per task spec assertions 1-5):
//   1. Default active tab is `"AI"` (`aria-selected="true"` on the AI
//      `<Tabs.Trigger>` — REQ-10).
//   2. AI panel content is the byte-exact lifted copy (mirrors the
//      regression assertions from T11's `AnalyticsAIPanel.test.tsx`
//      — REQ-10 lift-verbatim contract).
//   3. Click the `"EV Charging"` trigger → EV panel renders.
//   4. KPI tile labels + 6 section headings (`Stations Map`, `Stations`,
//      `Charging by Operator`, `Charging by Municipality`, `AC vs DC`,
//      `Connector Types`) appear byte-exact in the EV panel.
//   5. Map container + DataTable + 4 Recharts surfaces present.
//
// Mocking strategy:
//   - `vi.mock("react-leaflet", ...)`: identity components — keeps the
//     map mount cheap + deterministic; the real StationsMap.test.tsx
//     already pins the leaflet runtime contract.
//   - `vi.mock("react-leaflet-cluster", ...)`: identity component
//     (default export).
//   - `vi.mock("leaflet", ...)`: stub the small subset of the L API the
//     production component reaches into so the manual Leaflet effect in
//     `StationsMap` is a no-op (it would otherwise call `L.layerGroup`,
//     `L.divIcon`, `L.marker` which require a real `<MapContainer>`'s
//     internal context).
//
// jsdom + Recharts caveat: chart components use `<ResponsiveContainer>`,
// which computes child dimensions via `getBoundingClientRect()` +
// global `ResizeObserver`. jsdom returns 0×0 for both, so we install
// the same minimal polyfills used in `-regional-flow.test.tsx` /
// `-fleet-overview-flow.test.tsx`.

import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as AnalyticsRoute } from "./analytics"

// ---------------------------------------------------------------------------
// Module mocks — keep leaflet runtime out of jsdom for this flow test. The
// stand-alone `StationsMap.test.tsx` already pins the real leaflet +
// react-leaflet-cluster integration; here we only care that the panel
// composes a map container surface so the flow assertion #5 can check
// for one.
// ---------------------------------------------------------------------------

vi.mock("react-leaflet", async () => {
  const React = await import("react")
  function MapContainer(props: { children?: React.ReactNode }) {
    return React.createElement(
      "div",
      { "data-testid": "mock-map-container" },
      props.children as React.ReactNode,
    )
  }
  function TileLayer() {
    return React.createElement("div", { "data-testid": "mock-tile-layer" })
  }
  function useMap() {
    // Return a minimal stand-in object — the production `StationMarkers`
    // child only uses it as a handle to attach a `L.layerGroup` to.
    // Since `L.layerGroup` is also mocked below, no real Leaflet API is
    // touched.
    return { addLayer: () => {}, removeLayer: () => {} }
  }
  return { MapContainer, TileLayer, useMap }
})

vi.mock("react-leaflet-cluster", async () => {
  const React = await import("react")
  function MarkerClusterGroup(props: { children?: React.ReactNode }) {
    return React.createElement(
      "div",
      { "data-testid": "mock-marker-cluster-group" },
      props.children as React.ReactNode,
    )
  }
  return { default: MarkerClusterGroup }
})

vi.mock("leaflet", () => {
  // Minimal stub matching the surface `StationsMap.tsx` consumes:
  //   - `L.layerGroup()` returns an object with `addTo`, `clearLayers`,
  //     `addLayer`.
  //   - `L.divIcon(...)` returns an opaque token.
  //   - `L.marker(...)` returns an object with `.on(...)` chainable.
  function layerGroup() {
    const grp = {
      addTo: () => grp,
      clearLayers: () => {},
      addLayer: () => grp,
    }
    return grp
  }
  function divIcon(opts: unknown) {
    return opts
  }
  function marker() {
    const m = {
      on: () => m,
    }
    return m
  }
  return {
    default: { layerGroup, divIcon, marker },
    layerGroup,
    divIcon,
    marker,
  }
})

// Also stub the side-effect-only leaflet CSS import so vite's css resolver
// inside vitest does not try to parse the real package CSS.
vi.mock("leaflet/dist/leaflet.css", () => ({}))

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts <ResponsiveContainer>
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
      width: 800,
      height: 520,
      top: 0,
      left: 0,
      right: 800,
      bottom: 520,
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

function mockMatch(matcher: RegExp, spec: MockResponseSpec) {
  routes.push({
    match: (url: string) => matcher.test(url),
    spec,
  })
}

// ---------------------------------------------------------------------------
// Router harness — re-parents the production routes onto a synthetic root.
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

  const analyticsChild = createRoute({
    getParentRoute: () => layout,
    path: "/analytics",
    component: AnalyticsRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([analyticsChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures — happy-path EV payloads with non-empty buckets so all 4 chart
// surfaces render at least one shape.
// ---------------------------------------------------------------------------

const ALICE = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

const STATIONS_PAGE_PAYLOAD = {
  items: [
    {
      id: 1,
      site_id: "site-a",
      operator_name: "Ignitis ON",
      address: "Gedimino pr. 1",
      municipality: "Vilnius",
      county: "Vilnius",
      latitude: 54.687,
      longitude: 25.279,
      connector_count: 2,
      available_count: 1,
      latest_status_observed_at: "2026-05-12T10:00:00Z",
    },
    {
      id: 2,
      site_id: "site-b",
      operator_name: "ELMO",
      address: "Laisvės al. 5",
      municipality: "Kaunas",
      county: "Kaunas",
      latitude: 54.898,
      longitude: 23.904,
      connector_count: 3,
      available_count: 0,
      latest_status_observed_at: "2026-05-12T10:00:00Z",
    },
  ],
  total: 2,
  page: 1,
  page_size: 100,
}

const STATS_SUMMARY_PAYLOAD = {
  station_count: 1234,
  connector_count: 5678,
  pct_available: 42.5,
  ac_count: 3000,
  dc_count: 2000,
  fastest_charger_kw: 350,
  top_operators: [
    { operator_name: "Ignitis ON", station_count: 200 },
    { operator_name: "ELMO", station_count: 150 },
  ],
}

const BY_OPERATOR_PAYLOAD = {
  items: [
    { operator_name: "Ignitis ON", station_count: 200, connector_count: 400 },
    { operator_name: "ELMO", station_count: 150, connector_count: 300 },
    { operator_name: "Unknown", station_count: 10, connector_count: 20 },
  ],
}

const BY_MUNICIPALITY_PAYLOAD = {
  items: [
    { municipality: "Vilnius", station_count: 120, connector_count: 240 },
    { municipality: "Kaunas", station_count: 80, connector_count: 160 },
    { municipality: "Klaipėda", station_count: 40, connector_count: 80 },
  ],
}

const BY_CONNECTOR_TYPE_PAYLOAD = {
  items: [
    { connector_type: "Type 2", station_count: 300, connector_count: 600 },
    { connector_type: "CCS", station_count: 100, connector_count: 200 },
    { connector_type: "CHAdeMO", station_count: 50, connector_count: 100 },
  ],
}

function mockEvHappyPath() {
  mockMatch(/\/api\/v1\/ev\/stations(\?.*)?$/, {
    status: 200,
    body: STATIONS_PAGE_PAYLOAD,
  })
  mockMatch(/\/api\/v1\/ev\/stats\/summary/, {
    status: 200,
    body: STATS_SUMMARY_PAYLOAD,
  })
  mockMatch(/\/api\/v1\/ev\/stats\/by-operator/, {
    status: 200,
    body: BY_OPERATOR_PAYLOAD,
  })
  mockMatch(/\/api\/v1\/ev\/stats\/by-municipality/, {
    status: 200,
    body: BY_MUNICIPALITY_PAYLOAD,
  })
  mockMatch(/\/api\/v1\/ev\/stats\/by-connector-type/, {
    status: 200,
    body: BY_CONNECTOR_TYPE_PAYLOAD,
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
      width: 800,
      height: 520,
      top: 0,
      left: 0,
      right: 800,
      bottom: 520,
      toJSON() {},
    } as DOMRect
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

describe("Analytics tabbed-refactor integration flow — T17 (REQ-19)", () => {
  it("renders the AI tab by default (aria-selected='true' on the AI trigger) with the byte-exact lifted AI copy in the DOM", async () => {
    mockEvHappyPath()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/analytics", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Assertion 1: default active tab is `"AI"`. The Chakra v3
    // `<Tabs.Trigger>` exposes `role="tab"` + the `aria-selected` ARIA
    // state via radix's data-state attribute -> getByRole tab.
    const aiTrigger = await screen.findByRole("tab", { name: "AI" })
    const evTrigger = await screen.findByRole("tab", { name: "EV Charging" })
    expect(aiTrigger.getAttribute("aria-selected")).toBe("true")
    expect(evTrigger.getAttribute("aria-selected")).toBe("false")

    // Assertion 2: byte-exact lifted AI copy renders (REQ-10 lift-verbatim).
    // Mirrors `AnalyticsAIPanel.test.tsx` (T11) — same 3 strings.
    expect(await screen.findByText("AI Analytics")).toBeInTheDocument()
    expect(
      await screen.findByText("AI-driven insights, parts demand estimation, and recommendations"),
    ).toBeInTheDocument()
    expect(
      await screen.findByText(
        "Parts demand estimation, market insights, stocking recommendations — coming soon.",
      ),
    ).toBeInTheDocument()
  })

  it("clicking the 'EV Charging' trigger renders the EV panel with all KPI labels + 6 section headings + map + table + 4 chart surfaces", async () => {
    mockEvHappyPath()

    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    const router = buildRouter({ initialPath: "/analytics", queryClient })
    const { container } = renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Assertion 3: click the EV trigger.
    const evTrigger = await screen.findByRole("tab", { name: "EV Charging" })
    fireEvent.click(evTrigger)

    // Wait for the EV panel to become active (aria-selected flips).
    await waitFor(() => {
      expect(evTrigger.getAttribute("aria-selected")).toBe("true")
    })

    // Wait for the summary fetch to land so the KPI tiles render. Use
    // any frozen KPI label as the marker.
    expect(await screen.findByText("Total Stations")).toBeInTheDocument()

    // Assertion 4a: every KPI tile label appears byte-exact.
    expect(screen.getByText("Total Stations")).toBeInTheDocument()
    expect(screen.getByText("Total Connectors")).toBeInTheDocument()
    expect(screen.getByText("Available Now")).toBeInTheDocument()
    expect(screen.getByText("AC / DC Mix")).toBeInTheDocument()
    expect(screen.getByText("Fastest Charger")).toBeInTheDocument()

    // Assertion 4b: 6 section headings byte-exact. (`Stations` matches both
    // the section heading and other content — anchor via headings only.)
    expect(await screen.findByRole("heading", { name: "Stations Map" })).toBeInTheDocument()
    expect(await screen.findByRole("heading", { name: "Stations" })).toBeInTheDocument()
    expect(await screen.findByRole("heading", { name: "Charging by Operator" })).toBeInTheDocument()
    expect(
      await screen.findByRole("heading", { name: "Charging by Municipality" }),
    ).toBeInTheDocument()
    expect(await screen.findByRole("heading", { name: "AC vs DC" })).toBeInTheDocument()
    expect(await screen.findByRole("heading", { name: "Connector Types" })).toBeInTheDocument()

    // Assertion 5a: map container surface present. The mocked
    // `<MapContainer>` carries `data-testid="mock-map-container"`.
    expect(await screen.findByTestId("mock-map-container")).toBeInTheDocument()

    // Assertion 5b: DataTable present — the `<StationsTable>` carries
    // `data-testid="ev-stations-table"`.
    expect(await screen.findByTestId("ev-stations-table")).toBeInTheDocument()

    // Assertion 5c: 4 Recharts surfaces present. Each chart card carries
    // a unique `data-testid` (one per chart).
    expect(await screen.findByTestId("ev-chart-by-operator")).toBeInTheDocument()
    expect(await screen.findByTestId("ev-chart-by-municipality")).toBeInTheDocument()
    expect(await screen.findByTestId("ev-chart-ac-vs-dc")).toBeInTheDocument()
    expect(await screen.findByTestId("ev-chart-connector-types")).toBeInTheDocument()

    // Belt-and-braces: at least 4 `.recharts-surface` SVG roots are
    // mounted (one per chart). Recharts emits the surface inside the
    // ResponsiveContainer once the ResizeObserver settles.
    await waitFor(() => {
      const surfaces = container.querySelectorAll(".recharts-surface")
      expect(surfaces.length).toBeGreaterThanOrEqual(4)
    })

    // Assertion 4 (sanity): each backend fetch fired at least once so
    // we know the panel actually composed the live happy path (not a
    // stale-cache short-circuit).
    expect(fetchedUrls.some((u) => /\/api\/v1\/ev\/stats\/summary/.test(u))).toBe(true)
    expect(fetchedUrls.some((u) => /\/api\/v1\/ev\/stations(\?.*)?$/.test(u))).toBe(true)
    expect(fetchedUrls.some((u) => /\/api\/v1\/ev\/stats\/by-operator/.test(u))).toBe(true)
    expect(fetchedUrls.some((u) => /\/api\/v1\/ev\/stats\/by-municipality/.test(u))).toBe(true)
    expect(fetchedUrls.some((u) => /\/api\/v1\/ev\/stats\/by-connector-type/.test(u))).toBe(true)
  })
})
