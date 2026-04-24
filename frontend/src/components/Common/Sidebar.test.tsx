// REQ-9 tests for the Sidebar's "Settings" nav entry + active-state styling.
//
// This test file lives OUTSIDE the `routes/` tree, so the TanStack Router vite
// plugin's `routeFileIgnorePrefix` rule does NOT apply — no leading `-` is
// needed (only sibling files of route definitions get harvested by the
// generator).
//
// The harness mirrors `routes/-_layout.test.tsx`: build a synthetic router
// with `createMemoryHistory`, mount `<Sidebar />` inside an `Outlet` so
// `useRouterState()` resolves the active path, and switch the initial entry
// per case to exercise both active and inactive styling for the new entry.
import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { fireEvent, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { SIDEBAR_AI_LABEL } from "@/components/Chat/strings"
import * as ChatContextModule from "@/contexts/ChatContext"
import { renderWithProviders } from "@/test/renderWithProviders"

import Sidebar from "./Sidebar"

function buildRouter({ initialPath }: { initialPath: string }) {
  // Synthetic root that carries the same `{ queryClient }` context shape the
  // production root expects (see `routes/__root.tsx`). We do NOT wire the
  // real layout/route components — only Sidebar is under test, so the routes
  // are stub `Outlet`s whose only purpose is to make `<Link to="/settings" />`
  // resolve to a valid `href` and to set `routerState.location.pathname` to
  // the initial entry.
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => (
      <>
        <Sidebar />
        <Outlet />
      </>
    ),
  })

  // Mirror every `to` listed in Sidebar's `navItems` array so each `<Link>`
  // can resolve. Missing routes would crash the router during link rendering.
  const indexRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/",
    component: () => null,
  })
  // dashboard-brand-model T12 — the legacy `/brands` placeholder entry was
  // renamed + relinked to `/brand-model` (the actual route shipped by T11
  // of dashboard-brand-model). Mirror the new path here so `<Link
  // to="/brand-model">` resolves in this synthetic router.
  const brandModelRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/brand-model",
    component: () => null,
  })
  const regionsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/regional",
    component: () => null,
  })
  const fuelEmissionsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/fuel-emissions",
    component: () => null,
  })
  const ageMileageRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/age-mileage",
    component: () => null,
  })
  // dashboard-import-origins T15 — new dashboard route shipped by T14.
  // Mirror it here so `<Link to="/import-origins">` resolves in this
  // synthetic router.
  const importOriginsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/import-origins",
    component: () => null,
  })
  const analyticsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/analytics",
    component: () => null,
  })
  const settingsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/settings",
    component: () => null,
  })
  // fleet-database T11 — register the new route so `<Link to="/fleet/explore">`
  // can resolve in this synthetic router. Mirrors `routeTree.gen.ts`'s
  // registration of `/_layout/fleet/explore` (route file
  // `frontend/src/routes/_layout/fleet.explore.tsx`, created in T10).
  const fleetExploreRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/fleet/explore",
    component: () => null,
  })
  // ai-1-parts-demand-foundation T12 — Parts Forecast sidebar entry.
  const partsForecastRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/parts-forecast",
    component: () => null,
  })

  const routeTree = rootRoute.addChildren([
    indexRoute,
    brandModelRoute,
    regionsRoute,
    fuelEmissionsRoute,
    ageMileageRoute,
    importOriginsRoute,
    analyticsRoute,
    settingsRoute,
    fleetExploreRoute,
    partsForecastRoute,
  ])

  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })

  return {
    router: createRouter({
      routeTree,
      history: createMemoryHistory({ initialEntries: [initialPath] }),
      context: { queryClient },
    }),
    queryClient,
  }
}

// The Sidebar root uses `display={{ base: 'none', md: 'flex' }}` so on the
// jsdom default viewport (the `base` breakpoint, no `matchMedia` width
// context) it paints `display: none`, which removes descendants from the
// accessibility tree. Tests therefore opt into `hidden: true` for `getByRole`
// queries — production behaviour at the `md+` breakpoint is unaffected.
// This mirrors the same convention `Navbar.test.tsx` uses (REQ-5).
const ROLE_OPTS = { hidden: true } as const

