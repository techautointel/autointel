// Tests for `lib/evCharging.ts` — the hand-rolled fetch + react-query
// `queryOptions` factories for the EV Charging Infrastructure dashboard.
//
// Mirrors the assertion style of `lib/dashboard.test.ts` /
// `lib/regional.test.ts`: `vi.spyOn(globalThis, "fetch")` +
// `restoreAllMocks` afterEach. Per-endpoint shape testing is parametrized
// over the 6 EV endpoints to keep the test count manageable while still
// asserting URL + verb + `credentials: "include"` + 200/401/network
// behaviour for each.

import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import {
  type ConnectorDetail,
  type EvConnectorTypeBucketResponse,
  type EvConnectorTypeBucketRow,
  type EvMunicipalityBucketResponse,
  type EvMunicipalityBucketRow,
  type EvOperatorBucketResponse,
  type EvOperatorBucketRow,
  type EvStationsListQuery,
  type EvStatsSummary,
  type EvTopOperator,
  evStationQueryOptions,
  evStationsQueryOptions,
  evStatsByConnectorTypeQueryOptions,
  evStatsByMunicipalityQueryOptions,
  evStatsByOperatorQueryOptions,
  evStatsSummaryQueryOptions,
  evQueryKeyPrefix,
  fetchEvStation,
  fetchEvStations,
  fetchEvStatsByConnectorType,
  fetchEvStatsByMunicipality,
  fetchEvStatsByOperator,
  fetchEvStatsSummary,
  type RecentStatusItem,
  type StationDetail,
  type StationSummary,
  type StationsPage,
} from "./evCharging"

afterEach(() => {
  vi.restoreAllMocks()
})

// -- Sample payloads (mirror backend Pydantic shapes verbatim) --------------

const sampleStation: StationSummary = {
  id: 1,
  site_id: "site-1",
  operator_name: "Ignitis ON",
  address: "Gedimino pr. 1, Vilnius",
  municipality: "Vilnius",
  county: "Vilnius",
  latitude: 54.687,
  longitude: 25.279,
  connector_count: 2,
  available_count: 1,
  latest_status_observed_at: "2026-05-12T12:00:00Z",
}

const sampleStationsPage: StationsPage = {
  items: [sampleStation],
  total: 1,
  page: 1,
  page_size: 50,
}

const sampleStationDetail: StationDetail = {
  id: 1,
  site_id: "site-1",
  station_id: "station-1",
  operator_name: "Ignitis ON",
  operator_phone: "+37060000000",
  operator_url: "https://ignitison.lt",
  address: "Gedimino pr. 1, Vilnius",
  municipality: "Vilnius",
  county: "Vilnius",
  latitude: 54.687,
  longitude: 25.279,
  last_updated: "2026-05-12T12:00:00Z",
  connectors: [
    {
      id: 10,
      connector_index: 0,
      connector_type: "Type 2",
      power_kw: 22.0,
      current_type: "AC",
      voltage: 400,
      amperage: 32,
      latest_status: "AVAILABLE",
      latest_status_observed_at: "2026-05-12T12:00:00Z",
      recent_history: [{ status: "AVAILABLE", observed_at: "2026-05-12T12:00:00Z" }],
    },
  ],
}

const sampleStatsSummary: EvStatsSummary = {
  station_count: 1,
  connector_count: 2,
  pct_available: 50.0,
  ac_count: 1,
  dc_count: 1,
  fastest_charger_kw: 150.0,
  top_operators: [{ operator_name: "Ignitis ON", station_count: 1 }],
}

const sampleByOperator: EvOperatorBucketResponse = {
  items: [{ operator_name: "Ignitis ON", station_count: 1, connector_count: 2 }],
}

const sampleByMunicipality: EvMunicipalityBucketResponse = {
  items: [{ municipality: "Vilnius", station_count: 1, connector_count: 2 }],
}

const sampleByConnectorType: EvConnectorTypeBucketResponse = {
  items: [{ connector_type: "Type 2", station_count: 1, connector_count: 1 }],
}

// -- Per-endpoint parametrized tests (200 / 401 / network) ------------------

interface EndpointCase {
  name: string
  url: string
  fetcher: () => Promise<unknown>
  samplePayload: unknown
}

