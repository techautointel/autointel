import { afterEach, describe, expect, it, vi } from "vitest"

import {
  AuthBadCredentialsError,
  AuthNetworkError,
  AuthRateLimitedError,
  AuthUnauthorizedError,
  currentUserQueryKey,
  currentUserQueryOptions,
  fetchCurrentUser,
  login,
  logout,
} from "./auth"

afterEach(() => {
  vi.restoreAllMocks()
})

describe("login()", () => {
  it("POSTs urlencoded credentials to /api/v1/auth/login with credentials: include", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 204 }))

    const result = await login({ email: "u@x.lt", password: "secret" })

    expect(result).toBeUndefined()
    expect(fetchSpy).toHaveBeenCalledTimes(1)

    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/auth/login")
    expect(init?.method).toBe("POST")
    expect(init?.credentials).toBe("include")

    const headers = new Headers(init?.headers)
    expect(headers.get("Content-Type")).toBe("application/x-www-form-urlencoded")

    expect(init?.body).toBe("username=u%40x.lt&password=secret")
  })

  it("throws AuthBadCredentialsError on 400", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 400 }))

    await expect(login({ email: "u@x.lt", password: "wrong" })).rejects.toBeInstanceOf(
      AuthBadCredentialsError,
    )
  })

  it("throws AuthRateLimitedError with parsed retryAfterSeconds on 429 with Retry-After", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(null, {
        status: 429,
        headers: { "Retry-After": "30" },
      }),
    )

    let caught: unknown
    try {
      await login({ email: "u@x.lt", password: "secret" })
    } catch (e) {
      caught = e
    }
    expect(caught).toBeInstanceOf(AuthRateLimitedError)
    expect((caught as AuthRateLimitedError).retryAfterSeconds).toBe(30)
  })

  it("throws AuthRateLimitedError with retryAfterSeconds null on 429 without Retry-After", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 429 }))

    let caught: unknown
    try {
      await login({ email: "u@x.lt", password: "secret" })
    } catch (e) {
      caught = e
    }
    expect(caught).toBeInstanceOf(AuthRateLimitedError)
    expect((caught as AuthRateLimitedError).retryAfterSeconds).toBeNull()
  })

  it("throws AuthRateLimitedError with retryAfterSeconds null on 429 with non-numeric Retry-After", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(null, {
        status: 429,
        headers: { "Retry-After": "soon" },
      }),
    )

    let caught: unknown
    try {
      await login({ email: "u@x.lt", password: "secret" })
    } catch (e) {
      caught = e
    }
    expect(caught).toBeInstanceOf(AuthRateLimitedError)
    expect((caught as AuthRateLimitedError).retryAfterSeconds).toBeNull()
  })

  it("throws AuthNetworkError when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("net"))

    await expect(login({ email: "u@x.lt", password: "secret" })).rejects.toBeInstanceOf(
      AuthNetworkError,
    )
  })
})

describe("error classes", () => {
  it("AuthUnauthorizedError is constructible and an Error", () => {
    const e = new AuthUnauthorizedError()
    expect(e).toBeInstanceOf(Error)
    expect(e).toBeInstanceOf(AuthUnauthorizedError)
  })
})

describe("logout()", () => {
  it("POSTs to /api/v1/auth/logout with credentials: include and resolves on 204", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 204 }))

    const result = await logout()

    expect(result).toBeUndefined()
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/auth/logout")
    expect(init?.method).toBe("POST")
    expect(init?.credentials).toBe("include")
  })

  it("throws AuthUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(logout()).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })
})

describe("fetchCurrentUser()", () => {
  it("GETs /api/v1/users/me with credentials: include and returns parsed UserRead on 200", async () => {
    const user = {
      id: "u1",
      email: "alice@example.com",
      is_active: true,
      is_superuser: false,
      is_verified: true,
      created_at: "2026-04-25T00:00:00Z",
    }
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(user), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )

    const result = await fetchCurrentUser()

    expect(result).toEqual(user)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe("/api/v1/users/me")
    expect(init?.method ?? "GET").toBe("GET")
    expect(init?.credentials).toBe("include")
  })

  it("throws AuthUnauthorizedError on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    await expect(fetchCurrentUser()).rejects.toBeInstanceOf(AuthUnauthorizedError)
  })
})

describe("currentUserQueryOptions()", () => {
  it('returns { queryKey: ["currentUser"], staleTime: 30_000, queryFn: fetchCurrentUser, retry: false on AuthUnauthorizedError }', () => {
    const opts = currentUserQueryOptions()

    expect(opts.queryKey).toEqual(["currentUser"])
    expect(currentUserQueryKey).toEqual(["currentUser"])
    expect(opts.staleTime).toBe(30_000)
    expect(typeof opts.queryFn).toBe("function")

    // queryFn should call fetchCurrentUser; we verify it issues the /users/me request.
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: "u1",
          email: "a@x.lt",
          is_active: true,
          is_superuser: false,
          is_verified: true,
          created_at: "2026-04-25T00:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    )
    // Invoke queryFn the same way react-query would (with a context arg).
    const fn = opts.queryFn as (...args: unknown[]) => Promise<unknown>
    return fn({} as never).then(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/v1/users/me",
        expect.objectContaining({ credentials: "include" }),
      )
    })
  })

  it("retry option does not retry on AuthUnauthorizedError", () => {
    const opts = currentUserQueryOptions()
    expect(opts.retry).toBeDefined()
    // retry can be a boolean or a function (failureCount, error) => boolean
    if (typeof opts.retry === "function") {
      const retryFn = opts.retry as (failureCount: number, error: Error) => boolean
      expect(retryFn(0, new AuthUnauthorizedError())).toBe(false)
    } else {
      expect(opts.retry).toBe(false)
    }
  })
})
