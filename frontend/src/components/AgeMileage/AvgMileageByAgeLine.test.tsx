// T12 unit tests for AvgMileageByAgeLine — line chart of average mileage
// per age bucket (REQ-6).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AvgMileageByAgeLine } from "./AvgMileageByAgeLine"
import type { StatsAvgMileageByAge } from "@/lib/dashboard"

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

const FIXED_ORDER = ["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]

function makeFixture(): StatsAvgMileageByAge {
  // 7 buckets in REQ-6 fixed order; 6 with mileage, 1 with NULL avg.
  return {
    snapshot_date: "2026-01-01",
    items: FIXED_ORDER.map((label, i) => ({
      age_bucket: label,
      avg_rida_km: i === 6 ? null : 50_000 + i * 25_000,
      count_with_rida: i === 6 ? 0 : 5,
    })),
  }
}

describe("AvgMileageByAgeLine — T12", () => {
  it("renders ONE line curve for the avg-mileage series", () => {
    const { container } = renderWithProviders(<AvgMileageByAgeLine data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-line-curve")).toHaveLength(1)
  })

  it("attaches data-testid='avg-mileage-line' to the Card.Root", () => {
    const { container } = renderWithProviders(<AvgMileageByAgeLine data={makeFixture()} />)

    expect(container.querySelector("[data-testid='avg-mileage-line']")).not.toBeNull()
  })
})
