// Phase 4 (ai-1-parts-demand-narrative) — AiNarrativePanel tests.
//
// Two scenarios:
//   1. 200 happy path — the panel renders the 3 paragraphs + "Fresh"
//      badge when `cache_hit=false`.
//   2. 503 friendly-fallback — the panel renders the byte-exact
//      "AI narrative temporarily unavailable" copy and the rest of the
//      dashboard is unaffected (rendered separately by other tests).

import { screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import {
  AI_NARRATIVE_ANOMALIES_HEADING,
  AI_NARRATIVE_FRESH_BADGE,
  AI_NARRATIVE_RECOMMENDATIONS_HEADING,
  AI_NARRATIVE_TOP_DEMAND_HEADING,
  AI_NARRATIVE_UNAVAILABLE_COPY,
  AiNarrativePanel,
} from "./AiNarrativePanel"

let fetchSpy: MockInstance | null = null

beforeEach(() => {
  fetchSpy = vi.spyOn(globalThis, "fetch")
})

afterEach(() => {
  fetchSpy?.mockRestore()
  vi.restoreAllMocks()
})

describe("AiNarrativePanel — 200 happy path", () => {
  it("renders the 3 paragraphs from a 200 response with the Fresh badge", async () => {
    fetchSpy?.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          snapshot_date: "2026-04-01",
          generated_at: "2026-04-01T12:00:00Z",
          top_demand_paragraph:
            "Brake wear leads demand again, concentrated in the southern counties.",
          anomalies_paragraph: "No notable anomalies this snapshot.",
          recommendations_paragraph:
            "Prioritise stocking brake pads in Klaipėda before next quarter.",
          model_id: "gemini-2.5-pro",
          cache_hit: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    )

    renderWithProviders(<AiNarrativePanel snapshotDate="2026-04-01" />)

    await waitFor(() => {
      expect(screen.getByText(AI_NARRATIVE_TOP_DEMAND_HEADING)).toBeInTheDocument()
    })
    expect(screen.getByText(AI_NARRATIVE_ANOMALIES_HEADING)).toBeInTheDocument()
    expect(screen.getByText(AI_NARRATIVE_RECOMMENDATIONS_HEADING)).toBeInTheDocument()

    expect(screen.getByText(/Brake wear leads demand again/)).toBeInTheDocument()
    expect(screen.getByText("No notable anomalies this snapshot.")).toBeInTheDocument()
    expect(screen.getByText(/Prioritise stocking brake pads/)).toBeInTheDocument()

    // Cache badge reflects "Fresh" (cache_hit=false).
    expect(screen.getByTestId("ai-narrative-cache-badge").textContent).toContain(
      AI_NARRATIVE_FRESH_BADGE,
    )
    expect(screen.getByTestId("ai-narrative-generated-at").textContent).toContain("Generated")
  })
})

describe("AiNarrativePanel — 503 friendly fallback", () => {
  it("renders the byte-exact AI_NARRATIVE_UNAVAILABLE_COPY when the backend returns 503", async () => {
    fetchSpy?.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: "AI narrative temporarily unavailable, dashboard data is still accurate",
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    )

    renderWithProviders(<AiNarrativePanel snapshotDate="2026-04-01" />)

    await waitFor(() => {
      expect(screen.getByTestId("ai-narrative-unavailable")).toBeInTheDocument()
    })
    expect(screen.getByTestId("ai-narrative-unavailable").textContent).toBe(
      AI_NARRATIVE_UNAVAILABLE_COPY,
    )
    // No section headings in the fallback path — only the friendly copy.
    expect(screen.queryByText(AI_NARRATIVE_TOP_DEMAND_HEADING)).not.toBeInTheDocument()
  })
})
