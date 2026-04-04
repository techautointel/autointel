// Tests for `lib/dashboard.ts` — the hand-rolled fetch + react-query
// `queryOptions` factories for the Fleet Overview dashboard.
//
// Mirrors the assertion style of `lib/auth.test.ts` + `lib/settings.test.ts`:
// `vi.spyOn(globalThis, "fetch")` (NOT `global.fetch` — baseline-fixed
// convention) + `restoreAllMocks` afterEach. Per-endpoint shape testing is
// parametrized over the 6 stats endpoints + 1 snapshot-pointer endpoint to
// keep the test count manageable while still asserting URL + verb +
// `credentials: "include"` + 200/401/404/network behaviour for each.

import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import {
  type AgeStatItem,
  type CategoryStatItem,
  type CountyStatItem,
  dashboardStatsByAgeQueryOptions,
  dashboardStatsByCategoryQueryOptions,
  dashboardStatsByCountyQueryOptions,
  dashboardStatsByEmissionStandardQueryOptions,
  dashboardStatsByFuelQueryOptions,
  dashboardStatsByOwnerTypeQueryOptions,
  dashboardStatsByPowertrainQueryOptions,
  dashboardStatsQueryKeyPrefix,
  dashboardStatsTotalQueryOptions,
  DashboardEmptyError,
  dashboardSnapshotPointerQueryOptions,
  DashboardNetworkError,
  DashboardUnauthorizedError,
  type EmissionStandardStatItem,
  fetchSnapshotPointer,
  fetchStatsByAge,
  fetchStatsByCategory,
  fetchStatsByCounty,
  fetchStatsByEmissionStandard,
  fetchStatsByFuel,
  fetchStatsByOwnerType,
  fetchStatsByPowertrain,
  fetchStatsTotal,
  type FuelStatItem,
  type LatestSnapshotPointer,
  type OwnerTypeStatItem,
  type PowertrainStatItem,
  type StatsByAge,
  type StatsByCategory,
  type StatsByCounty,
  type StatsByEmissionStandard,
  type StatsByFuel,
  type StatsByOwnerType,
  type StatsByPowertrain,
  type StatsTotal,
} from "./dashboard"

afterEach(() => {
  vi.restoreAllMocks()
})

// -- Per-endpoint parametrized tests ----------------------------------------

interface EndpointCase {
  name: string
  url: string
  fetcher: () => Promise<unknown>
  samplePayload: unknown
}

const endpoints: EndpointCase[] = [
  {
    name: "fetchSnapshotPointer",
    url: "/api/v1/vehicles/snapshots/latest",
    fetcher: fetchSnapshotPointer,
    samplePayload: {
      snapshot_date: "2026-01-01",
      row_count: 10,
      imported_at: "2026-01-01T00:00:00Z",
    },
  },
  {
    name: "fetchStatsTotal",
    url: "/api/v1/vehicles/stats/total",
    fetcher: fetchStatsTotal,
    samplePayload: {
      snapshot_date: "2026-01-01",
      total_active: 8,
      total_deregistered: 2,
      total: 10,
    },
  },
  {
    name: "fetchStatsByCategory",
    url: "/api/v1/vehicles/stats/by-category",
    fetcher: fetchStatsByCategory,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { kategorija_klase_code: "M1", kategorija_klase_description_en: null, count: 7 },
        { kategorija_klase_code: "N1", kategorija_klase_description_en: null, count: 3 },
      ],
    },
  },
  {
    name: "fetchStatsByFuel",
    url: "/api/v1/vehicles/stats/by-fuel",
    fetcher: fetchStatsByFuel,
    // fuel-category-derivation REQ-5 reshape: items are now keyed by the
    // derived 8-bucket `fuel_category` enum, NOT the raw `DEGALAI` code.
    // `fuel_category_description_en` is non-nullable.
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 5 },
        { fuel_category: "petrol", fuel_category_description_en: "Petrol", count: 5 },
      ],
    },
  },
  {
    name: "fetchStatsByOwnerType",
    url: "/api/v1/vehicles/stats/by-owner-type",
    fetcher: fetchStatsByOwnerType,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { vald_tipas_code: "Fizinis", count: 6 },
        { vald_tipas_code: "Juridinis", count: 4 },
      ],
    },
  },
  {
    name: "fetchStatsByCounty",
    url: "/api/v1/vehicles/stats/by-county",
    fetcher: fetchStatsByCounty,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { apskritis_code: "VIL", apskritis_description_en: null, count: 7 },
        { apskritis_code: "KAU", apskritis_description_en: null, count: 3 },
      ],
    },
  },
  {
    name: "fetchStatsByAge",
    url: "/api/v1/vehicles/stats/by-age",
    fetcher: fetchStatsByAge,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { age_bucket: "<3 yrs", count: 0 },
        { age_bucket: "3-5", count: 2 },
        { age_bucket: "6-10", count: 8 },
        { age_bucket: "11-15", count: 0 },
        { age_bucket: "16-20", count: 0 },
        { age_bucket: ">20", count: 0 },
        { age_bucket: "unknown", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsByPowertrain",
    url: "/api/v1/vehicles/stats/by-powertrain",
    fetcher: fetchStatsByPowertrain,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { powertrain: "BEV", count: 1 },
        { powertrain: "Hybrid", count: 2 },
        { powertrain: "ICE", count: 7 },
        { powertrain: "Unknown", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsByEmissionStandard",
    url: "/api/v1/vehicles/stats/by-emission-standard",
    fetcher: fetchStatsByEmissionStandard,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { emission_standard: "Euro 1", count: 0 },
        { emission_standard: "Euro 2", count: 0 },
        { emission_standard: "Euro 3", count: 1 },
        { emission_standard: "Euro 4", count: 2 },
        { emission_standard: "Euro 5", count: 3 },
        { emission_standard: "Euro 6", count: 4 },
        { emission_standard: "Other", count: 0 },
        { emission_standard: "Unknown", count: 0 },
      ],
    },
  },
]

