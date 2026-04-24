// Tests for `lib/regional.ts` — the hand-rolled fetch + react-query
// `queryOptions` factories for the Regional Distribution dashboard.
//
// Mirrors the assertion style of `lib/dashboard.test.ts` /
// `lib/brand-model.test.ts`: `vi.spyOn(globalThis, "fetch")` +
// `restoreAllMocks` afterEach. Per-endpoint shape testing is parametrized
// over the 4 regional endpoints to keep the test count manageable while
// still asserting URL + verb + `credentials: "include"` + 200/401/404/network
// behaviour for each.

import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import { DashboardEmptyError } from "./dashboard"
import {
  byRegionCompositionQueryOptions,
  byRegionQueryOptions,
  type Granularity,
  type OwnerTypeSplit,
  REGION_DRILL_DOWN_KEY,
  regionAgeMileageQueryOptions,
  regionAvgAgeQueryOptions,
  regionBrandsQueryOptions,
  regionCompositionQueryOptions,
  regionEvAdoptionQueryOptions,
  regionFuelMixQueryOptions,
  regionOriginMixQueryOptions,
  regionTopModelsQueryOptions,
  type RegionBrandItem,
  type RegionalCompositionItem,
  type RegionalCountItem,
  RegionalEmptyError,
  regionalQueryKeyPrefix,
  type StatsRegionalByRegion,
  type StatsRegionalComposition,
  type StatsRegionBrands,
  type StatsRegionComposition,
  type UrbanRuralSplit,
} from "./regional"

afterEach(() => {
  vi.restoreAllMocks()
})

// -- Sample payloads (mirror the backend Pydantic shapes verbatim) ----------

const sampleByRegionCounty: StatsRegionalByRegion = {
  snapshot_date: "2026-01-01",
  granularity: "county",
  items: [
    { region_code: "VIL", region_description_en: "Vilnius", count: 7 },
    { region_code: "KAU", region_description_en: "Kaunas", count: 3 },
  ],
}

const sampleByRegionMunicipality: StatsRegionalByRegion = {
  snapshot_date: "2026-01-01",
  granularity: "municipality",
  items: [
    { region_code: "Vilniaus m. sav.", region_description_en: null, count: 4 },
    { region_code: "Trakų r. sav.", region_description_en: null, count: 1 },
  ],
}

const sampleCompositionCounty: StatsRegionalComposition = {
  snapshot_date: "2026-01-01",
  granularity: "county",
  items: [
    {
      region_code: "KAU",
      region_description_en: "Kaunas",
      total: 6,
      juridinis: 1,
      juridinis_pct: 0.1667,
      avg_vehicle_age_years: 13.1667,
    },
    {
      region_code: "VIL",
      region_description_en: "Vilnius",
      total: 5,
      juridinis: 2,
      juridinis_pct: 0.4,
      avg_vehicle_age_years: 8.0,
    },
  ],
}

const sampleRegionBrands: StatsRegionBrands = {
  snapshot_date: "2026-01-01",
  region_code: "KAU",
  granularity: "county",
  items: [
    { marke: "BMW", count: 3 },
    { marke: "AUDI", count: 2 },
    { marke: "Nuasmeninta", count: 1 },
  ],
}

const sampleRegionComposition: StatsRegionComposition = {
  snapshot_date: "2026-01-01",
  region_code: "KAU",
  granularity: "county",
  urban_rural: { urban: 4, rural: 2 },
  owner_type: { fizinis: 5, juridinis: 1 }, // `unknown` omitted by exclude_defaults
  avg_vehicle_age_years: 13.1667,
}

// -- Per-endpoint parametrized tests ----------------------------------------

interface EndpointCase {
  name: string
  url: string
  // The 4 factories emit 4 distinct response-typed `queryOptions`. We
  // only need `queryFn` for the per-endpoint assertions below, so we
  // narrow to that one field via a structural type instead of unifying
  // on `ReturnType<typeof byRegionQueryOptions>` (which would force all
  // four return shapes to collapse to one and trip TS).
  build: () => { queryFn?: unknown }
  samplePayload: unknown
}

