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
  type AgeMileageMatrixCell,
  type AgeStatItem,
  type AvgMileageByAgeItem,
  type BodyTypeItem,
  type CategoryStatItem,
  type Co2BinItem,
  type Co2ByCountyItem,
  type CountyStatItem,
  dashboardStatsAgeMileageMatrixQueryOptions,
  dashboardStatsAvgMileageByAgeQueryOptions,
  dashboardStatsByAgeQueryOptions,
  dashboardStatsByBodyTypeQueryOptions,
  dashboardStatsByCategoryQueryOptions,
  dashboardStatsByCountyQueryOptions,
  dashboardStatsByEmissionStandardQueryOptions,
  dashboardStatsByFirstLtRegYearQueryOptions,
  dashboardStatsByFuelDetailQueryOptions,
  dashboardStatsByFuelQueryOptions,
  dashboardStatsByMileageQueryOptions,
  dashboardStatsByOwnerTypeQueryOptions,
  dashboardStatsByPowertrainQueryOptions,
  dashboardStatsByProductionYearQueryOptions,
  dashboardStatsCo2ByCountyQueryOptions,
  dashboardStatsCo2DistributionQueryOptions,
  dashboardStatsCo2TotalQueryOptions,
  dashboardStatsEuroByFuelQueryOptions,
  dashboardStatsEvAdoptionByYearQueryOptions,
  dashboardStatsHighMileageSegmentsQueryOptions,
  dashboardStatsQueryKeyPrefix,
  dashboardStatsTotalQueryOptions,
  DashboardEmptyError,
  dashboardSnapshotPointerQueryOptions,
  DashboardNetworkError,
  DashboardUnauthorizedError,
  type EmissionStandardStatItem,
  type EuroByFuelItem,
  type EvAdoptionItem,
  fetchSnapshotPointer,
  fetchStatsAgeMileageMatrix,
  fetchStatsAvgMileageByAge,
  fetchStatsByAge,
  fetchStatsByBodyType,
  fetchStatsByCategory,
  fetchStatsByCounty,
  fetchStatsByEmissionStandard,
  fetchStatsByFirstLtRegYear,
  fetchStatsByFuel,
  fetchStatsByFuelDetail,
  fetchStatsByMileage,
  fetchStatsByOwnerType,
  fetchStatsByPowertrain,
  fetchStatsByProductionYear,
  fetchStatsCo2ByCounty,
  fetchStatsCo2Distribution,
  fetchStatsCo2Total,
  fetchStatsEuroByFuel,
  fetchStatsEvAdoptionByYear,
  fetchStatsHighMileageSegments,
  fetchStatsTotal,
  type FirstLtRegYearItem,
  type FuelDetailStatItem,
  type FuelStatItem,
  type HighMileageSegmentItem,
  type LatestSnapshotPointer,
  type MileageItem,
  type OwnerTypeStatItem,
  type PowertrainStatItem,
  type ProductionYearItem,
  type StatsAgeMileageMatrix,
  type StatsAvgMileageByAge,
  type StatsByAge,
  type StatsByBodyType,
  type StatsByCategory,
  type StatsByCounty,
  type StatsByEmissionStandard,
  type StatsByFirstLtRegYear,
  type StatsByFuel,
  type StatsByFuelDetail,
  type StatsByMileage,
  type StatsByOwnerType,
  type StatsByPowertrain,
  type StatsByProductionYear,
  type StatsCo2ByCounty,
  type StatsCo2Distribution,
  type StatsCo2Total,
  type StatsEuroByFuel,
  type StatsEvAdoptionByYear,
  type StatsHighMileageSegments,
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
  // dashboard-fuel-emissions T07 — 6 new owned endpoints. Same per-endpoint
  // shape (200 happy / 401 / 404 / network error) covered by the parametrized
  // assertions above.
  {
    name: "fetchStatsByFuelDetail",
    url: "/api/v1/vehicles/stats/by-fuel-detail",
    fetcher: fetchStatsByFuelDetail,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { degalai_code: "Dyzelinas", degalai_description_en: "Diesel", count: 5 },
        { degalai_code: "Benzinas", degalai_description_en: "Petrol", count: 4 },
        { degalai_code: "Unknown", degalai_description_en: null, count: 3 },
      ],
    },
  },
  {
    name: "fetchStatsEvAdoptionByYear",
    url: "/api/v1/vehicles/stats/ev-adoption-by-year",
    fetcher: fetchStatsEvAdoptionByYear,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { year: 2018, bev_count: 0, hybrid_count: 1 },
        { year: 2019, bev_count: 0, hybrid_count: 0 },
        { year: 2020, bev_count: 1, hybrid_count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsCo2Distribution",
    url: "/api/v1/vehicles/stats/co2-distribution",
    fetcher: fetchStatsCo2Distribution,
    samplePayload: {
      snapshot_date: "2026-01-01",
      // 22-element fixed-order array per backend CO2_BIN_LABELS — 20 standard
      // 20-g/km bins covering 0..399 + `400+` overflow + `Unknown`.
      items: [
        { bin_label: "0–19", bin_lower: 0, bin_upper: 19, count: 0 },
        { bin_label: "20–39", bin_lower: 20, bin_upper: 39, count: 0 },
        { bin_label: "40–59", bin_lower: 40, bin_upper: 59, count: 0 },
        { bin_label: "60–79", bin_lower: 60, bin_upper: 79, count: 0 },
        { bin_label: "80–99", bin_lower: 80, bin_upper: 99, count: 1 },
        { bin_label: "100–119", bin_lower: 100, bin_upper: 119, count: 0 },
        { bin_label: "120–139", bin_lower: 120, bin_upper: 139, count: 2 },
        { bin_label: "140–159", bin_lower: 140, bin_upper: 159, count: 1 },
        { bin_label: "160–179", bin_lower: 160, bin_upper: 179, count: 2 },
        { bin_label: "180–199", bin_lower: 180, bin_upper: 199, count: 0 },
        { bin_label: "200–219", bin_lower: 200, bin_upper: 219, count: 1 },
        { bin_label: "220–239", bin_lower: 220, bin_upper: 239, count: 0 },
        { bin_label: "240–259", bin_lower: 240, bin_upper: 259, count: 1 },
        { bin_label: "260–279", bin_lower: 260, bin_upper: 279, count: 0 },
        { bin_label: "280–299", bin_lower: 280, bin_upper: 299, count: 0 },
        { bin_label: "300–319", bin_lower: 300, bin_upper: 319, count: 0 },
        { bin_label: "320–339", bin_lower: 320, bin_upper: 339, count: 0 },
        { bin_label: "340–359", bin_lower: 340, bin_upper: 359, count: 0 },
        { bin_label: "360–379", bin_lower: 360, bin_upper: 379, count: 0 },
        { bin_label: "380–399", bin_lower: 380, bin_upper: 399, count: 0 },
        { bin_label: "400+", bin_lower: 400, bin_upper: null, count: 1 },
        { bin_label: "Unknown", bin_lower: null, bin_upper: null, count: 3 },
      ],
    },
  },
  {
    name: "fetchStatsCo2ByCounty",
    url: "/api/v1/vehicles/stats/co2-by-county",
    fetcher: fetchStatsCo2ByCounty,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        {
          apskritis_code: "KAU",
          apskritis_description_en: "Kaunas",
          avg_co2_g_per_km: 211.25,
          vehicle_count: 4,
        },
        {
          apskritis_code: "VIL",
          apskritis_description_en: "Vilnius",
          avg_co2_g_per_km: 168.0,
          vehicle_count: 5,
        },
      ],
    },
  },
  {
    name: "fetchStatsEuroByFuel",
    url: "/api/v1/vehicles/stats/euro-by-fuel",
    fetcher: fetchStatsEuroByFuel,
    samplePayload: {
      snapshot_date: "2026-01-01",
      // Each fuel emits all 8 Euro buckets in fixed sibling-owned order.
      items: [
        { emission_standard: "Euro 1", degalai_code: "Dyzelinas", count: 0 },
        { emission_standard: "Euro 2", degalai_code: "Dyzelinas", count: 0 },
        { emission_standard: "Euro 3", degalai_code: "Dyzelinas", count: 1 },
        { emission_standard: "Euro 4", degalai_code: "Dyzelinas", count: 0 },
        { emission_standard: "Euro 5", degalai_code: "Dyzelinas", count: 2 },
        { emission_standard: "Euro 6", degalai_code: "Dyzelinas", count: 2 },
        { emission_standard: "Other", degalai_code: "Dyzelinas", count: 0 },
        { emission_standard: "Unknown", degalai_code: "Dyzelinas", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsCo2Total",
    url: "/api/v1/vehicles/stats/co2-total",
    fetcher: fetchStatsCo2Total,
    // Flat shape — no items list (mirrors StatsTotal precedent).
    samplePayload: {
      snapshot_date: "2026-01-01",
      total_co2_g_per_km: 1520,
      total_co2_tonnes_per_km: 0.0,
      active_vehicle_count: 11,
      covered_vehicle_count: 8,
    },
  },
  // dashboard-age-mileage T11 — 7 new owned endpoints. Same per-endpoint
  // shape (200 happy / 401 / 404 / network error) covered by the parametrized
  // assertions above. Backend Pydantic models use a shared `BucketCountItem`
  // (`{bucket, count}`) for the four single-axis envelopes — the TS surface
  // exposes 4 distinct interface names per the spec.
  {
    name: "fetchStatsByProductionYear",
    url: "/api/v1/vehicles/stats/by-production-year",
    fetcher: fetchStatsByProductionYear,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { bucket: "1996", count: 0 },
        { bucket: "2010", count: 4 },
        { bucket: "2024", count: 2 },
        { bucket: ">30 yrs", count: 1 },
        { bucket: "Unknown", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsByFirstLtRegYear",
    url: "/api/v1/vehicles/stats/by-first-lt-reg-year",
    fetcher: fetchStatsByFirstLtRegYear,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { bucket: "1996", count: 0 },
        { bucket: "2024", count: 5 },
        { bucket: ">30 yrs", count: 0 },
        { bucket: "Unknown", count: 1 },
      ],
    },
  },
  {
    name: "fetchStatsByMileage",
    url: "/api/v1/vehicles/stats/by-mileage",
    fetcher: fetchStatsByMileage,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { bucket: "<50k", count: 1 },
        { bucket: "50-100k", count: 2 },
        { bucket: "100-200k", count: 4 },
        { bucket: "200-300k", count: 2 },
        { bucket: "300-500k", count: 1 },
        { bucket: ">500k", count: 0 },
        { bucket: "Unknown", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsAgeMileageMatrix",
    url: "/api/v1/vehicles/stats/age-mileage-matrix",
    fetcher: fetchStatsAgeMileageMatrix,
    samplePayload: {
      snapshot_date: "2026-01-01",
      // 7×7 = 49 cells on the wire (rectangular Cartesian product).
      // Sample includes one non-zero cell + a couple of zero cells.
      items: [
        { age_bucket: "<3 yrs", mileage_bucket: "<50k", count: 1 },
        { age_bucket: "<3 yrs", mileage_bucket: "50-100k", count: 0 },
        { age_bucket: "6-10", mileage_bucket: "100-200k", count: 3 },
        { age_bucket: "unknown", mileage_bucket: "Unknown", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsByBodyType",
    url: "/api/v1/vehicles/stats/by-body-type",
    fetcher: fetchStatsByBodyType,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { bucket: "Sedan", count: 7 },
        { bucket: "Hatchback", count: 3 },
        { bucket: "Other", count: 1 },
        { bucket: "Unknown", count: 0 },
      ],
    },
  },
  {
    name: "fetchStatsAvgMileageByAge",
    url: "/api/v1/vehicles/stats/avg-mileage-by-age",
    fetcher: fetchStatsAvgMileageByAge,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        { age_bucket: "<3 yrs", avg_rida_km: 12000.0, count_with_rida: 2 },
        { age_bucket: "3-5", avg_rida_km: 45000.0, count_with_rida: 4 },
        { age_bucket: "6-10", avg_rida_km: 130000.0, count_with_rida: 8 },
        { age_bucket: "11-15", avg_rida_km: null, count_with_rida: 0 },
        { age_bucket: "16-20", avg_rida_km: null, count_with_rida: 0 },
        { age_bucket: ">20", avg_rida_km: null, count_with_rida: 0 },
        { age_bucket: "unknown", avg_rida_km: null, count_with_rida: 0 },
      ],
    },
  },
  {
    name: "fetchStatsHighMileageSegments",
    url: "/api/v1/vehicles/stats/high-mileage-segments",
    fetcher: fetchStatsHighMileageSegments,
    samplePayload: {
      snapshot_date: "2026-01-01",
      items: [
        {
          marke: "TOYOTA",
          komercinis_pav: "Avensis",
          count_high_mileage: 3,
          avg_rida_km: 250000.0,
          avg_age_years: 12.5,
        },
        {
          marke: "VOLVO",
          komercinis_pav: "V70",
          count_high_mileage: 1,
          avg_rida_km: 220000.0,
          avg_age_years: null,
        },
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
    // dashboard-fuel-emissions T07 — 6 new owned factories.
    {
      name: "dashboardStatsByFuelDetailQueryOptions",
      factory: dashboardStatsByFuelDetailQueryOptions,
      expectedKey: ["vehicles", "stats", "by-fuel-detail"],
      expectedUrl: "/api/v1/vehicles/stats/by-fuel-detail",
    },
    {
      name: "dashboardStatsEvAdoptionByYearQueryOptions",
      factory: dashboardStatsEvAdoptionByYearQueryOptions,
      expectedKey: ["vehicles", "stats", "ev-adoption-by-year"],
      expectedUrl: "/api/v1/vehicles/stats/ev-adoption-by-year",
    },
    {
      name: "dashboardStatsCo2DistributionQueryOptions",
      factory: dashboardStatsCo2DistributionQueryOptions,
      expectedKey: ["vehicles", "stats", "co2-distribution"],
      expectedUrl: "/api/v1/vehicles/stats/co2-distribution",
    },
    {
      name: "dashboardStatsCo2ByCountyQueryOptions",
      factory: dashboardStatsCo2ByCountyQueryOptions,
      expectedKey: ["vehicles", "stats", "co2-by-county"],
      expectedUrl: "/api/v1/vehicles/stats/co2-by-county",
    },
    {
      name: "dashboardStatsEuroByFuelQueryOptions",
      factory: dashboardStatsEuroByFuelQueryOptions,
      expectedKey: ["vehicles", "stats", "euro-by-fuel"],
      expectedUrl: "/api/v1/vehicles/stats/euro-by-fuel",
    },
    {
      name: "dashboardStatsCo2TotalQueryOptions",
      factory: dashboardStatsCo2TotalQueryOptions,
      expectedKey: ["vehicles", "stats", "co2-total"],
      expectedUrl: "/api/v1/vehicles/stats/co2-total",
    },
    // dashboard-age-mileage T11 — 7 new owned factories.
    {
      name: "dashboardStatsByProductionYearQueryOptions",
      factory: dashboardStatsByProductionYearQueryOptions,
      expectedKey: ["vehicles", "stats", "by-production-year"],
      expectedUrl: "/api/v1/vehicles/stats/by-production-year",
    },
    {
      name: "dashboardStatsByFirstLtRegYearQueryOptions",
      factory: dashboardStatsByFirstLtRegYearQueryOptions,
      expectedKey: ["vehicles", "stats", "by-first-lt-reg-year"],
      expectedUrl: "/api/v1/vehicles/stats/by-first-lt-reg-year",
    },
    {
      name: "dashboardStatsByMileageQueryOptions",
      factory: dashboardStatsByMileageQueryOptions,
      expectedKey: ["vehicles", "stats", "by-mileage"],
      expectedUrl: "/api/v1/vehicles/stats/by-mileage",
    },
    {
      name: "dashboardStatsAgeMileageMatrixQueryOptions",
      factory: dashboardStatsAgeMileageMatrixQueryOptions,
      expectedKey: ["vehicles", "stats", "age-mileage-matrix"],
      expectedUrl: "/api/v1/vehicles/stats/age-mileage-matrix",
    },
    {
      name: "dashboardStatsByBodyTypeQueryOptions",
      factory: dashboardStatsByBodyTypeQueryOptions,
      expectedKey: ["vehicles", "stats", "by-body-type"],
      expectedUrl: "/api/v1/vehicles/stats/by-body-type",
    },
    {
      name: "dashboardStatsAvgMileageByAgeQueryOptions",
      factory: dashboardStatsAvgMileageByAgeQueryOptions,
      expectedKey: ["vehicles", "stats", "avg-mileage-by-age"],
      expectedUrl: "/api/v1/vehicles/stats/avg-mileage-by-age",
    },
    {
      name: "dashboardStatsHighMileageSegmentsQueryOptions",
      factory: dashboardStatsHighMileageSegmentsQueryOptions,
      expectedKey: ["vehicles", "stats", "high-mileage-segments"],
      expectedUrl: "/api/v1/vehicles/stats/high-mileage-segments",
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
    // dashboard-fuel-emissions T07 — 6 new owned fetchers.
    expectTypeOf(fetchStatsByFuelDetail).returns.resolves.toEqualTypeOf<StatsByFuelDetail>()
    expectTypeOf(fetchStatsEvAdoptionByYear).returns.resolves.toEqualTypeOf<StatsEvAdoptionByYear>()
    expectTypeOf(fetchStatsCo2Distribution).returns.resolves.toEqualTypeOf<StatsCo2Distribution>()
    expectTypeOf(fetchStatsCo2ByCounty).returns.resolves.toEqualTypeOf<StatsCo2ByCounty>()
    expectTypeOf(fetchStatsEuroByFuel).returns.resolves.toEqualTypeOf<StatsEuroByFuel>()
    expectTypeOf(fetchStatsCo2Total).returns.resolves.toEqualTypeOf<StatsCo2Total>()
    // dashboard-age-mileage T11 — 7 new owned fetchers.
    expectTypeOf(fetchStatsByProductionYear).returns.resolves.toEqualTypeOf<StatsByProductionYear>()
    expectTypeOf(
      fetchStatsByFirstLtRegYear,
    ).returns.resolves.toEqualTypeOf<StatsByFirstLtRegYear>()
    expectTypeOf(fetchStatsByMileage).returns.resolves.toEqualTypeOf<StatsByMileage>()
    expectTypeOf(fetchStatsAgeMileageMatrix).returns.resolves.toEqualTypeOf<StatsAgeMileageMatrix>()
    expectTypeOf(fetchStatsByBodyType).returns.resolves.toEqualTypeOf<StatsByBodyType>()
    expectTypeOf(fetchStatsAvgMileageByAge).returns.resolves.toEqualTypeOf<StatsAvgMileageByAge>()
    expectTypeOf(
      fetchStatsHighMileageSegments,
    ).returns.resolves.toEqualTypeOf<StatsHighMileageSegments>()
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
    // dashboard-fuel-emissions T07 — 6 new owned item shapes.
    const fuelDetail: FuelDetailStatItem = {
      degalai_code: "Dyzelinas",
      degalai_description_en: "Diesel",
      count: 5,
    }
    const ev: EvAdoptionItem = { year: 2020, bev_count: 1, hybrid_count: 0 }
    const bin: Co2BinItem = {
      bin_label: "0–19",
      bin_lower: 0,
      bin_upper: 19,
      count: 0,
    }
    const co2County: Co2ByCountyItem = {
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius",
      avg_co2_g_per_km: 168.0,
      vehicle_count: 5,
    }
    const euroByFuel: EuroByFuelItem = {
      emission_standard: "Euro 6",
      degalai_code: "Dyzelinas",
      count: 2,
    }
    const co2Total: StatsCo2Total = {
      snapshot_date: "2026-01-01",
      total_co2_g_per_km: 1520,
      total_co2_tonnes_per_km: 0.0,
      active_vehicle_count: 11,
      covered_vehicle_count: 8,
    }
    // dashboard-age-mileage T11 — 7 new owned item shapes.
    const productionYear: ProductionYearItem = { bucket: "2010", count: 4 }
    const firstLtRegYear: FirstLtRegYearItem = { bucket: "2024", count: 5 }
    const mileage: MileageItem = { bucket: "100-200k", count: 4 }
    const matrixCell: AgeMileageMatrixCell = {
      age_bucket: "6-10",
      mileage_bucket: "100-200k",
      count: 3,
    }
    const bodyType: BodyTypeItem = { bucket: "Sedan", count: 7 }
    const avgMileageByAge: AvgMileageByAgeItem = {
      age_bucket: "6-10",
      avg_rida_km: 130000.0,
      count_with_rida: 8,
    }
    const highMileage: HighMileageSegmentItem = {
      marke: "TOYOTA",
      komercinis_pav: "Avensis",
      count_high_mileage: 3,
      avg_rida_km: 250000.0,
      avg_age_years: 12.5,
    }

    expect(cat.kategorija_klase_code).toBe("M1")
    expect(fuel.fuel_category).toBe("diesel")
    expect(owner.vald_tipas_code).toBe("Fizinis")
    expect(county.apskritis_code).toBe("VIL")
    expect(age.age_bucket).toBe("<3 yrs")
    expect(powertrain.powertrain).toBe("BEV")
    expect(emission.emission_standard).toBe("Euro 6")
    expect(fuelDetail.degalai_code).toBe("Dyzelinas")
    expect(ev.year).toBe(2020)
    expect(bin.bin_label).toBe("0–19")
    expect(co2County.apskritis_code).toBe("VIL")
    expect(euroByFuel.emission_standard).toBe("Euro 6")
    expect(co2Total.total_co2_tonnes_per_km).toBe(0.0)
    expect(productionYear.bucket).toBe("2010")
    expect(firstLtRegYear.bucket).toBe("2024")
    expect(mileage.bucket).toBe("100-200k")
    expect(matrixCell.age_bucket).toBe("6-10")
    expect(matrixCell.mileage_bucket).toBe("100-200k")
    expect(bodyType.bucket).toBe("Sedan")
    expect(avgMileageByAge.avg_rida_km).toBe(130000.0)
    expect(highMileage.marke).toBe("TOYOTA")
    expect(highMileage.avg_age_years).toBe(12.5)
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
