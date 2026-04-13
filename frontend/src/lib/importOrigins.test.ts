// Tests for `lib/importOrigins.ts` — the hand-rolled fetch + react-query
// `queryOptions` factories for the Import Origins dashboard.
//
// Mirrors the assertion style of `lib/regional.test.ts` /
// `lib/dashboard.test.ts`: `vi.spyOn(globalThis, "fetch")` +
// `restoreAllMocks` afterEach. Per-endpoint shape testing is parametrized
// over the 6 owned import-origins endpoints to keep the test count
// manageable while still asserting URL + verb + `credentials: "include"` +
// 200/401/network behaviour for each.

import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import { DashboardEmptyError } from "./dashboard"
import {
  type AvgAgeByOriginItem,
  avgAgeByOriginQueryOptions,
  type BlocBreakdownItem,
  type BrandByOriginItem,
  brandByOriginQueryOptions,
  byOriginQueryOptions,
  importOriginsQueryKeyPrefix,
  type OriginByCountyCounty,
  type OriginByCountyItem,
  originByCountyQueryOptions,
  type OriginByYearItem,
  originByYearQueryOptions,
  originBlocBreakdownQueryOptions,
  type OriginStatItem,
  type StatsAvgAgeByOrigin,
  type StatsBrandByOrigin,
  type StatsByOrigin,
  type StatsOriginBlocBreakdown,
  type StatsOriginByCounty,
  type StatsOriginByYear,
} from "./importOrigins"

afterEach(() => {
  vi.restoreAllMocks()
})

// -- Sample payloads (mirror the backend Pydantic shapes verbatim) ----------

const sampleByOrigin: StatsByOrigin = {
  snapshot_date: "2026-01-01",
  items: [
    { kilmes_salis_code: "DEU", count: 7 },
    { kilmes_salis_code: "USA", count: 3 },
    { kilmes_salis_code: "Other", count: 2 },
    { kilmes_salis_code: "Unknown", count: 1 },
  ],
}

const sampleOriginByYear: StatsOriginByYear = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU", "USA", "JPN", "KOR", "GBR"],
  items: [
    { year: 2024, counts: { DEU: 3, USA: 1, JPN: 0, KOR: 0, GBR: 0, Other: 1 } },
    { year: 2025, counts: { DEU: 2, USA: 0, JPN: 1, KOR: 0, GBR: 0, Other: 0 } },
  ],
}

const sampleOriginByCounty: StatsOriginByCounty = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU", "USA"],
  counties: [
    { apskritis_code: "VIL", apskritis_description_en: "Vilnius" },
    { apskritis_code: "KAU", apskritis_description_en: "Kaunas" },
  ],
  items: [
    { apskritis_code: "VIL", kilmes_salis_code: "DEU", count: 4 },
    { apskritis_code: "KAU", kilmes_salis_code: "USA", count: 2 },
  ],
}

const sampleBrandByOrigin: StatsBrandByOrigin = {
  snapshot_date: "2026-01-01",
  top_origins: ["DEU", "USA", "JPN", "KOR", "GBR"],
  items: [
    {
      marke_code: "BMW",
      total: 5,
      counts: { DEU: 5, USA: 0, JPN: 0, KOR: 0, GBR: 0, Other: 0 },
    },
    {
      marke_code: "FORD",
      total: 3,
      counts: { DEU: 0, USA: 3, JPN: 0, KOR: 0, GBR: 0, Other: 0 },
    },
  ],
}

const sampleAvgAgeByOrigin: StatsAvgAgeByOrigin = {
  snapshot_date: "2026-01-01",
  items: [
    { kilmes_salis_code: "DEU", count: 7, avg_age_years: 10.0 },
    { kilmes_salis_code: "USA", count: 3, avg_age_years: 8.5 },
    { kilmes_salis_code: "CHE", count: 1, avg_age_years: null },
  ],
}

