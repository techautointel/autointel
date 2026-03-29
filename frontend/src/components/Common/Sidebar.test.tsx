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
import { screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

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
  const brandsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/brands",
    component: () => null,
  })
  const regionsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/regions",
    component: () => null,
  })
  const fuelRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/fuel",
    component: () => null,
  })
  const ageRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/age",
    component: () => null,
  })
  const originsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/origins",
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

  const routeTree = rootRoute.addChildren([
    indexRoute,
    brandsRoute,
    regionsRoute,
    fuelRoute,
    ageRoute,
    originsRoute,
    analyticsRoute,
    settingsRoute,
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
