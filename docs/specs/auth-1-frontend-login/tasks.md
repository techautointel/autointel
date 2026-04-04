# Tasks: AUTH-1 Frontend Login + Protected Routes + Nav

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

All accept commands run from repo root unless noted. Frontend test runner: `cd frontend && npx vitest run <path>`. Type check: `cd frontend && npx tsc --noEmit`.

---

## T01 — Scaffold `lib/auth.ts` API module + failing tests for REQ-2 happy path

- **Status**: ✅ done
- **Boundary**: `frontend/src/lib/auth.ts`, `frontend/src/lib/auth.test.ts`
- **Depends**: —
- **Accept**: `cd frontend && npx vitest run src/lib/auth.test.ts` — green; the happy-path test for `login()` passes.
- **Description**:
  - **TDD first**: write `auth.test.ts` with one test — `login({ email: 'u@x.lt', password: 'secret' })` calls `fetch` exactly once with URL `/api/v1/auth/login`, method `POST`, header `Content-Type: application/x-www-form-urlencoded`, body string `username=u%40x.lt&password=secret`, and `credentials: 'include'`; resolves to `undefined` on a 204 mocked response.
  - Implement `lib/auth.ts` exporting `login({ email, password })`. Use `URLSearchParams` to build the body so encoding is deterministic.
  - Add a leading file-comment justifying the hand-rolled fetch (transport mismatch with generated SDK; see design.md Risks).
  - Do NOT add error classes or other endpoints in this task.
  - No new runtime deps. No edits outside the boundary.

## T02 — Add error classes + 400/429/401/network mappings to `lib/auth.ts`

- **Status**: ✅ done
- **Boundary**: `frontend/src/lib/auth.ts`, `frontend/src/lib/auth.test.ts`
- **Depends**: T01
- **Accept**: `cd frontend && npx vitest run src/lib/auth.test.ts` — all error-mapping cases green.
- **Description**:
  - **TDD first**: extend `auth.test.ts` with cases — 400 → throws `AuthBadCredentialsError`; 429 with `Retry-After: 30` → throws `AuthRateLimitedError` whose `.retryAfterSeconds === 30`; 429 without `Retry-After` → throws `AuthRateLimitedError` whose `.retryAfterSeconds === null`; rejected `fetch` (e.g. `Promise.reject(new TypeError('net'))`) → throws `AuthNetworkError`.
  - Add the four error classes (`AuthBadCredentialsError`, `AuthRateLimitedError`, `AuthUnauthorizedError`, `AuthNetworkError`) per design.md Data model.
  - Wire `login()` to map status codes; parse `Retry-After` as base-10 integer, default to `null` on missing/non-numeric.
  - Boundary stays the same — no other files.

## T03 — Add `logout()` + `fetchCurrentUser()` + `currentUserQueryOptions()` to `lib/auth.ts`

- **Status**: ✅ done
- **Boundary**: `frontend/src/lib/auth.ts`, `frontend/src/lib/auth.test.ts`
- **Depends**: T02
- **Accept**: `cd frontend && npx vitest run src/lib/auth.test.ts` — all cases green (login + logout + me + queryOptions shape).
- **Description**:
  - **TDD first**: add tests for `logout()` (POST `/api/v1/auth/logout`, `credentials: 'include'`, resolves on 204, throws `AuthUnauthorizedError` on 401) and `fetchCurrentUser()` (GET `/api/v1/users/me`, `credentials: 'include'`, returns parsed JSON `UserRead` on 200, throws `AuthUnauthorizedError` on 401).
  - Test `currentUserQueryOptions()` returns an object with `queryKey: ['currentUser']` and `staleTime: 30_000` and a `queryFn` that calls `fetchCurrentUser`.
  - Implement the three exports. Re-export `UserRead` as `CurrentUser`.
  - Mark `AuthUnauthorizedError` as `retry: false` via the queryOptions `retry` field so react-query does not loop on 401.

## T04 — Test helper `renderWithProviders` + `mockFetchOnce`

