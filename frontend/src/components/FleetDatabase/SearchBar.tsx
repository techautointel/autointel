// `<SearchBar />` — debounced free-text search input for the Fleet
// Database route (polish-fleet-database REQ-8).
//
// Owns an internal controlled `<Input>` whose value is seeded from the
// `value` prop (so URL `?q=…` hydration works on mount + on prop
// change, e.g. user clicking back/forward). On every keystroke the
// internal state updates immediately so the input reflects the user's
// typing; a 300ms debounce settles to the final value and calls
// `onCommit` exactly once per quiet window.
//
// Token discipline (CLAUDE.md hard rules):
//   - Chakra `<Input>` (no raw HTML).
//   - Theme tokens — `ui.surface` / `ui.border` / `ui.text.primary` —
//     no hardcoded hex.
//   - Desktop-only — no responsive breakpoints.
//
// A11y: the parent route is responsible for the visible label or the
// visually-hidden equivalent. A default `aria-label` is provided so the
// input still has an accessible name when the parent doesn't supply
// one.

import { Input } from "@chakra-ui/react"
import { useEffect, useState } from "react"

import { useDebouncedValue } from "@/lib/useDebouncedValue"

// Frozen UI strings — kept at module scope so any drift trips the
// component test in one shot.
export const SEARCH_PLACEHOLDER = "Search by make or model…"
const DEFAULT_ARIA_LABEL = "Search vehicles by make or model"
const DEBOUNCE_MS = 300

interface SearchBarProps {
  /** Current canonical value (e.g. from URL `?q=…`). */
  value: string
  /** Called when the debounced value settles (300ms after the last keystroke). */
  onCommit: (value: string) => void
  /** Optional override for the input's accessible name. */
  "aria-label"?: string
}

export function SearchBar({
  value,
  onCommit,
  "aria-label": ariaLabel = DEFAULT_ARIA_LABEL,
}: SearchBarProps) {
  // Local controlled state mirrors the URL value but updates synchronously
  // on every keystroke so the user sees their typing without a 300ms lag.
  const [draft, setDraft] = useState(value)

  // External value changes (e.g. URL navigation, programmatic clear)
  // re-seed the local draft. Without this, navigating to
  // `/fleet/explore?q=bmw` while the input is empty would leave it empty.
  useEffect(() => {
    setDraft(value)
  }, [value])

  // Debounced version of the local draft — fires onCommit only after the
  // user stops typing for 300ms.
  const debouncedDraft = useDebouncedValue(draft, DEBOUNCE_MS)

  useEffect(() => {
    // Skip the no-op commit when the debounced value matches the
    // already-canonical URL value (e.g. on first mount or after the
    // parent's URL update flushes back into `value`). Without this
    // guard, the parent route would issue a redundant navigate() on
    // every render that re-seeds the URL.
    if (debouncedDraft === value) return
    onCommit(debouncedDraft)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedDraft])

  return (
    <Input
      type="search"
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      placeholder={SEARCH_PLACEHOLDER}
      aria-label={ariaLabel}
      bg="ui.surface"
      borderColor="ui.border"
      color="ui.text.primary"
      _placeholder={{ color: "ui.text.secondary" }}
    />
  )
}
