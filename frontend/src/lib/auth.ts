// Hand-rolled fetch carve-out for the auth endpoints.
//
// The generated client at `frontend/src/client/` posts via axios with
// `withCredentials: false` and serializes login as multipart FormData. The
// AUTH-1 spec (REQ-2 acceptance) requires the request body be the exact
// `application/x-www-form-urlencoded` string `username=...&password=...`
// and tests assert that shape via `vi.spyOn(global, "fetch")`. Neither matches
// the generated transport. The spec explicitly authorizes a hand-rolled
// `fetch` here when "the generated client cannot represent it ergonomically".
//
// Scope of the carve-out: only `/api/v1/auth/login`, `/api/v1/auth/logout`,
// `/api/v1/users/me` (GET + PATCH for password change). All other endpoints
// continue to use the generated client. If a future regen emits
// `URLSearchParams` for urlencoded forms, delete `login()` here and switch to
// the generated `AuthService` method.
// See `docs/specs/auth-1-frontend-login/design.md` (Risks) for context.

import { queryOptions } from "@tanstack/react-query"

import type { UserRead } from "@/client"

export type CurrentUser = UserRead

export interface LoginCredentials {
  email: string
  password: string
}

export class AuthBadCredentialsError extends Error {
  readonly status = 400
  constructor(message = "Invalid email or password.") {
    super(message)
    this.name = "AuthBadCredentialsError"
  }
}

export class AuthRateLimitedError extends Error {
  readonly status = 429
  constructor(public readonly retryAfterSeconds: number | null) {
    super("Too many attempts.")
    this.name = "AuthRateLimitedError"
  }
}

export class AuthUnauthorizedError extends Error {
  readonly status = 401
  constructor(message = "Unauthorized.") {
    super(message)
    this.name = "AuthUnauthorizedError"
  }
}

export class AuthNetworkError extends Error {
  constructor(message = "Network error.") {
    super(message)
    this.name = "AuthNetworkError"
  }
}

export class AuthInvalidPasswordError extends Error {
  readonly status = 400
  constructor(public readonly reason: string | null = null) {
    super(reason ?? "Invalid password.")
    this.name = "AuthInvalidPasswordError"
  }
}

function parseRetryAfter(headerValue: string | null): number | null {
  if (headerValue === null) return null
  const trimmed = headerValue.trim()
  if (trimmed === "") return null
  // Base-10 integer parse; non-numeric (incl. HTTP-date forms) -> null.
  if (!/^\d+$/.test(trimmed)) return null
  const n = parseInt(trimmed, 10)
  return Number.isNaN(n) ? null : n
}

export async function login({ email, password }: LoginCredentials): Promise<void> {
  const body = new URLSearchParams()
  body.set("username", email)
  body.set("password", password)

  let response: Response
  try {
    response = await fetch("/api/v1/auth/login", {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: body.toString(),
      credentials: "include",
    })
  } catch (cause) {
    throw new AuthNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 204) return

  if (response.status === 400) throw new AuthBadCredentialsError()
  if (response.status === 401) throw new AuthUnauthorizedError()
  if (response.status === 429) {
    throw new AuthRateLimitedError(parseRetryAfter(response.headers.get("Retry-After")))
  }

  throw new Error(`Unexpected login response status: ${response.status}`)
}

export async function logout(): Promise<void> {
  let response: Response
  try {
    response = await fetch("/api/v1/auth/logout", {
      method: "POST",
      credentials: "include",
    })
  } catch (cause) {
    throw new AuthNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 204) return
  if (response.status === 401) throw new AuthUnauthorizedError()

  throw new Error(`Unexpected logout response status: ${response.status}`)
}

export async function fetchCurrentUser(): Promise<CurrentUser> {
  let response: Response
  try {
    response = await fetch("/api/v1/users/me", {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
    })
  } catch (cause) {
    throw new AuthNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as CurrentUser
  }
  if (response.status === 401) throw new AuthUnauthorizedError()

  throw new Error(`Unexpected /users/me response status: ${response.status}`)
}

export async function changePassword(newPassword: string): Promise<void> {
  let response: Response
  try {
    response = await fetch("/api/v1/users/me", {
      method: "PATCH",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ password: newPassword }),
    })
  } catch (cause) {
    throw new AuthNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) return
  if (response.status === 401) throw new AuthUnauthorizedError()
  if (response.status === 400) {
    let reason: string | null = null
    try {
      const detail = (await response.json()) as { detail?: unknown }
      if (typeof detail.detail === "string") reason = detail.detail
      else if (
        detail.detail !== null &&
        typeof detail.detail === "object" &&
        "reason" in (detail.detail as Record<string, unknown>)
      ) {
        const r = (detail.detail as Record<string, unknown>).reason
        if (typeof r === "string") reason = r
      }
    } catch {
      // body not JSON — fall through with reason = null
    }
    throw new AuthInvalidPasswordError(reason)
  }

  throw new Error(`Unexpected /users/me PATCH response status: ${response.status}`)
}

// Canonical react-query cache key for the signed-in user. Exported so route
// guards, hooks, and tests target the same cache slot.
export const currentUserQueryKey = ["currentUser"] as const

// staleTime=30s prevents `beforeLoad` route guards from hammering /users/me on
// every navigation; design.md Risks documents this choice.
export function currentUserQueryOptions() {
  return queryOptions<CurrentUser, Error>({
    queryKey: currentUserQueryKey as unknown as string[],
    queryFn: fetchCurrentUser,
    staleTime: 30_000,
    // 401 is terminal — react-query must not loop the guard. Any other error
    // (network, 5xx) keeps default react-query retry semantics off here too,
    // since the layout guard treats failures as "redirect to login".
    retry: (_failureCount, error) => !(error instanceof AuthUnauthorizedError),
  })
}
