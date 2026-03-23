// REQ-7 tests for the `/settings` placeholder page.
//
// The test file is prefixed with `-` so TanStack Router's vite plugin
// (default `routeFileIgnorePrefix: "-"`) skips it during route generation.
// Without the prefix, this co-located `*.test.tsx` would land in the
// generated `routeTree.gen.ts` (the same problem T06 of `auth-1-frontend-login`
// hit — see `routes/-auth-flow.test.tsx` and `_layout/-index.test.tsx`).
//
// REQ-8 (the unauthenticated redirect) is covered by the existing `_layout.tsx`
// guard tests in `routes/-_layout.test.tsx`; we deliberately do NOT add a
// guard inside `settings.tsx` so REQ-8 has nothing new to assert here.
import { QueryClient } from "@tanstack/react-query"
import { screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { SettingsPage } from "./settings"

const PRIMED_USER = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
  is_active: true,
  is_superuser: false,
  is_verified: true,
  created_at: "2026-04-25T00:00:00Z",
}

const SETTINGS_PAYLOAD = {
  settings: { version: 1 },
  updated_at: "2026-04-25T00:00:00Z",
}

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
}

let fetchSpy: MockInstance | null = null

beforeEach(() => {
  fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify(SETTINGS_PAYLOAD), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  )
})

afterEach(() => {
  fetchSpy?.mockRestore()
  fetchSpy = null
  vi.restoreAllMocks()
})

describe("SettingsPage (/_layout/settings) — REQ-7", () => {
  it("renders the heading 'Settings' and the literal placeholder paragraph after the query resolves", async () => {
    const queryClient = makeClient()
    // Prime the currentUser cache so that, even though SettingsPage doesn't
    // use it directly, any incidental reads in render see an authed user.
    queryClient.setQueryData(["currentUser"], PRIMED_USER)

    renderWithProviders(<SettingsPage />, { queryClient })

    // After the GET /api/v1/settings/me query resolves, the heading and the
    // exact placeholder copy must be in the document. The placeholder string
    // is asserted verbatim because spec REQ-7 acceptance and the T10
    // integration test grep for it character-for-character.
    expect(await screen.findByRole("heading", { name: "Settings" })).toBeInTheDocument()
    expect(
      await screen.findByText("Settings will appear here as features are added."),
    ).toBeInTheDocument()
  })

  it("fires exactly one GET /api/v1/settings/me with credentials: include on mount", async () => {
    const queryClient = makeClient()
    queryClient.setQueryData(["currentUser"], PRIMED_USER)

    renderWithProviders(<SettingsPage />, { queryClient })

    // Wait for the query to actually run.
    await waitFor(() => {
      expect(fetchSpy?.mock.calls.length ?? 0).toBeGreaterThanOrEqual(1)
    })

    // Exactly one fetch call against the settings endpoint.
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy!.mock.calls[0] as [string, RequestInit | undefined]
    expect(url).toBe("/api/v1/settings/me")
    expect(init?.method ?? "GET").toBe("GET")
    expect(init?.credentials).toBe("include")
  })
})
