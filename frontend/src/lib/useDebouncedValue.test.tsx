// Vitest harness for the `useDebouncedValue<T>` hook
// (polish-fleet-database REQ-8 timing acceptance).

import { act, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { useDebouncedValue } from "./useDebouncedValue"

describe("useDebouncedValue", () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it("returns the initial value synchronously on first render", () => {
    const { result } = renderHook(() => useDebouncedValue("a", 300))
    expect(result.current).toBe("a")
  })

  it("settles to the LAST value 300ms after the final update (rapid sequence)", () => {
    const { result, rerender } = renderHook(({ value }) => useDebouncedValue(value, 300), {
      initialProps: { value: "" },
    })

    rerender({ value: "b" })
    rerender({ value: "bm" })
    rerender({ value: "bmw" })

    // Before the timer fires, the debounced value is still the initial.
    expect(result.current).toBe("")

    // 200ms in — still pending.
    act(() => {
      vi.advanceTimersByTime(200)
    })
    expect(result.current).toBe("")

    // Crossing the 300ms threshold from the final update fires the timer.
    act(() => {
      vi.advanceTimersByTime(100)
    })
    expect(result.current).toBe("bmw")
  })

  it("each new value RESETS the timer — only the last value's setTimeout survives", () => {
    const { result, rerender } = renderHook(({ value }) => useDebouncedValue(value, 300), {
      initialProps: { value: "a" },
    })

    rerender({ value: "b" })
    act(() => {
      vi.advanceTimersByTime(250)
    })
    // Timer was 50ms from firing — but a new value resets it.
    rerender({ value: "c" })
    act(() => {
      vi.advanceTimersByTime(250)
    })
    // 250ms after the latest update → still pending.
    expect(result.current).toBe("a")
    act(() => {
      vi.advanceTimersByTime(50)
    })
    expect(result.current).toBe("c")
  })
})