// ---------------------------------------------------------------------------
// ChatContext harness — T09 wires the AI sidebar entry to
// `useChatContext().toggleDrawer()`. The sidebar would throw if the hook were
// called outside a `<ChatProvider>`; the synthetic router root in
// `buildRouter()` does NOT mount one (kept lean — every other entry is a
// pure `<Link>`). Spying on the module's `useChatContext` hook lets each
// test inject a deterministic context value plus a `toggleDrawer` jest fn
// it can assert on. The spy is restored in `afterEach`.
// ---------------------------------------------------------------------------

type ChatContextValue = NonNullable<ReturnType<typeof ChatContextModule.useOptionalChatContext>>

interface ChatContextOverrides {
  isOpen?: boolean
}

function buildChatContextValue(overrides: ChatContextOverrides = {}): ChatContextValue {
  return {
    messages: [],
    isStreaming: false,
    currentReasoning: [],
    lastError: null,
    isOpen: overrides.isOpen ?? false,
    sendMessage: vi.fn().mockResolvedValue(undefined),
    clearConversation: vi.fn(),
    cancelStream: vi.fn(),
    openDrawer: vi.fn(),
    closeDrawer: vi.fn(),
    toggleDrawer: vi.fn(),
  }
}

function primeChatContext(overrides: ChatContextOverrides = {}): ChatContextValue {
  const ctx = buildChatContextValue(overrides)
  vi.spyOn(ChatContextModule, "useOptionalChatContext").mockReturnValue(ctx)
  return ctx
}

// Default-prime `useChatContext` for every test so the existing describe
// blocks (which do NOT exercise the AI entry) still get a working hook
// when Sidebar.tsx now calls `useChatContext()` for its AI row.
beforeEach(() => {
  primeChatContext()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe("Sidebar — Fleet Overview entry (REQ-8)", () => {
  it("renders a 'Fleet Overview' link whose href resolves to /", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", {
      name: "Fleet Overview",
      ...ROLE_OPTS,
    })
    expect(link).toBeInTheDocument()
    expect(link.getAttribute("href")).toBe("/")
  })

  it("does NOT render a link labeled 'Overview' (renamed in T07)", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the sidebar to render before asserting absence.
    await screen.findByRole("link", { name: "Fleet Overview", ...ROLE_OPTS })

    expect(screen.queryByRole("link", { name: "Overview", ...ROLE_OPTS })).toBeNull()
  })
})

describe("Sidebar — Fuel & Emissions dashboard entry (dashboard-fuel-emissions T10)", () => {
  it("renders a 'Fuel & Emissions' link whose href resolves to /fuel-emissions", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // After Tcleanup-1 there is exactly ONE entry labeled "Fuel & Emissions"
    // and its href targets the new dashboard at /fuel-emissions. The legacy
    // placeholder route has been deleted along with its route file.
    await screen.findByRole("link", { name: "Fleet Overview", ...ROLE_OPTS })
    const links = screen.getAllByRole("link", { name: "Fuel & Emissions", ...ROLE_OPTS })
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute("href")).toBe("/fuel-emissions")
  })

  it("places the /fuel-emissions entry below the 'Fleet Overview' + 'Fleet Database' entries", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("link", { name: "Fleet Overview", ...ROLE_OPTS })

    // After fleet-database T11 the order at the top of the sidebar is:
    //   Fleet Overview (/) → Fleet Database (/fleet/explore) → Fuel & Emissions
    // The two "Fleet …" entries stay grouped at the top with the dashboard
    // leading. Assert the relative DOM order of the three entries.
    const allLinks = screen.getAllByRole("link", ROLE_OPTS)
    const hrefs = allLinks.map((l) => l.getAttribute("href"))
    const fleetIdx = hrefs.indexOf("/")
    expect(fleetIdx).toBeGreaterThanOrEqual(0)
    expect(hrefs[fleetIdx + 1]).toBe("/fleet/explore")
    expect(hrefs[fleetIdx + 2]).toBe("/fuel-emissions")
  })

  it("preserves the existing nav entries' labels, targets, and order around the new entry", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("link", { name: "Fleet Overview", ...ROLE_OPTS })

    // Post-cleanup-pass nav order: every legacy placeholder route
    // (`/origins`, `/age`, `/brands`, `/regions`) has been deleted, and the
    // sidebar carries exactly ONE entry per dashboard. 10 rows total
    // (ai-1-parts-demand-foundation T12 inserted "Parts Forecast" between
    // "Analytics" and "Settings").
    const expected: ReadonlyArray<readonly [string, string]> = [
      ["Fleet Overview", "/"],
      ["Fleet Database", "/fleet/explore"],
      ["Fuel & Emissions", "/fuel-emissions"],
      ["Brand & Model", "/brand-model"],
      ["Regional Distribution", "/regional"],
      ["Age & Mileage", "/age-mileage"],
      ["Import Origins", "/import-origins"],
      ["Analytics", "/analytics"],
      ["Parts Forecast", "/parts-forecast"],
      ["Settings", "/settings"],
    ]

    const allLinks = screen.getAllByRole("link", ROLE_OPTS)
    const actual = allLinks.map(
      (l) => [l.textContent?.trim() ?? "", l.getAttribute("href") ?? ""] as const,
    )
    expect(actual).toEqual(expected)
  })
})

