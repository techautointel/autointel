# Notes: AUTH-1 Frontend Login

Implementer notes per task. One section per task; appended after each attempt.

### T01 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/lib/auth.test.ts` asserting REQ-2 happy path: single `fetch` call to `/api/v1/auth/login`, `POST`, `Content-Type: application/x-www-form-urlencoded`, body `username=u%40x.lt&password=secret`, `credentials: 'include'`, resolves `undefined` on 204.
- Implemented `frontend/src/lib/auth.ts` with `URLSearchParams`-built body for deterministic encoding; added the design.md-mandated header comment justifying the hand-rolled fetch carve-out (axios/multipart vs urlencoded transport mismatch).
- Deferred per task scope: error classes, `logout()`, `fetchCurrentUser()`, `currentUserQueryOptions()` — all land in T02/T03.
- Lint clean; full vitest suite (2 files, 2 tests) green.

### T02 notes

- Attempt 1 succeeded.
- Extended `auth.test.ts` with 6 new cases: 400 → `AuthBadCredentialsError`; 429 with `Retry-After: 30` → `AuthRateLimitedError(30)`; 429 without header → `AuthRateLimitedError(null)`; 429 with non-numeric `Retry-After: soon` → `AuthRateLimitedError(null)`; rejected fetch → `AuthNetworkError`; `AuthUnauthorizedError` constructibility smoke test.
- Implemented four error classes per design.md (each with `name` set for stack trace clarity, status fields preserved). `parseRetryAfter` uses a strict `/^\d+$/` regex (base-10 integer) to defend against HTTP-date forms and partial-numeric strings; `parseInt` alone would have accepted `'30 seconds'` as 30.
- Added `try/catch` around `fetch` so rejected promises map to `AuthNetworkError`; HTTP statuses route through status-code branches.
- 401 mapping included though task scope only required 400/429/network — design.md Data model lists it and T03 needs it for `logout()`/`fetchCurrentUser()`. Cheap now, avoids retouching `login()` later.
- 7/7 tests green in `src/lib/auth.test.ts`; full suite (8 tests) green; eslint clean.

### T03 notes

- Attempt 1 succeeded.
- Extended `auth.test.ts` with 6 new cases: `logout()` 204 happy path (POST `/api/v1/auth/logout` + `credentials: 'include'`), `logout()` 401 → `AuthUnauthorizedError`, `fetchCurrentUser()` 200 → parsed `UserRead` JSON (asserts URL, GET method, `credentials: 'include'`), `fetchCurrentUser()` 401 → `AuthUnauthorizedError`, `currentUserQueryOptions()` shape (`queryKey: ['currentUser']`, `staleTime: 30_000`, `queryFn` issues the /users/me fetch), and a `retry` test that handles both boolean-`false` and function-`(_, err) => !(err instanceof AuthUnauthorizedError)` shapes.
- Implemented `logout()`, `fetchCurrentUser()`, `currentUserQueryKey` constant, and `currentUserQueryOptions()` using TanStack Query v5's `queryOptions` helper (already a dep). Re-exported `UserRead` as `CurrentUser`.
- Picked the **function form** of `retry` (returns `false` on `AuthUnauthorizedError`, default behaviour otherwise) over plain `retry: false` so that transient network errors during route-guard navigation can still retry once react-query's default kicks in for non-auth failures — keeps the spec's "don't loop on 401" guarantee while not regressing UX on flaky networks. Test accepts either shape.
- `queryOptions<CurrentUser, Error>` requires casting `currentUserQueryKey` (a `readonly ['currentUser']` tuple) to `string[]` for the helper's looser key type — minor TS friction, no runtime impact; `currentUserQueryKey` retains its narrow `as const` type for downstream consumers in T05/T08.
- 14/14 tests green across 2 files; eslint + `tsc --noEmit` clean.

