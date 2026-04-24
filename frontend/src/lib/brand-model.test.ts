// Tests for `lib/brand-model.ts` — the hand-rolled fetch + react-query
// `queryOptions` factories for the Brand & Model dashboard.
//
// Mirrors the assertion style of `lib/dashboard.test.ts`:
// `vi.spyOn(globalThis, "fetch")` + `restoreAllMocks` afterEach. Each of the
// 8 endpoint factories is parametrized over the four standard error
// channels (200 / 401 / 404 / network). Plus a multi-value-list URL
// serialisation contract test (REQ + spec — `?brand=BMW&brand=AUDI` via
// `URLSearchParams.append`, NOT comma-joined nor `?brand[]=...`).
//
// The `dashboardStatsByFuel*` collision is resolved by a sibling factory
// `dashboardStatsByFuelFilteredQueryOptions` re-using the existing fetcher
// shape but accepting a `BrandModelFilters` arg — the no-filter Fleet
// Overview call site lives untouched in `lib/dashboard.ts`.

import { afterEach, describe, expect, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import {
  type BrandLookupResponse,
  type BrandModelFilters,
  brandModelQueryKeyPrefix,
  dashboardListBrandsQueryOptions,
  dashboardListModelsQueryOptions,
  dashboardSearchVehiclesQueryOptions,
  dashboardStatsByFuelFilteredQueryOptions,
  dashboardStatsByRegionQueryOptions,
  dashboardStatsByYearQueryOptions,
  dashboardStatsTopBrandsQueryOptions,
  dashboardStatsTopModelsQueryOptions,
  DashboardEmptyError,
  type ModelLookupResponse,
  type StatsByFuelFiltered,
  type StatsByRegion,
  type StatsByYear,
  type StatsTopBrands,
  type StatsTopModels,
  type VehicleSearchPage,
} from "./brand-model"

afterEach(() => {
  vi.restoreAllMocks()
})

// Loose factory shape — every brand-model factory returns a queryOptions-like
// object with a queryFn that issues the fetch + a queryKey + retry/staleTime.
// Typed as `unknown[]` for queryKey to allow the trailing filter-token object.
type Factory = (filters: BrandModelFilters) => {
  queryKey: readonly unknown[]
  queryFn?: unknown
  retry?: unknown
  staleTime?: number
}

// Sample 200 payloads — kept module-local so the per-factory parametrize can
// reference them. Each payload is shaped as the corresponding TS interface so
// the type system catches drift between `lib/brand-model.ts` and the tests.

const sampleBrandsResponse: BrandLookupResponse = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 12 },
    { brand: "AUDI", count: 7 },
  ],
}

const sampleModelsResponse: ModelLookupResponse = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", model: "X5", count: 4 },
    { brand: "BMW", model: "320", count: 3 },
  ],
}

const sampleStatsByFuel: StatsByFuelFiltered = {
  snapshot_date: "2026-01-01",
  items: [
    {
      fuel_category: "diesel",
      fuel_category_description_en: "Diesel internal-combustion engine",
      count: 10,
    },
  ],
}

const sampleStatsTopBrands: StatsTopBrands = {
  snapshot_date: "2026-01-01",
  items: [
    { brand: "BMW", count: 12 },
    { brand: "AUDI", count: 7 },
  ],
}

const sampleStatsTopModels: StatsTopModels = {
  snapshot_date: "2026-01-01",
  items: [{ brand: "BMW", model: "X5", count: 4 }],
}

const sampleStatsByYear: StatsByYear = {
  snapshot_date: "2026-01-01",
  items: [
    { year_bucket: "2026", count: 1 },
    { year_bucket: "2025", count: 2 },
  ],
}

const sampleStatsByRegion: StatsByRegion = {
  snapshot_date: "2026-01-01",
  items: [{ apskritis_code: "VIL", apskritis_description_en: "Vilnius", count: 5 }],
}

const sampleSearchPage: VehicleSearchPage = {
  items: [
    {
      snapshot_date: "2026-01-01",
      marke: "BMW",
      komercinis_pav: "X5",
      gamybos_metai: 2024,
      degalai_code: "Dyzelinas",
      apskritis_code: "VIL",
      rida: 12000,
      dae_statusas_code: "T",
    },
  ],
  total: 1,
  page: 1,
  page_size: 25,
}

interface FactoryCase {
  name: string
  factory: Factory
  /** The path portion before the query-string. */
  pathPrefix: string
  samplePayload: unknown
  /** Filters to use for the test invocation (default: empty). */
  filters: BrandModelFilters
  expectedKeyPrefix: readonly string[]
}

