// REQ-5 + REQ-6 tests for Navbar.
//
// Primes `['currentUser']` cache so `useAuth` resolves synchronously, renders
// `<Navbar />` via `renderWithProviders`, and asserts (a) the email + Logout
// button are visible and (b) clicking Logout posts to /api/v1/auth/logout with
// credentials and clears the cache slot.
import { QueryClient } from "@tanstack/react-query"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { mockFetchOnce, renderWithProviders } from "@/test/renderWithProviders"

// Mock TanStack Router's `useNavigate` so Navbar can be tested in isolation
// without mounting a router. The Navbar wires `useNavigate()` directly into
// `useLogout({ navigate })`; tests assert the cache + fetch shape, not the
// navigation target (the `useLogout` test in `hooks/useAuth.test.tsx` already
// covers REQ-6's `{ to: '/login' }` navigation contract).
const navigateSpy = vi.fn()
vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => navigateSpy,
}))

import Navbar from "./Navbar"

afterEach(() => {
  vi.restoreAllMocks()
  navigateSpy.mockReset()
})

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

const PRIMED_USER = {
  id: "u",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

// The Navbar root uses `display={{ base: 'none', md: 'flex' }}` so that on
// mobile widths the bar collapses. jsdom evaluates the `base` breakpoint
// (no `matchMedia` width context) and thus paints `display: none`, which
// removes descendants from the accessibility tree. Tests therefore opt into
// `hidden: true` for `getByRole` queries — production behaviour at the `md+`
// breakpoint is unaffected.
const ROLE_OPTS = { hidden: true } as const

describe("Navbar", () => {
  it("renders the signed-in user's email and a Log out button (REQ-5)", () => {
    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)

    renderWithProviders(<Navbar />, { queryClient })

    expect(screen.getByText("alice@example.com")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /log ?out/i, ...ROLE_OPTS })).toBeInTheDocument()
  })

  it("clicking Log out posts to /api/v1/auth/logout and clears the currentUser cache (REQ-6)", async () => {
    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)
    const spy = mockFetchOnce({ status: 204 })

    renderWithProviders(<Navbar />, { queryClient })

    const button = screen.getByRole("button", { name: /log ?out/i, ...ROLE_OPTS })
    fireEvent.click(button)

    await waitFor(() => {
      expect(spy).toHaveBeenCalledTimes(1)
    })

    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toBe("/api/v1/auth/logout")
    expect(init.method).toBe("POST")
    expect(init.credentials).toBe("include")

    await waitFor(() => {
      expect(queryClient.getQueryData(["currentUser"])).toBeUndefined()
    })

    // Confirm the `useNavigate()` wiring lands on /login on logout success.
    expect(navigateSpy).toHaveBeenCalledWith({ to: "/login" })
  })
})
