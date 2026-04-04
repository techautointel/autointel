# Review log — settings-foundation

Append one section per task, most recent at the bottom. Reviewer agent verdicts only;
implementer notes live in `notes.md`.

## T08 review — 2026-04-25T13:45Z

**Verdict**: ACCEPT

**Rationale**: All eight T08 verification points pass. The placeholder paragraph
`Settings will appear here as features are added.` is byte-exact in both
`frontend/src/routes/_layout/settings.tsx` (line 32) and
`frontend/src/routes/_layout/-settings.test.tsx` (line 75) — confirmed via
`grep -F`. The route file declares `createFileRoute("/_layout/settings")({ component: SettingsPage })`
with `SettingsPage` exported by name; ships no auth-guard code (REQ-8 is left to the
parent `_layout.tsx` guard); renders a `Heading` "Settings" plus a `Spinner`
(loading) or the placeholder `Text` (success); contains no fabricated sub-section
headings (the only "Profile / Notifications / Display" hit is a comment explicitly
forbidding them). The co-located test uses the mandatory `-` prefix and asserts both
(a) the heading + literal placeholder render after the query resolves and (b)
exactly one `fetch('/api/v1/settings/me', { method: 'GET', credentials: 'include' })`
fires on mount. `routeTree.gen.ts` regenerated cleanly with the new
`LayoutSettingsImport` while correctly ignoring `-settings.test.tsx`.