- **Status**: ✅ done
- **Boundary**: `frontend/src/test/renderWithProviders.tsx`, `frontend/src/test/renderWithProviders.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npx vitest run src/test/renderWithProviders.test.tsx` — sanity test green (renders a stub component wrapped with QueryClient + ChakraProvider; `mockFetchOnce(204)` triggers a fetch that returns 204).
- **Description**:
  - **TDD first**: write a tiny smoke test that calls `renderWithProviders(<div data-testid="ok" />)` and asserts the testid is present, then a separate test for `mockFetchOnce({ status: 204 })` that triggers `fetch('/x')` and asserts the response status is 204.
  - Implement `renderWithProviders(ui, { queryClient?, initialEntries? })` returning `{ queryClient, ...rtl }`. Wrap in `CustomProvider` (existing) + `QueryClientProvider`. Default `QueryClient` has `defaultOptions.queries.retry = false` and `gcTime = 0` to keep tests deterministic.
  - Implement `mockFetchOnce({ status, headers?, body? })` that wraps `vi.spyOn(global, 'fetch').mockResolvedValueOnce(new Response(...))` with sane defaults; returns the spy.
  - Do NOT depend on TanStack Router here — router-specific helpers come in T08.

## T05 — `useAuth` + `useLogout` hooks

- **Status**: ✅ done
- **Boundary**: `frontend/src/hooks/useAuth.ts`, `frontend/src/hooks/useAuth.test.tsx`
- **Depends**: T03, T04
- **Accept**: `cd frontend && npx vitest run src/hooks/useAuth.test.tsx` — green.
- **Description**:
  - **TDD first**: write tests using `renderHook` from `@testing-library/react`:
    - `useAuth()` returns `{ user, isLoading, isError }` shape; with `mockFetchOnce({ status: 200, body: { id: 'u', email: 'a@x.lt', is_active: true, is_superuser: false, is_verified: true, created_at: '...' } })`, after `waitFor(() => result.current.user)` the email is `'a@x.lt'`.
    - `useLogout().mutateAsync()` issues exactly one POST to `/api/v1/auth/logout` with `credentials: 'include'`, then `queryClient.getQueryData(['currentUser'])` is `undefined`, and the supplied `navigate` spy was called with `{ to: '/login' }`.
  - Implement `useAuth()` thin wrapper around `useQuery(currentUserQueryOptions())`.
  - Implement `useLogout()` as `useMutation` whose `onSuccess` calls `queryClient.removeQueries({ queryKey: currentUserQueryKey })` then `navigate({ to: '/login' })`. Accept `navigate` via parameter (or `useNavigate()` from TanStack Router; tests inject a mock by spying the module). Pick whichever makes the test cleanest — document the choice in `useAuth.ts`.
  - Export `currentUserQueryKey = ['currentUser'] as const`.

