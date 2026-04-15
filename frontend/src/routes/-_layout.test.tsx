// REQ-1 + REQ-7 tests for the `_layout` route guard and `/login` bounce.
//
// The test file is named with the `-` prefix because the TanStack Router vite
// plugin's default `routeFileIgnorePrefix` is `-`; without the prefix a co-
// located `_layout.test.tsx` would be re-registered as a route during
// `vite build`, polluting the generated routeTree (this is the same problem
// that bit T06 — see `routes/-login.test.tsx` and the convention note in
// tasks.md). The leading `-` keeps the file colocated with the production
// route while excluding it from route generation.
//
// The harness builds an in-memory router with `__root + _layout + _layout/ +
// _layout/brands + /login` (the *real* file routes, re-parented if needed) so
// `beforeLoad` / `redirect` resolution exercises actual production code paths.
// `fetch` is mocked per-case with a global default mock so any unexpected call
// fails loudly rather than hitting jsdom's default fetch.
import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "./_layout"
import { Route as LoginRoute } from "./login"
import { Route as BrandModelRoute } from "./_layout/brand-model"
import { Route as IndexRoute } from "./_layout/index"

interface FetchMockEntry {
  status: number
  body?: unknown
}

function jsonResponse({ status, body }: FetchMockEntry): Response {
  if (body === undefined) {
    return new Response(null, { status })
  }
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  })
}

function installFetchMock(meResponse: FetchMockEntry) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    if (url.endsWith("/api/v1/users/me")) {
      return jsonResponse(meResponse)
    }
    throw new Error(`Unexpected fetch call to ${url}`)
  })
}

function buildRouter({
  initialPath,
  queryClient,
}: {
  initialPath: string
  queryClient: QueryClient
}) {
  // We re-parent the real LayoutRoute / IndexRoute / BrandsRoute / LoginRoute
  // file-routes onto a synthetic root that carries the `{ queryClient }`
  // context. The route options (component + beforeLoad + validateSearch) are
  // the production code under test — that's the whole point.
  const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
    component: () => <Outlet />,
  })

  const layout = createRoute({
    getParentRoute: () => rootRoute,
    id: "_layout",
    component: LayoutRoute.options.component,
    beforeLoad: LayoutRoute.options.beforeLoad,
  })

  const indexChild = createRoute({
    getParentRoute: () => layout,
    path: "/",
    component: IndexRoute.options.component,
  })

  const brandModelChild = createRoute({
    getParentRoute: () => layout,
    path: "/brand-model",
    component: BrandModelRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([
    layout.addChildren([indexChild, brandModelChild]),
    login,
  ])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

function freshQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe("_layout guard (REQ-1)", () => {
  beforeEach(() => {
    installFetchMock({ status: 401 })
  })

  it("unauthenticated visit to / redirects to /login?redirect=%2F", async () => {
    const queryClient = freshQueryClient()
    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })
    expect(router.state.location.search).toMatchObject({ redirect: "/" })
  })

  it("unauthenticated visit to /brand-model redirects to /login?redirect=%2Fbrand-model", async () => {
    const queryClient = freshQueryClient()
    const router = buildRouter({ initialPath: "/brand-model", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })
    expect(router.state.location.search).toMatchObject({ redirect: "/brand-model" })
  })
})

describe("/login bounce when authenticated (REQ-7)", () => {
  it("authenticated visit to /login redirects to /", async () => {
    installFetchMock({
      status: 200,
      body: {
        id: "00000000-0000-0000-0000-000000000001",
        email: "alice@example.com",
        is_active: true,
        is_superuser: false,
        is_verified: true,
        created_at: "2026-04-25T00:00:00Z",
      },
    })
    const queryClient = freshQueryClient()
    const router = buildRouter({ initialPath: "/login", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/")
    })
  })
})
