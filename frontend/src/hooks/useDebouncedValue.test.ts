// Tests for `useDebouncedValue` (T04 — table-foundation spec, REQ-8 + REQ-9 substrate).
//
// Covers:
//   1. Initial value returned synchronously on first render.
//   2. Last-value-wins under rapid rerenders within the debounce window.
//   3. Boundary timing: 299ms still old, +1ms flips to new.
//   4. Cleanup safety: unmounting before the timer fires does not throw,
//      and `act(() => vi.runAllTimers())` produces no warnings.

import { act, renderHook } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { useDebouncedValue } from "./useDebouncedValue"

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe("useDebouncedValue", () => {
  it("returns the initial value synchronously on first render", () => {
    const { result } = renderHook(({ value }) => useDebouncedValue(value, 300), {
      initialProps: { value: "initial" },
    })

    expect(result.current).toBe("initial")
  })

  it("collapses rapid rerenders within the debounce window — last value wins", () => {
    vi.useFakeTimers()

    const { result, rerender } = renderHook(
      ({ value }: { value: string }) => useDebouncedValue(value, 300),
      { initialProps: { value: "" } },
    )

    // Three rapid updates within the 300ms window. Each new value resets the
    // pending timer (cleanup fires `clearTimeout`), so only the final value
    // should land after we advance past the window.
    rerender({ value: "a" })
    act(() => {
      vi.advanceTimersByTime(50)
    })
    rerender({ value: "ab" })
    act(() => {
      vi.advanceTimersByTime(50)
    })
    rerender({ value: "abc" })

    // Still old — only 100ms of "real" time has elapsed against pending timers,
    // and the most recent timer (started at the third rerender) hasn't fired.
    expect(result.current).toBe("")

    act(() => {
      vi.advanceTimersByTime(300)
    })

    expect(result.current).toBe("abc")
  })

  it("flips the value exactly at the debounce boundary (299ms old → 300ms new)", () => {
    vi.useFakeTimers()

    const { result, rerender } = renderHook(
      ({ value }: { value: string }) => useDebouncedValue(value, 300),
      { initialProps: { value: "old" } },
    )

    rerender({ value: "foo" })

    // 299ms — still the old value.
    act(() => {
      vi.advanceTimersByTime(299)
    })
    expect(result.current).toBe("old")

    // +1ms (300ms total) — boundary crossed, new value emitted.
    act(() => {
      vi.advanceTimersByTime(1)
    })
    expect(result.current).toBe("foo")
  })

  it("does not throw or warn when unmounted before the timer fires", () => {
    vi.useFakeTimers()

    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {})

    const { unmount, rerender } = renderHook(
      ({ value }: { value: string }) => useDebouncedValue(value, 300),
      { initialProps: { value: "a" } },
    )

    // Schedule a pending update, then unmount before it fires.
    rerender({ value: "b" })
    expect(() => {
      unmount()
    }).not.toThrow()

    // Flushing all pending timers must not produce any React warnings about
    // setting state on an unmounted component (the cleanup MUST clear the
    // pending timeout).
    act(() => {
      vi.runAllTimers()
    })

    expect(consoleErrorSpy).not.toHaveBeenCalled()
  })
})
