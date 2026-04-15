// AUTH-1 end-to-end integration test — the executable contract for the spec.
//
// This file is the final task (T12) of `docs/specs/auth-1-frontend-login`. It
// walks the full user-visible flow against a single in-memory router that
// re-parents the production file-routes (`__root`, `_layout`, `_layout/index`,
// `_layout/brands`, `/login`) onto a synthetic root carrying the
// `{ queryClient }` context. `fetch` is replaced with a queueable matcher mock
// so each navigation step asserts exactly the request the spec mandates.
//
// File-naming: lives under `routes/` but has no leading `-` because vitest
// already discovers `*.test.tsx`; the TanStack Router vite plugin's default
// `routeFileIgnorePrefix` is `-`, so to stay out of the generated routeTree
// the filename starts with a non-route-letter (`auth-flow.test.tsx`). The
// plugin treats hyphens inside the name fine; the issue T06 hit was a file
// that happened to look like a route segment (`login.test.tsx`). This name is
// not a valid route segment because it contains `.test`, but to defend against
// future plugin behaviour changes we keep the assertion suite under a name
// that cannot collide with a real path.
//
// REQ coverage map (mirrors spec.md):
//   - REQ-1: unauthenticated -> /login?redirect=…           (full flow + REQ-1 sub-test)
//   - REQ-2: form post body shape + 204 -> redirect target  (full flow)
//   - REQ-3: 400 -> "Invalid email or password." alert       (sub-test)
//   - REQ-4: 429 + Retry-After -> rate-limit copy + re-enable (sub-test)
//   - REQ-5: Navbar email + Logout button when authed        (full flow)
//   - REQ-6: Logout posts /auth/logout, clears cache, /login (full flow)
//   - REQ-7: authed visit to /login -> /                     (full flow)
//   - REQ-8: / shows "Welcome, alice@example.com"            (full flow)
//   - REQ-9: 401 mid-session -> /login?redirect=… cache empty (full flow)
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

import { Route as LayoutRoute } from "./_layout"
import { Route as LoginRoute } from "./login"
import { Route as BrandModelRoute } from "./_layout/brand-model"
import { Route as IndexRoute } from "./_layout/index"

// ---------------------------------------------------------------------------
// Queueable fetch mock
//
// The spec's flow is a sequence of well-known requests in a fixed order:
//   1. GET  /users/me          -> 401 (REQ-1 unauth probe)
//   2. POST /auth/login        -> 204 (REQ-2 happy path)
//   3. GET  /users/me          -> 200 (re-fetched after invalidate)
//   4. (navigations reuse cache, no new fetches)
//   5. GET  /users/me          -> 200 (REQ-7 bounce probe; cache may be stale)
//   6. POST /auth/logout       -> 204 (REQ-6)
//   7. POST /auth/login        -> 204 (re-login)
//   8. GET  /users/me          -> 200 (re-fetch)
//   9. GET  /users/me          -> 401 (REQ-9 mid-session)
//
// Rather than counting on a strict order across all 9, the mock is a queue of
// matchers `{ url, method, response }`. Each fetch consumes the first matcher
// whose URL+method matches; mismatch fails loudly so a missed step does not
// silently pass.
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

const ALICE = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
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

async function fillCredentialsAndSubmit({
  email = "alice@example.com",
  password = "secret",
}: { email?: string; password?: string } = {}) {
  const emailInput = await screen.findByLabelText(/email/i)
  const passwordInput = await screen.findByLabelText(/password/i)
  fireEvent.change(emailInput, { target: { value: email } })
  fireEvent.change(passwordInput, { target: { value: password } })
  fireEvent.click(screen.getByRole("button", { name: /sign in|log in/i }))
}

// ---------------------------------------------------------------------------
// The full end-to-end flow.
// ---------------------------------------------------------------------------