const endpoints: EndpointCase[] = [
  {
    name: "fetchEvStatsSummary",
    url: "/api/v1/ev/stats/summary",
    fetcher: fetchEvStatsSummary,
    samplePayload: sampleStatsSummary,
  },
  {
    name: "fetchEvStatsByOperator",
    url: "/api/v1/ev/stats/by-operator",
    fetcher: fetchEvStatsByOperator,
    samplePayload: sampleByOperator,
  },
  {
    name: "fetchEvStatsByMunicipality",
    url: "/api/v1/ev/stats/by-municipality",
    fetcher: fetchEvStatsByMunicipality,
    samplePayload: sampleByMunicipality,
  },
  {
    name: "fetchEvStatsByConnectorType",
    url: "/api/v1/ev/stats/by-connector-type",
    fetcher: fetchEvStatsByConnectorType,
    samplePayload: sampleByConnectorType,
  },
]

describe.each(endpoints)("$name", ({ url, fetcher, samplePayload }) => {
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

  it("throws AuthUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(fetcher()).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws AuthNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    const err = await fetcher().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(AuthNetworkError)
  })
})

// -- Parametrized list (`/stations`) and detail (`/stations/{id}`) tests ----
//
// These two endpoints take parameters so they live outside the simple
// `endpoints` table above.

describe("fetchEvStations", () => {
  it("GETs /api/v1/ev/stations with default params and returns parsed JSON on 200", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStationsPage), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const result = await fetchEvStations({})

    expect(result).toEqual(sampleStationsPage)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [calledUrl, init] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe("/api/v1/ev/stations")
    expect(init?.method ?? "GET").toBe("GET")
    expect(init?.credentials).toBe("include")
  })

  it("encodes multi-value filters as repeated query keys", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify(sampleStationsPage), { status: 200 }))

    await fetchEvStations({
      operator: ["Ignitis ON", "Eldrive"],
      municipality: ["Vilnius"],
      current_type: ["AC", "DC"],
      page: 2,
      page_size: 25,
    })

    const [calledUrl] = fetchSpy.mock.calls[0]
    const url = String(calledUrl)
    expect(url.startsWith("/api/v1/ev/stations?")).toBe(true)
    // Operator repeated twice (encoded), municipality once, current_type twice.
    const params = new URLSearchParams(url.slice(url.indexOf("?") + 1))
    expect(params.getAll("operator")).toEqual(["Ignitis ON", "Eldrive"])
    expect(params.getAll("municipality")).toEqual(["Vilnius"])
    expect(params.getAll("current_type")).toEqual(["AC", "DC"])
    expect(params.get("page")).toBe("2")
    expect(params.get("page_size")).toBe("25")
  })

  it("encodes bbox as a comma-separated 4-tuple", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify(sampleStationsPage), { status: 200 }))

    await fetchEvStations({ bbox: [24.0, 54.0, 25.0, 55.0] })

    const [calledUrl] = fetchSpy.mock.calls[0]
    const url = String(calledUrl)
    expect(new URLSearchParams(url.slice(url.indexOf("?") + 1)).get("bbox")).toBe("24,54,25,55")
  })

  it("throws AuthUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))
    await expect(fetchEvStations({})).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws AuthNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))
    const err = await fetchEvStations({}).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(AuthNetworkError)
  })
})

describe("fetchEvStation", () => {
  it("GETs /api/v1/ev/stations/{id} and returns parsed JSON on 200", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleStationDetail), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const result = await fetchEvStation(1)

    expect(result).toEqual(sampleStationDetail)
    const [calledUrl, init] = fetchSpy.mock.calls[0]
    expect(calledUrl).toBe("/api/v1/ev/stations/1")
    expect(init?.credentials).toBe("include")
  })

  it("throws AuthUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))
    await expect(fetchEvStation(1)).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws AuthNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))
    const err = await fetchEvStation(1).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(AuthNetworkError)
  })
})

// -- queryOptions factory shape ---------------------------------------------