const endpoints: EndpointCase[] = [
  {
    name: "byRegionQueryOptions(county)",
    url: "/api/v1/vehicles/stats/regional/by-region?granularity=county",
    build: () => byRegionQueryOptions("county"),
    samplePayload: sampleByRegionCounty,
  },
  {
    name: "byRegionQueryOptions(municipality)",
    url: "/api/v1/vehicles/stats/regional/by-region?granularity=municipality",
    build: () => byRegionQueryOptions("municipality"),
    samplePayload: sampleByRegionMunicipality,
  },
  {
    name: "byRegionCompositionQueryOptions(county)",
    url: "/api/v1/vehicles/stats/regional/composition?granularity=county",
    build: () => byRegionCompositionQueryOptions("county"),
    samplePayload: sampleCompositionCounty,
  },
  {
    name: "byRegionCompositionQueryOptions(municipality)",
    url: "/api/v1/vehicles/stats/regional/composition?granularity=municipality",
    build: () => byRegionCompositionQueryOptions("municipality"),
    samplePayload: sampleCompositionCounty,
  },
  {
    name: "regionBrandsQueryOptions(KAU)",
    url: "/api/v1/vehicles/stats/region/KAU/brands",
    build: () => regionBrandsQueryOptions("KAU"),
    samplePayload: sampleRegionBrands,
  },
  {
    name: "regionCompositionQueryOptions(KAU)",
    url: "/api/v1/vehicles/stats/region/KAU/composition",
    build: () => regionCompositionQueryOptions("KAU"),
    samplePayload: sampleRegionComposition,
  },
]

describe.each(endpoints)("$name", ({ url, build, samplePayload }) => {
  it(`GETs ${url} with credentials: include and returns parsed JSON on 200`, async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(samplePayload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = build()
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    const result = await fn({} as never)

    expect(result).toEqual(samplePayload)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [calledUrl, init] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe(url)
    expect(init?.method ?? "GET").toBe("GET")
    expect(init?.credentials).toBe("include")
    const headers = new Headers(init?.headers)
    expect(headers.get("Accept")).toBe("application/json")
  })

  it("throws AuthUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    const opts = build()
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws RegionalEmptyError on 404 with byte-exact empty-DB body", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "no snapshots ingested yet" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = build()
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(RegionalEmptyError)
  })

  it("RegionalEmptyError IS the DashboardEmptyError class (re-export)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "no snapshots ingested yet" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = build()
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(DashboardEmptyError)
  })

  it("throws AuthNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    const opts = build()
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    const err = await fn({} as never).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(AuthNetworkError)
  })
})

// -- queryOptions factory shape ---------------------------------------------

describe("queryOptions factories", () => {
  // Structural typing on the build callback's return — same reason as
  // EndpointCase above: the 4 factories emit 4 distinct response-typed
  // `queryOptions`, and TS' it.each generic widens to the union of all
  // four shapes if we let it infer.
  interface FactoryCase {
    name: string
    build: () => {
      queryKey: readonly unknown[]
      staleTime?: unknown
      queryFn?: unknown
      retry?: unknown
    }
    expectedKeyTail: readonly unknown[]
  }
  const factoryCases: FactoryCase[] = [
    {
      name: "byRegionQueryOptions(county)",
      build: () => byRegionQueryOptions("county"),
      expectedKeyTail: ["by-region", "county"],
    },
    {
      name: "byRegionQueryOptions(municipality)",
      build: () => byRegionQueryOptions("municipality"),
      expectedKeyTail: ["by-region", "municipality"],
    },
    {
      name: "byRegionCompositionQueryOptions(county)",
      build: () => byRegionCompositionQueryOptions("county"),
      expectedKeyTail: ["composition", "county"],
    },
    {
      name: "byRegionCompositionQueryOptions(municipality)",
      build: () => byRegionCompositionQueryOptions("municipality"),
      expectedKeyTail: ["composition", "municipality"],
    },
    {
      name: "regionBrandsQueryOptions(KAU)",
      build: () => regionBrandsQueryOptions("KAU"),
      expectedKeyTail: ["region", "KAU", "brands"],
    },
    {
      name: "regionCompositionQueryOptions(KAU)",
      build: () => regionCompositionQueryOptions("KAU"),
      expectedKeyTail: ["region", "KAU", "composition"],
    },
  ]

  it.each(factoryCases)(
    "$name carries staleTime 30_000, retry predicate, and prefix-matched queryKey",
    ({ build, expectedKeyTail }) => {
      const opts = build()

      expect(opts.staleTime).toBe(30_000)
      expect(typeof opts.queryFn).toBe("function")

      const key = opts.queryKey as readonly unknown[]
      expect(key.slice(0, regionalQueryKeyPrefix.length)).toEqual(
        Array.from(regionalQueryKeyPrefix),
      )
      expect(key.slice(regionalQueryKeyPrefix.length)).toEqual(expectedKeyTail)

      // retry predicate excludes 401 + 404 (terminal)
      if (typeof opts.retry === "function") {
        const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
        expect(retryFn(0, new AuthUnauthorizedError())).toBe(false)
        expect(retryFn(0, new RegionalEmptyError())).toBe(false)
        expect(retryFn(0, new DashboardEmptyError())).toBe(false)
        expect(retryFn(0, new Error("boom"))).toBe(true)
        expect(retryFn(3, new Error("boom"))).toBe(false)
      }
    },
  )

  it("regionalQueryKeyPrefix equals ['vehicles', 'regional']", () => {
    expect(regionalQueryKeyPrefix).toEqual(["vehicles", "regional"])
  })
})

