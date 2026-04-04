# Spec: AUTH-1 Frontend Login + Protected Routes + Nav

> **Slug:** `auth-1-frontend-login`  **Priority:** P0  **Source:** `docs/features.md#auth-1-login--logout-p0`

## Summary

Ship the frontend half of AUTH-1: a login page, a TanStack Router protected-route guard, and an app-wide navbar showing the signed-in user's email and a logout button. The backend (login, logout, /users/me, cookie session, rate-limiting) was delivered in `auth-foundation` and is locked. This spec wires the React 18 + Chakra UI 3 + TanStack Router SPA against that surface so a user can sign in at `/login`, land on a placeholder dashboard at `/`, see their email in the navbar, and log out — the smallest clickable end-to-end vertical slice.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1**: WHEN an unauthenticated user navigates to any route under the authenticated layout (e.g. `/`, `/brands`, `/age`, `/fuel`, `/regions`, `/origins`, `/analytics`), THE SYSTEM SHALL redirect them to `/login` preserving the intended destination as a `redirect` search param.
  - **Acceptance**:
    - Visiting `/` while `GET /api/v1/users/me` returns 401 results in `window.location.pathname === "/login"` and `?redirect=%2F` in the URL.
    - Visiting `/brands` while unauthenticated results in `?redirect=%2Fbrands`.
    - The guard is implemented via TanStack Router `beforeLoad` (or equivalent loader) on the `_layout` route — not a per-page useEffect.

- **REQ-2**: WHEN an unauthenticated user submits the login form at `/login` with valid credentials, THE SYSTEM SHALL call `POST /api/v1/auth/login` with form-encoded `username` + `password`, and on a 204 response navigate to the `redirect` query param (or `/` when absent).
  - **Acceptance**:
    - The form uses Chakra `Field` primitives with plain `useState` for value and error tracking — no `react-hook-form` or other form library is added (zero new runtime deps).
    - In a vitest test with `vi.spyOn(global, "fetch")`, submitting `email=u@x.lt` + `password=secret` results in exactly one `fetch` call to `/api/v1/auth/login` with `Content-Type: application/x-www-form-urlencoded` and body `username=u%40x.lt&password=secret`, and `credentials: "include"`.
    - On 204 with `?redirect=%2Fbrands` in the URL, the router navigates to `/brands`.
    - On 204 with no `redirect` param, the router navigates to `/`.

- **REQ-3**: WHEN the login request returns HTTP 400 (bad credentials), THE SYSTEM SHALL display an inline error message `Invalid email or password.` beneath the form and keep the user on `/login`.
  - **Acceptance**:
    - On a 400 response, the rendered DOM contains text `Invalid email or password.` (queryable via `screen.getByText`).
    - The error element is styled in red (Chakra `color="red.500"` or equivalent semantic token) and has `role="alert"`.
    - No navigation occurs — the route remains `/login`.

- **REQ-4**: WHEN the login request returns HTTP 429 (rate-limited), THE SYSTEM SHALL display an inline error `Too many attempts — try again in {N} seconds.` using the `Retry-After` response header when present, and `Too many attempts — try again shortly.` when absent.
  - **Acceptance**:
    - On a 429 with header `Retry-After: 30`, the rendered DOM contains `Too many attempts — try again in 30 seconds.`.
    - On a 429 with no `Retry-After` header, the rendered DOM contains `Too many attempts — try again shortly.`.
    - The submit button is re-enabled after the response so the user is not permanently blocked client-side.

- **REQ-5**: WHEN an authenticated user is rendered inside the authenticated layout, THE SYSTEM SHALL render an app-wide navbar containing the user's email (from `GET /api/v1/users/me`) and a Logout button.
  - **Acceptance**:
    - With `/api/v1/users/me` mocked to return `{ id: "uuid", email: "alice@example.com", is_active: true, is_superuser: false }`, the rendered DOM contains text `alice@example.com`.
    - The navbar contains a button with accessible name matching `/log ?out/i`.
    - The navbar is rendered exactly once across the authenticated app (not per-page).

- **REQ-6**: WHEN an authenticated user clicks the Logout button, THE SYSTEM SHALL call `POST /api/v1/auth/logout`, invalidate any cached `/users/me` query, and navigate to `/login`.
  - **Acceptance**:
    - Clicking Logout produces exactly one `fetch` call to `/api/v1/auth/logout` with `method: "POST"` and `credentials: "include"`.
    - After the response resolves, `useQuery(['currentUser'])` (or equivalent key) is invalidated/removed so a subsequent route guard re-checks auth.
    - The router navigates to `/login`.

- **REQ-7**: WHEN an authenticated user navigates to `/login` directly, THE SYSTEM SHALL redirect them to `/` (no-op for already-signed-in users).
  - **Acceptance**:
    - With `/users/me` returning 200, visiting `/login` results in `window.location.pathname === "/"`.

- **REQ-8**: WHEN an authenticated user lands on `/`, THE SYSTEM SHALL render a placeholder dashboard greeting them by email.
  - **Acceptance**:
    - With `/users/me` returning `{ email: "alice@example.com", ... }`, the `/` route renders text matching `/Welcome, alice@example.com/`.
    - The greeting renders alongside the existing stub dashboard widgets (kept intentionally as a visual shell to design real dashboards against; real data wiring is the job of the DB-1..DB-6 specs).