const factories: FactoryCase[] = [
  {
    name: "dashboardListBrandsQueryOptions",
    factory: dashboardListBrandsQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/brands",
    samplePayload: sampleBrandsResponse,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "brands"] as const,
  },
  {
    name: "dashboardListModelsQueryOptions",
    factory: dashboardListModelsQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/models",
    samplePayload: sampleModelsResponse,
    filters: { brand: ["BMW"] },
    expectedKeyPrefix: ["vehicles", "brand-model", "models"] as const,
  },
  {
    name: "dashboardStatsByFuelFilteredQueryOptions",
    factory: dashboardStatsByFuelFilteredQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/stats/by-fuel",
    samplePayload: sampleStatsByFuel,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "by-fuel"] as const,
  },
  {
    name: "dashboardStatsTopBrandsQueryOptions",
    factory: dashboardStatsTopBrandsQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/stats/top-brands",
    samplePayload: sampleStatsTopBrands,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "top-brands"] as const,
  },
  {
    name: "dashboardStatsTopModelsQueryOptions",
    factory: dashboardStatsTopModelsQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/stats/top-models",
    samplePayload: sampleStatsTopModels,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "top-models"] as const,
  },
  {
    name: "dashboardStatsByYearQueryOptions",
    factory: dashboardStatsByYearQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/stats/by-year",
    samplePayload: sampleStatsByYear,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "by-year"] as const,
  },
  {
    name: "dashboardStatsByRegionQueryOptions",
    factory: dashboardStatsByRegionQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/stats/by-region",
    samplePayload: sampleStatsByRegion,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "by-region"] as const,
  },
  {
    name: "dashboardSearchVehiclesQueryOptions",
    factory: dashboardSearchVehiclesQueryOptions as Factory,
    pathPrefix: "/api/v1/vehicles/search",
    samplePayload: sampleSearchPage,
    filters: {},
    expectedKeyPrefix: ["vehicles", "brand-model", "search"] as const,
  },
]

function invokeQueryFn(factory: Factory, filters: BrandModelFilters): Promise<unknown> {
  const opts = factory(filters)
  const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
  return fn({} as never)
}

describe.each(factories)(
  "$name",
  ({ factory, pathPrefix, samplePayload, filters, expectedKeyPrefix }) => {
    it(`200 → returns the typed payload (path ${pathPrefix})`, async () => {
      const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
        new Response(JSON.stringify(samplePayload), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )

      const result = await invokeQueryFn(factory, filters)

      expect(result).toEqual(samplePayload)
      expect(fetchSpy).toHaveBeenCalledTimes(1)
      const [calledUrl, init] = fetchSpy.mock.calls[0]
      expect(typeof calledUrl).toBe("string")
      const calledUrlStr = calledUrl as string
      expect(calledUrlStr.startsWith(pathPrefix)).toBe(true)
      expect(init?.method ?? "GET").toBe("GET")
      expect(init?.credentials).toBe("include")
    })

    it("401 → throws AuthUnauthorizedError", async () => {
      vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))
      await expect(invokeQueryFn(factory, filters)).rejects.toBeInstanceOf(AuthUnauthorizedError)
    })

    it("404 → throws DashboardEmptyError", async () => {
      vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "no snapshots ingested yet" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        }),
      )
      await expect(invokeQueryFn(factory, filters)).rejects.toBeInstanceOf(DashboardEmptyError)
    })

    it("network error → throws AuthNetworkError", async () => {
      vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))
      await expect(invokeQueryFn(factory, filters)).rejects.toBeInstanceOf(AuthNetworkError)
    })

    it("queryKey starts with the expected prefix + includes filter token", () => {
      const opts = factory(filters)
      const key = opts.queryKey
      expect(key.slice(0, expectedKeyPrefix.length)).toEqual(expectedKeyPrefix)
      expect(key.length).toBeGreaterThan(expectedKeyPrefix.length)
    })

    it("retry predicate: 401 + 404 terminal; generic errors retry up to 3", () => {
      const opts = factory(filters)
      expect(typeof opts.retry).toBe("function")
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new AuthUnauthorizedError())).toBe(false)
      expect(retryFn(0, new DashboardEmptyError())).toBe(false)
      expect(retryFn(0, new Error("boom"))).toBe(true)
      expect(retryFn(2, new Error("boom"))).toBe(true)
      expect(retryFn(3, new Error("boom"))).toBe(false)
    })

    it("staleTime is pinned at 30_000 ms", () => {
      const opts = factory(filters)
      expect(opts.staleTime).toBe(30_000)
    })
  },
)

// ---------------------------------------------------------------------------
// Multi-value query-string serialisation contract.
//
// Per spec REQ + tasks.md T08: every multi-value list (`brand`, `model`,
// `region`, `fuel`, `owner_type`) MUST serialise as repeated query keys
// (`?brand=BMW&brand=AUDI`) via `URLSearchParams.append`. NOT comma-joined.
// NOT `?brand[]=...`. Pinned with one explicit URL assertion.
// ---------------------------------------------------------------------------

