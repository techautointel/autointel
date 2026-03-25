import { afterEach, describe, expect, it, vi } from "vitest"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"
import {
  dataTableQueryOptions,
  type Page,
  PAGE_SIZE,
  searchFromTableQuery,
  tableQueryFromSearch,
  tableSearchSchema,
  TableNetworkError,
  type TableQuery,
  type TableSearch,
  TableUnauthorizedError,
} from "./table"

afterEach(() => {
  vi.restoreAllMocks()
})

interface FixtureRow {
  id: string
  name: string
}

describe("PAGE_SIZE", () => {
  it("equals 25 (REQ-6: page-size fixed at 25 in v1)", () => {
    expect(PAGE_SIZE).toBe(25)
  })
})

describe("Page<TRow> envelope type", () => {
  it("describes the wire envelope with snake_case page_size to match the backend", () => {
    // Compile-time + runtime smoke: a literal of the Page<TRow> shape
    // type-checks with the exact four keys (REQ-2). Mirrors backend
    // `app.core.pagination.Page` field names byte-exact.
    const sample: Page<FixtureRow> = {
      items: [{ id: "1", name: "BMW" }],
      total: 1,
      page: 1,
      page_size: 25,
    }
    expect(sample.items).toHaveLength(1)
    expect(sample.page_size).toBe(25)
  })
})

describe("tableQueryFromSearch()", () => {
  it("returns the canonical defaults for an empty search object", () => {
    expect(tableQueryFromSearch({})).toEqual({
      page: 1,
      pageSize: 25,
      sort: undefined,
      search: undefined,
      filters: {},
    })
  })

  it("translates filter_<col> URL keys to filters[<col>] (REQ-11)", () => {
    const search: TableSearch = {
      page: 3,
      sort: "-name",
      search: "BMW",
      filter_region: "Vilnius",
    }

    expect(tableQueryFromSearch(search)).toEqual({
      page: 3,
      pageSize: 25,
      sort: "-name",
      search: "BMW",
      filters: { region: "Vilnius" },
    })
  })

  it("collects multiple filter_<col> keys into the filters map", () => {
    const search: TableSearch = {
      filter_region: "Vilnius",
      filter_brand: "BMW",
    }

    const q = tableQueryFromSearch(search)
    expect(q.filters).toEqual({ region: "Vilnius", brand: "BMW" })
  })
})

describe("searchFromTableQuery()", () => {
  it("translates filters[<col>] back to filter_<col> and OMITS pageSize (fixed)", () => {
    const query: TableQuery = {
      page: 3,
      pageSize: 25,
      sort: "-name",
      search: "BMW",
      filters: { region: "Vilnius", brand: "BMW" },
    }

    const search = searchFromTableQuery(query)
    expect(search).toEqual({
      page: 3,
      sort: "-name",
      search: "BMW",
      filter_region: "Vilnius",
      filter_brand: "BMW",
    })
    // Defensive: pageSize is fixed at PAGE_SIZE; URL stays clean.
    expect((search as Record<string, unknown>).pageSize).toBeUndefined()
    expect((search as Record<string, unknown>).page_size).toBeUndefined()
  })

  it("round-trips: searchFromTableQuery(tableQueryFromSearch(s)) deep-equals s", () => {
    const original: TableSearch = {
      page: 7,
      sort: "name",
      search: "foo",
      filter_region: "Kaunas",
      filter_brand: "Audi",
    }

    const out = searchFromTableQuery(tableQueryFromSearch(original))
    expect(out).toEqual(original)
  })
})