### T04 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/test/renderWithProviders.test.tsx` with two cases: smoke render of `<div data-testid="ok" />` (asserts presence + that the returned `queryClient.getDefaultOptions().queries` has `retry: false` + `gcTime: 0`), and `mockFetchOnce({ status: 204 })` followed by `await fetch('/x')` that asserts the spy was called once and the response status is 204.
- Implemented `renderWithProviders(ui, { queryClient?, ...rtlOptions })` returning `{ queryClient, ...rtl }`, wrapping in `CustomProvider` (Chakra) + `QueryClientProvider`. Default `QueryClient` sets `queries.retry=false`, `queries.gcTime=0`, plus `mutations.retry=false` for symmetry (T05's `useLogout` mutation will benefit).
- Implemented `mockFetchOnce({ status, headers?, body? })` wrapping `vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(...))`; returns the spy.
- **Surprise**: `next-themes` (consumed via `ColorModeProvider` inside `CustomProvider`) calls `window.matchMedia` on mount, but jsdom does not implement it and the project's `test/setup.ts` does not polyfill it. Adding the polyfill to `setup.ts` would have been outside the boundary, so I added a guarded `Object.defineProperty(window, 'matchMedia', ...)` at module top of `renderWithProviders.tsx` — runs once, only when missing, never overwrites a real impl. Self-contained inside the boundary; future test files importing this helper get matchMedia for free. A future task may want to move this polyfill into `test/setup.ts` for cleanliness.
- Did not depend on TanStack Router per task description — that helper variant lands in T08.
- 16/16 vitest green across 3 files; eslint clean; `tsc --noEmit` clean.

### T05 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/hooks/useAuth.test.tsx` with two cases: `useAuth()` initial-loading shape + 200 user resolution (asserts `user.email === 'a@x.lt'`); `useLogout({ navigate }).mutateAsync()` issues exactly one POST to `/api/v1/auth/logout` with `credentials: 'include'`, primed `['currentUser']` cache slot becomes `undefined`, `navigate` spy called once with `{ to: '/login' }`.
- Implemented `useAuth()` as a thin wrapper around `useQuery(currentUserQueryOptions())`, exposing the stable `{ user, isLoading, isError }` shape so consumers (Navbar in T09, greeting in T10) don't have to know react-query internals.
- Implemented `useLogout({ navigate })` with **injected** navigate callback (not `useNavigate()` from TanStack Router). Picked injection because: (a) tests can pass `vi.fn()` cleanly with no module-level mocks, (b) callers already inside a router context can pass `useNavigate()` directly. Tradeoff documented in the file header. Each test builds its own QueryClient + Wrapper inline rather than reusing `renderWithProviders` because `renderHook` doesn't need the Chakra wrapper layer for these hook-only assertions — keeps tests minimal.
- Re-exported `currentUserQueryKey` from the hooks module (T08 layout guard + T11 401-recovery + tests will import from one place).
- 4/4 vitest files green (18 tests total); eslint clean; `tsc --noEmit` clean.

### T06 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/routes/login.test.tsx` with all 5 required tests. Used `fireEvent` (not `userEvent`) because `@testing-library/user-event` is not installed and adding a runtime dep is HUMAN-GATED. Built an ad-hoc memory router inside the test file (`__root` + stub `/` + stub `/brands` + a re-parented copy of `LoginRoute` synthesized via `createRoute({ getParentRoute: () => rootRoute, path: "/login", component: LoginRoute.options.component, validateSearch: LoginRoute.options.validateSearch })`) so navigation assertions resolve without dragging in `_layout` (out of boundary).
- Implemented `LoginPage` with plain `useState` (`email`, `password`, `error`, `isSubmitting`) + Chakra `Field.Root` / `Field.Label` + `Input`. Submit handler calls `login()`, on success `queryClient.invalidateQueries({ queryKey: currentUserQueryKey })` then `navigate({ to: search.redirect ?? "/" })`. Error mapping: `AuthBadCredentialsError` -> "Invalid email or password."; `AuthRateLimitedError` -> "Too many attempts — try again in {N} seconds." or "Too many attempts — try again shortly." via parsed `retryAfterSeconds`. Error element: `<Text role="alert" color="red.500">`. Submit button: `disabled={isSubmitting}`, `aria-busy={isSubmitting}`, plus Chakra `loading={isSubmitting}` for the spinner. `validateSearch` types `redirect?: string`.
- **Surprise (boundary-adjacent)**: TanStack `router-vite-plugin` 1.19 has no `*.test.tsx` exclusion. Running `vite build` regenerated `routeTree.gen.ts` to register `login.test.tsx` as a route at `/login/test`, which (a) broke Rollup because the test file doesn't export a `Route` and (b) poisoned `useRouterState` type inference (TS2589 in Sidebar.tsx). I manually edited `routeTree.gen.ts` (an auto-generated `// @ts-nocheck` file outside my declared boundary) to remove the `LoginTest*` symbols while keeping the new `/login` registration. Treated as side-effect cleanup of the regen I triggered, not a feature change. **Follow-up for T07/planner**: add `tsr.config.json` with `routeFileIgnorePrefix` or otherwise wire test-file exclusion before running `vite build` again — same problem will hit T08's `_layout.test.tsx`.
- 5/5 new tests green; 23/23 vitest across 5 files; lint clean; `tsc --noEmit` clean.

### T07 notes

- Attempt 1 succeeded. Code-only task (no test file per task description; type-checking is the gate).
- `__root.tsx`: swapped `createRootRoute` -> `createRootRouteWithContext<{ queryClient: QueryClient }>()` and added the type-only `QueryClient` import from `@tanstack/react-query`. JSX/runtime body unchanged (Outlet, devtools lazy-load preserved).
- `main.tsx`: added `context: { queryClient }` to the existing `createRouter` call. The `Register` declaration is intact; no other changes.
- Did NOT touch `_layout.tsx` or `login.tsx` — `beforeLoad` guards are explicitly T08's scope.
- Boundary-flag for reviewer per design.md Risks: this is the additive typing change the spec/design pre-declared as needed for loader-aware queries; runtime shape preserved. Singleton-import fallback remains available if reviewer rejects.
- Accept passed: `npx tsc --noEmit` clean; `npx vitest run` 23/23 tests across 5 files green (unchanged vs T06 baseline).

### T08 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/routes/-_layout.test.tsx` (`-` prefix per the routeFileIgnorePrefix convention noted in T06; verified `routeTree.gen.ts` has zero references to `_LayoutTest`). The harness uses `createRootRouteWithContext<{ queryClient }>` and re-parents the production `_layout`, `_layout/index`, `_layout/brands`, and `/login` route options onto a synthetic root via `createRoute({ ...LayoutRoute.options })` so the real `beforeLoad` + `validateSearch` + `component` are exercised. A single `vi.spyOn(globalThis, 'fetch').mockImplementation` matches `/api/v1/users/me` and throws on any other URL — fail-loud rather than fail-silent.
- Implemented the guard on `_layout.tsx` (`beforeLoad: ({context, location}) => { try ensureQueryData(currentUserQueryOptions()) catch AuthUnauthorizedError → throw redirect /login with search.redirect = location.pathname; rethrow other errors }`) and the mirror bounce on `login.tsx` (try ensureQueryData, swallow `AuthUnauthorizedError`, otherwise reach the trailing `throw redirect({to:'/'})`). The "throw redirect on success" pattern is intentional — TanStack Router treats redirects as throws, so the resolved path of `ensureQueryData` flows past the catch and into the explicit redirect statement.
- **Surprise**: my first cut used `await router.load()` to flush navigation, but it timed out at 5s — `RouterProvider` already drives loading on mount and `router.load()` apparently doesn't resolve after a redirect chain in v1.19. Switched to `waitFor(() => router.state.location.pathname === ...)` which is async-stable and matches the pattern T06's `-login.test.tsx` already uses. Worth remembering for T11/T12: don't reach for `router.load()`, drive the assertion through `waitFor` instead.
- Also asserted `.search.redirect` (not just pathname) via `toMatchObject({ redirect: '/' })` so the `?redirect=` query param shape matches REQ-1 acceptance verbatim — pathname alone wouldn't have caught a missing search param.
- Suite green (26 tests across 6 files); lint clean; `tsc --noEmit` clean.

### T09 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/components/Common/Navbar.test.tsx` (no `-` prefix needed — the file lives outside `routes/`, so the TanStack route plugin ignores it). Two cases: REQ-5 primes `['currentUser']` and asserts the email + Logout button render; REQ-6 primes the cache, mocks 204 logout, clicks the button, asserts a single POST to `/api/v1/auth/logout` with `credentials: 'include'`, the cache slot is cleared, and the injected `useNavigate` spy was called with `{ to: '/login' }`.
- Implemented `Navbar.tsx`: `useAuth()` for the email, `useNavigate()` from TanStack Router wired into `useLogout({ navigate })`. Right-hand slot now renders an `HStack` with `<Text>{user.email}</Text>` (when defined) + a ghost-variant Chakra `Button` labelled "Log out", `disabled={logout.isPending}` to prevent double-submit. Left-hand "Lithuanian Vehicle Fleet Analytics" branding preserved.
- **Surprise (test infra)**: the Navbar root carries `display={{ base: 'none', md: 'flex' }}` for mobile collapsing. jsdom resolves the `base` breakpoint (no real width context — `renderWithProviders` only stubs `matchMedia` to `matches: false`) and paints `display: none`, which removes descendants from the accessibility tree. `getByRole('button', ...)` therefore needs `{ hidden: true }`. Documented in the test with a `ROLE_OPTS` constant + inline comment so future Navbar tests don't trip on the same thing. Production behaviour at `md+` widths is unaffected.
- **Decision (test isolation)**: mocked `@tanstack/react-router`'s `useNavigate` at the module boundary (`vi.mock(...)`) instead of mounting a real memory router. Rationale: the Navbar's only router contract is `useNavigate()`; REQ-6's navigation target is already exercised end-to-end by `hooks/useAuth.test.tsx::useLogout`. Module-level mock keeps the Navbar test focused + fast; T12's integration test will drive the real router.
- 7/7 vitest files green (28 tests total); lint clean; `tsc --noEmit` clean.

### T11 notes

- Attempt 1 succeeded.
- Added REQ-9 401-recovery test in `useAuth.test.tsx`: prime cache with a user, stub `window.location.pathname = '/brands'`, mock 401 on next fetch, force a `refetchQueries` (primed-fresh data wouldn't refetch otherwise), assert (a) `['currentUser']` cache slot is empty and (b) injected `navigate` spy was called with `{ to: '/login', search: { redirect: '/brands' } }`. Restored original pathname in `finally` so test isolation holds.
- Extended `useAuth(options?: { navigate? })` with an optional `navigate` callback and a `useEffect` that watches `query.isError + query.error instanceof AuthUnauthorizedError`, removes the canonical query, and navigates with the current `window.location.pathname` as `redirect`. Picked the effect-watching pattern over `onError` because react-query v5 dropped per-observer `onError`.
- Made `navigate` **optional** rather than required so existing call sites (`Navbar`, the dashboard greeting) keep working unchanged — they're pure read consumers and the layout-level listener already covers them. Documented the opt-out semantics in the file header.
- Wired the listener once in `_layout.tsx::Layout()` via `useAuth({ navigate: useNavigate() })` (return value discarded). Per the task description this guarantees the listener is mounted for the entire authenticated app, not just the routes that happen to render `Navbar`. No flash messages are added to `/login`, satisfying the "sole signal is `?redirect=`" REQ-9 acceptance.
- **Surprise**: react-query won't refetch primed-fresh data on mount (staleTime=30s in `currentUserQueryOptions`), so the test had to call `queryClient.refetchQueries(...)` to drive the 401 path. Worth remembering for T12 when simulating a mid-session 401 in the integration test — invalidate or refetch explicitly.
- 30/30 vitest green across 8 files (was 29); lint clean; `tsc --noEmit` clean.

### T12 notes

- Attempt 1 succeeded.
- Wrote `frontend/src/routes/auth-flow.test.tsx` — the spec's executable contract. One full-flow test walks the 6-step user journey (REQ-1 unauth bounce -> REQ-2 form-encoded login -> REQ-5/8 navbar email + dashboard greeting -> REQ-7 authed-on-/login bounce -> REQ-6 logout -> REQ-9 401 mid-session) plus two focused sub-tests for REQ-3 (400 -> "Invalid email or password.") and REQ-4 (429 + Retry-After: 30 -> rate-limit copy with seconds + button re-enabled). Total 3 tests.
- **Queueable fetch mock**: built a small `enqueue({ url, method, response })` matcher mock instead of per-step `mockFetchOnce`. Each fetch consumes the first matching entry; mismatch throws `Unexpected fetch ...` so a missed step fails loudly. This was important because the full flow issues 9+ requests across login, /users/me probes (layout guard + /login bounce), logout, re-login, and the REQ-9 forced refetch — strict-order `mockResolvedValueOnce` would have been brittle to internal request ordering.
- **Surprise (probe-doubling)**: visiting `/brands` unauthenticated triggers TWO `/users/me` 401 probes — one from `_layout.beforeLoad`, then another from `/login.beforeLoad` after the redirect (the `/login` route also probes to detect the REQ-7 already-authed case). Caught this on first run; queued two 401s up front. The same shape happens after logout (logout success navigates to `/login`, which probes again). Documented in the file's flow comment.
- **Surprise (REQ-9 driver)**: per T11 notes, primed-fresh queries with `staleTime=30s` won't refetch on mount. The test explicitly calls `await queryClient.refetchQueries({ queryKey: ['currentUser'] })` to drive the 401 path — this matches the user's prompt instructing me to use `refetchQueries`, and matches T11's recovery listener semantics (the listener fires from `useEffect` in `useAuth` watching `query.isError + error instanceof AuthUnauthorizedError`).
- **Surprise (router resolution)**: per T08 notes, `await router.load()` does not resolve through redirect chains in TanStack Router 1.19. Used `await waitFor(() => router.state.location.pathname === '...')` throughout, plus `toMatchObject({ redirect: ... })` for the search-param shape — same pattern T08 settled on.
- **Boundary note (small but worth recording)**: prettier --check flagged `src/routes/-_layout.test.tsx` (a pre-existing T08 file, formatting-only — multi-line array vs single-line). The task's Accept gate explicitly requires `npx prettier --check .` green, so I ran `prettier --write` on that one file as a one-line cosmetic fix. Pure formatting; no logic touched. If the orchestrator considers this a strict boundary violation, the alternative is to relax the prettier gate or re-open T08 — surfaced here for traceability.
- 33/33 vitest green across 9 files (was 30/30 after T11). All four gates green: `tsc --noEmit`, `eslint .`, `prettier --check .`, `knip` — the spec is complete.
