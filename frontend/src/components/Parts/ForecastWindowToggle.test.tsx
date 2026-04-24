import { fireEvent, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import {
  ForecastWindowToggle,
  TOGGLE_LABEL_12MO,
  TOGGLE_LABEL_3MO,
  TOGGLE_LABEL_6MO,
} from "./ForecastWindowToggle"

describe("ForecastWindowToggle", () => {
  it("renders 3 tabs with frozen labels", () => {
    renderWithProviders(<ForecastWindowToggle value="3mo" onChange={() => {}} />)
    expect(screen.getByText(TOGGLE_LABEL_3MO)).toBeInTheDocument()
    expect(screen.getByText(TOGGLE_LABEL_6MO)).toBeInTheDocument()
    expect(screen.getByText(TOGGLE_LABEL_12MO)).toBeInTheDocument()
  })

  it("emits the new window key when a tab is clicked", () => {
    const onChange = vi.fn()
    renderWithProviders(<ForecastWindowToggle value="3mo" onChange={onChange} />)
    fireEvent.click(screen.getByTestId("forecast-window-6mo"))
    expect(onChange).toHaveBeenCalledWith("6mo")
  })

  it("marks the active tab via aria-selected=true", () => {
    renderWithProviders(<ForecastWindowToggle value="12mo" onChange={() => {}} />)
    expect(screen.getByTestId("forecast-window-12mo").getAttribute("aria-selected")).toBe("true")
    expect(screen.getByTestId("forecast-window-3mo").getAttribute("aria-selected")).toBe("false")
  })
})
