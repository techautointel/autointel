// T15 unit tests for `<ConnectorTypesChart>` — REQ-14 chart #4.
//
// Recharts `<BarChart>` from `/stats/by-connector-type`.
// Pinned by the task spec:
//   1. Section heading "Connector Types" byte-exact (from strings.ts)
//   2. `.recharts-bar-rectangle` selector present (chart renders)
//   3. Bar fill resolves to a CSS var (NOT a hex literal) — token-driven
//   4. Wrapped in `<Card.Root cursor="default">`
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/BrandModel/BrandsChart.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import type { EvConnectorTypeBucketResponse } from "@/lib/evCharging"

import { ConnectorTypesChart } from "./ConnectorTypesChart"
import { SECTION_CONNECTOR_TYPES } from "../strings"

let originalResizeObserver: typeof globalThis.ResizeObserver | undefined
let originalGetBoundingClientRect: typeof Element.prototype.getBoundingClientRect

class ResizeObserverPolyfill {
  private callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element) {
    const rect = {
      x: 0,
      y: 0,
      width: 800,
      height: 320,
      top: 0,
      left: 0,
      right: 800,
      bottom: 320,
      toJSON() {},
    }
    this.callback(
      [
        {
          target,
          contentRect: rect as DOMRectReadOnly,
          borderBoxSize: [],
          contentBoxSize: [],
          devicePixelContentBoxSize: [],
        },
      ],
      this as unknown as ResizeObserver,
    )
  }
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  originalResizeObserver = globalThis.ResizeObserver
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver

  originalGetBoundingClientRect = Element.prototype.getBoundingClientRect
  Element.prototype.getBoundingClientRect = function () {
    return {
      x: 0,
      y: 0,
      width: 800,
      height: 320,
      top: 0,
      left: 0,
      right: 800,
      bottom: 320,
      toJSON() {},
    } as DOMRect
  }
})

afterEach(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

function makeFixture(): EvConnectorTypeBucketResponse {
  return {
    items: [
      { connector_type: "Type 2", station_count: 50, connector_count: 120 },
      { connector_type: "CCS", station_count: 30, connector_count: 80 },
      { connector_type: "CHAdeMO", station_count: 10, connector_count: 25 },
    ],
  }
}

describe("ConnectorTypesChart — T15", () => {
  it("renders the byte-exact section heading 'Connector Types'", () => {
    const { getByText } = renderWithProviders(<ConnectorTypesChart data={makeFixture()} />)
    expect(getByText("Connector Types")).toBeInTheDocument()
    expect(SECTION_CONNECTOR_TYPES).toBe("Connector Types")
  })

  it("renders a Recharts BarChart with one rectangle per connector type", () => {
    const { container } = renderWithProviders(<ConnectorTypesChart data={makeFixture()} />)
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(3)
  })

  it("uses a CSS-var (theme-token) bar fill — NOT a hex literal", () => {
    const { container } = renderWithProviders(<ConnectorTypesChart data={makeFixture()} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    const fill = bars[0]?.getAttribute("fill") ?? ""
    // Resolves to a Chakra CSS-var reference like `var(--chakra-colors-ui-primary)`.
    expect(fill).toMatch(/var\(.*colors.*ui.*primary/i)
    // Must NOT be a hex literal.
    expect(fill).not.toMatch(/^#[0-9a-f]{3,8}$/i)
  })

  it("wraps the chart in a Card.Root with cursor='default'", () => {
    const { container } = renderWithProviders(<ConnectorTypesChart data={makeFixture()} />)
    const card = container.querySelector("[data-testid='ev-chart-connector-types']")
    expect(card).not.toBeNull()
    // Chakra v3 emits the cursor via a generated emotion CSS class; assert
    // via the resolved computed style rather than the inline `style` attr.
    expect(window.getComputedStyle(card as HTMLElement).cursor).toBe("default")
  })

  it("renders zero bars on empty data without crashing", () => {
    const { container } = renderWithProviders(<ConnectorTypesChart data={{ items: [] }} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })
})
