// Tiny generic debounce hook for the Fleet Database search bar
// (polish-fleet-database REQ-8). Returns a value that mirrors `value`
// 300ms (or `delay` ms) AFTER the last update — rapid sequential
// updates settle to the final value once the timer elapses.
//
// Usage pattern in `<SearchBar>`: the local `<input>` controls a
// `useState` whose setter the user types into; the debounced version is
// passed to the `onCommit` callback, so the parent route re-fetches at
// most once per 300ms-quiet-window.
//
// `setTimeout` + `clearTimeout` inside `useEffect` is the canonical
// React pattern. The timer is reset on every value change; only the
// final `setTimeout` survives long enough to fire.

import { useEffect, useState } from "react"

export function useDebouncedValue<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState<T>(value)

  useEffect(() => {
    const handle = setTimeout(() => {
      setDebounced(value)
    }, delay)
    return () => {
      clearTimeout(handle)
    }
  }, [value, delay])

  return debounced
}
