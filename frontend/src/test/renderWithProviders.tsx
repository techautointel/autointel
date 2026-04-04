import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, type RenderOptions, type RenderResult } from "@testing-library/react"
import type { ReactElement, ReactNode } from "react"
import { vi } from "vitest"

import { CustomProvider } from "@/components/ui/provider"

// Test helper: renders `ui` wrapped in Chakra (CustomProvider) + a fresh
// react-query QueryClient with deterministic defaults so cache state never
// leaks between tests. Router-aware variants land in T08.
//
// jsdom (the vitest default) does not implement `window.matchMedia`, but
// `next-themes` (consumed via ColorModeProvider inside CustomProvider) calls it
// on mount. Polyfill it here once so every consumer of `renderWithProviders`
// gets a working stub without each test needing its own setup boilerplate.
if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  })
}

export interface RenderWithProvidersOptions extends Omit<RenderOptions, "wrapper"> {
  queryClient?: QueryClient
}

export interface RenderWithProvidersResult extends RenderResult {
  queryClient: QueryClient
}

function makeTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        gcTime: 0,
      },
      mutations: {
        retry: false,
      },
    },
  })
}

export function renderWithProviders(
  ui: ReactElement,
  options: RenderWithProvidersOptions = {},
): RenderWithProvidersResult {
  const { queryClient = makeTestQueryClient(), ...rtlOptions } = options

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <CustomProvider>
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </CustomProvider>
    )
  }

  const result = render(ui, { wrapper: Wrapper, ...rtlOptions })
  return { queryClient, ...result }
}

export interface MockFetchOnceInit {
  status: number
  headers?: HeadersInit
  body?: BodyInit | null
}

// Standardises `vi.spyOn(global, 'fetch').mockResolvedValueOnce(...)` so tests
// don't have to repeat the Response/spy boilerplate. Returns the spy so callers
// can assert on its calls.
export function mockFetchOnce(init: MockFetchOnceInit) {
  const { status, headers, body = null } = init
  const response = new Response(body, { status, headers })
  const spy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(response)
  return spy
}