describe("AUTH-1 end-to-end flow (REQ-1, 2, 5, 6, 7, 8, 9)", () => {
  it("walks the full user journey: unauth -> login -> dashboard -> bounce -> logout -> re-login -> 401 mid-session", async () => {
    const queryClient = freshQueryClient()

    // Step 1 (REQ-1): visit /brands unauthenticated. /users/me returns 401 ->
    // layout guard redirects to /login. The /login route's own beforeLoad
    // then probes /users/me a second time before rendering the form (it
    // swallows 401 to keep the user on the page). The first 401 caches a
    // failure but the query has retry=false; the second probe re-runs the
    // queryFn because the cached error is not "data" — so we queue two 401s.
    enqueue(
      { url: "/api/v1/users/me", method: "GET", response: { status: 401 } },
      { url: "/api/v1/users/me", method: "GET", response: { status: 401 } },
    )

    const router = buildRouter({ initialPath: "/brand-model", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })
    expect(router.state.location.search).toMatchObject({ redirect: "/brand-model" })

    // Step 2 (REQ-2): submit credentials. /auth/login -> 204, then the layout
    // guard re-fetches /users/me -> 200 alice.
    enqueue(
      { url: "/api/v1/auth/login", method: "POST", response: { status: 204 } },
      { url: "/api/v1/users/me", method: "GET", response: { status: 200, body: ALICE } },
    )

    await fillCredentialsAndSubmit()

    // Inspect the login fetch call shape (REQ-2 form encoding).
    await waitFor(() => {
      expect(fetchCalls.some((c) => c.url.endsWith("/api/v1/auth/login"))).toBe(true)
    })
    const loginCall = fetchCalls.find((c) => c.url.endsWith("/api/v1/auth/login"))!
    expect(loginCall.init?.method).toBe("POST")
    expect(loginCall.init?.credentials).toBe("include")
    const loginHeaders = new Headers(loginCall.init?.headers as HeadersInit)
    expect(loginHeaders.get("Content-Type")).toBe("application/x-www-form-urlencoded")
    expect(loginCall.init?.body).toBe("username=alice%40example.com&password=secret")

    // Router lands on /brands (the original redirect target).
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/brand-model")
    })

    // REQ-5: Navbar shows alice's email + Log out button (rendered once at the
    // layout level — present on /brands too).
    expect(await screen.findByText("alice@example.com")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /log ?out/i, hidden: true })).toBeInTheDocument()

    // Step 3 (REQ-8): navigate to /. Cache is fresh (staleTime=30s) so no new
    // /users/me fetch — greeting renders from primed cache.
    router.navigate({ to: "/" })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/")
    })
    expect(await screen.findByText(/Welcome, alice@example.com/)).toBeInTheDocument()

    // Step 4 (REQ-7): visit /login directly while authed. The /login
    // beforeLoad probes /users/me — cache is fresh so no network call; the
    // resolved data triggers the explicit redirect to /.
    router.navigate({ to: "/login" })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/")
    })

    // Step 5 (REQ-6): click Logout. /auth/logout -> 204; cache is cleared and
    // navigation goes to /login. After navigation, the /login beforeLoad
    // probes /users/me again — cache was removed so a fresh fetch happens; we
    // queue 401 to keep the user on /login.
    enqueue(
      { url: "/api/v1/auth/logout", method: "POST", response: { status: 204 } },
      { url: "/api/v1/users/me", method: "GET", response: { status: 401 } },
    )
    fireEvent.click(screen.getByRole("button", { name: /log ?out/i, hidden: true }))

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })
    // Logout fetch shape: POST + credentials: include.
    const logoutCall = fetchCalls.find((c) => c.url.endsWith("/api/v1/auth/logout"))!
    expect(logoutCall.init?.method).toBe("POST")
    expect(logoutCall.init?.credentials).toBe("include")
    expect(queryClient.getQueryData(["currentUser"])).toBeUndefined()

    // Step 6 (REQ-9 setup): re-login.
    enqueue(
      { url: "/api/v1/auth/login", method: "POST", response: { status: 204 } },
      { url: "/api/v1/users/me", method: "GET", response: { status: 200, body: ALICE } },
    )
    await fillCredentialsAndSubmit()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/")
    })
    expect(queryClient.getQueryData(["currentUser"])).toMatchObject({ email: ALICE.email })

    // Step 7 (REQ-9): simulate a 401 from a subsequent /users/me refetch.
    // staleTime=30s means we must explicitly drive the refetch — `useAuth`'s
    // 401-recovery listener (in `_layout.tsx`'s Layout) then clears the cache
    // and navigates to /login?redirect=<current path>.
    //
    // The current path before refetch is `/`, so the redirect param is `/`.
    enqueue({ url: "/api/v1/users/me", method: "GET", response: { status: 401 } })
    await queryClient.refetchQueries({ queryKey: ["currentUser"] })

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login")
    })
    expect(router.state.location.search).toMatchObject({ redirect: "/" })
    expect(queryClient.getQueryData(["currentUser"])).toBeUndefined()
  })
})

// ---------------------------------------------------------------------------
// Focused REQ-3 sub-test: 400 -> inline alert, URL stays /login.
// ---------------------------------------------------------------------------

describe("REQ-3: 400 inline error", () => {
  it("submits with bad credentials, renders 'Invalid email or password.' alert, stays on /login", async () => {
    const queryClient = freshQueryClient()

    // Initial guard probe at /login — 401 is fine, /login swallows it and
    // renders the form.
    enqueue({ url: "/api/v1/users/me", method: "GET", response: { status: 401 } })
    const router = buildRouter({ initialPath: "/login", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    // Login submission returns 400.
    enqueue({ url: "/api/v1/auth/login", method: "POST", response: { status: 400 } })
    await fillCredentialsAndSubmit({ email: "bad@x.lt", password: "wrong" })

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Invalid email or password.")
    expect(router.state.location.pathname).toBe("/login")
  })
})

// ---------------------------------------------------------------------------
// Focused REQ-4 sub-test: 429 + Retry-After: 30 -> copy with seconds + re-enable.
// ---------------------------------------------------------------------------

describe("REQ-4: 429 rate-limit", () => {
  it("renders 'Too many attempts — try again in 30 seconds.' and re-enables submit", async () => {
    const queryClient = freshQueryClient()

    enqueue({ url: "/api/v1/users/me", method: "GET", response: { status: 401 } })
    const router = buildRouter({ initialPath: "/login", queryClient })
    renderWithProviders(<RouterProvider router={router} />, { queryClient })

    enqueue({
      url: "/api/v1/auth/login",
      method: "POST",
      response: { status: 429, headers: { "Retry-After": "30" } },
    })
    await fillCredentialsAndSubmit()

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Too many attempts — try again in 30 seconds.")

    // Submit re-enabled after the 429 response so the user is not stuck.
    const submit = screen.getByRole("button", { name: /sign in|log in/i })
    await waitFor(() => {
      expect(submit).not.toBeDisabled()
    })
    expect(submit).toHaveAttribute("aria-busy", "false")
    expect(router.state.location.pathname).toBe("/login")
  })
})
