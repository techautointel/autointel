// Tests for `lib/fleet.ts` — the hand-rolled fetch + react-query
// `queryOptions` factory for the Fleet Database POST /vehicles/query
// endpoint (fleet-database REQ-5).
//
// Mirrors the assertion style of `lib/dashboard.test.ts`:
// `vi.spyOn(globalThis, "fetch")` + `restoreAllMocks` afterEach.
//
// Coverage:
//   1. `fleetQueryOptions(...)` returns useQuery-compatible options whose
//      `queryKey` is the stable shape `["vehicles", "query", spec,
//      aggregations, page, sort]` (+ `snapshot_date` when provided).
//   2. Identical filter spec inputs across two calls produce DEEP-EQUAL
//      queryKey arrays (cache-hit per REQ-5 acceptance — react-query hashes
//      the key, deep-equal is sufficient).
//   3. Different filter specs produce different queryKey shapes (no false
//      cache hits).
//   4. Retry predicate excludes 401 (`FleetUnauthorizedError`) — mirrors
//      `lib/dashboard.ts`. Also excludes 404 (`FleetEmptyError`).
//   5. POST body codec — mocks fetch, invokes the queryFn, asserts the
//      request body JSON matches the expected `VehiclesQueryRequest` shape
//      (snake_case keys, structured filters with the `"in"` JSON alias
//      intact, aggregations array).
//   6. Public type-surface smoke checks (`expectTypeOf`).

import { afterEach, describe, expect, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import {
  type ApskritisAggregateRow,
  type FilterSpec,
  fleetQueryOptions,
  FleetEmptyError,
  FleetNetworkError,
  FleetUnauthorizedError,
  type FuelAggregateRow,
  type MarkeAggregateRow,
  type VehicleRow,
  type VehiclesQueryResponse,
} from "./fleet"

afterEach(() => {
  vi.restoreAllMocks()
})

// -- Sample payloads --------------------------------------------------------

const SAMPLE_RESPONSE: VehiclesQueryResponse = {
  snapshot_date: "2026-01-01",
  applied_filters: { marke: { in: ["BMW"] } },
  total: 7,
  aggregations: {
    total: 7,
    by_marke_top_20: [{ marke: "BMW", count: 7 }],
  },
  items: [
    {
      marke: "BMW",
      komercinis_pav: "M3",
      gamybos_metai: 2024,
      kategorija_klase_code: "M1",
      kategorija_klase_description_en: "Passenger car",
      fuel_category: "petrol",
      fuel_category_description_en: "Petrol",
      rida: 12345,
      galia: 250,
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius",
      dae_statusas_code: "T",
      // polish-data-quality T08/T09 — new derived columns. Type-level
      // backfill only (no behavioral assertion in this file).
      production_year_derived: 2024,
      vehicle_age_years_source: "gamybos_metai",
      // polish-fleet-database REQ-4 — 3 new row-projection fields.
      kilmes_salis: "DEU",
      keb_pavadinimas: "Sedan",
      vehicle_age_years: 2,
    },
  ],
  page: 1,
  page_size: 25,
  total_pages: 1,
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  })
}

// -- queryKey stability tests (REQ-5 acceptance) ----------------------------

describe("fleetQueryOptions() — queryKey shape + stability", () => {
  it("returns the canonical 6-element queryKey shape when snapshot_date is omitted", () => {
    const spec: FilterSpec = {}
    const opts = fleetQueryOptions(spec, [], 1, "-gamybos_metai")
    expect(opts.queryKey).toEqual(["vehicles", "query", spec, [], 1, "-gamybos_metai"])
  })

  it("appends snapshot_date as the 7th element when provided", () => {
    const spec: FilterSpec = {}
    const opts = fleetQueryOptions(spec, ["total"], 2, "gamybos_metai", "2026-01-01")
    expect(opts.queryKey).toEqual([
      "vehicles",
      "query",
      spec,
      ["total"],
      2,
      "gamybos_metai",
      "2026-01-01",
    ])
  })

  it("two calls with deep-equal inputs produce deep-equal queryKey arrays (cache-hit)", () => {
    const a = fleetQueryOptions(
      { marke: { in: ["BMW", "AUDI"] }, gamybos_metai: { gte: 2020, lte: 2026 } },
      ["total", "by_marke_top_20"],
      1,
      "-gamybos_metai",
    )
    const b = fleetQueryOptions(
      { marke: { in: ["BMW", "AUDI"] }, gamybos_metai: { gte: 2020, lte: 2026 } },
      ["total", "by_marke_top_20"],
      1,
      "-gamybos_metai",
    )
    // Deep-equal — react-query's queryKey hash is structural so this is
    // sufficient to drive a cache HIT. Reference-equality NOT required.
    expect(a.queryKey).toEqual(b.queryKey)
  })

  it("different filter specs produce different queryKey arrays (no false cache hits)", () => {
    const a = fleetQueryOptions({ marke: { in: ["BMW"] } }, [], 1, "-gamybos_metai")
    const b = fleetQueryOptions({ marke: { in: ["AUDI"] } }, [], 1, "-gamybos_metai")
    expect(a.queryKey).not.toEqual(b.queryKey)
  })

  it("different aggregations lists produce different queryKey arrays", () => {
    const a = fleetQueryOptions({}, ["total"], 1, "-gamybos_metai")
    const b = fleetQueryOptions({}, ["total", "by_marke_top_20"], 1, "-gamybos_metai")
    expect(a.queryKey).not.toEqual(b.queryKey)
  })

  it("different page numbers produce different queryKey arrays", () => {
    const a = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const b = fleetQueryOptions({}, [], 2, "-gamybos_metai")
    expect(a.queryKey).not.toEqual(b.queryKey)
  })

  it("different sort strings produce different queryKey arrays", () => {
    const a = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const b = fleetQueryOptions({}, [], 1, "gamybos_metai")
    expect(a.queryKey).not.toEqual(b.queryKey)
  })

  it("queryKey starts with the prefix ['vehicles', 'query']", () => {
    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const key = opts.queryKey as readonly unknown[]
    expect(key.slice(0, 2)).toEqual(["vehicles", "query"])
  })
})

