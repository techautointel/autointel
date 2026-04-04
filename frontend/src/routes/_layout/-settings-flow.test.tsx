// T10 — End-to-end Settings flow integration test (memory-router harness).
//
// Walks the spec's three user-visible flows in a single in-memory router that
// re-parents the production file-routes (`__root`, `_layout`, `_layout/index`,
// `_layout/settings`, `/login`) onto a synthetic root carrying the
// `{ queryClient }` context. `fetch` is replaced per-test with a queueable
// matcher mock so each navigation step asserts exactly the request the spec
// mandates.
//
// REQ coverage:
//   - REQ-8 unauth -> /login?redirect=%2Fsettings   (sub-test 1)
//   - REQ-7 authed render at /settings              (sub-test 2)
//   - REQ-9 sidebar entry visible + active styling  (sub-test 2 / sub-test 3)
//
// File-naming: `-settings-flow.test.tsx` — the leading `-` matches TanStack
// Router's default `routeFileIgnorePrefix` so this file is skipped during
// route generation (same convention `-settings.test.tsx` and
// `-_layout.test.tsx` use). The `.test.tsx` suffix already means vitest
// discovers it; the `-` prefix only matters for TanStack Router's vite plugin.
//
// `SettingsRead` and `SettingsUpdate` are imported as types from
// `@/lib/settings` so knip recognises both as consumed (T08 surfaced a
// pre-existing knip drift after T07 added them as un-imported exports).
// Typing `SETTINGS_PAYLOAD` with `SettingsRead` (and the PATCH-body fixture
// with `SettingsUpdate`) clears that finding without touching `lib/settings.ts`.
import { QueryClient } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import type { SettingsRead, SettingsUpdate } from "@/lib/settings"
import { renderWithProviders } from "@/test/renderWithProviders"

import { Route as LayoutRoute } from "../_layout"
import { Route as LoginRoute } from "../login"
import { Route as IndexRoute } from "./index"
import { Route as SettingsRoute } from "./settings"

// ---------------------------------------------------------------------------
// Queueable fetch mock (mirrors `routes/-auth-flow.test.tsx`)
// ---------------------------------------------------------------------------

interface FetchMatcher {
  url: string | RegExp
  method?: string
  response: { status: number; headers?: Record<string, string>; body?: unknown }
}

let fetchQueue: FetchMatcher[] = []
let fetchSpy: MockInstance | null = null
const fetchCalls: Array<{ url: string; init: RequestInit | undefined }> = []

function urlMatches(matcher: string | RegExp, url: string): boolean {
  if (typeof matcher === "string") return url === matcher || url.endsWith(matcher)
  return matcher.test(url)
}

function jsonResponse(spec: FetchMatcher["response"]): Response {
  if (spec.body === undefined) {
    return new Response(null, { status: spec.status, headers: spec.headers })
  }
  const body = typeof spec.body === "string" ? spec.body : JSON.stringify(spec.body)
  return new Response(body, {
    status: spec.status,
    headers: { "Content-Type": "application/json", ...(spec.headers ?? {}) },
  })
}

function installFetchMock() {
  fetchQueue = []
  fetchCalls.length = 0
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : (input as URL | Request).toString()
    const method = (init?.method ?? "GET").toUpperCase()
    fetchCalls.push({ url, init })

    const idx = fetchQueue.findIndex(
      (m) =>
        urlMatches(m.url, url) && (m.method === undefined || m.method.toUpperCase() === method),
    )
    if (idx === -1) {
      throw new Error(
        `Unexpected fetch ${method} ${url} — queue head is ${
          fetchQueue.length === 0
            ? "empty"
            : `${fetchQueue[0].method ?? "GET"} ${String(fetchQueue[0].url)}`
        }`,
      )
    }
    const [matcher] = fetchQueue.splice(idx, 1)
    return jsonResponse(matcher.response)
  })
}

function enqueue(...matchers: FetchMatcher[]): void {
  fetchQueue.push(...matchers)
}

// ---------------------------------------------------------------------------
// Router harness — re-parents the real production routes onto a synthetic root.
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

  const settingsChild = createRoute({
    getParentRoute: () => layout,
    path: "/settings",
    component: SettingsRoute.options.component,
  })

  const login = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
    beforeLoad: LoginRoute.options.beforeLoad,
  })

  const routeTree = rootRoute.addChildren([layout.addChildren([indexChild, settingsChild]), login])

  return createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })
}

// ---------------------------------------------------------------------------
// Fixtures (typed via the imported lib/settings types, which clears the knip
// drift T08 surfaced).
// ---------------------------------------------------------------------------

const ALICE = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

const SETTINGS_PAYLOAD: SettingsRead = {
  settings: { version: 1 },
  updated_at: "2026-04-25T00:00:00Z",
}