describe("multi-value query-string serialisation", () => {
  it("filter {brand: ['BMW', 'AUDI']} serialises as ?brand=BMW&brand=AUDI", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStatsTopBrands), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dashboardStatsTopBrandsQueryOptions({ brand: ["BMW", "AUDI"] })
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [calledUrl] = fetchSpy.mock.calls[0]
    const calledUrlStr = calledUrl as string
    // Path + raw query string assertion: explicitly NOT brand=BMW%2CAUDI and
    // NOT brand[]=...
    expect(calledUrlStr).toBe("/api/v1/vehicles/stats/top-brands?brand=BMW&brand=AUDI")
    expect(calledUrlStr).not.toMatch(/brand=BMW%2CAUDI/)
    expect(calledUrlStr).not.toMatch(/brand%5B%5D/)
    expect(calledUrlStr).not.toMatch(/brand\[\]/)
  })

  it("region multi-value also serialises with repeated keys (regression for all 5 list axes)", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStatsByRegion), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dashboardStatsByRegionQueryOptions({ region: ["VIL", "KAU"] })
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [calledUrl] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe("/api/v1/vehicles/stats/by-region?region=VIL&region=KAU")
  })

  it("scalar filters serialise once (year_from numeric)", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStatsByYear), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dashboardStatsByYearQueryOptions({ year_from: 2015 })
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [calledUrl] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe("/api/v1/vehicles/stats/by-year?year_from=2015")
  })

  it("fuel_category serialises as repeated query keys (production-bug regression)", async () => {
    // Production bug: FilterModal sent the 8 derived `fuel_category`
    // bucket codes via the `fuel` axis, which on the backend hit a FK
    // lookup against `Degalai.code` (raw values like `Dyzelinas`). The
    // new `fuel_category` axis routes them to the direct column on
    // `vehicle_snapshots.fuel_category` so the filter actually matches.
    // This test pins the URL serialisation: derived buckets MUST go out
    // as `?fuel_category=diesel`, NOT `?fuel=diesel`.
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStatsTopBrands), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dashboardStatsTopBrandsQueryOptions({ fuel_category: ["diesel", "petrol"] })
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [calledUrl] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe(
      "/api/v1/vehicles/stats/top-brands?fuel_category=diesel&fuel_category=petrol",
    )
    // Belt-and-suspenders: the legacy `fuel` axis must NOT appear (the
    // bug's fingerprint).
    expect(calledUrl as string).not.toMatch(/[?&]fuel=/)
  })

  it("empty filters yield no query-string", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStatsTopBrands), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dashboardStatsTopBrandsQueryOptions({})
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [calledUrl] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe("/api/v1/vehicles/stats/top-brands")
  })
})

// ---------------------------------------------------------------------------
// queryKey filter serialisation determinism — different filter objects yield
// different keys; equivalent filter objects yield equal keys.
// ---------------------------------------------------------------------------

describe("queryKey serialisation determinism", () => {
  it("equivalent filter objects yield deeply-equal queryKeys", () => {
    const a = dashboardStatsTopBrandsQueryOptions({ brand: ["BMW", "AUDI"], year_from: 2015 })
    const b = dashboardStatsTopBrandsQueryOptions({ year_from: 2015, brand: ["BMW", "AUDI"] })
    expect(a.queryKey).toEqual(b.queryKey)
  })

  it("different filter values yield different queryKeys", () => {
    const a = dashboardStatsTopBrandsQueryOptions({ brand: ["BMW"] })
    const b = dashboardStatsTopBrandsQueryOptions({ brand: ["AUDI"] })
    expect(a.queryKey).not.toEqual(b.queryKey)
  })
})

// ---------------------------------------------------------------------------
// brandModelQueryKeyPrefix — the Retry button uses this to invalidate the
// whole family.
// ---------------------------------------------------------------------------

describe("brandModelQueryKeyPrefix", () => {
  it("is the constant tuple ['vehicles', 'brand-model']", () => {
    expect(brandModelQueryKeyPrefix).toEqual(["vehicles", "brand-model"])
  })

  it("every factory's queryKey starts with the prefix", () => {
    const factoryList: Factory[] = [
      dashboardListBrandsQueryOptions as Factory,
      dashboardListModelsQueryOptions as Factory,
      dashboardStatsByFuelFilteredQueryOptions as Factory,
      dashboardStatsTopBrandsQueryOptions as Factory,
      dashboardStatsTopModelsQueryOptions as Factory,
      dashboardStatsByYearQueryOptions as Factory,
      dashboardStatsByRegionQueryOptions as Factory,
      dashboardSearchVehiclesQueryOptions as Factory,
    ]
    for (const factory of factoryList) {
      const key = factory({}).queryKey
      expect(key.slice(0, 2)).toEqual(brandModelQueryKeyPrefix)
    }
  })
})
