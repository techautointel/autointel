import { screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { mockFetchOnce, renderWithProviders } from "./renderWithProviders"

afterEach(() => {
  vi.restoreAllMocks()
})

describe("renderWithProviders", () => {
  it("renders the supplied UI inside Chakra + QueryClient providers", () => {
    const { queryClient } = renderWithProviders(<div data-testid="ok">hi</div>)

    expect(screen.getByTestId("ok")).toBeInTheDocument()
    expect(queryClient).toBeDefined()
    // deterministic defaults: no retries, no GC delays leaking between tests
    expect(queryClient.getDefaultOptions().queries?.retry).toBe(false)
    expect(queryClient.getDefaultOptions().queries?.gcTime).toBe(0)
  })
})

describe("mockFetchOnce", () => {
  it("mocks a single fetch call with the supplied status", async () => {
    const spy = mockFetchOnce({ status: 204 })

    const res = await fetch("/x")

    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy).toHaveBeenCalledWith("/x")
    expect(res.status).toBe(204)
  })
})
