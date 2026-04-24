import { screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AI_NARRATIVE_PLACEHOLDER_COPY, AiNarrativePlaceholder } from "./AiNarrativePlaceholder"

describe("AiNarrativePlaceholder", () => {
  it("renders the byte-exact Phase-4 placeholder copy", () => {
    renderWithProviders(<AiNarrativePlaceholder />)
    expect(screen.getByText(AI_NARRATIVE_PLACEHOLDER_COPY)).toBeInTheDocument()
  })
})