// -- Retry predicate (mirrors dashboard) ------------------------------------

describe("fleetQueryOptions() — retry predicate", () => {
  it("does NOT retry on FleetUnauthorizedError (401 — layout guard handles redirect)", () => {
    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    expect(opts.retry).toBeDefined()
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new FleetUnauthorizedError())).toBe(false)
      expect(retryFn(2, new FleetUnauthorizedError())).toBe(false)
    } else {
      expect(opts.retry).toBe(false)
    }
  })

  it("does NOT retry on FleetEmptyError (404 — empty-DB sentinel)", () => {
    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new FleetEmptyError())).toBe(false)
    }
  })

  it("DOES retry on a generic transient error (capped at 3)", () => {
    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new Error("boom"))).toBe(true)
      expect(retryFn(2, new Error("boom"))).toBe(true)
      expect(retryFn(3, new Error("boom"))).toBe(false)
    }
  })
})

// -- POST body codec --------------------------------------------------------

describe("fleetQueryOptions() — queryFn POSTs the expected body", () => {
  it("POSTs to /api/v1/vehicles/query with credentials: include + JSON content-type", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse(SAMPLE_RESPONSE))

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/vehicles/query")
    expect(init?.method).toBe("POST")
    expect(init?.credentials).toBe("include")
    const headers = new Headers(init?.headers)
    expect(headers.get("Accept")).toBe("application/json")
    expect(headers.get("Content-Type")).toBe("application/json")
  })

  it("POSTs the canonical VehiclesQueryRequest body (snake_case keys, structured filters)", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse(SAMPLE_RESPONSE))

    const spec: FilterSpec = {
      marke: { in: ["BMW", "AUDI"] },
      gamybos_metai: { gte: 2020, lte: 2026 },
    }
    const opts = fleetQueryOptions(spec, ["total", "by_marke_top_20"], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [, init] = fetchSpy.mock.calls[0]
    expect(typeof init?.body).toBe("string")
    const parsed = JSON.parse(init?.body as string) as Record<string, unknown>
    expect(parsed).toEqual({
      filters: {
        marke: { in: ["BMW", "AUDI"] },
        gamybos_metai: { gte: 2020, lte: 2026 },
      },
      aggregations: ["total", "by_marke_top_20"],
      page: 1,
      page_size: 25,
      sort: "-gamybos_metai",
    })
    // Critical: the JSON wire key for the InFilter operator is "in"
    // (a TS reserved word) — never "in_". This pin protects the
    // backend's Pydantic alias from a frontend-side rename drift.
    const filters = parsed.filters as Record<string, Record<string, unknown>>
    expect(Object.keys(filters.marke)).toEqual(["in"])
    expect("in_" in filters.marke).toBe(false)
  })

  it("includes snapshot_date in the request body when provided", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse(SAMPLE_RESPONSE))

    const opts = fleetQueryOptions(
      { dae_statusas_code: { eq: "T" } },
      ["by_apskritis"],
      3,
      "gamybos_metai",
      "2026-01-01",
    )
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [, init] = fetchSpy.mock.calls[0]
    const parsed = JSON.parse(init?.body as string) as Record<string, unknown>
    expect(parsed).toEqual({
      snapshot_date: "2026-01-01",
      filters: { dae_statusas_code: { eq: "T" } },
      aggregations: ["by_apskritis"],
      page: 3,
      page_size: 25,
      sort: "gamybos_metai",
    })
  })

  it("omits snapshot_date from the body when not provided (no null literal)", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse(SAMPLE_RESPONSE))

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [, init] = fetchSpy.mock.calls[0]
    const parsed = JSON.parse(init?.body as string) as Record<string, unknown>
    expect("snapshot_date" in parsed).toBe(false)
  })

  it("returns the parsed VehiclesQueryResponse on 200", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse(SAMPLE_RESPONSE))

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<VehiclesQueryResponse>
    const result = await fn({} as never)
    expect(result).toEqual(SAMPLE_RESPONSE)
  })
})

