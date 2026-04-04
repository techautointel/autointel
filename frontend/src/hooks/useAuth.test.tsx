import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { mockFetchOnce } from "@/test/renderWithProviders"

import { useAuth, useLogout } from "./useAuth"

// Build a fresh QueryClient + wrapper per test so cache state never leaks.
function makeWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  }
  return { queryClient, Wrapper }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe("useAuth", () => {
  it("returns { user, isLoading, isError } and resolves to fetched user on 200", async () => {
    mockFetchOnce({
      status: 200,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: "u",
        email: "a@x.lt",
        is_active: true,
        is_superuser: false,
        is_verified: true,
        created_at: "2026-04-25T00:00:00Z",
      }),
    })

    const { Wrapper } = makeWrapper()
    const { result } = renderHook(() => useAuth(), { wrapper: Wrapper })

    // Initial shape (loading): user undefined, isLoading true, isError false.
    expect(result.current).toEqual(
      expect.objectContaining({
        user: undefined,
        isLoading: true,
        isError: false,
      }),
    )

    await waitFor(() => {
      expect(result.current.user).toBeDefined()
    })

    expect(result.current.user?.email).toBe("a@x.lt")
    expect(result.current.isLoading).toBe(false)
    expect(result.current.isError).toBe(false)
  })
})

describe("useAuth 401 mid-session recovery (REQ-9)", () => {
  it("clears the currentUser cache and navigates to /login with the current path as ?redirect= when /users/me returns 401", async () => {
    // Prime the cache with a user (simulates a previously-authenticated session
    // that goes 401 on a subsequent refetch).
    const { queryClient, Wrapper } = makeWrapper()
    queryClient.setQueryData(["currentUser"], {
      id: "u",
      email: "a@x.lt",
      is_active: true,
      is_superuser: false,
      is_verified: true,
      created_at: "2026-04-25T00:00:00Z",
    })

    // Drive the mid-session refetch through a 401.
    mockFetchOnce({ status: 401 })

    // Stub the current path so we can assert the redirect search param.
    const originalPathname = window.location.pathname
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...window.location, pathname: "/brands" },
    })

    const navigate = vi.fn()

    try {
      renderHook(() => useAuth({ navigate }), { wrapper: Wrapper })

      // Force the refetch — react-query won't refetch primed-fresh data on
      // mount unless we invalidate or staleTime is exceeded.
      await queryClient.refetchQueries({ queryKey: ["currentUser"] })

      await waitFor(() => {
        expect(navigate).toHaveBeenCalled()
      })

      // (a) cache is cleared on 401.
      expect(queryClient.getQueryData(["currentUser"])).toBeUndefined()

      // (b) navigate spy received { to: '/login', search: { redirect: '/brands' } }.
      expect(navigate).toHaveBeenCalledWith({
        to: "/login",
        search: { redirect: "/brands" },
      })
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: { ...window.location, pathname: originalPathname },
      })
    }
  })
})

describe("useLogout", () => {
  it("issues POST /api/v1/auth/logout, clears currentUser cache, and navigates to /login", async () => {
    const spy = mockFetchOnce({ status: 204 })
    const navigate = vi.fn()

    const { queryClient, Wrapper } = makeWrapper()
    // Prime the cache with a user so we can verify removal.
    queryClient.setQueryData(["currentUser"], {
      id: "u",
      email: "a@x.lt",
      is_active: true,
      is_superuser: false,
      is_verified: true,
      created_at: "2026-04-25T00:00:00Z",
    })

    const { result } = renderHook(() => useLogout({ navigate }), { wrapper: Wrapper })

    await result.current.mutateAsync()

    // Exactly one POST to /api/v1/auth/logout with credentials: 'include'.
    expect(spy).toHaveBeenCalledTimes(1)
    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toBe("/api/v1/auth/logout")
    expect(init.method).toBe("POST")
    expect(init.credentials).toBe("include")

    // Cache slot for currentUser is gone.
    expect(queryClient.getQueryData(["currentUser"])).toBeUndefined()

    // Navigated to /login via the supplied spy.
    expect(navigate).toHaveBeenCalledTimes(1)
    expect(navigate).toHaveBeenCalledWith({ to: "/login" })
  })
})