describe("Sidebar — Settings entry (REQ-9)", () => {
  it("renders a 'Settings' link whose href resolves to /settings", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", { name: "Settings", ...ROLE_OPTS })
    expect(link).toBeInTheDocument()
    expect(link.getAttribute("href")).toBe("/settings")
  })

  it("renders the Settings entry with active-state styling when the current route is /settings", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/settings" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // The active-state styling is applied by the inner Flex (the link's only
    // direct child); Chakra emits the props as inline styles, so
    // `font-weight: var(--chakra-font-weights-semibold)` lands on the
    // computed style. Use `toHaveStyle` against the Chakra CSS variable.
    const link = await screen.findByRole("link", { name: "Settings", ...ROLE_OPTS })
    const innerFlex = link.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    expect(innerFlex).toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })
  })

  it("does NOT render the Settings entry with active-state styling when the current route is /", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", { name: "Settings", ...ROLE_OPTS })
    const innerFlex = link.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    // Inactive state: `fontWeight={isActive ? "semibold" : "normal"}`. Chakra
    // emits the inactive value as `var(--chakra-font-weights-normal)` (or no
    // `font-weight` rule at all in some builds). Either way it must NOT be
    // `semibold`.
    expect(innerFlex).not.toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })
  })
})

describe("Sidebar — Fleet Database entry (fleet-database REQ-11)", () => {
  it("renders a 'Fleet Database' link whose href resolves to /fleet/explore", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", {
      name: "Fleet Database",
      ...ROLE_OPTS,
    })
    expect(link).toBeInTheDocument()
    expect(link.getAttribute("href")).toBe("/fleet/explore")
  })

  it("places the 'Fleet Database' entry immediately after 'Fleet Overview' (top of sidebar)", async () => {
    // Decision: place "Fleet Database" at index 1 (between "Fleet Overview"
    // and "Fuel & Emissions") so the two "Fleet …" entries sit adjacent at
    // the top with the dashboard leading. tasks.md says "alphabetically
    // below Fleet Overview"; literal alphabetical order would put Database
    // ABOVE Overview ('D' < 'O'), but the visual intent is to keep the
    // related entries grouped with the dashboard first. Documented in
    // notes.md § "T11 notes".
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("link", { name: "Fleet Database", ...ROLE_OPTS })

    const allLinks = screen.getAllByRole("link", ROLE_OPTS)
    const hrefs = allLinks.map((l) => l.getAttribute("href"))
    const overviewIdx = hrefs.indexOf("/")
    expect(overviewIdx).toBeGreaterThanOrEqual(0)
    expect(hrefs[overviewIdx + 1]).toBe("/fleet/explore")
  })

  it("renders the Fleet Database entry with active-state styling when the current route is /fleet/explore", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/fleet/explore" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Same active-state convention as the Settings test: the inner Flex
    // (the link's only direct child) carries the semibold font-weight when
    // `currentPath === item.to`.
    const link = await screen.findByRole("link", {
      name: "Fleet Database",
      ...ROLE_OPTS,
    })
    const innerFlex = link.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    expect(innerFlex).toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })
  })

  it("does NOT render the Fleet Database entry with active-state styling when the current route is /", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", {
      name: "Fleet Database",
      ...ROLE_OPTS,
    })
    const innerFlex = link.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    expect(innerFlex).not.toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })
  })

  it("uses theme tokens (no raw hex literals) for the Fleet Database entry styling — source-level grep", async () => {
    // Source-level discipline: the Sidebar.tsx file must not introduce any
    // hardcoded hex colors when the new entry is added. Theme tokens only.
    // This mirrors the token-discipline checks in
    // ActiveFilterChips.test.tsx and AggregatePanel.test.tsx (T08, T09).
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "Sidebar.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })
})