const sampleBlocBreakdown: StatsOriginBlocBreakdown = {
  snapshot_date: "2026-01-01",
  items: [
    { bloc: "Domestic", count: 1 },
    { bloc: "EU", count: 10 },
    { bloc: "Non-EU", count: 8 },
    { bloc: "Unknown", count: 1 },
  ],
}

// -- Per-endpoint parametrized tests ----------------------------------------

interface EndpointCase {
  name: string
  url: string
  // The 6 factories emit 6 distinct response-typed `queryOptions`; we only
  // need `queryFn` for the per-endpoint assertions below, so we narrow to
  // that one field via a structural type instead of unifying on
  // `ReturnType<typeof byOriginQueryOptions>` (which would force all six
  // return shapes to collapse to one and trip TS).
  build: () => { queryFn?: unknown }
  samplePayload: unknown
}

const endpoints: EndpointCase[] = [
  {
    name: "byOriginQueryOptions",
    url: "/api/v1/vehicles/stats/by-origin",
    build: () => byOriginQueryOptions(),
    samplePayload: sampleByOrigin,
  },
  {
    name: "originByYearQueryOptions",
    url: "/api/v1/vehicles/stats/origin-by-year",
    build: () => originByYearQueryOptions(),
    samplePayload: sampleOriginByYear,
  },
  {
    name: "originByCountyQueryOptions",
    url: "/api/v1/vehicles/stats/origin-by-county",
    build: () => originByCountyQueryOptions(),
    samplePayload: sampleOriginByCounty,
  },
  {
    name: "brandByOriginQueryOptions",
    url: "/api/v1/vehicles/stats/brand-by-origin",
    build: () => brandByOriginQueryOptions(),
    samplePayload: sampleBrandByOrigin,
  },
  {
    name: "avgAgeByOriginQueryOptions",
    url: "/api/v1/vehicles/stats/avg-age-by-origin",
    build: () => avgAgeByOriginQueryOptions(),
    samplePayload: sampleAvgAgeByOrigin,
  },
  {
    name: "originBlocBreakdownQueryOptions",
    url: "/api/v1/vehicles/stats/origin-bloc-breakdown",
    build: () => originBlocBreakdownQueryOptions(),
    samplePayload: sampleBlocBreakdown,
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

  it("throws DashboardEmptyError on 404 with byte-exact empty-DB body", async () => {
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
  // EndpointCase above: the 6 factories emit 6 distinct response-typed
  // `queryOptions`, and TS' it.each generic widens to the union of all
  // six shapes if we let it infer.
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
      name: "byOriginQueryOptions",
      build: () => byOriginQueryOptions(),
      expectedKeyTail: ["by-origin"],
    },
    {
      name: "originByYearQueryOptions",
      build: () => originByYearQueryOptions(),
      expectedKeyTail: ["origin-by-year"],
    },
    {
      name: "originByCountyQueryOptions",
      build: () => originByCountyQueryOptions(),
      expectedKeyTail: ["origin-by-county"],
    },
    {
      name: "brandByOriginQueryOptions",
      build: () => brandByOriginQueryOptions(),
      expectedKeyTail: ["brand-by-origin"],
    },
    {
      name: "avgAgeByOriginQueryOptions",
      build: () => avgAgeByOriginQueryOptions(),
      expectedKeyTail: ["avg-age-by-origin"],
    },
    {
      name: "originBlocBreakdownQueryOptions",
      build: () => originBlocBreakdownQueryOptions(),
      expectedKeyTail: ["origin-bloc-breakdown"],
    },
  ]

  it.each(factoryCases)(
    "$name carries staleTime 30_000, retry predicate, and prefix-matched queryKey",
    ({ build, expectedKeyTail }) => {
      const opts = build()

      expect(opts.staleTime).toBe(30_000)
      expect(typeof opts.queryFn).toBe("function")

      const key = opts.queryKey as readonly unknown[]
      expect(key.slice(0, importOriginsQueryKeyPrefix.length)).toEqual(
        Array.from(importOriginsQueryKeyPrefix),
      )
      expect(key.slice(importOriginsQueryKeyPrefix.length)).toEqual(expectedKeyTail)

      // retry predicate excludes 401 (terminal) but includes other errors
      // until react-query's default 3-attempt cap.
      if (typeof opts.retry === "function") {
        const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
        expect(retryFn(0, new AuthUnauthorizedError())).toBe(false)
        expect(retryFn(0, new Error("boom"))).toBe(true)
      }
    },
  )

  it("importOriginsQueryKeyPrefix equals ['vehicles', 'stats', 'import-origins']", () => {
    expect(importOriginsQueryKeyPrefix).toEqual(["vehicles", "stats", "import-origins"])
  })
})