describe("dataTableQueryOptions()", () => {
  it("queryFn fetches the canonical wire URL with credentials: include (REQ-5)", async () => {
    const payload = { items: [], total: 0, page: 2, page_size: 25 }
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(payload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: {
        page: 2,
        pageSize: 25,
        search: "BMW",
        filters: { region: "Vilnius" },
        sort: "-name",
      },
      queryKey: ["vehicles"],
    })

    expect(opts.queryKey).toEqual(["vehicles"])
    expect(typeof opts.queryFn).toBe("function")

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe(
      "/api/v1/vehicles?page=2&page_size=25&sort=-name&search=BMW&filter[region]=Vilnius",
    )
    expect(init?.credentials).toBe("include")
    const headers = new Headers(init?.headers)
    expect(headers.get("Accept")).toBe("application/json")
  })

  it("OMITS the search param when search is an empty string", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, search: "", filters: {} },
      queryKey: ["vehicles"],
    })

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [url] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/vehicles?page=1&page_size=25")
    expect(String(url)).not.toContain("search=")
  })

  it("OMITS the search param when search is undefined", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, filters: {} },
      queryKey: ["vehicles"],
    })

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [url] = fetchSpy.mock.calls[0]
    expect(String(url)).not.toContain("search=")
  })

  it("emits zero filter[...] params for an empty filters object", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, filters: {} },
      queryKey: ["vehicles"],
    })

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [url] = fetchSpy.mock.calls[0]
    expect(String(url)).not.toContain("filter[")
  })

  it("composes multiple filter[...] params (REQ-9)", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: {
        page: 1,
        pageSize: 25,
        filters: { region: "Vilnius", brand: "BMW" },
      },
      queryKey: ["vehicles"],
    })

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    const [url] = fetchSpy.mock.calls[0]
    const urlString = String(url)
    expect(urlString).toContain("filter[region]=Vilnius")
    expect(urlString).toContain("filter[brand]=BMW")
  })

  it("queryFn throws TableUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, filters: {} },
      queryKey: ["vehicles"],
    })

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(TableUnauthorizedError)
    // Shared 401 token: also instance of AuthUnauthorizedError.
    const fetchSpy2 = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
    await expect(fn({} as never)).rejects.toBeInstanceOf(AuthUnauthorizedError)
    expect(fetchSpy2).toHaveBeenCalled()
  })

  it("queryFn throws TableNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, filters: {} },
      queryKey: ["vehicles"],
    })

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await expect(fn({} as never)).rejects.toBeInstanceOf(TableNetworkError)
    // TableNetworkError extends AuthNetworkError so callers can assert either.
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))
    await expect(fn({} as never)).rejects.toBeInstanceOf(AuthNetworkError)
  })

  it("retry option does not retry on TableUnauthorizedError (terminal 401)", () => {
    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, filters: {} },
      queryKey: ["vehicles"],
    })
    expect(opts.retry).toBeDefined()
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new TableUnauthorizedError())).toBe(false)
    } else {
      expect(opts.retry).toBe(false)
    }
  })

  it("retry option caps non-401 transient errors at 3 retries (mirrors lib/auth.ts)", () => {
    // The follow-up fix: previously `retry` returned `true` indefinitely for any
    // non-401 error, which would loop forever on a flaky `TableNetworkError`.
    // Now: capped at `failureCount < 3`, matching `lib/auth.ts` / `lib/settings.ts`.
    const opts = dataTableQueryOptions<FixtureRow>({
      endpoint: "/api/v1/vehicles",
      query: { page: 1, pageSize: 25, filters: {} },
      queryKey: ["vehicles"],
    })
    expect(opts.retry).toBeDefined()
    if (typeof opts.retry !== "function") {
      throw new Error("expected opts.retry to be a function predicate, not a boolean")
    }
    const retryFn = opts.retry as (failureCount: number, error: Error) => boolean

    // Transient error allows retries below the cap.
    expect(retryFn(0, new TableNetworkError("boom"))).toBe(true)
    expect(retryFn(2, new TableNetworkError("boom"))).toBe(true)
    // At/above the cap, no further retries.
    expect(retryFn(3, new TableNetworkError("boom"))).toBe(false)
    expect(retryFn(4, new TableNetworkError("boom"))).toBe(false)
    // Plain Error (any non-`TableUnauthorizedError`) follows the same cap.
    expect(retryFn(2, new Error("boom"))).toBe(true)
    expect(retryFn(3, new Error("boom"))).toBe(false)
    // 401 token still terminal at any failureCount (existing behaviour preserved).
    expect(retryFn(0, new TableUnauthorizedError())).toBe(false)
    expect(retryFn(2, new TableUnauthorizedError())).toBe(false)
  })
})

describe("tableSearchSchema()", () => {
  it("returns a validateSearch callable that preserves the typed shape unchanged for known keys", () => {
    const validate = tableSearchSchema(["region", "brand"])
    const input: Record<string, unknown> = {
      page: 3,
      sort: "-name",
      search: "BMW",
      filter_region: "Vilnius",
      filter_brand: "BMW",
    }

    const out = validate(input)
    expect(out).toEqual({
      page: 3,
      sort: "-name",
      search: "BMW",
      filter_region: "Vilnius",
      filter_brand: "BMW",
    })
  })

  it("strips unknown keys (and unknown filter_<col> keys not in the column list)", () => {
    const validate = tableSearchSchema(["region"])
    const input: Record<string, unknown> = {
      page: 1,
      somethingElse: "ignored",
      filter_region: "Vilnius",
      filter_country: "lt", // not in filterableColumns -> stripped
    }

    const out = validate(input) as Record<string, unknown>
    expect(out.page).toBe(1)
    expect(out.filter_region).toBe("Vilnius")
    expect(out.filter_country).toBeUndefined()
    expect(out.somethingElse).toBeUndefined()
  })

  it("returns an empty object when the input has no known keys", () => {
    const validate = tableSearchSchema(["region"])
    const out = validate({}) as Record<string, unknown>
    expect(out).toEqual({})
  })
})