describe("Sidebar — Brand & Model entry (dashboard-brand-model T12)", () => {
  // T12 audits the legacy `{ label: "Brands & Models", to: "/brands" }`
  // placeholder entry and renames + relinks it to the new dashboard route
  // shipped by dashboard-brand-model T11. Position below "Fleet Overview"
  // (already #2 in the array — actually #4 after fleet-database T11
  // inserted "Fleet Database" at index 1) is preserved.

  it("renders a 'Brand & Model' link whose href resolves to /brand-model (byte-exact label)", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Byte-exact label assertion: getByRole's `name` matcher does
    // string-equality on the accessible name (which here equals the link's
    // visible text content). The legacy "Brands & Models" plural label
    // would NOT match this exact-string query.
    const link = await screen.findByRole("link", {
      name: "Brand & Model",
      ...ROLE_OPTS,
    })
    expect(link).toBeInTheDocument()
    expect(link.getAttribute("href")).toBe("/brand-model")
  })

  it("does NOT render a link labeled 'Brands & Models' (renamed in T12)", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Wait for the sidebar to render before asserting absence.
    await screen.findByRole("link", { name: "Brand & Model", ...ROLE_OPTS })

    expect(screen.queryByRole("link", { name: "Brands & Models", ...ROLE_OPTS })).toBeNull()
  })

  it("regression guard: '/' link still shows 'Fleet Overview' (fleet-overview T11)", async () => {
    // Defensive byte-exact assertion guarding fleet-overview's own T11
    // contract — the Sidebar entry for the index route MUST stay byte-equal
    // to "Fleet Overview". T12 must not collaterally touch any other entry.
    const { router, queryClient } = buildRouter({ initialPath: "/" })

    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", {
      name: "Fleet Overview",
      ...ROLE_OPTS,
    })
    expect(link.getAttribute("href")).toBe("/")
  })
})

describe("Sidebar — Regional Distribution atomic swap (dashboard-regional T14 / REQ-7)", () => {
  it("renders a /regional link labelled 'Regional Distribution'", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })
    const link = await screen.findByRole("link", {
      name: "Regional Distribution",
      ...ROLE_OPTS,
    })
    expect(link.getAttribute("href")).toBe("/regional")
  })

  it("does NOT render any link to the legacy /regions placeholder", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    const { container } = renderWithProviders(<RouterProvider router={router} />, { queryClient })
    await screen.findByRole("link", { name: "Regional Distribution", ...ROLE_OPTS })
    expect(container.querySelector('a[href="/regions"]')).toBeNull()
    expect(screen.queryByRole("link", { name: "Regions", ...ROLE_OPTS })).toBeNull()
  })
})

