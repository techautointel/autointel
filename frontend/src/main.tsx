import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  RouterProvider,
  createRouter,
  encode as qssEncode,
  parseSearchWith,
} from "@tanstack/react-router"
import { StrictMode } from "react"
import ReactDOM from "react-dom/client"
import { routeTree } from "./routeTree.gen"

import { CustomProvider } from "./components/ui/provider"

// Leaflet CSS — required at app boot for tile + control positioning in
// the real browser. Single import once at app startup; harmless in jsdom
// (vitest does not paint pixels). Consumed by `<RegionalMap>` (see
// `dashboard-regional` spec REQ-17 + T10 task brief).
import "leaflet/dist/leaflet.css"

const queryClient = new QueryClient()

// `parseSearch` / `stringifySearch` overrides — see dashboard-brand-model
// Tcleanup-1.
//
// TanStack Router 1.19's defaults serialise array search params via
// `JSON.stringify` (`?brand=%5B%22BMW%22%5D` — a JSON-encoded array literal),
// which neither the `lib/brand-model.ts` fetcher nor FastAPI's repeated-
// query-key parser can read back. The brand-model dashboard's URL contract
// (REQ-1, REQ-9 + `lib/brand-model.ts` `appendListParam`) requires repeated
// keys (`?brand=BMW&brand=AUDI`); the qss codec from
// `@tanstack/react-router` produces exactly that shape.
//
// Wiring is identical to the test harness in
// `routes/_layout/-brand-model.test.tsx`,
// `hooks/useBrandModelFilters.test.tsx`, and
// `components/BrandModel/FilterPanel.test.tsx` so the unit tests' pinned
// behaviour matches what production renders.
const parseSearch = parseSearchWith((s: string) => {
  // Try JSON first so numeric / boolean / escaped-string axes round-trip
  // (`?year_from=2015` → `2015` (number), not `"2015"`); fall through to
  // the bare string when JSON.parse rejects (most filter axes).
  try {
    return JSON.parse(s)
  } catch {
    return s
  }
})

const stringifySearch = (search: Record<string, unknown>) => {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(search)) {
    if (value === undefined) continue
    out[key] = value
  }
  const str = qssEncode(out)
  return str ? `?${str}` : ""
}

const router = createRouter({
  routeTree,
  context: { queryClient },
  parseSearch,
  stringifySearch,
})
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router
  }
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <CustomProvider>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </CustomProvider>
  </StrictMode>,
)
