import type { QueryClient } from "@tanstack/react-query"
import { Outlet, createRootRouteWithContext } from "@tanstack/react-router"
import React, { Suspense } from "react"

import { ChatDrawer } from "@/components/Chat/ChatDrawer"
import { ChatProvider } from "@/contexts/ChatContext"

const loadDevtools = () =>
  Promise.all([import("@tanstack/router-devtools"), import("@tanstack/react-query-devtools")]).then(
    ([routerDevtools, reactQueryDevtools]) => {
      return {
        default: () => (
          <>
            <routerDevtools.TanStackRouterDevtools />
            <reactQueryDevtools.ReactQueryDevtools />
          </>
        ),
      }
    },
  )

const TanStackDevtools = import.meta.env.PROD ? () => null : React.lazy(loadDevtools)

// `<ChatProvider>` mounts at the root so the chat transcript + drawer state
// survive client-side route navigation (REQ-13). `<ChatDrawer />` is mounted
// at the root as a sibling of `<Outlet />` (T09 — the sidebar entry's
// `toggleDrawer()` call only opens the drawer if it is actually rendered
// somewhere in the tree). Mounting at the root keeps the drawer + its
// transcript alive across route navigation alongside the provider.
export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: () => (
    <ChatProvider>
      <Outlet />
      <ChatDrawer />
      <Suspense>
        <TanStackDevtools />
      </Suspense>
    </ChatProvider>
  ),
})
