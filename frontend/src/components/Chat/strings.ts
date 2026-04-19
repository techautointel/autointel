// Frozen UI strings for the chat surface.
//
// Per CLAUDE.md "All UI strings hoisted as module-level frozen `const`
// objects": every string the `<ChatDrawer>` renders lives here as a
// readonly literal. This isolates copy churn from layout / a11y churn
// (the design-reviewer will iterate on copy without needing to touch
// the component, and vice versa) and gives the byte-stability test a
// single place to look for the canonical labels.
//
// Used by:
//   - `frontend/src/components/Chat/ChatDrawer.tsx` (T08)
//   - `frontend/src/components/Common/Sidebar.tsx` (T09 — `SIDEBAR_AI_LABEL`)

import type { ChatErrorCode } from "@/lib/chat"

/** Drawer header title — the assistant's user-facing brand. */
export const DRAWER_TITLE = "Fleet AI" as const

/** Empty-state heading shown when `messages.length === 0`. */
export const EMPTY_STATE_HEADING = "Ask anything about the Lithuanian vehicle fleet" as const

/**
 * Example prompts surfaced in the empty state. Clicking one seeds the
 * input with the prompt text and immediately sends it (saves the user a
 * tap on the very first turn).
 */
export const EXAMPLE_PROMPTS: readonly string[] = [
  "How many BMWs were registered in Kaunas?",
  "Show EV adoption per year",
  "Top 10 brands in 2026",
] as const

/** Placeholder for the input row's textarea. */
export const INPUT_PLACEHOLDER = "Ask about the fleet…" as const

/** ARIA label for the send-message button (icon-only). */
export const SEND_BUTTON_LABEL = "Send" as const

/** ARIA label for the cancel-stream button (icon-only). */
export const STOP_BUTTON_LABEL = "Stop" as const

/** ARIA label for the clear-conversation button. */
export const CLEAR_BUTTON_LABEL = "Clear conversation" as const

/** ARIA label for the close-drawer button. */
export const CLOSE_BUTTON_LABEL = "Close" as const

/** Visible label for the retry control on an error bubble. */
export const RETRY_BUTTON_LABEL = "Retry" as const

/** Summary text on the collapsible reasoning trail (`<details>` summary). */
export const REASONING_TOGGLE_LABEL = "Thinking…" as const

/** Loader label shown while waiting for the first assistant frame to arrive. */
export const THINKING_INDICATOR_LABEL = "Thinking" as const

/**
 * Sidebar nav-item label for the AI entry. Consumed by
 * `frontend/src/components/Common/Sidebar.tsx` (T09) as the byte-exact
 * label rendered for the AI row.
 */
export const SIDEBAR_AI_LABEL = "Analytic" as const

/**
 * Mapping from `ChatErrorCode` → user-facing heading. The wire-level
 * `message` from the backend goes underneath. The default branch
 * (unknown / future codes) falls back to `ERROR_TITLE_DEFAULT`.
 */
export const ERROR_TITLES: Readonly<Record<ChatErrorCode, string>> = {
  vertex_unauthenticated: "AI service is not authorized.",
  vertex_quota: "AI quota reached — try again shortly.",
  vertex_deadline: "AI request timed out.",
  vertex_internal: "Something went wrong with the AI.",
  no_snapshots_available: "No fleet data available yet.",
  tool_error: "The AI tried to fetch data and hit an error.",
} as const

/** Fallback title when `error.code` isn't in `ERROR_TITLES`. */
export const ERROR_TITLE_DEFAULT = "Something went wrong." as const