describe.each(endpoints)("$name()", ({ url, fetcher, samplePayload }) => {
  it(`GETs ${url} with credentials: include and returns parsed JSON on 200`, async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(samplePayload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const result = await fetcher()

    expect(result).toEqual(samplePayload)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [calledUrl, init] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe(url)
    expect(init?.method ?? "GET").toBe("GET")
    expect(init?.credentials).toBe("include")
    const headers = new Headers(init?.headers)
    expect(headers.get("Accept")).toBe("application/json")
  })

  it("throws DashboardUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(fetcher()).rejects.toBeInstanceOf(DashboardUnauthorizedError)
  })

  it("DashboardUnauthorizedError IS the AuthUnauthorizedError class (shared 401 token)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(fetcher()).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws DashboardEmptyError on 404", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "no snapshots ingested yet" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    )

    await expect(fetcher()).rejects.toBeInstanceOf(DashboardEmptyError)
  })

  it("throws DashboardNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    const err = await fetcher().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(DashboardNetworkError)
    expect(err).toBeInstanceOf(AuthNetworkError)
  })
})

// -- queryOptions factories --------------------------------------------------

describe("dashboardSnapshotPointerQueryOptions()", () => {
  it("returns queryOptions with the right key + staleTime + queryFn", () => {
    const opts = dashboardSnapshotPointerQueryOptions()

    expect(opts.queryKey).toEqual(["vehicles", "snapshots", "latest"])
    expect(opts.staleTime).toBe(30_000)
    expect(typeof opts.queryFn).toBe("function")
  })

  it("queryFn issues GET /api/v1/vehicles/snapshots/latest with credentials: include", async () => {
    const opts = dashboardSnapshotPointerQueryOptions()
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          snapshot_date: "2026-01-01",
          row_count: 10,
          imported_at: "2026-01-01T00:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    )

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/v1/vehicles/snapshots/latest",
      expect.objectContaining({ credentials: "include" }),
    )
  })

  it("retry predicate does NOT retry on DashboardUnauthorizedError", () => {
    const opts = dashboardSnapshotPointerQueryOptions()
    expect(opts.retry).toBeDefined()
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new DashboardUnauthorizedError())).toBe(false)
    } else {
      expect(opts.retry).toBe(false)
    }
  })

  it("retry predicate does NOT retry on DashboardEmptyError", () => {
    const opts = dashboardSnapshotPointerQueryOptions()
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new DashboardEmptyError())).toBe(false)
    } else {
      expect(opts.retry).toBe(false)
    }
  })

  it("retry predicate DOES retry on a generic transient error (capped at 3)", () => {
    const opts = dashboardSnapshotPointerQueryOptions()
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new Error("boom"))).toBe(true)
      expect(retryFn(2, new Error("boom"))).toBe(true)
      expect(retryFn(3, new Error("boom"))).toBe(false)
    }
  })
})