## T06 — `LoginPage` route + form + REQ-2/3/4 tests

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/login.tsx`, `frontend/src/routes/-login.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run src/routes/-login.test.tsx` — green; covers happy path, 400 inline error, 429 with header, 429 without header, submit-button disabled-while-in-flight + re-enable on error.

> **Convention** — TanStack Router's vite plugin treats every `.tsx` file in `src/routes/` as a route by default. Prefix test files with `-` (the plugin's default `routeFileIgnorePrefix`) so colocated tests don't pollute the routeTree. Apply this to T08 (`-_layout.test.tsx`) and T10 (`-index.test.tsx`) too.
- **Description**:
  - **TDD first**: write the five tests above. Use `renderWithProviders` mounted into a memory router built ad-hoc with just `__root` + `/login` + a stub `/` and `/brands` so navigation assertions resolve. Use `userEvent.type` + `userEvent.click`. Assert `screen.getByRole('alert')` text, `await screen.findByRole(...)` for navigation completion, and `expect(button).toHaveAttribute('aria-busy', 'true')` during in-flight (await fetch resolution to flip back).
  - Implement `LoginPage` as a Chakra `Field`-based form with `useState` for `email`, `password`, `error`, `isSubmitting`. On submit: set `isSubmitting=true`, clear error, call `login()`, on success `queryClient.invalidateQueries({ queryKey: currentUserQueryKey })` then `navigate({ to: search.redirect ?? '/' })`. On `AuthBadCredentialsError` set error to `'Invalid email or password.'`. On `AuthRateLimitedError` set error to either `Too many attempts — try again in {N} seconds.` or `Too many attempts — try again shortly.`.
  - Error element: `<Text role="alert" color="red.500">{error}</Text>`.
  - Submit button: `disabled={isSubmitting}`, `aria-busy={isSubmitting}`, `loading` Chakra prop optional.
  - Add `validateSearch` to the route to type `redirect?: string`.
  - Do NOT add the authenticated-redirect bounce here — that lands in T08.

## T07 — Wire `queryClient` into router context (`main.tsx` + `__root.tsx`)

- **Status**: ✅ done
- **Boundary**: `frontend/src/main.tsx`, `frontend/src/routes/__root.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx tsc --noEmit` — passes; `cd frontend && npx vitest run` — all already-written tests still green.
- **Description**:
  - Modify `__root.tsx` to use `createRootRouteWithContext<{ queryClient: QueryClient }>()` (import `QueryClient` type from `@tanstack/react-query`).
  - Modify `main.tsx` to pass `context: { queryClient }` to `createRouter`. Keep the `Register` declaration intact.
  - No JSX/runtime change beyond typing.
  - This task has no new test — type-checking is the gate. Flag in implementer notes: this is a HUMAN-FLAGGABLE tweak per CLAUDE.md if reviewer pushes back ("preserve current shape" wording in spec) — if rejected, fall back to importing a singleton `queryClient` directly in `_layout.tsx`.

## T08 — `_layout` route guard + REQ-1/REQ-7 + login bounce

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/_layout.tsx`, `frontend/src/routes/login.tsx`, `frontend/src/routes/_layout.test.tsx`
- **Depends**: T06, T07
- **Accept**: `cd frontend && npx vitest run src/routes/_layout.test.tsx` — green; assertions cover unauth `/` → `/login?redirect=%2F`, unauth `/brands` → `/login?redirect=%2Fbrands`, auth visiting `/login` → `/`.
- **Description**:
  - **TDD first**: build a memory-router test harness (in the test file) that wires `__root`, `_layout`, `_layout/index`, `_layout/brands` (use the existing stub), and `/login`. Use `createMemoryHistory({ initialEntries: ['/'] })`. Mock `fetch` for `/users/me`: 401 case for guard tests, 200 case for the bounce test. After `await router.load()`, assert `router.state.location.pathname` and `.search.redirect`.
  - Modify `_layout.tsx`: add `beforeLoad: async ({ context, location }) => { try { await context.queryClient.ensureQueryData(currentUserQueryOptions()) } catch (e) { if (e instanceof AuthUnauthorizedError) throw redirect({ to: '/login', search: { redirect: location.pathname } }) ; throw e } }`. Keep existing `component: Layout` as-is (Sidebar + Navbar + Outlet).
  - Modify `login.tsx`: add a `beforeLoad` that calls `context.queryClient.ensureQueryData(currentUserQueryOptions()).then(() => { throw redirect({ to: '/' }) }).catch((e) => { if (e instanceof AuthUnauthorizedError) return; throw e })`. (Or equivalent control flow — only redirect when fetch resolves successfully.)
  - The `_layout.test.tsx` covers REQ-1 + REQ-7. No code outside boundary.

## T09 — Navbar email + Logout button (REQ-5 + REQ-6)

- **Status**: ✅ done
- **Boundary**: `frontend/src/components/Common/Navbar.tsx`, `frontend/src/components/Common/Navbar.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run src/components/Common/Navbar.test.tsx` — green.
- **Description**:
  - **TDD first**: prime the query cache with `queryClient.setQueryData(['currentUser'], { id: 'u', email: 'alice@example.com', is_active: true, is_superuser: false, is_verified: true, created_at: '2026-04-25T00:00:00Z' })`, render `<Navbar />` via `renderWithProviders`. Assert `getByText('alice@example.com')` and `getByRole('button', { name: /log ?out/i })`. Click the button with `mockFetchOnce({ status: 204 })` for logout, assert one fetch call to `/api/v1/auth/logout` with `method: 'POST'` and `credentials: 'include'`, then `queryClient.getQueryData(['currentUser'])` is `undefined`.
  - Modify `Navbar.tsx`: import `useAuth` + `useLogout`. In the right-hand slot replace the static "Data source" text with an `HStack` of `<Text>{user?.email}</Text>` + `<Button variant="ghost" onClick={() => logout.mutate()}>Log out</Button>`. Preserve the left-hand "Lithuanian Vehicle Fleet Analytics" branding.
  - Do not break the existing layout — Navbar is rendered exactly once by `_layout.tsx` (already true).

