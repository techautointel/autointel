# Design: AUTH-1 Frontend Login + Protected Routes + Nav

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Wire the existing React 18 + TanStack Router 1.19 + Chakra UI 3 SPA against the locked auth-foundation backend by adding three thin layers: (1) a tiny `auth` API module that hand-rolls `fetch` for the three relevant endpoints (`/auth/login`, `/auth/logout`, `/users/me`), because the regenerated client transports via axios with `withCredentials: false` and posts FormData rather than `application/x-www-form-urlencoded` — neither matches the spec's REQ-2 acceptance contract, and the spec explicitly authorizes a hand-rolled fetch when "the generated client cannot represent it ergonomically"; (2) a `useAuth` hook backed by `react-query` (`['currentUser']`) that exposes `user`, `isLoading`, `isError`, `logout`, and a `requireAuth` helper for the route guard; (3) a `beforeLoad` guard on the existing `_layout` route that queries `currentUser` and `throw redirect()`s to `/login` on 401, plus a mirror guard on the new `/login` route that bounces authenticated users to `/`. The existing `Navbar.tsx` (currently a static branding strip) is extended to render the user's email + a Logout button when `useAuth` resolves; the existing `_layout/index.tsx` keeps its stub dashboard widgets (visual shell for future DB-1..DB-6 specs) and gains a `Welcome, {email}` greeting at the top. All tests use `vi.spyOn(global, "fetch")` returning realistic `Response` objects (status, headers, body) — no MSW, no new deps. The query client is exported from `main.tsx` and re-imported in tests via a `renderWithProviders` helper to ensure cache invalidation on logout / 401 is observable.

## Architecture

```mermaid
flowchart LR
    A[User] -->|navigates /| B[_layout beforeLoad]
    B -->|queryClient.ensureQueryData currentUser| C[GET /api/v1/users/me<br/>credentials: include]
    C -->|200 UserRead| D[_layout renders<br/>Sidebar + Navbar + Outlet]
    C -->|401| E[throw redirect /login?redirect=...]
    D --> F[Navbar shows email + Logout]
    F -->|click Logout| G[POST /api/v1/auth/logout]
    G --> H[queryClient.removeQueries currentUser]
    H --> I[router.navigate /login]
    A -->|/login submit| J[POST /api/v1/auth/login<br/>x-www-form-urlencoded]
    J -->|204| K[router.navigate redirect ?? /]
    J -->|400| L[show 'Invalid email or password.']
    J -->|429| M[show retry-after copy]
```

## File plan

### Create

- `frontend/src/lib/auth.ts` — pure functions: `login({email,password})`, `logout()`, `fetchCurrentUser()`, `currentUserQueryOptions()`. Hand-rolled `fetch` with `credentials: "include"`. Throws typed errors (`AuthBadCredentialsError`, `AuthRateLimitedError` carrying `retryAfterSeconds | null`, `AuthUnauthorizedError`, `AuthNetworkError`).
- `frontend/src/hooks/useAuth.ts` — wraps `useQuery(['currentUser'], fetchCurrentUser)` plus `useLogout()` that calls `logout()`, removes the query, and navigates to `/login`. Re-exports `currentUserQueryKey` so the layout guard and tests can target the same cache slot.
- `frontend/src/routes/login.tsx` — TanStack `createFileRoute('/login')` with `validateSearch` for `redirect`, a `beforeLoad` that bounces authenticated users to `/`, and a `LoginPage` component using `useState` + Chakra `Field` primitives. Submit handler invokes `login()`, on success calls `queryClient.invalidateQueries(currentUserQueryKey)` then `router.navigate({ to: redirect ?? '/' })`. Submit button has `aria-busy`, disabled while in flight.
- `frontend/src/routes/login.test.tsx` — vitest tests for REQ-2/3/4 (form post body, 400 inline error, 429 with/without `Retry-After`).
- `frontend/src/lib/auth.test.ts` — unit tests for `login()` request shape (URL, headers, body, credentials) and error mapping (400→AuthBadCredentialsError, 429→AuthRateLimitedError with parsed `retryAfterSeconds`).
- `frontend/src/hooks/useAuth.test.tsx` — tests REQ-6 (logout mutation calls POST + removes cache + navigates) and REQ-9 (401 from `/users/me` clears cache + redirects with `?redirect=`).
- `frontend/src/test/renderWithProviders.tsx` — test helper exporting `renderWithProviders(ui, { initialEntries, queryClient })` that wraps with `ChakraProvider` (existing `CustomProvider`), a fresh `QueryClient`, and a memory router built from a slim route tree containing the routes under test. Also exports `mockFetchOnce(responseInit, body)` helper to standardize `vi.spyOn(global, "fetch")` mocks.