**Verification commands run**:
- `cd frontend && npx vitest run src/routes/_layout/-settings.test.tsx` → 1 file / 2 tests passed.
- `cd frontend && npx vitest run` → 11 files / 46 tests passed (no regressions vs. T07's 44 baseline).
- `cd frontend && npx tsc --noEmit` → clean.
- `cd frontend && npx eslint src/routes/_layout/settings.tsx src/routes/_layout/-settings.test.tsx` → clean.
- `cd frontend && npx prettier --check src/routes/_layout/settings.tsx src/routes/_layout/-settings.test.tsx` → clean.
- `git show --name-only HEAD` → only the four allowed files in the T08 commit
  (`settings.tsx`, `-settings.test.tsx`, `tasks.md`, `notes.md`); no edits to
  `_layout.tsx`, `Sidebar.tsx`, `lib/settings.ts`, or `routeTree.gen.ts` (the
  latter regenerated as untracked working-tree state, additive only).

**Security review**: No SQL, no untrusted HTML, no secrets. Placeholder copy is a
static literal; data flows through the typed `settingsQueryOptions()` client; no
PII or "Nuasmeninta" handling applies (no vehicle dataset interaction at v1).

**Style / consistency**: Matches `lib/auth.ts` + `_layout/index.tsx` idioms. Comments
explain *why* the placeholder is spec-frozen and *why* there is no auth guard here —
both non-obvious facts that justify their inline notes per CLAUDE.md.

**Observations / follow-ups (non-blocking; do NOT roll into T08)**:
- The implementer surfaced (and chose not to fix, correctly per Boundary) a
  pre-existing knip drift in `frontend/src/lib/settings.ts`: three exported types
  (`SettingsBlob`, `SettingsRead`, `SettingsUpdate`) are flagged "Unused exported
  types". This is **T07's verification gap** — T07's notes show the suite stopped
  at `eslint` / `prettier` / `tsc` / `vitest` and never ran `make check-frontend`,
  which is the gate that includes knip. Out-of-scope for T08; should be addressed
  by either (a) folding into T07 as a verification-gap fix, or (b) a dedicated
  follow-up task. T09 / T10 will continue to fail `make check-frontend` until this
  is resolved.
- Consider promoting `SettingsValidationError` (currently a plain `Error` inline in
  `updateSettings`) to a dedicated exported class when the first form/UI lands and
  needs per-field 422 surfacing. Not actionable now.

## T09 review — 2026-04-25T16:50Z

**Verdict**: ACCEPT

**Rationale**: All seven verification points pass. `Sidebar.tsx` adds exactly one
`FiSettings` specifier to the existing `react-icons/fi` import (prettier expanded
the import to multi-line because the specifier list crossed its threshold — pure
formatting, not a new statement) and exactly one nav-items row
`{ label: "Settings", icon: FiSettings, to: "/settings" }`. The existing
`isActive = currentPath === item.to` rendering logic is untouched. The label
`Settings` is byte-exact (`grep -F 'Settings' Sidebar.tsx` matches the spec
literal in REQ-9 acceptance bullet 2). The new `Sidebar.test.tsx` file ships
3 non-trivial tests using the `routes/-_layout.test.tsx` memory-router harness
pattern (synthetic `createRootRouteWithContext<{ queryClient }>` + stub child
routes for every `to` in `navItems` so `<Link>` resolves), reuses the
`ROLE_OPTS = { hidden: true }` convention from `Navbar.test.tsx` to work around
jsdom's `display: none` collapse of the `display={{ base: 'none', md: 'flex' }}`
root, and asserts the active-state via Chakra's emitted CSS variable
(`font-weight: var(--chakra-font-weights-semibold)`) on the link's inner Flex.

**Verification commands run**:
- `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx` → 3 tests passed.
- `cd frontend && npx vitest run` → 12 files / 49 tests passed (matches T08
  baseline of 46 + 3 new; no regressions).
- `cd frontend && npx tsc --noEmit` → clean (Accept criterion).
- `cd frontend && npx eslint src/components/Common/Sidebar.tsx src/components/Common/Sidebar.test.tsx` → clean.
- `cd frontend && npx prettier --check src/components/Common/Sidebar.tsx src/components/Common/Sidebar.test.tsx` → clean.
- `git show --name-only HEAD` → exactly the four allowed files: `Sidebar.tsx`,
  `Sidebar.test.tsx`, `tasks.md`, `notes.md`. No edits to `_layout.tsx`,
  `lib/settings.ts`, `routes/_layout/settings.tsx`, or `routeTree.gen.ts`.

**Security review**: No SQL, no untrusted-input rendering (the label is a static
literal), no secrets, no PII. The icon import is from a vendored `react-icons/fi`
package and the `to` value is a hard-coded path. Nothing reflects user input.

**Style / consistency**: Comments explain the *why* per CLAUDE.md — the
top-of-file comment justifies the absence of the `-` prefix (file lives outside
`routes/`, so the TanStack Router `routeFileIgnorePrefix` doesn't apply); the
`ROLE_OPTS` block-comment cross-references the Navbar.test.tsx precedent and
explains the jsdom matchMedia gap; the inactive-assertion comment explains why
negation (`not.toHaveStyle`) is used rather than positive `normal`. No dead
code, no commented-out blocks, no trailing whitespace.

**Observations / follow-ups (non-blocking; do NOT roll into T09)**:
- The pre-existing knip drift in `frontend/src/lib/settings.ts` (3 unused
  exported types — `SettingsBlob`, `SettingsRead`, `SettingsUpdate`) flagged by
  T08 still blocks `make check-frontend`. Per the T09 review brief this is a
  T07 verification gap, NOT a T09 issue, so it does not affect this verdict.
  The planner has noted T10 will fold the fix in (consumer will
  `import type { SettingsRead }`).
- The implementer's note about `Sidebar.tsx` showing as "new file" in
  `git show` is an artifact of the initial-commit history — the file existed
  on disk untracked before T09 (alongside `Navbar.tsx`, also untracked) and
  was added to the index in this commit. The semantic change is still the
  minimal "+ FiSettings + one nav-items row" the spec requires; the apparent
  whole-file addition in the diff reflects git's view of an untracked → tracked
  transition, not an unscoped rewrite. Recommend the orchestrator note this
  for future reviewers so the same observation isn't re-flagged.

## T10 review — 2026-04-25T17:05Z

**Verdict**: ACCEPT (test track only — qa-engineer browser-probe is the remaining downstream gate, run separately per the task description)

**Rationale**: All six verification clusters pass. The two new test files (`backend/tests/modules/settings/test_integration.py` — 9 tests; `frontend/src/routes/_layout/-settings-flow.test.tsx` — 3 tests) cover every backend REQ (REQ-1 through REQ-6 plus REQ-10 file-presence) and the three frontend REQs in scope here (REQ-7, REQ-8, REQ-9). The two flagged-as-loose assertions are tight: REQ-5 brackets the 401 calls with `SELECT count(*)` pre/post and asserts `== 0` on both sides (lines 312-334), and REQ-10 asserts `len(matches) == 1` after globbing both possible filename forms (lines 371-377). The whitespace-collapse trick for the migration-content substring check (line 384) is sound — the wrapped form `op.create_table(\n        "user_settings"` collapses to `op.create_table( "user_settings"`, and the test accepts both that form and the non-wrapped variant; manually grepping the actual `7b7f2ebe1c9a_add_user_settings_table.py` confirms the wrapped form is what's on disk, so the trick is load-bearing and correct. Implementer correctly held T10 status at `⬜ pending` (annotated to call out the pending browser-probe step) and did NOT touch `frontend/src/lib/settings.ts` (verified via `stat -f %Sm` showing the T07 file mtime 16:29 predates both T10 files at 16:52 / 16:53).

**Verification commands run**:
- `cd backend && uv run pytest tests/modules/settings/test_integration.py -v` → 9/9 passed in 4.24s.
- `cd backend && uv run pytest` → 272 passed, 1 skipped, 2 xfailed, 1 xpassed (matches expected 263 + 9 = 272 baseline; no regressions).
- `cd frontend && npx vitest run src/routes/_layout/-settings-flow.test.tsx` → 3/3 passed.
- `cd /Users/netc/DEVELOPMENT/autointel && make check-backend` → exit 0; ruff + ruff format --check + mypy + vulture + deptry + pytest all green; 272 passed, coverage 94%.
- `cd /Users/netc/DEVELOPMENT/autointel && make check-frontend` → exit 0; eslint + prettier --check + tsc + knip + vitest all green; 13 files / 52 tests passed (matches expected 49 + 3 = 52 baseline; no regressions; knip clean).
- `git status` confirms only the four declared boundary files are modified/untracked: `backend/tests/modules/settings/test_integration.py` (untracked new), `frontend/src/routes/_layout/-settings-flow.test.tsx` (untracked new), `docs/specs/settings-foundation/notes.md` (modified), `docs/specs/settings-foundation/tasks.md` (modified, status-line annotation only). No edits outside boundary, no edits to `lib/settings.ts`.

**REQ-coverage walkthrough** (one bullet per assertion the user flagged as needing strict review):
- REQ-1 (line 144-183): inserts a `User` + `UserSettings(settings={"version": 1, "foo": "bar"})`, SELECT round-trips the dict, then `delete(User)` and `SELECT count(*)` post-delete asserts `== 0` (cascade delete verified at the Postgres FK layer). Tight.
- REQ-2 (line 191-218): pre-asserts `count == 0` for the seeded user, fires GET, post-asserts `count == 1`. Exactly-one row, not "at least one". Tight.
- REQ-3 (line 226-245): asserts presence of `settings` + `updated_at`, absence of `user_id` (with an explicit `f"user_id must not be exposed; got body={body!r}"` failure message), and `datetime.fromisoformat(...)` parses the `updated_at` value as ISO-8601 (handles both `Z` and `+00:00` suffixes). Tight.
- REQ-4 replace (line 253-275): seeds `{y: 2}` via PATCH, replaces with `{x: 1}`, asserts both `== {"version": 1, "x": 1}` AND `"y" not in replace.json()["settings"]`. Tight.
- REQ-4 422-missing-settings (line 278-288): PATCH `{}` → 422. Status-only — acceptable here because T02 schema unit tests exhaustively cover the validator's structure; integration test verifies the contract surface, not Pydantic's wire format.
- REQ-4 422-missing-version (line 291-304): PATCH `{"settings": {"foo": "bar"}}` → 422. Same rationale.
- REQ-5 (line 312-334): **strict on both clauses** — pre-asserts `count == 0`, GET → 401, PATCH → 401, post-asserts `count == 0` with explicit failure message `"unauthenticated requests must not insert any user_settings rows"`. Tight on the "no DB writes" requirement the user flagged.
- REQ-6 (line 342-355): asserts `/api/v1/settings/me` is in `paths`, both `get` and `patch` operations are present, and `tags == ["settings"]` exactly (not "contains 'settings'"). Tight.
- REQ-10 (line 363-402): **strict on the "exactly one" requirement the user flagged** — globs both `*_create_user_settings.py` (spec text) and `*_add_user_settings_table.py` (actual T05 filename), concatenates, asserts `len(matches) == 1`. A future stray file matching either pattern would fail loudly. The substring check uses whitespace-collapse to survive ruff/black line-wrapping (`op.create_table(\n        "user_settings"` → `op.create_table( "user_settings"` after collapse, and the test accepts both with-and-without the inserted space). The `JSONB` substring check is on the raw file content (not the normalized form), which is fine because `JSONB` itself is never wrapped or split.
- REQ-7 + REQ-9 frontend (lines 237-289): primes `["currentUser"]` cache to bypass the layout guard's `/users/me` fetch, queues `GET /api/v1/settings/me` → 200 with typed `SettingsRead` body, asserts heading "Settings" + literal placeholder "Settings will appear here as features are added." render via `findByRole`/`findByText`, asserts exactly one settings GET fired with `credentials: 'include'`, asserts the sidebar Settings link has `href="/settings"`, asserts the inner Flex carries `font-weight: var(--chakra-font-weights-semibold)` (active state). Mirrors T09's stable assertion idiom.
- REQ-8 frontend (lines 210-229): `/settings` initial entry, `/users/me` 401 × 2 queued (one for layout guard, one for login route's `beforeLoad`), asserts `router.state.location.pathname === "/login"` AND `router.state.location.search` matches `{redirect: "/settings"}`. Tight on URL + redirect param.
- REQ-9 inactive (lines 291-316): same harness at `/`, asserts the sidebar entry does NOT have semibold weight. Mirror-image of REQ-9 active.

**Knip drift — fixed by import-only**: `import type { SettingsRead, SettingsUpdate } from "@/lib/settings"` on line 38, USED at line 180 (typing `SETTINGS_PAYLOAD: SettingsRead`) and line 190 (typing `SETTINGS_PATCH_BODY: SettingsUpdate`). The third sub-test ends with a runtime `expect(SETTINGS_PATCH_BODY.settings.version).toBe(1)` (line 315) that anchors `SettingsUpdate` as a value-position consumption — not a dead `import type` that some linters strip. Knip exits clean under `make check-frontend`. The boundary widening allowed by the orchestrator (to edit `lib/settings.ts`) was correctly NOT exercised; mtime check confirms `lib/settings.ts` was untouched.

**Security review**: No SQL string-concatenation (all queries are SQLAlchemy `select()` / `delete()` with bound parameters). No secrets in test files (the `_TEST_PASSWORD = "Settings-T10-Secret"` is a fixture password, not a real credential). No PII / "Nuasmeninta" handling (no vehicle dataset interaction). No path traversal (the alembic-versions glob path is constructed from `Path(__file__).resolve().parents[3] / "alembic" / "versions"`, no untrusted input). No XSS (no untrusted strings reflected into JSX — fixtures are static literals).

**Style / consistency**: Both files mirror the AUTH-1 conventions cited in implementer notes (`-auth-flow.test.tsx` for the memory-router harness; `tests/modules/auth/test_login_logout.py` for the httpx + ASGITransport pattern). Comments explain the *why* per CLAUDE.md — the REQ-10 whitespace-collapse trick has an inline justification, the `{ hidden: true }` jsdom workaround references the `Navbar.test.tsx` precedent, and the typed fixtures explicitly note they exist to clear the knip drift. No dead code, no commented-out blocks, no trailing whitespace. ruff format / prettier / eslint / mypy / tsc all clean.

**Scope check**: Only the 4 declared boundary files touched. No unrelated refactors. Implementer correctly held T10's status at `⬜ pending` rather than flipping to `✅` (the orchestrator does the flip after browser-probe lands).

**Observations / follow-ups (non-blocking; do NOT roll into T10)**:
- The pre-existing T07 knip drift is now naturally closed by T10's typed imports — no `lib/settings.ts` edit was ever needed. T07's verification gap (failing to run `make check-frontend`) is closed by this task; no separate fix is needed.
- The implementer's notes flagged two pre-existing items that remain open and out of scope here: (a) E501 line-length errors in `app/core/config.py:50,54` (T03 / T04 surfaced); (b) the `tests/modules/test_integration_layout.py` allowed-prefix frozenset that requires per-context boundary widening (T04 surfaced). Both should be picked up by whichever future task next touches those files.
- The qa-engineer browser-probe is the remaining gate — it must visit `/settings` while authenticated, confirm the Sidebar entry shows active styling, and capture a DevTools network entry for the single `GET /api/v1/settings/me`. Findings should be appended to `notes.md` under a `## T10 browser-probe` section, after which the orchestrator may flip T10 to `✅`.
