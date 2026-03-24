import type { QueryClient } from "@tanstack/react-query"
import { Outlet, createRootRouteWithContext } from "@tanstack/react-router"
import React, { Suspense } from "react"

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

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: () => (
    <>
      <Outlet />
      <Suspense>
        <TanStackDevtools />
      </Suspense>
    </>
  ),
})