### Modify

- `frontend/src/routes/_layout.tsx` — add `beforeLoad({ location })` that calls `queryClient.ensureQueryData(currentUserQueryOptions())`; on rejection with `AuthUnauthorizedError`, `throw redirect({ to: '/login', search: { redirect: location.href } })`. The `queryClient` is reached via the route context (passed from the router at construction time — see main.tsx modification).
- `frontend/src/main.tsx` — pass `queryClient` into `createRouter({ routeTree, context: { queryClient } })` so route loaders can access it; add the `Register` interface `context` typing.
- `frontend/src/routes/__root.tsx` — change `createRootRoute` to `createRootRouteWithContext<{ queryClient: QueryClient }>()` to thread context typing to children. No runtime behaviour change.
- `frontend/src/components/Common/Navbar.tsx` — render `useAuth().user?.email` in the right-hand slot and a Chakra `Button` (variant ghost) labelled "Log out" wired to `useLogout()`. Preserve existing branding text on the left.
- `frontend/src/components/Common/Navbar.test.tsx` — REQ-5 test (renders email + logout button when user is authed).
- `frontend/src/routes/_layout/index.tsx` — prepend a `Container` rendering `Welcome, {user.email}` above the existing stub-dashboard widgets (kept intentionally as a visual shell for future DB-* specs).
- `frontend/src/routes/_layout/index.test.tsx` — REQ-8 test (greeting renders alongside stub widgets).
- `frontend/src/routes/_layout.test.tsx` — REQ-1 + REQ-7 tests (unauth → redirect to /login with ?redirect=; auth on /login → redirect to /).

## Data model

No backend models added. Frontend-only TypeScript types:

```ts
// frontend/src/lib/auth.ts
import type { UserRead } from '@/client'

export type CurrentUser = UserRead  // re-export for ergonomics

export class AuthBadCredentialsError extends Error { readonly status = 400 }
export class AuthRateLimitedError extends Error {
  readonly status = 429
  constructor(public retryAfterSeconds: number | null) { super() }
}
export class AuthUnauthorizedError extends Error { readonly status = 401 }
export class AuthNetworkError extends Error {}
```

The query key `['currentUser']` is the canonical handle; cached value type is `CurrentUser`.

## API contract

| Method | Path | Request | Response | Auth | Consumer |
|---|---|---|---|---|---|
| POST | `/api/v1/auth/login` | form-encoded `username` + `password`, `credentials: include` | 204 (set-cookie `autointel_session`) · 400 bad creds · 429 rate-limit (+ `Retry-After`) · 422 validation | open | `lib/auth.ts::login` |
| POST | `/api/v1/auth/logout` | empty body, `credentials: include` | 204 · 401 if no session | session cookie | `lib/auth.ts::logout` |
| GET | `/api/v1/users/me` | `credentials: include` | 200 `UserRead` · 401 | session cookie | `lib/auth.ts::fetchCurrentUser` |

Backend is locked — no OpenAPI delta. Generated client is **not** modified by this feature; we bypass it for the three endpoints due to transport mismatch (axios + multipart vs the spec-required `vi.spyOn(global, "fetch")` urlencoded body). When the dashboard specs (DB-1..DB-6) introduce GET endpoints we will use the generated client normally; cookie auth flows through the browser regardless.

## Test strategy