describe("stats *QueryOptions() factories", () => {
  const cases = [
    {
      name: "dashboardStatsTotalQueryOptions",
      factory: dashboardStatsTotalQueryOptions,
      expectedKey: ["vehicles", "stats", "total"],
      expectedUrl: "/api/v1/vehicles/stats/total",
    },
    {
      name: "dashboardStatsByCategoryQueryOptions",
      factory: dashboardStatsByCategoryQueryOptions,
      expectedKey: ["vehicles", "stats", "by-category"],
      expectedUrl: "/api/v1/vehicles/stats/by-category",
    },
    {
      name: "dashboardStatsByFuelQueryOptions",
      factory: dashboardStatsByFuelQueryOptions,
      expectedKey: ["vehicles", "stats", "by-fuel"],
      expectedUrl: "/api/v1/vehicles/stats/by-fuel",
    },
    {
      name: "dashboardStatsByOwnerTypeQueryOptions",
      factory: dashboardStatsByOwnerTypeQueryOptions,
      expectedKey: ["vehicles", "stats", "by-owner-type"],
      expectedUrl: "/api/v1/vehicles/stats/by-owner-type",
    },
    {
      name: "dashboardStatsByCountyQueryOptions",
      factory: dashboardStatsByCountyQueryOptions,
      expectedKey: ["vehicles", "stats", "by-county"],
      expectedUrl: "/api/v1/vehicles/stats/by-county",
    },
    {
      name: "dashboardStatsByAgeQueryOptions",
      factory: dashboardStatsByAgeQueryOptions,
      expectedKey: ["vehicles", "stats", "by-age"],
      expectedUrl: "/api/v1/vehicles/stats/by-age",
    },
    {
      name: "dashboardStatsByPowertrainQueryOptions",
      factory: dashboardStatsByPowertrainQueryOptions,
      expectedKey: ["vehicles", "stats", "by-powertrain"],
      expectedUrl: "/api/v1/vehicles/stats/by-powertrain",
    },
    {
      name: "dashboardStatsByEmissionStandardQueryOptions",
      factory: dashboardStatsByEmissionStandardQueryOptions,
      expectedKey: ["vehicles", "stats", "by-emission-standard"],
      expectedUrl: "/api/v1/vehicles/stats/by-emission-standard",
    },
  ]

  it.each(cases)(
    "$name returns queryOptions with the expected key + url + retry predicate",
    async ({ factory, expectedKey, expectedUrl }) => {
      const opts = factory()

      expect(opts.queryKey).toEqual(expectedKey)
      expect(opts.staleTime).toBe(30_000)
      expect(typeof opts.queryFn).toBe("function")

      // retry predicate excludes 401 + 404 (terminal)
      if (typeof opts.retry === "function") {
        const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
        expect(retryFn(0, new DashboardUnauthorizedError())).toBe(false)
        expect(retryFn(0, new DashboardEmptyError())).toBe(false)
        expect(retryFn(0, new Error("boom"))).toBe(true)
      }

      // queryFn hits the right URL
      const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
        new Response(JSON.stringify({ snapshot_date: "2026-01-01", items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
      await fn({} as never)
      expect(fetchSpy).toHaveBeenCalledWith(
        expectedUrl,
        expect.objectContaining({ credentials: "include" }),
      )
    },
  )

  it(`${"dashboardStatsTotalQueryOptions"} cache key prefix matches dashboardStatsQueryKeyPrefix`, () => {
    // T05's Retry button uses dashboardStatsQueryKeyPrefix to invalidate ALL
    // 6 stats queries via prefix-match — assert each stats key starts with it.
    expect(dashboardStatsQueryKeyPrefix).toEqual(["vehicles", "stats"])
    for (const { factory } of cases) {
      const key = factory().queryKey as readonly unknown[]
      expect(key.slice(0, 2)).toEqual(["vehicles", "stats"])
    }
  })
})

describe("error classes", () => {
  it("DashboardEmptyError is constructible and an Error", () => {
    const e = new DashboardEmptyError()
    expect(e).toBeInstanceOf(Error)
    expect(e).toBeInstanceOf(DashboardEmptyError)
    expect(e.name).toBe("DashboardEmptyError")
  })

  it("DashboardNetworkError extends AuthNetworkError", () => {
    const e = new DashboardNetworkError()
    expect(e).toBeInstanceOf(Error)
    expect(e).toBeInstanceOf(AuthNetworkError)
    expect(e).toBeInstanceOf(DashboardNetworkError)
    expect(e.name).toBe("DashboardNetworkError")
  })

  it("DashboardUnauthorizedError IS AuthUnauthorizedError (shared class object)", () => {
    expect(DashboardUnauthorizedError).toBe(AuthUnauthorizedError)
  })
})

// -- Type-level assertions --------------------------------------------------
//
// Compile-time + runtime smoke checks that every public type interface is
// reachable through the corresponding fetch function's return type AND
// matches the wire shape we assert in the parametrized tests above. These
// assertions are intentionally low-effort (mirroring the parametrized
// payloads) — their purpose is to ensure each public type is consumed at
// least once so future Pydantic-side renames trip a compile error here too.

describe("public type surface", () => {
  it("fetch function return types resolve to their declared interfaces", () => {
    expectTypeOf(fetchSnapshotPointer).returns.resolves.toEqualTypeOf<LatestSnapshotPointer>()
    expectTypeOf(fetchStatsTotal).returns.resolves.toEqualTypeOf<StatsTotal>()
    expectTypeOf(fetchStatsByCategory).returns.resolves.toEqualTypeOf<StatsByCategory>()
    expectTypeOf(fetchStatsByFuel).returns.resolves.toEqualTypeOf<StatsByFuel>()
    expectTypeOf(fetchStatsByOwnerType).returns.resolves.toEqualTypeOf<StatsByOwnerType>()
    expectTypeOf(fetchStatsByCounty).returns.resolves.toEqualTypeOf<StatsByCounty>()
    expectTypeOf(fetchStatsByAge).returns.resolves.toEqualTypeOf<StatsByAge>()
    expectTypeOf(fetchStatsByPowertrain).returns.resolves.toEqualTypeOf<StatsByPowertrain>()
    expectTypeOf(
      fetchStatsByEmissionStandard,
    ).returns.resolves.toEqualTypeOf<StatsByEmissionStandard>()
  })

  it("item-row interfaces match the documented snake_case wire shape", () => {
    // These literals also serve as runtime documentation of the wire shape
    // T05 + T06 will consume.
    const cat: CategoryStatItem = {
      kategorija_klase_code: "M1",
      kategorija_klase_description_en: null,
      count: 1,
    }
    const fuel: FuelStatItem = {
      fuel_category: "diesel",
      fuel_category_description_en: "Diesel",
      count: 1,
    }
    const owner: OwnerTypeStatItem = { vald_tipas_code: "Fizinis", count: 1 }
    const county: CountyStatItem = {
      apskritis_code: "VIL",
      apskritis_description_en: null,
      count: 1,
    }
    const age: AgeStatItem = { age_bucket: "<3 yrs", count: 0 }
    const powertrain: PowertrainStatItem = { powertrain: "BEV", count: 1 }
    const emission: EmissionStandardStatItem = { emission_standard: "Euro 6", count: 4 }

    expect(cat.kategorija_klase_code).toBe("M1")
    expect(fuel.fuel_category).toBe("diesel")
    expect(owner.vald_tipas_code).toBe("Fizinis")
    expect(county.apskritis_code).toBe("VIL")
    expect(age.age_bucket).toBe("<3 yrs")
    expect(powertrain.powertrain).toBe("BEV")
    expect(emission.emission_standard).toBe("Euro 6")
  })
})

// -- T04 acceptance: prefix-match for shared Retry button -------------------

describe("T04 — by-powertrain / by-emission-standard queryOptions", () => {
  it("dashboardStatsByPowertrainQueryOptions().queryKey starts with dashboardStatsQueryKeyPrefix", () => {
    const opts = dashboardStatsByPowertrainQueryOptions()
    const key = opts.queryKey as readonly unknown[]
    expect(key.slice(0, dashboardStatsQueryKeyPrefix.length)).toEqual(
      Array.from(dashboardStatsQueryKeyPrefix),
    )
  })

  it("dashboardStatsByEmissionStandardQueryOptions().queryKey starts with dashboardStatsQueryKeyPrefix", () => {
    const opts = dashboardStatsByEmissionStandardQueryOptions()
    const key = opts.queryKey as readonly unknown[]
    expect(key.slice(0, dashboardStatsQueryKeyPrefix.length)).toEqual(
      Array.from(dashboardStatsQueryKeyPrefix),
    )
  })

  it("fetchStatsByPowertrain is a function", () => {
    expect(typeof fetchStatsByPowertrain).toBe("function")
  })

  it("fetchStatsByEmissionStandard is a function", () => {
    expect(typeof fetchStatsByEmissionStandard).toBe("function")
  })
})