// -- Error mapping (mirrors dashboard) --------------------------------------

describe("fleetQueryOptions() — error mapping", () => {
  it("throws FleetUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(FleetUnauthorizedError)
  })

  it("FleetUnauthorizedError IS the AuthUnauthorizedError class (shared 401 token)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws FleetEmptyError on 404", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ detail: "no snapshots ingested yet" }, 404),
    )

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(FleetEmptyError)
  })

  it("throws FleetNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    const err = await fn({} as never).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(FleetNetworkError)
    expect(err).toBeInstanceOf(AuthNetworkError)
  })
})

// -- Error class surface ----------------------------------------------------

describe("error classes", () => {
  it("FleetEmptyError is constructible and an Error", () => {
    const e = new FleetEmptyError()
    expect(e).toBeInstanceOf(Error)
    expect(e).toBeInstanceOf(FleetEmptyError)
    expect(e.name).toBe("FleetEmptyError")
  })

  it("FleetNetworkError extends AuthNetworkError", () => {
    const e = new FleetNetworkError()
    expect(e).toBeInstanceOf(Error)
    expect(e).toBeInstanceOf(AuthNetworkError)
    expect(e).toBeInstanceOf(FleetNetworkError)
    expect(e.name).toBe("FleetNetworkError")
  })

  it("FleetUnauthorizedError IS AuthUnauthorizedError (shared class object)", () => {
    expect(FleetUnauthorizedError).toBe(AuthUnauthorizedError)
  })
})

// -- Public type surface ----------------------------------------------------

describe("public type surface", () => {
  it("type interfaces match the documented snake_case wire shape", () => {
    // Compile-time pins — these literals also document the wire shape
    // T06+ codec helpers consume.
    const filterSpec: FilterSpec = {
      marke: { in: ["BMW"] },
      komercinis_pav: { contains: "M3" },
      gamybos_metai: { gte: 2020, lte: 2026 },
      dae_statusas_code: { eq: "T" },
      vald_tipas_code: { in: ["Fizinis"] },
      pirm_reg_data_lt: { gte: "2024-01-01", lte: "2026-04-01" },
    }
    const row: VehicleRow = {
      marke: "BMW",
      komercinis_pav: "M3",
      gamybos_metai: 2024,
      kategorija_klase_code: "M1",
      kategorija_klase_description_en: "Passenger car",
      fuel_category: "petrol",
      fuel_category_description_en: "Petrol",
      rida: 12345,
      galia: 250,
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius",
      dae_statusas_code: "T",
      production_year_derived: 2024,
      vehicle_age_years_source: "gamybos_metai",
      // polish-fleet-database REQ-4 — 3 new row-projection fields.
      kilmes_salis: "DEU",
      keb_pavadinimas: "Sedan",
      vehicle_age_years: 2,
    }
    const marke: MarkeAggregateRow = { marke: "BMW", count: 7 }
    const fuel: FuelAggregateRow = {
      fuel_category: "petrol",
      fuel_category_description_en: "Petrol",
      count: 7,
    }
    const apskritis: ApskritisAggregateRow = {
      apskritis_code: "VIL",
      apskritis_description_en: "Vilnius",
      count: 7,
    }

    expect(filterSpec.marke?.in).toEqual(["BMW"])
    expect(row.fuel_category_description_en).toBe("Petrol")
    expect(marke.marke).toBe("BMW")
    expect(fuel.fuel_category).toBe("petrol")
    expect(apskritis.apskritis_code).toBe("VIL")

    // queryFn return type pins to VehiclesQueryResponse — react-query
    // types `queryFn` as `QueryFunction<T> | undefined`, so the runtime
    // assertion is the load-bearing pin (the type-level pin would have
    // to peek through the Optional union; not worth the ceremony for a
    // smoke check).
    const opts = fleetQueryOptions({}, [], 1, "-gamybos_metai")
    expect(typeof opts.queryFn).toBe("function")
  })
})
