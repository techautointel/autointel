import type { QueryClient } from "@tanstack/react-query"
import { Outlet, createRootRouteWithContext } from "@tanstack/react-router"
import React, { Suspense } from "react"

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
// survive client-side route navigation (REQ-13). The drawer UI itself
// (T08) renders elsewhere; only the state container lives here.
export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: () => (
    <ChatProvider>
      <Outlet />
      <Suspense>
        <TanStackDevtools />
      </Suspense>
    </ChatProvider>
  ),
})
