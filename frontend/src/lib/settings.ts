// Hand-rolled fetch carve-out for the user-settings endpoints.
//
// Mirrors the structure + comment style of `lib/auth.ts`. The route uses a
// session cookie (`credentials: "include"`) and a tiny JSON contract:
//
//   GET   /api/v1/settings/me   -> 200 SettingsRead          | 401
//   PATCH /api/v1/settings/me   -> 200 SettingsRead (echo)   | 401 | 422
//
// The 401 token is shared with the rest of the auth surface: we re-export
// `AuthUnauthorizedError` from `lib/auth.ts` under the local alias
// `SettingsUnauthorizedError` so route guards / react-query retry predicates
// can treat any 401 uniformly (single `instanceof` check covers both
// `/users/me` and `/settings/me`). See `docs/specs/settings-foundation/design.md`.

import { queryOptions } from "@tanstack/react-query"

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"

export interface SettingsBlob {
  version: number
  [key: string]: unknown
}

export interface SettingsRead {
  settings: SettingsBlob
  // ISO-8601 timestamp from the backend (`SettingsRead.updated_at`).
  updated_at: string
}

export interface SettingsUpdate {
  settings: SettingsBlob
}

// Shared 401 token — same class object as `AuthUnauthorizedError`.
// Tests can assert `instanceof SettingsUnauthorizedError` *or*
// `instanceof AuthUnauthorizedError` and both pass.
export const SettingsUnauthorizedError = AuthUnauthorizedError
export type SettingsUnauthorizedError = AuthUnauthorizedError

// Network errors mirror the auth-side wrapper so callers don't have to
// import from two places. Concrete class re-export keeps the type relation.
export class SettingsNetworkError extends AuthNetworkError {
  constructor(message = "Network error.") {
    super(message)
    this.name = "SettingsNetworkError"
  }
}

export async function fetchSettings(): Promise<SettingsRead> {
  let response: Response
  try {
    response = await fetch("/api/v1/settings/me", {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
    })
  } catch (cause) {
    throw new SettingsNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as SettingsRead
  }
  if (response.status === 401) throw new SettingsUnauthorizedError()

  throw new Error(`Unexpected /settings/me GET response status: ${response.status}`)
}

export async function updateSettings(body: SettingsUpdate): Promise<SettingsRead> {
  let response: Response
  try {
    response = await fetch("/api/v1/settings/me", {
      method: "PATCH",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(body),
    })
  } catch (cause) {
    throw new SettingsNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 200) {
    return (await response.json()) as SettingsRead
  }
  if (response.status === 401) throw new SettingsUnauthorizedError()
  if (response.status === 422) {
    // Validation failure — surface the FastAPI detail when present so callers
    // can distinguish "missing version" from "missing settings".
    let detail: unknown = undefined
    try {
      detail = await response.json()
    } catch {
      // body wasn't JSON; fall through with detail = undefined
    }
    const err = new Error(
      `Settings PATCH validation error: ${
        detail && typeof detail === "object" ? JSON.stringify(detail) : "422"
      }`,
    )
    err.name = "SettingsValidationError"
    throw err
  }

  throw new Error(`Unexpected /settings/me PATCH response status: ${response.status}`)
}

// Canonical react-query cache key for the signed-in user's settings blob.
// Exported so the page, mutations, and tests target the same cache slot.
export const settingsQueryKey = ["settings", "me"] as const

// staleTime=30s mirrors `currentUserQueryOptions` so route navigation doesn't
// re-issue `/settings/me` on every mount; the page's mutation invalidates
// this key explicitly to force a refetch.
export function settingsQueryOptions() {
  return queryOptions<SettingsRead, Error>({
    queryKey: settingsQueryKey as unknown as string[],
    queryFn: fetchSettings,
    staleTime: 30_000,
    // 401 is terminal — don't loop the layout guard.
    retry: (_failureCount, error) => !(error instanceof SettingsUnauthorizedError),
  })
}