- **Unit (`lib/auth.test.ts`)**: `vi.spyOn(global, "fetch")` once per case. Assert exact URL, method, headers (`Content-Type: application/x-www-form-urlencoded` for login, none for logout/me beyond `Accept`), body (`username=u%40x.lt&password=secret`), and `credentials: "include"`. Cover 204 success, 400 → `AuthBadCredentialsError`, 429 with `Retry-After: 30` → `AuthRateLimitedError(30)`, 429 without header → `AuthRateLimitedError(null)`, network failure → `AuthNetworkError`.
- **Component (`routes/login.test.tsx`)**: render `<LoginPage>` via `renderWithProviders`, mock `fetch` to return relevant `Response`, type into Chakra fields with `userEvent`, click submit, assert navigation (router push) for happy path and `screen.getByRole('alert')` text for error paths. Assert submit button's `aria-busy` flips during in-flight and re-enables after error per REQ-4 acceptance.
- **Hook (`hooks/useAuth.test.tsx`)**: `renderHook(() => useLogout())`, mock fetch for POST `/auth/logout`, call mutate, assert one fetch call, then assert `queryClient.getQueryData(['currentUser'])` is `undefined` and a navigation spy was called with `{ to: '/login' }`. Separately, prime cache with a 401-rejection from `fetchCurrentUser` and assert REQ-9 path.
- **Layout guard (`routes/_layout.test.tsx`)**: build a memory router that includes `_layout` + `_layout/` routes; mock `/users/me` 401, navigate to `/`, assert resolved location is `/login` with `redirect=%2F`. Repeat with `/brands` → `redirect=%2Fbrands`. Then 200 + visit `/login` → resolved at `/`.
- **Navbar (`components/Common/Navbar.test.tsx`)**: prime `queryClient.setQueryData(['currentUser'], { email: 'alice@example.com', ... })`, render `<Navbar />`, assert `screen.getByText('alice@example.com')` and `screen.getByRole('button', { name: /log ?out/i })`.
- **Greeting (`routes/_layout/index.test.tsx`)**: prime cache, render the Index component, assert `Welcome, alice@example.com`.
- **No e2e in this spec** — Playwright is out of scope for AUTH-1; integration is achieved via the layout-guard router test which covers REQ-1+REQ-2+REQ-7 in a single navigation flow as the final task.
- **Type-check**: `cd frontend && npx tsc --noEmit` runs as part of the final integration task to catch context-typing regressions in `__root.tsx`/`main.tsx`.

## Risks & rollback

- **Risk**: Generated SDK transport mismatch (axios + multipart vs spec-required urlencoded over `fetch`). **Mitigation**: hand-rolled `fetch` in `lib/auth.ts`, scoped to three endpoints, justified inline; keeps the SDK untouched for dashboard work. **Tripwire**: if a future regen causes the SDK to emit `URLSearchParams` for urlencoded forms, we delete `lib/auth.ts::login` and switch to `AuthService.authAutointelSessionLogin` — recorded as TODO in `lib/auth.ts` header comment.
- **Risk**: Threading `queryClient` through router context requires changing `__root.tsx` and `main.tsx`, which the spec marks "preserve current shape". **Mitigation**: the change is additive (typing only — `createRootRouteWithContext` instead of `createRootRoute`; no JSX or runtime difference) and is the canonical TanStack Router pattern for loader-aware queries; flagged here so reviewer doesn't reject it. If reviewer disagrees, fall back to importing a singleton `queryClient` from `main.tsx` directly in route files.
- **Risk**: `beforeLoad` runs on every navigation; `ensureQueryData` will short-circuit on cache hits but we must set a sensible `staleTime` (≥30s) on `currentUserQueryOptions` to avoid hammering `/users/me`. **Mitigation**: explicit `staleTime: 30_000`, documented in `lib/auth.ts`.
- **Risk**: Test flakes from React 18 + StrictMode double-render duplicating fetch calls. **Mitigation**: tests use `renderWithProviders` *without* `StrictMode` (matches Chakra/RTL convention); production keeps StrictMode.
- **Rollback**: `git revert <merge-commit>` is safe — no schema changes, no backend migrations, no config changes. Generated client untouched. Worst case: stub `_layout.tsx` reverts to pass-through and `/login` route file is deleted; the existing dashboard stubs remain functional (they were untouched).

## Dependencies

Upstream specs that must be done first:

- `docs/specs/auth-foundation/spec.md` — backend login/logout/me + cookie + rate limiting (DONE — locked).
- `docs/specs/frontend-test-foundation/spec.md` — vitest + RTL + jsdom wiring (DONE — `frontend/src/test/setup.ts` confirmed).

## Decisions recorded

- No new ADR required. Inline rationale in `lib/auth.ts` header for the hand-rolled-fetch carve-out (transport mismatch with generated SDK + spec-mandated test contract). If this carve-out grows beyond auth (e.g. another endpoint demands urlencoded bodies) it should escalate to an ADR.