- **REQ-9**: WHEN any authenticated request returns HTTP 401, THE SYSTEM SHALL clear the cached current-user query and redirect to `/login`.
  - **Acceptance**:
    - Simulating a 401 from `/users/me` mid-session results in navigation to `/login` and an empty `currentUser` cache entry.
    - The redirect carries the current path as `?redirect=...` so the user lands back where they were after re-login.
    - No flash message is rendered on `/login` after a 401-driven redirect — the `?redirect=` query param is the sole signal that auth was required (revisit if user feedback shows confusion).

## Non-goals

- Self-registration UI, password reset, email verification (AUTH-3 / AUTH-4).
- "Remember me" checkbox.
- Social / OIDC login.
- Real dashboard content for `/`, `/brands`, `/age`, `/fuel`, `/regions`, `/origins`, `/analytics` — the existing stub routes remain untouched and out of scope; they will be replaced by DB-1..DB-6 specs.
- Backend changes — the auth-foundation API contract is locked.
- CSRF token UI handling — cookie is SameSite=Lax and the backend does not require a separate CSRF header for same-origin form posts; if that changes it becomes a separate spec.
- Multi-tab session sync (BroadcastChannel etc.).
- i18n / Lithuanian translation of error copy (matches existing English-only UI; revisit when language decision lands — features.md open question #5).
- Server-set flash messages on `/login` (e.g. "session expired") — `?redirect=` is the v1 signal.

## Constraints

- **Stack**: React 18, TanStack Router 1.19, Chakra UI 3, `@tanstack/react-query` (already deps). Tests via `vitest` + `@testing-library/react`. No real network in tests — use `vi.spyOn(global, "fetch")` for the login/logout/me surface (planner must inspect `frontend/src/test/setup.ts` and prefer MSW only if it is already wired; otherwise stay on `vi.spyOn`).
- **No new runtime deps**. `react-hook-form` and similar form libraries are explicitly out — login has 2 fields + 1 submit button, plain `useState` + Chakra `Field` is sufficient. Adding any runtime dep is HUMAN-GATED per `CLAUDE.md` and must be surfaced — it cannot be done silently by the implementer.
- **Generated client**: prefer methods from `frontend/src/client/` (already regenerated from the live OpenAPI spec). Hand-rolled fetch is allowed only for the form-encoded login body if the generated client cannot represent it ergonomically.
- **Cookie**: backend sets `autointel_session` HttpOnly + SameSite=Lax + Secure-in-prod. Frontend does NOT read or write this cookie directly; all auth state flows through `GET /api/v1/users/me`.
- **Structural preservation**: `frontend/src/main.tsx` and `frontend/src/routes/__root.tsx` keep their current shape. New routes are added as files (`/login`) and the existing `_layout` route is augmented with the auth guard + navbar.
- **Stub routes**: `frontend/src/routes/_layout/{brands,age,fuel,regions,origins,analytics}.tsx` are NOT modified by this spec. They become protected for free via the layout-level guard.
- **Performance**: login form interactive in <100ms after mount; no synchronous network calls during initial render of `/login`.
- **Security**: never persist plaintext password to `localStorage`/`sessionStorage`; never log the password; submit button disabled while a request is in flight to prevent double-submit.
- **Accessibility**: form inputs have `<label>`s, error messages use `role="alert"`, submit button reflects loading state via `aria-busy`.

## Open questions

- [x] RESOLVED 2026-04-25: Plain `useState` + Chakra `Field` primitives — no new dep. Login has 2 fields + 1 submit button; `react-hook-form` is overkill at this scale and would be HUMAN-GATED. Revisit when forms get complex. (Original: "Form library choice — `react-hook-form` (type-safe validation, ~12kB) vs Chakra Field primitives + plain `useState` vs uncontrolled native form. Recommend deferring to planner; if `react-hook-form` is chosen it is a HUMAN-GATED dep addition.")
- [x] RESOLVED 2026-04-25: NO flash messages in v1. The `?redirect=` query param is sufficient signal that auth was required. Keeps state simple; revisit if user feedback shows confusion. (Original: "Should the login page show server-set flash messages (e.g. \"session expired\") when redirected from a 401, or is the `?redirect=` param sufficient signal? Recommend the latter for v1 to keep state simple.")
- [x] RESOLVED 2026-04-25: `vi.spyOn(global, "fetch")` for v1 — no MSW added. Planner must inspect `frontend/src/test/setup.ts` and prefer MSW only if it is already wired; otherwise `vi.spyOn(global.fetch)` is fine for the small login/logout/me surface this spec covers. (Original: "Test transport — confirm whether MSW is already wired into `frontend/src/test-setup.ts`; if not, raw `vi.spyOn(global, \"fetch\")` is acceptable for v1.")

## References

- `docs/scope.md` — contract scope
- `docs/features.md#auth-1-login--logout-p0` — feature source
- `docs/specs/auth-foundation/spec.md` — backend contract this consumes (assumed location)
- `docs/decisions/0007-*.md` — session cookie auth decision
- `docs/decisions/0014-*.md` — fastapi-users + bcrypt
- `frontend/src/client/` — generated API client (login/logout/me)
- `frontend/src/routes/__root.tsx`, `frontend/src/main.tsx` — preserved entry points
- `frontend/src/routes/_layout/*.tsx` — stub routes that become protected via guard

## Change log

- 2026-04-25 — initial spec; 9 REQs covering login form, route guard, navbar, logout, 401-recovery; 3 open questions deferred to planner.
- 2026-04-25 — all 3 open questions resolved; spec ready for /plan. Plain useState forms, no flash messages, vi.spyOn for test transport — all keep zero-new-dep contract.