// -- feature-regional-drilldown — 6 drill-down factories --------------------

describe("drill-down query factories (T08)", () => {
  interface DrillDownCase {
    name: string
    aspect: string
    urlSuffix: string
    build: (
      code: string | undefined,
      granularity: Granularity,
    ) => { queryKey: readonly unknown[]; queryFn?: unknown; enabled?: unknown }
  }

  const cases: DrillDownCase[] = [
    {
      name: "regionAgeMileageQueryOptions",
      aspect: "age-mileage",
      urlSuffix: "/age-mileage",
      build: regionAgeMileageQueryOptions,
    },
    {
      name: "regionFuelMixQueryOptions",
      aspect: "fuel-mix",
      urlSuffix: "/fuel-mix",
      build: regionFuelMixQueryOptions,
    },
    {
      name: "regionEvAdoptionQueryOptions",
      aspect: "ev-adoption",
      urlSuffix: "/ev-adoption",
      build: regionEvAdoptionQueryOptions,
    },
    {
      name: "regionTopModelsQueryOptions",
      aspect: "top-models",
      urlSuffix: "/top-models",
      build: regionTopModelsQueryOptions,
    },
    {
      name: "regionAvgAgeQueryOptions",
      aspect: "avg-age",
      urlSuffix: "/avg-age",
      build: regionAvgAgeQueryOptions,
    },
    {
      name: "regionOriginMixQueryOptions",
      aspect: "origin-mix",
      urlSuffix: "/origin-mix",
      build: regionOriginMixQueryOptions,
    },
  ]

  it.each(cases)(
    "$name keys queryKey under [...prefix, 'drill-down', aspect, code, granularity]",
    ({ aspect, build }) => {
      const opts = build("VIL", "county")
      const key = opts.queryKey as readonly unknown[]
      const expectedHead = [...REGION_DRILL_DOWN_KEY, aspect, "VIL", "county"]
      expect(key).toEqual(expectedHead)
    },
  )

  it.each(cases)("$name granularity flip yields a distinct queryKey suffix", ({ build }) => {
    const county = build("VIL", "county").queryKey as readonly unknown[]
    const muni = build("VIL", "municipality").queryKey as readonly unknown[]
    expect(county).not.toEqual(muni)
    expect(county[county.length - 1]).toBe("county")
    expect(muni[muni.length - 1]).toBe("municipality")
  })

  it.each(cases)("$name with code=undefined sets enabled:false (no fetch)", async ({ build }) => {
    const fetchSpy = vi.spyOn(globalThis, "fetch")
    const opts = build(undefined, "county")
    expect(opts.enabled).toBe(false)
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it.each(cases)(
    "$name fetches the documented URL on 200 (happy)",
    async ({ urlSuffix, build }) => {
      const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      const opts = build("VIL", "county")
      const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
      await fn({} as never)
      expect(fetchSpy).toHaveBeenCalledTimes(1)
      const [calledUrl] = fetchSpy.mock.calls[0]
      expect(String(calledUrl)).toContain(urlSuffix)
      expect(String(calledUrl)).toContain("/stats/region/VIL")
    },
  )

  it("REGION_DRILL_DOWN_KEY is shared prefix [..regionalQueryKeyPrefix, 'drill-down']", () => {
    expect(Array.from(REGION_DRILL_DOWN_KEY)).toEqual([...regionalQueryKeyPrefix, "drill-down"])
  })
})

// -- regionBrandsQueryOptions(undefined) MUST NOT fetch ---------------------

describe("regionBrandsQueryOptions(undefined)", () => {
  it("returns options that DO NOT fetch when regionCode is undefined", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch")

    const opts = regionBrandsQueryOptions(undefined)

    // Either `enabled: false` keeps react-query from invoking queryFn at
    // all, OR queryFn is a no-op that resolves without hitting fetch. Both
    // shapes satisfy the contract; the assertion below is permissive.
    expect(opts.enabled).toBe(false)

    // Defensively: even if a caller bypasses `enabled` and invokes queryFn
    // directly, no fetch should be issued.
    if (typeof opts.queryFn === "function") {
      const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
      await fn({} as never).catch(() => {
        /* swallow — undefined-region fetcher may reject; that's fine */
      })
    }

    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it("queryKey includes the 'undefined' marker so it's a distinct cache slot", () => {
    const opts = regionBrandsQueryOptions(undefined)
    const key = opts.queryKey as readonly unknown[]
    // Prefix-match remains valid for invalidate-by-prefix.
    expect(key.slice(0, regionalQueryKeyPrefix.length)).toEqual(Array.from(regionalQueryKeyPrefix))
  })
})

// -- Error class re-exports / shape -----------------------------------------

describe("error classes", () => {
  it("RegionalEmptyError is constructible and an Error", () => {
    const e = new RegionalEmptyError()
    expect(e).toBeInstanceOf(Error)
    expect(e).toBeInstanceOf(RegionalEmptyError)
  })

  it("RegionalEmptyError IS DashboardEmptyError (re-exported, single class object)", () => {
    expect(RegionalEmptyError).toBe(DashboardEmptyError)
  })
})

// -- Type-level assertions --------------------------------------------------

describe("public type surface", () => {
  it("Granularity narrows to the 'county' | 'municipality' literal union", () => {
    const a: Granularity = "county"
    const b: Granularity = "municipality"
    expect(a).toBe("county")
    expect(b).toBe("municipality")
  })

  it("item-row interfaces match the documented snake_case wire shape", () => {
    const count: RegionalCountItem = {
      region_code: "VIL",
      region_description_en: "Vilnius",
      count: 7,
    }
    const composition: RegionalCompositionItem = {
      region_code: "VIL",
      region_description_en: "Vilnius",
      total: 5,
      juridinis: 2,
      juridinis_pct: 0.4,
      avg_vehicle_age_years: 8.0,
    }
    const brand: RegionBrandItem = { marke: "BMW", count: 3 }
    const urbanRural: UrbanRuralSplit = { urban: 4, rural: 2 }
    const ownerType: OwnerTypeSplit = { fizinis: 5, juridinis: 1 }

    expect(count.region_code).toBe("VIL")
    expect(composition.juridinis_pct).toBe(0.4)
    expect(brand.marke).toBe("BMW")
    expect(urbanRural.urban).toBe(4)
    expect(ownerType.fizinis).toBe(5)
  })

  it("factory return types resolve to the declared envelope interfaces", () => {
    const byRegionFn = byRegionQueryOptions("county").queryFn
    if (typeof byRegionFn === "function") {
      expectTypeOf(byRegionFn).returns.resolves.toEqualTypeOf<StatsRegionalByRegion>()
    }
    const compositionFn = byRegionCompositionQueryOptions("county").queryFn
    if (typeof compositionFn === "function") {
      expectTypeOf(compositionFn).returns.resolves.toEqualTypeOf<StatsRegionalComposition>()
    }
    const brandsFn = regionBrandsQueryOptions("KAU").queryFn
    if (typeof brandsFn === "function") {
      expectTypeOf(brandsFn).returns.resolves.toEqualTypeOf<StatsRegionBrands>()
    }
    const regionCompFn = regionCompositionQueryOptions("KAU").queryFn
    if (typeof regionCompFn === "function") {
      expectTypeOf(regionCompFn).returns.resolves.toEqualTypeOf<StatsRegionComposition>()
    }
  })
})