// -- Type-level assertions --------------------------------------------------

describe("public type surface", () => {
  it("item-row interfaces match the documented snake_case wire shape", () => {
    const origin: OriginStatItem = { kilmes_salis_code: "DEU", count: 7 }
    const byYear: OriginByYearItem = { year: 2025, counts: { DEU: 2, Other: 1 } }
    const county: OriginByCountyCounty = {
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius",
    }
    const cell: OriginByCountyItem = {
      apskritis_code: "VIL",
      kilmes_salis_code: "DEU",
      count: 4,
    }
    const brand: BrandByOriginItem = {
      marke_code: "BMW",
      total: 5,
      counts: { DEU: 5, Other: 0 },
    }
    const avgAge: AvgAgeByOriginItem = {
      kilmes_salis_code: "DEU",
      count: 7,
      avg_age_years: 10.0,
    }
    const bloc: BlocBreakdownItem = { bloc: "Domestic", count: 1 }

    expect(origin.kilmes_salis_code).toBe("DEU")
    expect(byYear.year).toBe(2025)
    expect(county.apskritis_code).toBe("VIL")
    expect(cell.count).toBe(4)
    expect(brand.total).toBe(5)
    expect(avgAge.avg_age_years).toBe(10.0)
    expect(bloc.bloc).toBe("Domestic")
  })

  it("BlocBreakdownItem.bloc narrows to the literal 4-bucket union", () => {
    const buckets: BlocBreakdownItem["bloc"][] = ["Domestic", "EU", "Non-EU", "Unknown"]
    expect(buckets).toHaveLength(4)
  })

  it("factory return types resolve to the declared envelope interfaces", () => {
    const byOriginFn = byOriginQueryOptions().queryFn
    if (typeof byOriginFn === "function") {
      expectTypeOf(byOriginFn).returns.resolves.toEqualTypeOf<StatsByOrigin>()
    }
    const byYearFn = originByYearQueryOptions().queryFn
    if (typeof byYearFn === "function") {
      expectTypeOf(byYearFn).returns.resolves.toEqualTypeOf<StatsOriginByYear>()
    }
    const byCountyFn = originByCountyQueryOptions().queryFn
    if (typeof byCountyFn === "function") {
      expectTypeOf(byCountyFn).returns.resolves.toEqualTypeOf<StatsOriginByCounty>()
    }
    const brandFn = brandByOriginQueryOptions().queryFn
    if (typeof brandFn === "function") {
      expectTypeOf(brandFn).returns.resolves.toEqualTypeOf<StatsBrandByOrigin>()
    }
    const avgAgeFn = avgAgeByOriginQueryOptions().queryFn
    if (typeof avgAgeFn === "function") {
      expectTypeOf(avgAgeFn).returns.resolves.toEqualTypeOf<StatsAvgAgeByOrigin>()
    }
    const blocFn = originBlocBreakdownQueryOptions().queryFn
    if (typeof blocFn === "function") {
      expectTypeOf(blocFn).returns.resolves.toEqualTypeOf<StatsOriginBlocBreakdown>()
    }
  })
})
