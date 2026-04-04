import { Flex } from "@chakra-ui/react"
import { Outlet, createFileRoute, redirect, useNavigate } from "@tanstack/react-router"

import Navbar from "@/components/Common/Navbar"
import Sidebar from "@/components/Common/Sidebar"
import { useAuth } from "@/hooks/useAuth"
import { AuthUnauthorizedError, currentUserQueryOptions } from "@/lib/auth"

// REQ-1 guard: every route under `_layout` requires an authenticated session.
// We hit `/users/me` via `ensureQueryData` so cached results are reused (the
// query has staleTime=30s — see `lib/auth.ts`); a 401 maps to `redirect()` to
// `/login` carrying the intended pathname so the user lands back where they
// were after sign-in. Any non-auth error (network, 5xx) is rethrown so the
// router surfaces it instead of silently bouncing the user.
export const Route = createFileRoute("/_layout")({
  beforeLoad: async ({ context, location }) => {
    try {
      await context.queryClient.ensureQueryData(currentUserQueryOptions())
    } catch (error) {
      if (error instanceof AuthUnauthorizedError) {
        throw redirect({
          to: "/login",
          search: { redirect: location.pathname },
        })
      }
      throw error
    }
  },
  component: Layout,
})

function Layout() {
  // REQ-9 (T11): mount the 401-recovery listener once for the whole
  // authenticated layout so a mid-session 401 from `/users/me` clears the
  // cache and bounces to `/login?redirect=<current path>` regardless of which
  // child route triggered the refetch. Return value is intentionally
  // discarded — Navbar / greeting consume `useAuth()` separately for read.
  const navigate = useNavigate()
  useAuth({ navigate })

  return (
    <Flex h="100vh" bg="ui.background">
      <Sidebar />
      <Flex direction="column" flex="1" bg="ui.background">
        <Navbar />
        <Flex flex="1" direction="column" px={12} py={8} overflowY="auto" maxW="100%">
          <Outlet />
        </Flex>
      </Flex>
    </Flex>
  )
}

export default Layout
