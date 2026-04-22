// Vitest harness for `<SearchBar />` (polish-fleet-database REQ-8).

import { act, fireEvent, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { SearchBar, SEARCH_PLACEHOLDER } from "./SearchBar"

describe("<SearchBar />", () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it("renders the byte-exact placeholder copy", () => {
    renderWithProviders(<SearchBar value="" onCommit={() => {}} />)
    const input = screen.getByPlaceholderText(SEARCH_PLACEHOLDER)
    expect(input).toBeInTheDocument()
    // Byte-exact pin.
    expect(SEARCH_PLACEHOLDER).toBe("Search by make or model…")
  })

  it("populates the input from the controlled `value` prop", () => {
    renderWithProviders(<SearchBar value="bmw" onCommit={() => {}} />)
    const input = screen.getByPlaceholderText(SEARCH_PLACEHOLDER) as HTMLInputElement
    expect(input.value).toBe("bmw")
  })

  it("re-seeds the input when `value` prop changes externally", () => {
    const { rerender } = renderWithProviders(<SearchBar value="bmw" onCommit={() => {}} />)
    const input = screen.getByPlaceholderText(SEARCH_PLACEHOLDER) as HTMLInputElement
    expect(input.value).toBe("bmw")

    rerender(<SearchBar value="audi" onCommit={() => {}} />)
    expect(input.value).toBe("audi")
  })

  it("fires `onCommit` exactly ONCE 300ms after the last keystroke (rapid sequence)", () => {
    const onCommit = vi.fn<(v: string) => void>()
    renderWithProviders(<SearchBar value="" onCommit={onCommit} />)
    const input = screen.getByPlaceholderText(SEARCH_PLACEHOLDER)

    // Type 3 chars in rapid succession.
    fireEvent.change(input, { target: { value: "b" } })
    fireEvent.change(input, { target: { value: "bm" } })
    fireEvent.change(input, { target: { value: "bmw" } })

    // 200ms in — debounce still pending.
    act(() => {
      vi.advanceTimersByTime(200)
    })
    expect(onCommit).not.toHaveBeenCalled()

    // Cross the 300ms threshold from the final keystroke.
    act(() => {
      vi.advanceTimersByTime(100)
    })
    expect(onCommit).toHaveBeenCalledTimes(1)
    expect(onCommit).toHaveBeenCalledWith("bmw")
  })

  it("does NOT fire `onCommit` when the debounced value matches the seeded prop", () => {
    const onCommit = vi.fn<(v: string) => void>()
    renderWithProviders(<SearchBar value="bmw" onCommit={onCommit} />)

    // Just settle the debounce — no input changes.
    act(() => {
      vi.advanceTimersByTime(400)
    })
    expect(onCommit).not.toHaveBeenCalled()
  })
})
