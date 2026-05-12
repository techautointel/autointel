// T11 load-bearing regression test for the AI tab content (REQ-10 lift-verbatim).
//
// This test is written FIRST per TDD. It renders `<AnalyticsAIPanel />`
// standalone (no router) and asserts byte-exact occurrence of every
// user-visible string from the current `frontend/src/routes/_layout/analytics.tsx`
// JSX subtree — pre-refactor. Any copy edit / token change / Chakra-version
// drift inside the AI panel fails this test.
//
// Source strings (extracted from `analytics.tsx` lines 13-26):
//   - heading: "AI Analytics"
//   - subtitle: "AI-driven insights, parts demand estimation, and recommendations"
//   - placeholder body: "Parts demand estimation, market insights, stocking recommendations — coming soon."

import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AnalyticsAIPanel } from "./AnalyticsAIPanel"

describe("AnalyticsAIPanel — REQ-10 lift-verbatim regression", () => {
  it("renders the 'AI Analytics' heading byte-exact", () => {
    const { getByText } = renderWithProviders(<AnalyticsAIPanel />)
    expect(getByText("AI Analytics")).toBeInTheDocument()
  })

  it("renders the AI subtitle byte-exact", () => {
    const { getByText } = renderWithProviders(<AnalyticsAIPanel />)
    expect(
      getByText("AI-driven insights, parts demand estimation, and recommendations"),
    ).toBeInTheDocument()
  })

  it("renders the placeholder card body byte-exact", () => {
    const { getByText } = renderWithProviders(<AnalyticsAIPanel />)
    expect(
      getByText(
        "Parts demand estimation, market insights, stocking recommendations — coming soon.",
      ),
    ).toBeInTheDocument()
  })
})
