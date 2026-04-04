// Hooks for the AUTH-1 spec: thin react-query wrappers around `lib/auth`.
//
// `useAuth` exposes the current-user query in a stable `{ user, isLoading,
// isError }` shape so consumers (Navbar, dashboard greeting, route guards via
// useEffect listeners in T11) don't have to know about react-query internals.
//
// REQ-9 (T11): when an authenticated `/users/me` request returns 401
// mid-session, `useAuth` removes the canonical `['currentUser']` cache slot
// and navigates to `/login?redirect=<current path>` so the user lands back
// where they were after re-login. The recovery listener fires from this hook
// (rather than `useLogout`) because any consumer of the current-user query
// can trigger the refetch — Navbar, the dashboard greeting, route guards —
// and we want a single place to clean up. To run the listener for the entire
// authenticated layout (and not just for routes that happen to render
// Navbar), `_layout.tsx`'s `Layout()` calls `useAuth({ navigate })` once.
// `navigate` is **injected** rather than pulled from `useNavigate()` for two
// reasons:
//  1. Tests can inject a `vi.fn()` spy without spying on the TanStack Router
//     module (which is awkward to mock at the module boundary).
//  2. Callers that already have a router-bound `navigate` (e.g. Navbar inside
//     `_layout`) can pass it directly; callers that don't can omit it (the
//     401 recovery listener is then a no-op — Navbar tests don't need it).
// Tradeoff: callers must remember to wire `navigate` if they want the
// recovery listener; documented at the hook.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect } from "react"

import {
  AuthUnauthorizedError,
  currentUserQueryKey,
  currentUserQueryOptions,
  logout as logoutRequest,
  type CurrentUser,
} from "@/lib/auth"

export { currentUserQueryKey }

export interface UseAuthResult {
  user: CurrentUser | undefined
  isLoading: boolean
  isError: boolean
}

export interface UseAuthOptions {
  // Optional navigation callback. When supplied, `useAuth` watches for
  // `AuthUnauthorizedError` from `/users/me` and, on 401, removes the
  // `['currentUser']` cache slot and calls `navigate({ to: '/login', search:
  // { redirect: <current path> } })`. Omit to opt out of the listener (e.g.
  // pure read-only consumers like Navbar/greeting that already render below
  // the layout-level listener).
  navigate?: (opts: { to: string; search?: { redirect: string } }) => void
}

export function useAuth(options: UseAuthOptions = {}): UseAuthResult {
  const { navigate } = options
  const queryClient = useQueryClient()
  const query = useQuery(currentUserQueryOptions())

  // REQ-9 401-recovery listener. Effect rather than `onError` because
  // react-query v5 dropped per-observer `onError`; watching `isError + error`
  // is the v5-idiomatic way to react to query failures from a hook.
  useEffect(() => {
    if (!navigate) return
    if (!query.isError) return
    if (!(query.error instanceof AuthUnauthorizedError)) return

    queryClient.removeQueries({ queryKey: currentUserQueryKey })
    const currentPath =
      typeof window !== "undefined" && window.location ? window.location.pathname : "/"
    navigate({ to: "/login", search: { redirect: currentPath } })
  }, [navigate, query.isError, query.error, queryClient])

  return {
    user: query.data,
    isLoading: query.isLoading,
    isError: query.isError,
  }
}

export interface UseLogoutOptions {
  // Navigation callback invoked on successful logout. Tests inject a spy;
  // production callers wire `useNavigate()` from TanStack Router and forward
  // its result here.
  navigate: (opts: { to: string }) => void
}

export function useLogout(options: UseLogoutOptions) {
  const { navigate } = options
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => logoutRequest(),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: currentUserQueryKey })
      navigate({ to: "/login" })
    },
  })
}