## T10 — Replace `/` placeholder dashboard with greeting (REQ-8)

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/_layout/index.tsx`, `frontend/src/routes/_layout/-index.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/index.test.tsx` — green.
- **Description**:
  - **TDD first**: prime cache, render the index component via `renderWithProviders`, assert `screen.getByText(/Welcome, alice@example.com/)` is present. Do NOT assert the stub widgets are absent — they are kept intentionally as a visual shell for the future DB-* dashboards.
  - Add a `Container maxW="full"` containing a `Text fontSize="3xl"` reading `Welcome, {user.email}` at the TOP of `_layout/index.tsx`, above the existing stub-dashboard widgets. Keep the existing widgets, imports, and layout exactly as-is.

## T11 — REQ-9 401-recovery test + `useAuth` 401 handling

- **Status**: ✅ done
- **Boundary**: `frontend/src/hooks/useAuth.ts`, `frontend/src/hooks/useAuth.test.tsx`, `frontend/src/routes/_layout.tsx`
- **Depends**: T08, T09
- **Accept**: `cd frontend && npx vitest run src/hooks/useAuth.test.tsx` — green for the new 401-mid-session case.
- **Description**:
  - **TDD first**: in `useAuth.test.tsx`, simulate a session that goes 401 mid-flight: prime cache with a user, then trigger a refetch where `fetch` returns 401, and assert (a) `queryClient.getQueryData(['currentUser'])` becomes `undefined`, (b) a navigation spy was called with `{ to: '/login', search: { redirect: <current path> } }`. Use `useAuth` itself (not `useLogout`) — the hook owns this.
  - Add a `useEffect`/`onError` callback in `useAuth` (or use `useQuery({ ..., throwOnError: false })` + `useEffect` watching `isError + error instanceof AuthUnauthorizedError`) that removes the query and navigates with the current path encoded as `?redirect=`.
  - Confirm `_layout.tsx` invokes `useAuth()` inside its component (not just `beforeLoad`) so the listener is mounted; if it doesn't, add a single `useAuth()` call at the top of `Layout()` and discard the return (the real consumer is `Navbar`, but we want the hook to run for the whole layout).
  - Confirm no flash message is rendered on `/login` after the 401 redirect (covered by absence of any code path that sets one).

## T12 — End-to-end integration test covering all REQs

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/auth-flow.test.tsx`
- **Depends**: T01, T02, T03, T04, T05, T06, T07, T08, T09, T10, T11
- **Accept**: `cd frontend && npx vitest run src/routes/auth-flow.test.tsx && cd frontend && npx tsc --noEmit && cd frontend && npx vitest run` — first command green for the new file, type-check clean, full suite green.
- **Description**:
  - Build a memory-router harness wiring all routes under test (`__root`, `_layout`, `_layout/index`, `_layout/brands`, `/login`) and a queueable fetch mock (helper that takes a list of `{ url, method?, response }` matchers).
  - Walk the full flow:
    1. Visit `/brands` unauthenticated → mock `/users/me` → 401 → assert URL is `/login?redirect=%2Fbrands` (REQ-1).
    2. Type credentials, submit → mock `/auth/login` → 204, then `/users/me` → 200 → assert URL becomes `/brands` (REQ-2).
    3. Navigate to `/` → assert `Welcome, alice@example.com` rendered (REQ-8) and Navbar shows `alice@example.com` + Logout button (REQ-5).
    4. Visit `/login` directly → assert redirected to `/` (REQ-7).
    5. Click Logout → mock `/auth/logout` → 204 → assert URL is `/login` and `currentUser` cache is empty (REQ-6).
    6. Re-login, then simulate 401 from a subsequent `/users/me` refetch → assert URL is `/login?redirect=...` and cache is empty (REQ-9).
  - Also assert REQ-3 inline (one focused sub-test): submit with `/auth/login` → 400 → `screen.getByRole('alert')` reads `Invalid email or password.` and URL still `/login`.
  - Also assert REQ-4 (one focused sub-test): submit with 429 + `Retry-After: 30` → alert reads `Too many attempts — try again in 30 seconds.`, button re-enabled.
  - This is the spec's executable contract — if any sub-step fails, escalate (do not patch by relaxing assertions).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty — flag any reviewer pushback re: `__root.tsx`/`main.tsx` typing change)

### T08 notes

- (empty)

### T09 notes

- (empty)

### T10 notes

- Added a top-of-VStack `Text fontSize="3xl"` greeting reading `Welcome, {user.email}` inside `_layout/index.tsx`; existing stub widgets (Fleet Overview heading, stats grid, chart placeholder cards) preserved verbatim per updated user instruction.
- Test file uses the `-` prefix (`-index.test.tsx`) per the T06 convention so the TanStack Router vite plugin ignores it.
- Imported `useAuth` from `@/hooks/useAuth` (already in scope via T05); rendered the greeting only when `user?.email` is defined so the dashboard still renders cleanly during the brief loading window before the cache resolves.
- Test renders the route's component via `Route.options.component` rather than exporting `Dashboard` separately — keeps the route module surface unchanged.

### T11 notes

- (empty)

### T12 notes

- (empty)