describe("queryOptions factories", () => {
  interface FactoryCase {
    name: string
    build: () => {
      queryKey: readonly unknown[]
      staleTime?: unknown
      queryFn?: unknown
      retry?: unknown
    }
    expectedKeySuffix: readonly unknown[]
  }

  const factoryCases: FactoryCase[] = [
    {
      name: "evStationsQueryOptions({})",
      build: () => evStationsQueryOptions({}),
      expectedKeySuffix: ["stations"],
    },
    {
      name: "evStationQueryOptions(1)",
      build: () => evStationQueryOptions(1),
      expectedKeySuffix: ["station", 1],
    },
    {
      name: "evStatsSummaryQueryOptions()",
      build: () => evStatsSummaryQueryOptions(),
      expectedKeySuffix: ["stats", "summary"],
    },
    {
      name: "evStatsByOperatorQueryOptions()",
      build: () => evStatsByOperatorQueryOptions(),
      expectedKeySuffix: ["stats", "by-operator"],
    },
    {
      name: "evStatsByMunicipalityQueryOptions()",
      build: () => evStatsByMunicipalityQueryOptions(),
      expectedKeySuffix: ["stats", "by-municipality"],
    },
    {
      name: "evStatsByConnectorTypeQueryOptions()",
      build: () => evStatsByConnectorTypeQueryOptions(),
      expectedKeySuffix: ["stats", "by-connector-type"],
    },
  ]

  it.each(factoryCases)(
    "$name carries staleTime 30_000, retry predicate, and prefix-matched queryKey",
    ({ build, expectedKeySuffix }) => {
      const opts = build()

      expect(opts.staleTime).toBe(30_000)
      expect(typeof opts.queryFn).toBe("function")

      const key = opts.queryKey as readonly unknown[]
      // Every factory's key starts with `["ev"]`.
      expect(key[0]).toBe("ev")
      expect(key.slice(1, 1 + expectedKeySuffix.length)).toEqual(Array.from(expectedKeySuffix))

      // retry predicate: 401 is terminal; other errors retry.
      if (typeof opts.retry === "function") {
        const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
        expect(retryFn(0, new AuthUnauthorizedError())).toBe(false)
        expect(retryFn(0, new Error("boom"))).toBe(true)
      }
    },
  )

  it("evQueryKeyPrefix equals ['ev'] and every factory's key starts with it", () => {
    expect(evQueryKeyPrefix).toEqual(["ev"])
    for (const { build } of factoryCases) {
      const key = build().queryKey as readonly unknown[]
      expect(key.slice(0, evQueryKeyPrefix.length)).toEqual(Array.from(evQueryKeyPrefix))
    }
  })
})

// -- Static type checks (compile-time only, no runtime cost) ----------------

describe("type exports", () => {
  it("StationSummary has the 11 REQ-6 fields", () => {
    expectTypeOf<StationSummary>().toEqualTypeOf<{
      id: number
      site_id: string
      operator_name: string | null
      address: string | null
      municipality: string | null
      county: string | null
      latitude: number | null
      longitude: number | null
      connector_count: number
      available_count: number
      latest_status_observed_at: string | null
    }>()
  })

  it("StationDetail nests ConnectorDetail with recent_history", () => {
    expectTypeOf<StationDetail["connectors"]>().toEqualTypeOf<ConnectorDetail[]>()
    expectTypeOf<ConnectorDetail["recent_history"]>().toEqualTypeOf<RecentStatusItem[]>()
  })

  it("EvStatsSummary carries top_operators as EvTopOperator[]", () => {
    expectTypeOf<EvStatsSummary["top_operators"]>().toEqualTypeOf<EvTopOperator[]>()
  })

  it("bucket envelopes carry an items array of their dimension-keyed row type", () => {
    expectTypeOf<EvOperatorBucketResponse["items"]>().toEqualTypeOf<EvOperatorBucketRow[]>()
    expectTypeOf<EvMunicipalityBucketResponse["items"]>().toEqualTypeOf<EvMunicipalityBucketRow[]>()
    expectTypeOf<EvConnectorTypeBucketResponse["items"]>().toEqualTypeOf<
      EvConnectorTypeBucketRow[]
    >()
  })

  it("EvStationsListQuery is structural and accepts partial params", () => {
    const q: EvStationsListQuery = {}
    expect(q).toEqual({})
  })
})
