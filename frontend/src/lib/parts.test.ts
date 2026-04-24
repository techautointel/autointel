import { describe, expect, it } from "vitest"

import {
  demandSummaryQueryOptions,
  partsCatalogQueryOptions,
  partsDemandQueryOptions,
  partsQueryKeyPrefix,
  topByBrandQueryOptions,
  topByRegionQueryOptions,
} from "./parts"

describe("parts query factories — query keys + URL composition", () => {
  it("partsCatalogQueryOptions has a stable queryKey and no params", () => {
    const opts = partsCatalogQueryOptions()
    expect(opts.queryKey).toEqual([...partsQueryKeyPrefix, "catalog"])
  })

  it("partsDemandQueryOptions normalizes missing params to null in queryKey", () => {
    const empty = partsDemandQueryOptions({})
    expect(empty.queryKey).toEqual([...partsQueryKeyPrefix, "demand", null, null, null, null])
    const filled = partsDemandQueryOptions({
      snapshot_date: "2026-04-01",
      part_id: 1,
      region: "VIL",
      brand: "TOYOTA",
    })
    expect(filled.queryKey).toEqual([
      ...partsQueryKeyPrefix,
      "demand",
      "2026-04-01",
      1,
      "VIL",
      "TOYOTA",
    ])
  })

  it("topByRegionQueryOptions short-circuits with enabled=false when part_id is undefined", () => {
    const opts = topByRegionQueryOptions({ part_id: undefined })
    expect(opts.enabled).toBe(false)
  })

  it("topByRegionQueryOptions enables when part_id is provided", () => {
    const opts = topByRegionQueryOptions({ part_id: 1, limit: 5 })
    expect(opts.enabled).toBe(true)
    expect(opts.queryKey).toEqual([...partsQueryKeyPrefix, "top-by-region", 1, null, 5])
  })

  it("topByBrandQueryOptions threads region into the queryKey", () => {
    const opts = topByBrandQueryOptions({ part_id: 1, region: "KAU" })
    expect(opts.enabled).toBe(true)
    expect(opts.queryKey).toEqual([...partsQueryKeyPrefix, "top-by-brand", 1, null, "KAU", null])
  })

  it("demandSummaryQueryOptions accepts an optional snapshot_date", () => {
    const empty = demandSummaryQueryOptions()
    expect(empty.queryKey).toEqual([...partsQueryKeyPrefix, "summary", null])
    const pinned = demandSummaryQueryOptions("2026-04-01")
    expect(pinned.queryKey).toEqual([...partsQueryKeyPrefix, "summary", "2026-04-01"])
  })
})