describe("Sidebar — Import Origins dashboard entry (dashboard-import-origins T15 / REQ-8)", () => {
  // T15 added a sidebar entry with byte-exact label "Import Origins"
  // linking to the dashboard route `/import-origins` (shipped by T14).
  // The cleanup pass deleted the legacy `Import Origins → /origins`
  // placeholder row so exactly ONE entry remains.

  it("renders exactly one /import-origins link with byte-exact label 'Import Origins'", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("link", { name: "Fleet Overview", ...ROLE_OPTS })
    const links = screen.getAllByRole("link", { name: "Import Origins", ...ROLE_OPTS })
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute("href")).toBe("/import-origins")
  })

  it("does NOT render any link to the legacy /origins placeholder", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    const { container } = renderWithProviders(<RouterProvider router={router} />, { queryClient })
    await screen.findByRole("link", { name: "Import Origins", ...ROLE_OPTS })
    expect(container.querySelector('a[href="/origins"]')).toBeNull()
  })
})

describe("Sidebar — Parts Forecast entry (ai-1-parts-demand-foundation T12 / REQ-14)", () => {
  it("renders a 'Parts Forecast' link whose href resolves to /parts-forecast", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", {
      name: "Parts Forecast",
      ...ROLE_OPTS,
    })
    expect(link).toBeInTheDocument()
    expect(link.getAttribute("href")).toBe("/parts-forecast")
  })

  it("places the Parts Forecast entry between Analytics and Settings", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("link", { name: "Parts Forecast", ...ROLE_OPTS })

    const allLinks = screen.getAllByRole("link", ROLE_OPTS)
    const hrefs = allLinks.map((l) => l.getAttribute("href"))
    const analyticsIdx = hrefs.indexOf("/analytics")
    expect(analyticsIdx).toBeGreaterThanOrEqual(0)
    expect(hrefs[analyticsIdx + 1]).toBe("/parts-forecast")
    expect(hrefs[analyticsIdx + 2]).toBe("/settings")
  })

  it("renders the Parts Forecast entry with active styling on the route", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/parts-forecast" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const link = await screen.findByRole("link", {
      name: "Parts Forecast",
      ...ROLE_OPTS,
    })
    const innerFlex = link.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    expect(innerFlex).toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })
  })

  it("imports the FiTool icon (source-level grep)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "Sidebar.tsx"), "utf8")
    expect(src).toMatch(/FiTool/)
  })
})