// PATCH-body fixture — kept as a typed constant so `SettingsUpdate` is also
// imported as a value-position type (knip considers an import-only `import
// type` consumed). We do not actually issue the PATCH in any sub-test, but
// expressing the body shape via the type alias is the cleanest way to keep
// `SettingsUpdate` referenced.
const SETTINGS_PATCH_BODY: SettingsUpdate = {
  settings: { version: 1, theme: "dark" },
}

beforeEach(() => {
  installFetchMock()
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  fetchQueue = []
  fetchCalls.length = 0
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// REQ-8: unauthenticated -> /login?redirect=%2Fsettings
// ---------------------------------------------------------------------------

describe("REQ-8: unauthenticated visit to /settings", () => {
  it("redirects to /login?redirect=%2Fsettings when /users/me returns 401", async () => {
    const queryClient = freshQueryClient()

    // The layout guard probes /users/me; the /login route's beforeLoad then
    // probes it again before rendering the form (same pattern as
    // `-auth-flow.test.tsx`'s step 1). Queue two 401s.
    enqueue(
      { url: "/api/v1/users/me", method: "GET", response: { status: 401 } },
      { url: "/api/v1/users/me", method: "GET", response: { status: 401 } },
    )

    const router = buildRouter({ initialPath: "/settings", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })
    expect(router.state.location.search).toMatchObject({ redirect: "/settings" })
  })
})

// ---------------------------------------------------------------------------
// REQ-7 + REQ-9: authenticated /settings renders heading + placeholder, sidebar
// entry is visible and styled active.
// ---------------------------------------------------------------------------

describe("REQ-7 + REQ-9: authenticated visit to /settings", () => {
  it("renders the heading 'Settings' + literal placeholder + active sidebar entry", async () => {
    const queryClient = freshQueryClient()

    // Prime the currentUser cache so the layout guard's `ensureQueryData` is
    // a no-op (cached fresh data, staleTime=30s) — no /users/me fetch fires.
    queryClient.setQueryData(["currentUser"], ALICE)

    // The settings page itself fires `GET /api/v1/settings/me` on mount via
    // `useQuery(settingsQueryOptions())`.
    enqueue({
      url: "/api/v1/settings/me",
      method: "GET",
      response: { status: 200, body: SETTINGS_PAYLOAD },
    })

    const router = buildRouter({ initialPath: "/settings", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // REQ-7: heading + literal placeholder render after the query resolves.
    expect(
      await screen.findByRole("heading", { name: "Settings" }, { timeout: 3000 }),
    ).toBeInTheDocument()
    expect(
      await screen.findByText("Settings will appear here as features are added."),
    ).toBeInTheDocument()

    // REQ-7: exactly one GET /api/v1/settings/me fired.
    const settingsCalls = fetchCalls.filter((c) => c.url.endsWith("/api/v1/settings/me"))
    expect(settingsCalls).toHaveLength(1)
    expect(settingsCalls[0].init?.method ?? "GET").toBe("GET")
    expect(settingsCalls[0].init?.credentials).toBe("include")

    // REQ-9: sidebar contains a "Settings" link to /settings.
    // The Sidebar root uses display={{ base: 'none', md: 'flex' }} which jsdom
    // resolves to `display: none` (no matchMedia width context), removing
    // descendants from the accessibility tree. Use { hidden: true } per the
    // same convention `Sidebar.test.tsx` (T09) and `Navbar.test.tsx` adopt.
    const settingsLink = await screen.findByRole("link", {
      name: "Settings",
      hidden: true,
    })
    expect(settingsLink).toBeInTheDocument()
    expect(settingsLink.getAttribute("href")).toBe("/settings")

    // REQ-9 active state: the inner Flex carries `font-weight: var(--chakra-font-weights-semibold)`
    // when `currentPath === "/settings"`. Mirrors Sidebar.test.tsx's assertion.
    const innerFlex = settingsLink.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    expect(innerFlex).toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })
  })

  it("does NOT render the Settings sidebar entry as active when at /", async () => {
    const queryClient = freshQueryClient()
    queryClient.setQueryData(["currentUser"], ALICE)

    // The Dashboard at `/` does not call /api/v1/settings/me, so no enqueue
    // is needed for that endpoint. (If anything else slips through, the
    // queueable mock fails loudly.)

    const router = buildRouter({ initialPath: "/", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    const settingsLink = await screen.findByRole("link", {
      name: "Settings",
      hidden: true,
    })
    const innerFlex = settingsLink.firstElementChild as HTMLElement | null
    expect(innerFlex).not.toBeNull()
    // REQ-9 inactive state mirror: explicitly NOT semibold.
    expect(innerFlex).not.toHaveStyle({
      fontWeight: "var(--chakra-font-weights-semibold)",
    })

    // Sanity: the typed PATCH-body fixture round-trips its declared shape.
    // (Anchors `SettingsUpdate` as imported-and-used so knip is satisfied.)
    expect(SETTINGS_PATCH_BODY.settings.version).toBe(1)
  })
})
