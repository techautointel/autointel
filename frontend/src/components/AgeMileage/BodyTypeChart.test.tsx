// T12 unit tests for BodyTypeChart — bar chart of the up-to-10 body-type
// buckets (REQ-5).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { BodyTypeChart } from "./BodyTypeChart"
import type { StatsByBodyType } from "@/lib/dashboard"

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
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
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
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
  }
})

afterEach(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

function makeFixture(): StatsByBodyType {
  // Top 8 + Other + Unknown = 10 buckets — the maximum response width.
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bucket: "Sedanas", count: 100 },
      { bucket: "Universalas", count: 80 },
      { bucket: "Hečbekas", count: 60 },
      { bucket: "Visureigis", count: 50 },
      { bucket: "Furgonas", count: 40 },
      { bucket: "Mikroautobusas", count: 30 },
      { bucket: "Krosoveris", count: 25 },
      { bucket: "Kupė", count: 20 },
      { bucket: "Other", count: 15 },
      { bucket: "Unknown", count: 5 },
    ],
  }
}

describe("BodyTypeChart — T12", () => {
  it("renders one bar per body-type bucket", () => {
    const { container } = renderWithProviders(<BodyTypeChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("attaches data-testid='body-type-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<BodyTypeChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='body-type-chart']")).not.toBeNull()
  })

  // ---- polish-age-mileage T04 (REQ-3) ----
  it("renders as a horizontal bar chart: body-type labels on Y axis, numeric counts on X axis", () => {
    // Fixture includes the longest realistic Lithuanian body-type label
    // ("Lengvasis automobilis") so the Y-axis `width` must accommodate it
    // without truncation.
    const fixture: StatsByBodyType = {
      snapshot_date: "2026-01-01",
      items: [
        { bucket: "Lengvasis automobilis", count: 100 },
        { bucket: "Universalas", count: 80 },
        { bucket: "Krosoveris", count: 50 },
      ],
    }

    const { container } = renderWithProviders(<BodyTypeChart data={fixture} />)

    // The category axis becomes the Y axis (Recharts' "vertical" layout).
    // jsdom + Recharts emits its tick `<text>` elements reliably for
    // category axes (unlike the X-axis 33-bucket case in
    // ProductionYearChart). Each tick `<text>` is a
    // `recharts-cartesian-axis-tick-value`. Filter to Y-axis ticks via
    // `orientation="left"`.
    const yAxisTicks = Array.from(
      container.querySelectorAll<SVGTextElement>(
        ".recharts-cartesian-axis-tick-value[orientation='left']",
      ),
    )
    const yTickTexts = yAxisTicks.map((t) =>
      Array.from(t.querySelectorAll("tspan"))
        .map((s) => s.textContent ?? "")
        .join(" "),
    )
    // Y axis carries the body-type category labels — the longest LT label
    // is fully present (no truncation ellipsis).
    expect(yTickTexts).toContain("Lengvasis automobilis")
    expect(yTickTexts).toContain("Universalas")
    expect(yTickTexts).toContain("Krosoveris")

    // The X axis carries numeric value ticks — none of its tick text
    // nodes contain the body-type label strings.
    const xAxisTicks = Array.from(
      container.querySelectorAll<SVGTextElement>(
        ".recharts-cartesian-axis-tick-value[orientation='bottom']",
      ),
    )
    const xTickTexts = xAxisTicks.map((t) =>
      Array.from(t.querySelectorAll("tspan"))
        .map((s) => s.textContent ?? "")
        .join(" "),
    )
    for (const xt of xTickTexts) {
      expect(xt).not.toContain("Lengvasis")
      expect(xt).not.toContain("Universalas")
      expect(xt).not.toContain("Krosoveris")
    }
  })
})
