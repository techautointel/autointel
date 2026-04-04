// REQ-2/3/4 tests for the LoginPage route.
//
// Mounts a memory-router built ad-hoc with `__root + /login + stub / + stub
// /brands` so navigation assertions can resolve without bringing in the full
// app route tree (avoids touching files outside this task's boundary).
import { QueryClient } from "@tanstack/react-query"
import {
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { Outlet } from "@tanstack/react-router"
import { afterEach, describe, expect, it, vi } from "vitest"

import { mockFetchOnce, renderWithProviders } from "@/test/renderWithProviders"

import { Route as LoginRoute } from "./login"

afterEach(() => {
  vi.restoreAllMocks()
})

interface BuildRouterOptions {
  initialPath?: string
  queryClient: QueryClient
}

// Builds a slim router containing __root + /login + stub / + stub /brands so we
// can assert on `router.state.location.pathname` after navigation. We rebuild
// the LoginRoute against this synthetic root so that a file-route generated
// against `/_layout` paths in the real route tree doesn't leak in.
function buildTestRouter({ initialPath = "/login", queryClient }: BuildRouterOptions) {
  const rootRoute = createRootRoute({
    component: () => <Outlet />,
  })

  const indexRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/",
    component: () => <div data-testid="home">home</div>,
  })

  const brandsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/brands",
    component: () => <div data-testid="brands">brands</div>,
  })

  // Re-parent the file-based LoginRoute under our synthetic root so the
  // inline-built router boots without the full _layout tree.
  const loginRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/login",
    component: LoginRoute.options.component,
    validateSearch: LoginRoute.options.validateSearch,
  })

  const routeTree = rootRoute.addChildren([indexRoute, brandsRoute, loginRoute])
  const history = createMemoryHistory({ initialEntries: [initialPath] })

  return createRouter({
    routeTree,
    history,
    context: { queryClient },
  })
}

function renderLogin({
  initialPath = "/login",
  queryClient,
}: {
  initialPath?: string
  queryClient?: QueryClient
} = {}) {
  const qc =
    queryClient ??
    new QueryClient({
      defaultOptions: {
        queries: { retry: false, gcTime: 0 },
        mutations: { retry: false },
      },
    })
  const router = buildTestRouter({ initialPath, queryClient: qc })
  const result = renderWithProviders(<RouterProvider router={router} />, { queryClient: qc })
  return { ...result, router, queryClient: qc }
}

describe("LoginPage", () => {
  it("REQ-2 happy path: posts urlencoded body, navigates to redirect or /", async () => {
    const spy = mockFetchOnce({ status: 204 })
    const { router } = renderLogin({ initialPath: "/login?redirect=%2Fbrands" })

    // Wait for the form to render (router boot is async).
    const emailInput = await screen.findByLabelText(/email/i)
    const passwordInput = await screen.findByLabelText(/password/i)

    fireEvent.change(emailInput, { target: { value: "u@x.lt" } })
    fireEvent.change(passwordInput, { target: { value: "secret" } })

    const submit = screen.getByRole("button", { name: /sign in|log in/i })
    fireEvent.click(submit)

    // Exactly one fetch call to the login endpoint with the spec-mandated shape.
    await waitFor(() => {
      expect(spy).toHaveBeenCalledTimes(1)
    })
    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toBe("/api/v1/auth/login")
    expect(init.method).toBe("POST")
    expect(init.credentials).toBe("include")
    const headers = new Headers(init.headers as HeadersInit)
    expect(headers.get("Content-Type")).toBe("application/x-www-form-urlencoded")
    expect(init.body).toBe("username=u%40x.lt&password=secret")

    // Router navigates to the redirect param.
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/brands")
    })
  })

  it("REQ-3: 400 renders inline 'Invalid email or password.' alert and stays on /login", async () => {
    mockFetchOnce({ status: 400 })
    const { router } = renderLogin()

    const emailInput = await screen.findByLabelText(/email/i)
    const passwordInput = await screen.findByLabelText(/password/i)
    fireEvent.change(emailInput, { target: { value: "bad@x.lt" } })
    fireEvent.change(passwordInput, { target: { value: "wrong" } })
    fireEvent.click(screen.getByRole("button", { name: /sign in|log in/i }))

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Invalid email or password.")
    expect(router.state.location.pathname).toBe("/login")
  })

  it("REQ-4a: 429 with Retry-After: 30 renders 'Too many attempts — try again in 30 seconds.'", async () => {
    mockFetchOnce({ status: 429, headers: { "Retry-After": "30" } })
    renderLogin()

    fireEvent.change(await screen.findByLabelText(/email/i), {
      target: { value: "u@x.lt" },
    })
    fireEvent.change(await screen.findByLabelText(/password/i), {
      target: { value: "secret" },
    })
    fireEvent.click(screen.getByRole("button", { name: /sign in|log in/i }))

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Too many attempts — try again in 30 seconds.")
  })

  it("REQ-4b: 429 without Retry-After renders 'Too many attempts — try again shortly.'", async () => {
    mockFetchOnce({ status: 429 })
    renderLogin()

    fireEvent.change(await screen.findByLabelText(/email/i), {
      target: { value: "u@x.lt" },
    })
    fireEvent.change(await screen.findByLabelText(/password/i), {
      target: { value: "secret" },
    })
    fireEvent.click(screen.getByRole("button", { name: /sign in|log in/i }))

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Too many attempts — try again shortly.")
  })

  it("disables submit + sets aria-busy during in-flight, re-enables after error response", async () => {
    // Hold the fetch open so we can observe the in-flight state.
    let resolveFetch!: (value: Response) => void
    const pending = new Promise<Response>((resolve) => {
      resolveFetch = resolve
    })
    const spy = vi.spyOn(globalThis, "fetch").mockReturnValueOnce(pending)

    renderLogin()

    fireEvent.change(await screen.findByLabelText(/email/i), {
      target: { value: "u@x.lt" },
    })
    fireEvent.change(await screen.findByLabelText(/password/i), {
      target: { value: "secret" },
    })
    const submit = screen.getByRole("button", { name: /sign in|log in/i })
    fireEvent.click(submit)

    // Mid-flight: button disabled + aria-busy=true.
    await waitFor(() => {
      expect(submit).toHaveAttribute("aria-busy", "true")
    })
    expect(submit).toBeDisabled()
    expect(spy).toHaveBeenCalledTimes(1)

    // Resolve with an error so we can see the button flip back.
    resolveFetch(new Response(null, { status: 400 }))

    await waitFor(() => {
      expect(submit).not.toBeDisabled()
    })
    expect(submit).toHaveAttribute("aria-busy", "false")
  })
})
