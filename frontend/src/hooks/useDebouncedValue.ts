// Generic debounce hook used by the table-foundation `<DataTable>` primitive
// (T05) for the global search box and per-column filter inputs (REQ-8 + REQ-9).
//
// On each value change the effect schedules a `setTimeout` that promotes the
// new value into local state after `delayMs`. The cleanup function clears the
// pending timeout, so rapid re-renders within the window cancel earlier
// pending updates — "last value wins". This also makes unmount safe: the
// pending timer is cleared before any setState fires on a stale instance.
//
// Type-preserving: `T` flows through unchanged from input to output.

import { useEffect, useState } from "react"

export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value)

  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delayMs)
    return () => clearTimeout(id)
  }, [value, delayMs])

  return debounced
}
