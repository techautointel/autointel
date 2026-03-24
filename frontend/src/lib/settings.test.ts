import { afterEach, describe, expect, it, vi } from "vitest"

import { AuthUnauthorizedError } from "./auth"
import {
  fetchSettings,
  settingsQueryKey,
  settingsQueryOptions,
  SettingsNetworkError,
  SettingsUnauthorizedError,
  updateSettings,
} from "./settings"

afterEach(() => {
  vi.restoreAllMocks()
})

describe("fetchSettings()", () => {
  it("GETs /api/v1/settings/me with credentials: include and returns parsed SettingsRead on 200", async () => {
    const payload = {
      settings: { version: 1 },
      updated_at: "2026-04-25T00:00:00Z",
    }
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(payload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const result = await fetchSettings()

    expect(result).toEqual(payload)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/settings/me")
    expect(init?.method ?? "GET").toBe("GET")
    expect(init?.credentials).toBe("include")
    const headers = new Headers(init?.headers)
    expect(headers.get("Accept")).toBe("application/json")
  })

  it("throws SettingsUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(fetchSettings()).rejects.toBeInstanceOf(SettingsUnauthorizedError)
  })

  it("SettingsUnauthorizedError IS the AuthUnauthorizedError class (shared 401 token)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(fetchSettings()).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })

  it("throws SettingsNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    await expect(fetchSettings()).rejects.toBeInstanceOf(SettingsNetworkError)
  })
})

describe("updateSettings()", () => {
  it("PATCHes /api/v1/settings/me with JSON body and returns parsed SettingsRead on 200", async () => {
    const reqBody = { settings: { version: 1, foo: "bar" } }
    const respBody = {
      settings: { version: 1, foo: "bar" },
      updated_at: "2026-04-25T00:00:00Z",
    }
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(respBody), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const result = await updateSettings(reqBody)

    expect(result).toEqual(respBody)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/settings/me")
    expect(init?.method).toBe("PATCH")
    expect(init?.credentials).toBe("include")
    const headers = new Headers(init?.headers)
    expect(headers.get("Content-Type")).toBe("application/json")
    expect(headers.get("Accept")).toBe("application/json")
    expect(init?.body).toBe(JSON.stringify(reqBody))
  })

  it("throws SettingsUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(updateSettings({ settings: { version: 1 } })).rejects.toBeInstanceOf(
      SettingsUnauthorizedError,
    )
  })

  it("throws an Error on 422 (validation failure)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "validation" }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
    )

    await expect(
      updateSettings({ settings: { foo: "bar" } as unknown as { version: number } }),
    ).rejects.toThrow()
  })

  it("throws SettingsNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    await expect(updateSettings({ settings: { version: 1 } })).rejects.toBeInstanceOf(
      SettingsNetworkError,
    )
  })
})

describe("settingsQueryOptions()", () => {
  it("returns queryOptions with key ['settings', 'me'], staleTime 30_000, fetchSettings as queryFn", () => {
    const opts = settingsQueryOptions()

    expect(opts.queryKey).toEqual(["settings", "me"])
    expect(settingsQueryKey).toEqual(["settings", "me"])
    expect(opts.staleTime).toBe(30_000)
    expect(typeof opts.queryFn).toBe("function")
  })

  it("queryFn issues the /api/v1/settings/me GET", async () => {
    const opts = settingsQueryOptions()
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ settings: { version: 1 }, updated_at: "2026-04-25T00:00:00Z" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )

    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    await fn({} as never)

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/v1/settings/me",
      expect.objectContaining({ credentials: "include" }),
    )
  })

  it("retry option does not retry on SettingsUnauthorizedError", () => {
    const opts = settingsQueryOptions()
    expect(opts.retry).toBeDefined()
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new SettingsUnauthorizedError())).toBe(false)
    } else {
      expect(opts.retry).toBe(false)
    }
  })
})