describe("Sidebar — AI entry (ai-fleet-chat T09 / REQ-7)", () => {
  // T09 adds an AI row at the bottom of the sidebar (above Settings) that
  // toggles the chat drawer's `isOpen` state. Unlike every other nav entry,
  // this row is NOT a `<Link>` — clicking it does not navigate; it calls
  // `useChatContext().toggleDrawer()`. The frozen label is sourced from
  // `Chat/strings.ts#SIDEBAR_AI_LABEL` (current value: "Analytic"); tests
  // import the const so any future relabel automatically flows through.

  it("renders an AI entry as a button (not a link) with the canonical SIDEBAR_AI_LABEL", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("link", { name: "Fleet Overview", ...ROLE_OPTS })

    // Byte-exact label assertion via getByRole.
    const aiButton = screen.getByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    expect(aiButton).toBeInTheDocument()
    // Defensive: ensure no `<a href="...">` was emitted for the AI row —
    // clicking AI must not navigate.
    expect(aiButton.tagName.toLowerCase()).not.toBe("a")
    expect(aiButton.getAttribute("href")).toBeNull()
  })

  it("renders the AI entry with the SparkleGlyph + AiLettermark icons (data-icon markers)", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    // The leading sparkle glyph is wrapped in `data-icon="AnalyticSparkle"`
    // and the inline "Ai" lettermark is wrapped in `data-icon="AiLettermark"`.
    // Tests assert the markers rather than depending on inline SVG internals.
    const aiButton = screen.getByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    expect(aiButton.querySelector('[data-icon="AnalyticSparkle"]')).not.toBeNull()
    expect(aiButton.querySelector('[data-icon="AiLettermark"]')).not.toBeNull()
  })

  it("places the AI entry at the bottom of the sidebar, below all nav links", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    const { container } = renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await screen.findByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })

    // Cleanup pass — UX feedback "make the button at the bottom of the
    // sidebar": the AI row lives in its own pinned-to-bottom sibling
    // block (`mt="auto"`), separated from the nav VStack by a dashed
    // divider. The `<FiChevronRight>` glyph on the right side hints
    // "opens a side panel" to the user.
    //
    // jsdom + Chakra's `display={{ base: 'none', md: 'flex' }}` collapses the
    // `<nav aria-label="Primary">` out of the accessibility tree at the
    // base breakpoint, so `getByRole("navigation", { hidden: true })` does
    // not find it. Drop down to the DOM and query directly — this is a
    // structural DOM-order assertion.
    const nav = container.querySelector('nav[aria-label="Primary"]')
    expect(nav).not.toBeNull()
    const rows: Array<readonly [string, "link" | "button"]> = []
    nav!.querySelectorAll("a, button").forEach((el) => {
      const label = el.textContent?.trim() ?? ""
      if (label.length === 0) return
      rows.push([label, el.tagName.toLowerCase() === "a" ? "link" : "button"])
    })

    // AI is the LAST focusable row. Every other row is a `<Link>`.
    expect(rows[rows.length - 1]).toEqual([SIDEBAR_AI_LABEL, "button"])
    // AI is the only "button"-kind nav row.
    const buttonRows = rows.filter(([, kind]) => kind === "button")
    expect(buttonRows).toEqual([[SIDEBAR_AI_LABEL, "button"]])
    // Settings is still in the list (didn't accidentally drop it during
    // the restructure) — it's now somewhere BEFORE AI in the link group.
    expect(rows.some(([label]) => label === "Settings")).toBe(true)
  })

  it("renders a right-chevron affordance on the AI button to hint it opens a side panel", async () => {
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const aiButton = await screen.findByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    // The chevron is wrapped in a marker `<span data-icon="FiChevronRight">`
    // (same convention as the leading `AnalyticSparkle` glyph). Asserting the marker
    // is more stable than asserting the SVG path/role.
    const chevron = aiButton.querySelector("[data-icon='FiChevronRight']")
    expect(chevron).not.toBeNull()
  })

  it("clicking the AI entry calls useChatContext().toggleDrawer()", async () => {
    const ctx = primeChatContext({ isOpen: false })
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const aiButton = await screen.findByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    fireEvent.click(aiButton)

    expect(ctx.toggleDrawer).toHaveBeenCalledTimes(1)
  })

  it("renders the AI entry with active-state styling when `isOpen === true`", async () => {
    primeChatContext({ isOpen: true })
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Cleanup pass: the AI button is now a gradient hero button. Its
    // label is ALWAYS semibold; active-state is signaled via the
    // `data-active="true"` attribute, which a CSS rule on the button
    // hooks into to paint the purple-200 glow ring. The data
    // attribute is the canonical test signal — Chakra-emitted CSS
    // class names + computed `box-shadow` aren't readable from
    // jsdom inline styles.
    const aiButton = await screen.findByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    expect(aiButton.getAttribute("data-active")).toBe("true")
  })

  it("does NOT render the AI entry with active-state styling when `isOpen === false`", async () => {
    primeChatContext({ isOpen: false })
    const { router, queryClient } = buildRouter({ initialPath: "/" })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const aiButton = await screen.findByRole("button", { name: SIDEBAR_AI_LABEL, ...ROLE_OPTS })
    expect(aiButton.getAttribute("data-active")).toBeNull()
  })

  it("uses the canonical SIDEBAR_AI_LABEL string from Chat/strings.ts (no hardcoded label literal)", async () => {
    // Source-level discipline: the canonical label lives in
    // `Chat/strings.ts` as `SIDEBAR_AI_LABEL`. The Sidebar must import +
    // use it rather than re-declare a parallel string. This guards against
    // T09 silently introducing a copy of "AI" that would drift from the
    // single source of truth.
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "Sidebar.tsx"), "utf8")
    expect(src).toMatch(/SIDEBAR_AI_LABEL/)
  })
})
