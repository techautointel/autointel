# Implementation notes — dashboard-regional

Appended by implementer/debugger. One section per task.

---

### T01 notes

**Status: BLOCKED — boundary conflict needs planner refinement.**

#### Attempt 1 — boundary / spec conflict discovered before TDD test was written

While loading context for T01 I discovered a hard URL-path collision between
the spec's REQ-1 and an existing endpoint shipped by the prior
`dashboard-brand-model` spec.

**The collision (verbatim):**

- `dashboard-regional` REQ-1 asks for
  `GET /api/v1/vehicles/stats/by-region?granularity=county`.
- `backend/app/modules/vehicles/routes.py:1635` already defines
  `@router.get("/stats/by-region", response_model=StatsByRegion,
  response_model_exclude_defaults=True)` for `dashboard-brand-model` REQ-6.
  The handler accepts `Annotated[BrandModelFilters, Query()]` (model_config
  `extra="ignore"`) and returns a `StatsByRegion` envelope with shape
  `{snapshot_date, items: [{apskritis_code, apskritis_description_en,
  count}, ...], applied_filters?: {...}}` — county-only, filter-aware.

**Why I cannot satisfy T01 inside the declared boundary:**

1. FastAPI / Starlette matches routes by path + method, NOT by query
   parameter shape. I empirically confirmed this with a one-shot
   reproduction (`uv run python -c "..."`): when two `@router.get('/foo')`
   handlers exist, the FIRST registered handler wins for every request
   regardless of the query string. The second handler is unreachable.
2. Therefore appending a new `@router.get("/stats/by-region")` AFTER the
   existing one in `routes.py` would compile + start, but the new handler
   would never be invoked. The T01 happy-path test
   (`test_by_region_county_happy_path`) calls
   `GET /vehicles/stats/by-region?granularity=county` — that request
   would route to the existing brand-model handler and return the
   filter-aware envelope, NOT the new dashboard-regional envelope.
3. Inserting the new handler BEFORE the existing one makes my new
   handler win for ALL `/stats/by-region` requests — which BREAKS the
   ~10 existing tests in
   `backend/tests/vehicles/test_brand_model_stats.py` that assert the
   filter-aware envelope shape (no `granularity` field, has
   `apskritis_code` not `region_code`, supports `applied_filters` echo,
   honors brand/fuel/region/owner/status filters, etc.). Those tests
   currently exercise the live route via httpx; they would all fail.
4. The hot-spot reminder in the task brief is explicit:
   `routes.py` and `schemas.py` are append-only — do NOT reorder,
   rename, or refactor any existing exports. Modifying the existing
   `get_stats_by_region` handler / `StatsByRegion` schema to absorb the
   new shape (e.g. dispatching on `granularity` presence) is a refactor
   of an existing export and is therefore out-of-bounds. Adding a
   sibling handler at the same URL is unreachable per (1)–(2).

The conflict is not solvable inside T01's boundary; it requires a
spec/design decision that lives one level up.

#### Specific evidence

- `backend/app/modules/vehicles/routes.py:1635-1699` — existing
  `get_stats_by_region` handler (filter-aware, county-only, brand-model
  dashboard).
- `backend/app/modules/vehicles/schemas.py:1299-1338` — existing
  `RegionStatItem` + `StatsByRegion` schemas (uses `apskritis_code`,
  not `region_code`; no `granularity` field).
- `backend/app/modules/vehicles/schemas.py:1416,1426` — both names live
  in `__all__`.
- `backend/tests/vehicles/test_brand_model_stats.py:1051-1230` — ~6 live
  tests exercising the existing route + envelope.
- The new design.md (lines 173-176, 296) declares a NEW
  `StatsByRegion` schema with fields
  `{snapshot_date, granularity, items: [{region_code,
  region_description_en, count}]}` — class-name + URL collision with
  the existing one.

#### Resolution paths that need planner input (NOT chosen by implementer)

The planner has at least four viable refinements. Picking among them is
out of the implementer's scope:

1. **Re-URL the new endpoint** — e.g.
   `GET /stats/regional/by-region?granularity=...` (keeps the old route
   alive for the brand-model dashboard, sidesteps Starlette's first-
   match rule, and does NOT touch any existing test). This is the
   smallest-blast-radius change and would also rename the new
   `RegionCountItem` / `StatsByRegion` schemas to avoid class collision
   in `__all__`.
2. **Unify the two endpoints under one handler** — replace the existing
   `get_stats_by_region` with a dispatch handler that returns the
   filter-aware envelope when any `BrandModelFilters` axis is populated,
   and the new dashboard-regional envelope when `granularity` is
   present. Requires migrating the brand-model dashboard's frontend
   client + ~10 tests; non-trivial.
3. **Deprecate + rename the existing route** — rename the brand-model
   handler to `/stats/brand-model/by-region` (or similar), migrate its
   callers (`frontend/src/lib/brand-model.ts` + tests), then mount the
   new dashboard-regional handler at the freed `/stats/by-region` URL.
4. **Replace the existing route** — remove the brand-model handler
   entirely and rely on the new endpoint for both dashboards, accepting
   the loss of `BrandModelFilters` integration on the regional axis. By
   far the largest blast radius.

Per CLAUDE.md "Hard rules" + the implementer brief's `Boundary conflict
— needs planner refinement` instruction, I am stopping here without
writing any code or test, marking T01 ❌ blocked, and returning control
to the orchestrator. No files outside `docs/specs/dashboard-regional/`
were modified on this attempt.

#### Files touched on attempt 1

- `docs/specs/dashboard-regional/tasks.md` — T01 status flipped
  ⬜ → 🔄 → ❌ blocked.
- `docs/specs/dashboard-regional/notes.md` — this file (created).

No backend or frontend source files, no schema/route edits, no fixture
file. Tree is clean of code changes from this attempt.

#### Resolution applied (orchestrator, 2026-04-28)

Took resolution path #1 (re-URL the new endpoint). Updated `spec.md`, `design.md`, and `tasks.md` via search/replace:
- URL: `/stats/by-region` → `/stats/regional/by-region`
- URL: `/stats/by-region/composition` → `/stats/regional/composition`
- Schema: `StatsByRegion` → `StatsRegionalByRegion`
- Schema: `StatsByRegionComposition` → `StatsRegionalComposition`
- Schema: `RegionCountItem` → `RegionalCountItem`
- Schema: `RegionCompositionItem` → `RegionalCompositionItem`

The other regional endpoints (`/stats/region/{region_code}/brands`, `/stats/region/{region_code}/composition`) use a distinct `/stats/region/` prefix and don't collide. T01 unblocked; re-invoking implementer.

#### Attempt 2 — green after URL re-prefix resolution (2026-04-28)

With the URL collision resolved at the spec level, T01 implementation
proceeded straight through the TDD loop with no further blockers.

What I did:

- Hand-crafted `backend/tests/vehicles/fixtures/sample-regional.csv`
  (14 rows; 69-column publisher header). Distribution: KAU=6, VIL=5,
  KLA=3 across the `apskritis` axis; 5 distinct municipalities — 3
  inside `URBAN_MUNICIPALITIES` (`Vilniaus m. sav.`, `Kauno m. sav.`,
  `Klaipėdos m. sav.`) and 4 outside it (`Trakų r. sav.`,
  `Prienų r. sav.`, `Kaišiadorių r. sav.`, `Kretingos r. sav.`); 8
  brands; both owner types; ages 1..35 spanning ≥3 distinct
  `vehicle_age_years` values. Wide enough for T02–T07 to reuse without
  re-authoring.
- Wrote `test_by_region_county_happy_path` in
  `backend/tests/vehicles/test_regional.py` mirroring the
  `test_brand_model_stats.py` httpx + `_seed_user` + `stream_ingest_legacy`
  harness. RED on first run with status 404 (no route) — exactly the
  expected pre-implementation reason.
- Created `backend/app/modules/vehicles/regional.py` with
  `stats_by_region(session, snapshot_date, *, granularity="county")` —
  single LEFT-JOIN GROUP BY through `apskritis` mirroring
  `stats._grouped_stats_with_lookup`'s NULL-bucket rule verbatim.
  Helper raises `ValueError` for any granularity other than
  `"county"` so T04 can flip the dispatch on without changing the
  signature.
- Added `Granularity = Literal["county", "municipality"]`,
  `RegionalCountItem`, `StatsRegionalByRegion` to `schemas.py`
  (append-only; placed in `__all__` alphabetically). Class names carry
  the `Regional` prefix so they don't collide with the existing
  brand-model `RegionStatItem` / `StatsByRegion` exports.
- Mounted `GET /stats/regional/by-region` in `routes.py` (append-only
  block at end of file; imports of the new `regional` module + the new
  schemas added inline near the route handler so the existing alphabetic
  import block stays untouched). The handler reuses the
  `services.resolve_snapshot_date` + 404 empty-DB pattern shipped by
  every other `/vehicles/*` route.

Decisions worth remembering:

- The granularity dispatch is plumbed all the way through the helper
  signature at T01 so T04 only widens the helper body, not the route
  layer. The route's `Literal["county", "municipality"]` annotation
  already routes invalid values to a 422 BEFORE the handler runs;
  T04 can ship its 422 test without backend code changes.
- The 14-row fixture is intentionally over-spec for T01 (the happy
  path only needs counties) so T02–T07 don't need to extend it — the
  full regional matrix lives in one file. `_FIXTURE_PATH` /
  `_TEST_EMAIL` constants in `test_regional.py` stay reusable across
  the whole spec's task family.
- I added `noqa: F401` for `regional` and the three new schemas at
  the import site near the bottom of `routes.py` would have been
  unnecessary (the imports ARE used by the new handler), so no noqa
  was needed — the existing `noqa: E402` at the bottom-of-file imports
  is the only quiet for this block.
- `make check-backend` green on first attempt after fixing two ruff
  nits caught by `ruff check`: an EN DASH (`–`) in `regional.py`'s
  module docstring (replaced with `-`) and a 94-char line in
  `schemas.py`'s `RegionalCountItem` docstring (split across two
  lines). Test count: 1068 passed + 1 skipped + 2 xfailed + 1 xpassed
  (no regression).

#### Files touched on attempt 2

- `backend/tests/vehicles/fixtures/sample-regional.csv` (new, 14 rows)
- `backend/tests/vehicles/test_regional.py` (new, 1 test)
- `backend/app/modules/vehicles/regional.py` (new, ~135 lines)
- `backend/app/modules/vehicles/routes.py` (append-only, +1 route + 1
  schema import block)
- `backend/app/modules/vehicles/schemas.py` (append-only, +1 type
  alias + 2 classes; `__all__` extended in alphabetical position)
- `docs/specs/dashboard-regional/tasks.md` (T01 status flip ⬜ → 🔄
  → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T02 notes

#### Attempt 1 — green on first run (TDD RED → GREEN → gate)

What I did:

- Wrote `test_urban_municipalities_membership` in
  `backend/tests/vehicles/test_regional.py` (appended below the T01
  block under a `T02 — URBAN_MUNICIPALITIES` section header). RED on
  first run with `ImportError: cannot import name
  'URBAN_MUNICIPALITIES' from 'app.modules.vehicles.services'` — the
  expected pre-implementation failure.
- Added `URBAN_MUNICIPALITIES` as a module-level `frozenset[str]` in
  `backend/app/modules/vehicles/services.py` directly below
  `_EMPTY_SENTINELS` (ahead of `_PARSE_FAILURE_LOGGER`). The
  multi-line block-style frozenset literal carries a 9-line docstring
  that cites spec § Pre-resolved decision 4 + Constraints "Hardcoded
  urban classification" and warns future-maintainers that drift trips
  the gate. Casing is byte-exact with `savivaldybe.code` so the T07
  classifier can compare without normalisation. Added
  `URBAN_MUNICIPALITIES` to `__all__` in alphabetical position (after
  `LOOKUP_TABLE_MAP`, before `ImportLogResult`).
- Test passed on the second run (post-implementation).

Decisions worth remembering:

- The test asserts via three independent assertions (isinstance, len,
  set-equality) rather than a single compound assertion so a future
  drift can be diagnosed at-a-glance from the failure message.
- Two ruff nits surfaced on the first `make check-backend` pass:
  (a) E501 line length on a long f-string assertion message (split
  by hoisting `len(...)` into an `actual_len` local), and (b) SIM300
  "Yoda condition" on `assert URBAN_MUNICIPALITIES == frozenset(...)`
  — fixed by hoisting the literal into a `canonical` local and
  flipping the order to `assert canonical == URBAN_MUNICIPALITIES`.
  ruff still treats the LHS-frozenset form as the literal-on-the-left
  case, but with the named local on the LHS the rule no longer fires.
- `make check-backend` final tally: 1069 passed, 1 skipped, 2 xfailed,
  1 xpassed (was 1068 passed pre-T02 — clean +1).

#### Files touched on T02

- `backend/app/modules/vehicles/services.py` (added `URBAN_MUNICIPALITIES`
  constant + docstring directly below `_EMPTY_SENTINELS`; added the name
  to `__all__`)
- `backend/tests/vehicles/test_regional.py` (appended
  `test_urban_municipalities_membership` under a new T02 section
  header — no changes to the T01 block)
- `docs/specs/dashboard-regional/tasks.md` (T02 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T03 notes

#### Attempt 1 — green on Accept criteria; knip flag deferred to T10 per spec author

What I did:

- Added `leaflet ^1.9.4` and `react-leaflet ^4.2.1` to `dependencies`,
  and `@types/leaflet ^1.9` to `devDependencies` in `frontend/package.json`,
  inserted in alphabetical position relative to neighbouring entries
  (after `axios`, between `react-icons` and `recharts`, after
  `@types/jest-dom` for the type package).
- Ran `npm install` from `frontend/`. Lockfile delta: 5 packages added —
  `leaflet`, `react-leaflet`, `@types/leaflet`, plus two transitive deps
  pulled by `react-leaflet@4.2.1` (`@react-leaflet/core@^2.1.0` and
  `@types/geojson` via `@types/leaflet`). 0 vulnerabilities.
- `npm run build` → green in 3.33s, 2723 modules transformed, 1.08 MB
  output bundle. The build did NOT pull in the leaflet code into the
  bundle (deps are declared but no source file imports them yet — Vite
  tree-shakes correctly), so no `react-leaflet 5.x` / React-19
  accidental bump occurred.
- `npm test -- --run` → 52 test files / 541 tests passed (no
  regressions vs pre-T03 baseline; same suite size as the prior
  fleet-overview state). Pre-existing jsdom CSS-parser noise is
  unchanged and unrelated to leaflet.

Decisions worth remembering:

- The spec's T03 Accept clause is intentionally narrower than the
  default `make check-frontend` gate: it lists only `npm install &&
  npm run build` + `npm test`, with the explicit Description note
  "this addition is human-approved per the 2026-04-27 callout in
  `spec.md` Constraints; no further gate." This is the spec author
  flagging that the full gate's `knip` step WILL fail at T03 because
  no source file imports the new deps yet. T03's Accept is honoured;
  the broken `knip` step is an expected, time-boxed condition.
- `make check-frontend` currently fails ONLY at the knip step —
  eslint, prettier --check, tsc, vitest are all green. Knip output:
  > Unused dependencies (2): leaflet, react-leaflet
  > Unused devDependencies (1): @types/leaflet
  This is structurally identical to the `recharts` case already
  handled by `frontend/knip.config.ts`'s `ignoreDependencies` array.
- T10 (the task that wires `import "leaflet/dist/leaflet.css"` in
  `main.tsx` and the runtime `react-leaflet` imports in
  `RegionalMap.tsx`) will resolve the knip flag automatically — once
  the deps are imported by source code, knip stops calling them
  unused. Until then the gate is intentionally amber on this one
  step.
- Boundary discipline: T03's Boundary is exactly two files
  (`package.json`, `package-lock.json`). Adding the three deps to
  `frontend/knip.config.ts`'s `ignoreDependencies` array would have
  greened `make check-frontend` on a single targeted edit (the
  recharts precedent), but is OUT of T03's declared boundary and the
  Description's "no further gate" carve-out gives the alternate
  resolution path (defer to T10's natural import-side fix).

Follow-up for the orchestrator / next implementer:

- If T04–T09 are scheduled before T10 and the orchestrator's
  pre-flight gate enforces full `make check-frontend` greenness
  (rather than per-task Accept clauses), the next implementer
  invocation can extend T10's Boundary to also touch
  `frontend/knip.config.ts`, OR the planner can refine T03 in-place
  to add the three deps to `ignoreDependencies` at install time
  (matching the recharts precedent). Both are zero-blast-radius;
  picking is a planner call, not an implementer call.

#### Files touched on T03

- `frontend/package.json` (+1 dep `leaflet`, +1 dep `react-leaflet`,
  +1 devDep `@types/leaflet`; alphabetic positions preserved)
- `frontend/package-lock.json` (5 packages added; lockfile-version
  unchanged; no peer-dep warnings)
- `docs/specs/dashboard-regional/tasks.md` (T03 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T04 notes

#### Attempt 1 — green on first run (TDD RED → GREEN → gate)

What I did:

- Appended 3 new tests under a `T04` section in
  `backend/tests/vehicles/test_regional.py`:
  `test_by_region_municipality_happy_path`,
  `test_by_region_invalid_granularity_422`,
  `test_by_region_empty_db_404` (parametrised over both granularities).
  RED on first run: only the municipality happy-path failed (with the
  expected `ValueError: unsupported granularity 'municipality'` from
  T01's defensive guard). The 422 + empty-DB-404 tests were already
  green pre-implementation because (a) the route's `Literal["county",
  "municipality"]` annotation already 422s `?granularity=foo` from
  pydantic before the handler runs, and (b) the empty-DB-404 branch in
  `get_stats_regional_by_region` runs BEFORE the helper dispatch, so
  the contract holds for both granularities without further code.
  Including these two tests still adds value as the spec's coverage
  matrix for REQ-2 + REQ-6.
- Refactored `regional.stats_by_region` from a single-branch helper
  into a public dispatch wrapper + two private branches:
  `_stats_by_region_county` (the T01 LEFT-JOIN-through-`Apskritis`
  body verbatim) and `_stats_by_region_municipality` (new — `GROUP BY
  VehicleSnapshot.savivaldybe`). The public function's signature is
  unchanged; the route layer's call site stays byte-exact.
- The municipality branch GROUPs against the plain
  `VehicleSnapshot.savivaldybe` `String` column (NOT a lookup-FK
  join). NULL `savivaldybe` collapses into the `"Unknown"` bucket;
  `region_description_en` is always `None` on this path because there
  is no `Savivaldybe` lookup table to source descriptions from.
- Routes.py was NOT touched — T01 already plumbed `granularity` all
  the way through the route handler to the helper, so widening the
  helper body is sufficient.

Decisions worth remembering:

- **There is no `Savivaldybe` lookup table.** The publisher's CSV
  stores municipality as a free-text `SAVIVALDYBE` column ingested
  verbatim into `VehicleSnapshot.savivaldybe: Mapped[str | None]`
  (see `models.py:277`). I considered creating one but rejected it:
  (a) out of T04's boundary, (b) the `RegionalCountItem` schema
  declares `region_description_en: str | None`, so emitting `None`
  satisfies the contract, (c) the design.md explicitly anticipates
  this — "municipality joins `savivaldybe` instead of `apskritis`"
  reads as a column comparison, not a table join, given the data
  model. Future tasks (T07 urban-rural classifier) compare the row's
  `savivaldybe` string against the `URBAN_MUNICIPALITIES` frozenset
  with no normalisation, so the stored casing is the join key.
- **Route handler stays untouched.** The 422 invalid-granularity
  test validates that this is correct: pydantic's `Literal` validator
  rejects `?granularity=foo` BEFORE the handler is invoked, surfaced
  as the standard FastAPI 422 envelope. No backend code addition
  needed for the 422 contract — the test merely pins the existing
  behaviour against future drift.
- **Empty-DB-404 was pre-implemented.** The route's
  `services.resolve_snapshot_date(...) is None` check + 404 raise
  predates the helper dispatch, so the contract holds for any
  granularity. The new test exercises both branches to lock that
  contract in place.
- `make check-backend` final tally: 1072 passed, 1 skipped, 2
  xfailed, 1 xpassed (was 1069 pre-T04 — clean +3 tests).
  ruff/mypy/vulture/deptry all green; ruff format reformatted
  `regional.py` (removed an end-of-line-too-long break in the
  ValueError message) + `test_regional.py` (no functional changes,
  just whitespace) on first invocation.

#### Files touched on T04

- `backend/app/modules/vehicles/regional.py` (split single-branch
  `stats_by_region` into wrapper + 2 private helpers; +57 lines net)
- `backend/tests/vehicles/test_regional.py` (appended 3 tests under
  a new `T04` section header — no changes to T01/T02 blocks)
- `docs/specs/dashboard-regional/tasks.md` (T04 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T05 notes

#### Attempt 1 — green on first run (TDD RED → GREEN → gate)

What I did:

- Appended 4 tests under a `T05` section in
  `backend/tests/vehicles/test_regional.py`, all matching the `-k
  composition_all` Accept clause:
  `test_regional_composition_all_county_happy_path`,
  `test_regional_composition_all_municipality_happy_path`,
  `test_regional_composition_all_invalid_granularity_422`,
  `test_regional_composition_all_empty_db_404` (parametrised over both
  granularities). RED on first run — all 4 failed with FastAPI's
  default `404 {"detail": "Not Found"}` (route not yet mounted), the
  expected pre-implementation reason.
- Added `RegionalCompositionItem` + `StatsRegionalComposition` to
  `schemas.py` directly below `StatsRegionalByRegion` (append-only;
  both names extended into `__all__` in alphabetical position).
  `RegionalCompositionItem` carries `total` + `juridinis` raw counts
  alongside the server-rounded `juridinis_pct` so a future client
  could re-derive the ratio at higher precision.
- Added `stats_by_region_composition(session, snapshot_date, *,
  granularity)` to `regional.py` with the same county-vs-municipality
  dispatch shape as `stats_by_region`. The county branch LEFT-JOINs
  through `Apskritis` AND `ValdTipas`; the municipality branch GROUPs
  by the free-text `VehicleSnapshot.savivaldybe` column AND
  LEFT-JOINs `ValdTipas`. Both branches use the same conditional-sum
  expression `SUM(CASE WHEN vald_tipas.code = 'Juridinis' THEN 1 ELSE
  0 END)` so the corporate-concentration aggregate stays in a single
  round-trip per the REQ-5 "no N+1 fan-out" contract. Items are
  ordered `region_code` ASC (REQ-5; client sorts client-side per
  ranking).
- `juridinis_pct` is rounded server-side to 4 decimals via the small
  helper `_juridinis_pct(juridinis, total)` which short-circuits
  `total == 0 → 0.0` per REQ-5 acceptance edge case (and per T16's
  `test_juridinis_pct_zero_when_total_zero` placeholder). A bucket
  emitted by the GROUP BY always has `total ≥ 1`, but the contract
  is explicit so the helper exists.
- Mounted `GET /stats/regional/composition` in `routes.py`
  (append-only; placed below the existing `get_stats_regional_by_region`
  block with its own schema-import line + module-level docstring
  comment block citing T05). Reuses `services.resolve_snapshot_date`
  + 404 empty-DB pattern verbatim.

Decisions worth remembering:

- **Conditional aggregate via `case((cond, val), else_=...)`**. SQLAlchemy
  2.x's `case` constructor takes positional `(cond, val)` tuples
  followed by `else_`; the older 1.x `case([(cond, val)], else_=)`
  bracketed shape is deprecated. The municipality branch's GROUP BY
  by the free-text column still benefits from the LEFT-JOIN against
  `ValdTipas` (no FK ambiguity — `vald_tipas_id` is a single FK on
  the snapshot row).
- **Sort order is `region_code` ASC, not `total` DESC** (REQ-5
  acceptance). The client sorts client-side for the two ranking
  displays — server-side asc-by-code keeps the contract independent
  of what the client wants to rank against (juridinis_pct,
  avg_vehicle_age_years).
- **Lithuanian-locale ordering**. The municipality-asc test asserts
  Python lexicographic sort (`==  sorted(codes)`) is satisfied for
  the 7 fixture strings — they happen to be ASCII-prefix-distinct so
  Postgres' default text collation matches Python's `<` comparison.
  No collation override needed.
- The `desc` import in `regional.py` survives because the existing
  T01/T04 helpers still use it for `count desc` ordering. Only the
  T05 helpers use `region_code asc` (no `desc` wrapper).
- `make check-backend` final tally: 1076 passed, 1 skipped, 2 xfailed,
  1 xpassed (was 1072 pre-T05 — clean +4 tests). ruff/format/mypy/
  vulture/deptry all green; ruff format reformatted `regional.py`
  (collapsed two helper signatures' newline placement) + the new
  T05 test block in `test_regional.py` (whitespace only).

#### Files touched on T05

- `backend/app/modules/vehicles/regional.py` (added
  `stats_by_region_composition` + 2 private helpers + `_juridinis_pct`;
  `__all__` extended; +183 lines net)
- `backend/app/modules/vehicles/schemas.py` (append-only; added
  `RegionalCompositionItem` + `StatsRegionalComposition`; `__all__`
  extended in alphabetical position)
- `backend/app/modules/vehicles/routes.py` (append-only; mounted
  `GET /stats/regional/composition` below the existing T01 route + 1
  schema import block)
- `backend/tests/vehicles/test_regional.py` (appended 4 tests under
  a new `T05` section header — no changes to T01/T02/T04 blocks)
- `docs/specs/dashboard-regional/tasks.md` (T05 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T06 notes

#### Attempt 1 — green on second TDD pass (one mypy nit)

What I did:

- Appended 4 tests under a `T06` section in
  `backend/tests/vehicles/test_regional.py` matching the `-k brands`
  Accept clause: `test_region_brands_county_happy_path` (top-brands
  for KAU, ≤10 contract, sort-desc check, 5-distinct-brands payload),
  `test_region_brands_municipality_happy_path` (granularity inferred
  for `Vilniaus m. sav.`, 4-distinct-brands payload),
  `test_region_brands_unknown_region_404` (`/ZZZ/brands` → 404
  byte-exact `"region not found"`), and `test_region_brands_empty_db_404`
  (REQ-6 for this endpoint — empty-DB envelope wins over unknown-region
  envelope by route ordering). Added a `_STATS_REGION_BRANDS_PREFIX`
  module constant. RED on first run (Starlette default 404 — route
  not yet mounted).
- Added `stats_region_brands(session, snapshot_date, region_code)` to
  `regional.py` — public entry-point returns
  `tuple[Literal["county", "municipality"], list[dict[str, Any]]]`
  via inline literal returns (so mypy narrows correctly without a
  cast). Lookup-then-dispatch logic: probe `apskritis.code` first; if
  hit, run the county branch; else probe whether ANY row in the
  snapshot has `savivaldybe == region_code` via a
  `select(exists().where(...))` subquery (cheap LIMIT-1-equivalent —
  see decision #1 below); if hit, run the municipality branch; else
  raise `UnknownRegionError`.
- Added `UnknownRegionError(LookupError)` next to the helper. The
  route layer catches the exact exception type and converts to
  `HTTPException(404, "region not found")`.
- Added `RegionBrandItem` (only `marke` + `count`) and
  `StatsRegionBrands` (`{snapshot_date, region_code, granularity,
  items}`) to `schemas.py` directly below `StatsRegionalComposition`.
  Both names slotted into `__all__` in alphabetical position
  (`RegionBrandItem` before `RegionStatItem`; `StatsRegionBrands`
  before `StatsRegionalByRegion`, since `B` < `a` in ASCII — same
  ordering rule the existing `__all__` already follows).
- Mounted `GET /stats/region/{region_code}/brands` in `routes.py`
  (append-only block at end of file with its own schema-import line +
  module-level docstring comment block citing T06). Empty-DB-404 check
  (`services.resolve_snapshot_date is None → 404 no snapshots
  ingested yet`) runs BEFORE the helper call, so the empty-DB envelope
  wins over the unknown-region envelope when the DB is empty (per the
  acceptance bullet — "empty DB → byte-exact 'no snapshots ingested
  yet'").

Decisions worth remembering:

- **`VehicleSnapshot` has a composite PK `(snapshot_date, row_hash)`
  and no `id` column** — my first municipality-probe attempt used
  `select(VehicleSnapshot.id).limit(1)` and crashed with
  `AttributeError`. Switched to
  `select(exists().where(snapshot_date=..., savivaldybe=...))` which
  is idiomatic SQLAlchemy 2.x for "does any row match" without
  needing a column to project. ~Same wall-time as `LIMIT 1` on the
  existing `(snapshot_date, savivaldybe)` index footprint from
  `data-ingestion-tp` REQ-2.
- **Granularity Literal needed inline** — the helper returns
  `tuple[Literal["county", "municipality"], ...]`. Originally I
  assigned `granularity = "county"` to a local before returning, but
  mypy widened the local to `str` and then complained about
  `StatsRegionBrands(granularity=str_value)`. Inlining the literals
  on the `return` statements (`return "county", items`) makes mypy
  narrow correctly — no `cast()` needed.
- **`UnknownRegionError` derives from `LookupError`, not `Exception`**
  — semantically it IS a lookup failure ("region not found in any
  lookup"). The route layer catches the exact type so unrelated
  lookup failures inside the helper still bubble up.
- **County wins on ambiguous ties** — the helper checks
  `apskritis.code` first; if found, returns immediately without
  probing `savivaldybe`. This matches REQ-3's docstring contract.
  In the canonical LT data, `apskritis.code` (3-letter codes like
  `VIL`) and `savivaldybe` (full LT names like `Vilniaus m. sav.`)
  cannot collide, but the contract is explicit.
- **`Nuasmeninta` rows are pass-through** — the GROUP BY's
  `MARKE='Nuasmeninta'` rows simply form a `Nuasmeninta` bucket if
  they rank in the top-10. No special handling. NULL-MARKE rows are
  dropped by `WHERE marke IS NOT NULL` (the chart shows brand names,
  not "Unknown" — different from the by-region NULL-FK collapse).
- `make check-backend` final tally: 1080 passed, 1 skipped, 2
  xfailed, 1 xpassed (was 1076 pre-T06 — clean +4 tests).
  ruff check / format / mypy / vulture / deptry / pytest all green.
  Two ruff format reformats (`regional.py` line-wrap nits in the
  new helper docstring, plus minor whitespace on the new T06 test
  block) on first invocation; mypy needed the inline-Literal fix
  described above.

#### Files touched on T06

- `backend/app/modules/vehicles/regional.py` (added
  `UnknownRegionError` exception class + `stats_region_brands`
  public helper + 2 private helpers; +127 lines net; `__all__`
  extended)
- `backend/app/modules/vehicles/schemas.py` (append-only; added
  `RegionBrandItem` + `StatsRegionBrands`; `__all__` extended in
  alphabetical positions)
- `backend/app/modules/vehicles/routes.py` (append-only; mounted
  `GET /stats/region/{region_code}/brands` below the existing T05
  route + 1 schema import block)
- `backend/tests/vehicles/test_regional.py` (appended 4 tests under
  a new `T06` section header + 1 module constant
  `_STATS_REGION_BRANDS_PREFIX`; no changes to T01/T02/T04/T05
  blocks)
- `docs/specs/dashboard-regional/tasks.md` (T06 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T07 notes

#### Attempt 1 — green on first run (TDD RED → GREEN → gate)

What I did:

- Appended 5 tests under a `T07` section in
  `backend/tests/vehicles/test_regional.py` matching the `-k
  region_composition` Accept clause:
  `test_region_composition_county_happy_path` (KAU urban=4 rural=2,
  fizinis=5 juridinis=1, mean age 79/6 ≈ 13.1667),
  `test_region_composition_urban_municipality_happy_path` (`Vilniaus m.
  sav.` urban=4 rural=0 — the whole municipality is in
  `URBAN_MUNICIPALITIES`),
  `test_region_composition_rural_municipality_happy_path` (`Trakų r.
  sav.` urban=0 rural=1 — outside the urban set),
  `test_region_composition_unknown_region_404` (`/ZZZ/composition` →
  404 byte-exact `"region not found"`), and
  `test_region_composition_empty_db_404` (REQ-6 for this endpoint —
  empty-DB envelope precedes the unknown-region envelope). RED on first
  run with status 404 from Starlette default (route not yet mounted) —
  exactly the expected pre-implementation reason.
- Added `UrbanRuralSplit`, `OwnerTypeSplit`, `StatsRegionComposition`
  schemas to `schemas.py` directly below `StatsRegionBrands`
  (append-only). `OwnerTypeSplit` carries `fizinis: int = 0`,
  `juridinis: int = 0`, `unknown: int = 0` defaults so the route's
  `response_model_exclude_defaults=True` strips empty buckets from the
  wire format — this is the "appears only when rows with NULL
  vald_tipas_id exist" rule from REQ-4 acceptance, implemented via the
  simpler-of-the-two strategies offered by the task description. All 3
  names slotted into `__all__` in alphabetical position.
- Added `stats_region_composition(session, snapshot_date, region_code)`
  to `regional.py` reusing T06's lookup-then-dispatch pattern verbatim:
  probe `apskritis.code` first; if hit → county branch (sums
  urban/rural across the snapshot rows in that county via SQL `CASE
  WHEN savivaldybe IN URBAN_MUNICIPALITIES`); else probe whether any
  row in the snapshot has `savivaldybe == region_code`; if hit →
  municipality branch (whole region urban-or-rural, decided once in
  Python before the aggregate query); else raise `UnknownRegionError`
  (route layer maps to 404 byte-exact `"region not found"`).
- The county branch's SQL uses 5 conditional `func.sum(case(...))`
  aggregates (urban, rural, fizinis, juridinis, unknown) plus
  `func.avg(vehicle_age_years)` — single round-trip, no per-row
  classification in Python. The municipality branch is a similar
  4-axis aggregate with `urban_rural` filled in from the
  Python-evaluated `is_urban` flag.
- Mounted `GET /stats/region/{region_code}/composition` in `routes.py`
  (append-only block above the existing `__all__`; new schema-import
  line + module-level docstring comment block citing T07). The route
  uses `response_model_exclude_defaults=True` so the `OwnerTypeSplit`
  defaults (zero buckets) are stripped from the JSON, satisfying the
  spec's "unknown bucket appears only when rows with NULL
  vald_tipas_id exist" rule.

Decisions worth remembering:

- **`unknown` field strategy: defaults + `response_model_exclude_defaults`.**
  The task description says "pick the simpler implementation". Picking
  the always-declared-with-default-0 path (vs. emitting/omitting the
  key at the route-handler layer) means there's exactly one source of
  truth for the JSON shape — pydantic — and the route handler stays
  ignorant of which bucket happens to be empty. Ditto for `fizinis` /
  `juridinis`: when those buckets are zero, they get stripped too. The
  client should treat absent-or-zero identically; the
  `test_region_composition_rural_municipality_happy_path` test
  explicitly asserts `body["owner_type"].get("fizinis", 0) == 0` to
  pin this contract.
- **Importing `URBAN_MUNICIPALITIES` from `services` is safe.** The
  module-header comment in `regional.py` says "MUST NOT import
  services (circular)", but `services.py` does NOT import `regional`,
  so a one-way constant import is acyclic. Importing the frozenset at
  module level (rather than re-defining it locally) keeps the spec's
  "single source of truth" invariant (the T02 verbatim-membership test
  is the gate).
- **Rural classification includes NULL-savivaldybe rows.** REQ-4 says
  "rural = everything else" — I read that as "every row that is not
  urban". A row with NULL `savivaldybe` cannot be classified urban
  (the membership test fails), so it falls through to rural per the
  spec. The T06 fixture has no NULL `savivaldybe` rows so this branch
  isn't directly exercised; but the SQL `CASE WHEN savivaldybe IN
  (URBAN_MUNICIPALITIES) THEN 0 ELSE 1` works correctly because SQL's
  `NULL IN (set)` evaluates to NULL (not true), pushing into the
  `ELSE 1` arm — same outcome.
- **`unknown` counts NULL `vald_tipas_id`, not NULL `vald_tipas.code`.**
  The conditional uses `VehicleSnapshot.vald_tipas_id.is_(None)` so
  rows whose FK is NULL count as `unknown`. Using `ValdTipas.code IS
  NULL` would also catch hypothetical lookup-rows with a NULL code,
  which is not the spec's intent. The T07 fixture has no NULL FKs so
  the contract is locked by the schema default + handler logic; T16's
  cross-cutting tests can add a NULL-FK row if drift becomes a
  concern.
- `make check-backend` final tally: 1085 passed, 1 skipped, 2 xfailed,
  1 xpassed (was 1080 pre-T07 — clean +5 tests). ruff check + format,
  mypy, vulture, deptry, pytest all green on the first invocation —
  no nits surfaced. Wall-clock ~2:43.

#### Files touched on T07

- `backend/app/modules/vehicles/regional.py` (added
  `stats_region_composition` public helper + 2 private branches +
  `_classify_urban` + `_materialise_composition_row`; +220 lines net;
  `__all__` extended; new `URBAN_MUNICIPALITIES` import)
- `backend/app/modules/vehicles/schemas.py` (append-only; added
  `UrbanRuralSplit` + `OwnerTypeSplit` + `StatsRegionComposition`;
  `__all__` extended in 3 alphabetical positions)
- `backend/app/modules/vehicles/routes.py` (append-only; mounted
  `GET /stats/region/{region_code}/composition` above the existing
  `__all__` + 1 schema import block)
- `backend/tests/vehicles/test_regional.py` (appended 5 tests under
  a new `T07` section header; no changes to T01/T02/T04/T05/T06
  blocks)
- `docs/specs/dashboard-regional/tasks.md` (T07 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T08 notes

#### Attempt 1 — upstream-not-found surprise + fallback path + size-cap juggling

**Headline surprise: the spec-named upstream repository does not exist.**
`https://github.com/AlgimantasZilinskas/Lithuania-GeoJSON` is HTTP 404
on both the GitHub API (`api.github.com/repos/...`) and the web URL.
GitHub search with `q=Lithuania+geojson+counties+municipalities` returns
0 hits; broadening to `q=Lithuania+geojson` returns 2 alternatives. We
took the REQ-18-anticipated fallback path ("simplify with mapshaper or
fall back to Natural Earth subset") and substituted with the closest
viable alternative: `seporaitis/lt-geojson@128ac949c89` (OSM-derived
via Overpass-Turbo, ODbL license — NOT CC BY 4.0). The README documents
this substitution exhaustively.

What I did:

- Downloaded the two raw OSM exports from
  `seporaitis/lt-geojson@128ac949c89/geojson/{counties,municipalities}.geojson`
  via raw.githubusercontent.com.
- Wrote a Node transform script (lived at `/tmp/transform-lt-geojson.mjs`,
  not vendored — output is the source of truth) that:
  1. Filters out Point label features (Overpass exports each admin
     unit as 1 polygon + 1 point label; raw counts were 20 / 114 →
     polygon counts are 10 / 60 exactly).
  2. Strips ~40 OSM cruft props per feature (`name:ru`, `wikidata`,
     `geonames:id`, ISO codes, etc.) keeping only what the dashboard
     needs to join + label.
  3. Rewrites county properties to `{code, name_lt, name_en}` where
     `code` is the 3-letter LT code (`VIL`, `KAU`, `KLA`, ...) that
     matches `apskritis.code` in the backend lookup table verbatim.
     Hard-coded the OSM-name → 3-letter-code mapping for the 10
     counties (e.g. `Vilniaus apskritis` → `VIL`).
  4. Rewrites municipality properties to `{name, name_full_lt}` where
     `name` is the publisher's abbreviated form (`Vilniaus m. sav.`,
     `Kauno r. sav.`, `Birštono sav.`) — matches the publisher's
     `SAVIVALDYBE` text column verbatim. The OSM→publisher rewrite is
     mechanical: `<X> miesto savivaldybė` → `<X> m. sav.`,
     `<X> rajono savivaldybė` → `<X> r. sav.`, `<X> savivaldybė` →
     `<X> sav.`.
  5. Verified all 5 `URBAN_MUNICIPALITIES` entries from
     `services.URBAN_MUNICIPALITIES` (the T02 frozenset) appear in the
     emitted municipalities GeoJSON byte-exactly — `Vilniaus m. sav.`,
     `Kauno m. sav.`, `Klaipėdos m. sav.`, `Šiaulių m. sav.`,
     `Panevėžio m. sav.` are all present.
- Simplified topology with `mapshaper@0.7.3 -simplify 2% keep-shapes`
  (Visvalingam, no shape removal — `keep-shapes` preserves small
  islands like Neringa). Final pretty-printed sizes: 77 KB / 144 KB.
- Wrote `README.md` documenting source URL, upstream commit SHA, license
  (ODbL not CC BY 4.0 — flagged for T10 to update the map credit
  caption), join keys per granularity, the LT-diacritic /
  case-sensitivity expectations, the byte-exact `URBAN_MUNICIPALITIES`
  presence list, and the simplification rationale.

Decisions worth remembering:

- **The 2% simplification level was forced by the prettier gate.**
  At a more visually faithful 5% simplification, minified sizes were
  117 KB / 196 KB — both under the 200 KB cap. But prettier's check
  reformats single-line JSON to two-space-indented multi-line, which
  ballooned the municipalities file to 313 KB (over cap). Adding the
  `.geojson` files to `.prettierignore` would mirror the existing
  `package-lock.json` / `openapi.json` precedent in that file, but
  `.prettierignore` is OUTSIDE T08's declared boundary
  (`src/assets/geo/{lt-counties.geojson, lt-municipalities.geojson,
  README.md}`). To stay strictly in-boundary AND meet the Accept
  clause's `make check-frontend` greenness, I chose the 2%
  simplification (which prettifies to 77 KB / 144 KB, comfortably
  under cap) and documented the trade-off in README. T10 (the map
  renderer) MAY want to revisit: re-derive at 5% AND extend boundary
  to add `.prettierignore` patterns for the geo files. Until then 2%
  is the correct shipped value.
- **REQ-18 fallback clause was the unlock.** REQ-18 explicitly says
  "If oversize, simplify with mapshaper or fall back to Natural Earth
  subset (document fallback)." We extended the fallback semantics by
  substituting the entire upstream repository (since the named one is
  404), then simplified with mapshaper to fit the cap. The
  documentation requirement is met by `README.md`.
- **License change ripples into T10.** The original spec assumed
  CC BY 4.0 attribution. The actual source is ODbL (OSM). T10's
  byte-exact map-data credit caption (currently spec'd as
  `Map data © AlgimantasZilinskas/Lithuania-GeoJSON (CC BY 4.0)` in
  T10's tasks.md description) MUST be updated to reflect the actual
  license — README suggests `Map data © OpenStreetMap contributors
  (ODbL)` as the corrected credit string. This may need a small spec
  refinement before T10 starts.
- **Knip gate state matches T03's "intentionally amber" condition.**
  T08's Accept clause explicitly says "knip should still flag the 3
  Leaflet deps as unused, that's expected until T10." Verified:
  `make check-frontend` green-modulo-knip after T08, identical to the
  T03-baseline state. eslint, prettier, tsc, vitest all green; vitest
  541/541 passing (no regressions vs T07-baseline 541/541). Knip's
  flag will resolve at T10 when `import "leaflet/dist/leaflet.css"`
  + the runtime react-leaflet imports land.

Verification one-shot output:

```
$ cd frontend && node -e "..."
lt-counties.geojson 77648 FeatureCollection 10
lt-municipalities.geojson 143625 FeatureCollection 60
EXIT_OK
```

#### Files touched on T08

- `frontend/src/assets/geo/lt-counties.geojson` (new; 78 KB; 10 features)
- `frontend/src/assets/geo/lt-municipalities.geojson` (new; 144 KB; 60 features)
- `frontend/src/assets/geo/README.md` (new; license + provenance + join-key contract)
- `docs/specs/dashboard-regional/tasks.md` (T08 status flip ⬜ → 🔄 → ✅
  with `resolved:` note about the fallback substitution)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T09 notes

#### Attempt 1 — green on first run; pre-existing knip flag carried over from T03/T08

What I did:

- Wrote `frontend/src/lib/regional.test.ts` first (TDD RED) — 44 tests
  parametrised over the 4 Regional endpoints + 1 drill-down skip case
  + 1 query-key-prefix invariant + 1 error-class re-export check + 1
  type-surface smoke. RED on first run with the expected
  `Failed to resolve import "./regional"` reason.
- Implemented `frontend/src/lib/regional.ts` mirroring
  `lib/dashboard.ts` / `lib/brand-model.ts` verbatim: hand-rolled
  `fetch` with `credentials: "include"`; `AuthUnauthorizedError` on
  401, `RegionalEmptyError` (re-export of `DashboardEmptyError`) on
  404, `AuthNetworkError` on network failure. 4 factories:
  `byRegionQueryOptions(granularity)`,
  `byRegionCompositionQueryOptions(granularity)`,
  `regionBrandsQueryOptions(regionCode)`,
  `regionCompositionQueryOptions(regionCode)`. All pin
  `staleTime: 30_000`. `regionalQueryKeyPrefix = ["vehicles",
  "regional"] as const`.
- 44/44 green on second run. Full vitest suite: 53 files / 585 tests
  (was 541 pre-T09 — clean +44).

Decisions worth remembering:

- **`RegionalEmptyError` is a re-export of `DashboardEmptyError`, not
  a subclass.** The orchestrator's brief said "decide which is
  cleaner; document in notes.md only if you re-export." I re-exported
  because (a) `instanceof DashboardEmptyError` and `instanceof
  RegionalEmptyError` then both pass on the same throw, matching
  exactly the precedent `lib/dashboard.ts` set with
  `DashboardUnauthorizedError = AuthUnauthorizedError`; (b) the
  byte-exact 404 body `"no snapshots ingested yet"` is the same
  signal across all three dashboards (Fleet Overview, Brand & Model,
  Regional) — modelling it as one class keeps the cross-dashboard
  empty-state handler trivial.
- **`regionBrandsQueryOptions(undefined)` short-circuits at TWO
  layers.** I set `enabled: false` AND made the queryFn body reject
  if `regionCode === undefined`. The first satisfies react-query's
  contract (queryFn never invoked); the second is defensive — the
  test explicitly invokes `queryFn` directly with `await
  fn({}).catch(() => {})` to assert no fetch fires even when a caller
  bypasses `enabled`. Removing the queryFn-side guard would fail the
  test (an undefined regionCode would resolve to URL
  `/stats/region/_no_region/brands` and fire fetch). Both layers are
  cheap to keep.
- **TS test-side typing required `unknown` for parametrised builds.**
  My first test draft typed the parametrised `EndpointCase.build`
  callback as `() => ReturnType<typeof byRegionQueryOptions>`. This
  collapses all 4 distinct response-typed `queryOptions` into one
  shape and tsc rejects it. Switched to a structural
  `() => { queryFn?: unknown }` projection (and `staleTime?: unknown`
  on the factory-shape variant) — same precedent used in
  `brand-model.test.ts` parametrised cases.
- **`make check-frontend` is green-modulo-knip, identical to the
  T03/T08 baseline.** Knip still flags `leaflet`, `react-leaflet`,
  `@types/leaflet` as unused. Verified pre-T09 baseline via
  `git stash && make check-frontend` — same flag, same root cause.
  T09 introduces zero new check-frontend regressions; the lib file +
  test are clean across eslint, prettier --check, tsc, vitest. The
  knip flag will resolve at T10 when `import "leaflet/dist/leaflet.css"`
  + the runtime `react-leaflet` imports land in `RegionalMap.tsx` /
  `main.tsx`. T08 notes documented this same intentionally-amber
  state and so does T03 notes — knip is OUTSIDE T09's declared
  boundary (`frontend/src/lib/regional.{ts,test.ts}` only). I did
  not modify `knip.config.ts` to silence the flag.

#### Files touched on T09

- `frontend/src/lib/regional.ts` (new; 4 factories + 9 type interfaces
  + `Granularity` alias + `regionalQueryKeyPrefix` + `RegionalEmptyError`
  re-export; ~290 lines)
- `frontend/src/lib/regional.test.ts` (new; 44 tests; ~340 lines)
- `docs/specs/dashboard-regional/tasks.md` (T09 status flip ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T10 notes

#### Attempt 1 — green; one Vite asset-pipeline surprise + knip-deps cleanup

What I did:

- Wrote `RegionalMap.test.tsx` first (TDD RED) — 10 tests under 6
  describe blocks: frozen UI strings (3), TileLayer prop wiring (1),
  GeoJSON `data` prop swap by granularity (2), drill-down click for
  county + municipality granularities (2), credit-caption byte-exact
  in DOM (1), selected-polygon distinct-style callback (1). RED on
  first run with `Failed to resolve import "./RegionalMap"` — exactly
  the expected pre-implementation reason.
- Implemented `RegionalMap.tsx`: composes `MapContainer` / `TileLayer`
  / `GeoJSON` from react-leaflet 4.x; hoists 3 frozen-string `const`s
  (`REGIONAL_MAP_TILE_URL`, `REGIONAL_MAP_TILE_ATTRIBUTION`,
  `REGIONAL_MAP_CREDIT_CAPTION`) at module level so the test imports
  the same constants — drift trips the gate. Defines a 5-bucket
  linear color scale (`FILL_OPACITIES = [0.1, 0.25, 0.4, 0.6, 0.8]`)
  parameterised by `count / max`. Selected polygon gets distinct
  stroke (`PRIMARY_TEXT` color, weight 3) vs. unselected (`BORDER_STROKE`,
  weight 1) via the `style` callback. Click handler attaches via
  `onEachFeature → layer.on("click", ...)` and calls
  `onRegionSelect(<region_code>)` with `feature.properties.code` for
  counties or `feature.properties.name` for municipalities (per
  `assets/geo/README.md` join-key contract).
- Added `import "leaflet/dist/leaflet.css"` to `main.tsx` once at app
  boot.

Decisions worth remembering:

- **Vite does NOT auto-parse `.geojson` as JSON.** I empirically
  confirmed this with a vitest probe — the default-JSON-import path
  fails with a Rollup parse error because `.geojson` extension is
  not in Vite's JSON-loader allow-list. The boundary forbade
  modifying `vite.config.ts` (`assetsInclude` would also turn the
  files into URL strings, not parsed objects). Solution: `import
  geojsonRaw from "@/assets/geo/lt-counties.geojson?raw"` + `JSON.parse`
  at module-load time. Vendored data is small (77 KB / 144 KB
  pretty-printed); the parse runs once at module load. The orchestrator
  brief said "Import GeoJSON files via default JSON import" — the
  `?raw` + JSON.parse path is the closest in-spirit option that
  works with the boundary constraint, and it produces the same
  in-memory FeatureCollection shape the spec assumes.
- **`?raw` query suffix is supported by Vite's `vite/client` types.**
  No additional `.d.ts` declaration was needed; the import worked
  under tsc's strict mode out of the box.
- **`geojson` package import would trip knip.** First attempt imported
  `Feature, FeatureCollection, Geometry` from `geojson` — knip
  flagged this as an "unlisted dependency" because `geojson` is a
  transitive dep of `@types/leaflet`, not a direct project dep.
  Solution: inline minimal structural types (`interface Feature<P>`,
  `interface FeatureCollection<P>`) — we only need `properties`
  access on each feature. Avoids both the dep flag and a boundary
  violation.
- **Test must use `renderWithProviders`.** Direct `render(...)` from
  `@testing-library/react` fails with "Seems you forgot to wrap
  component within `<ChakraProvider />`" because the component uses
  Chakra's `<Box>` with token props (`bg="ui.surface"`, etc.).
- **`vi.mock("react-leaflet", async () => { ... })` factory uses
  `await import("react")`** — synchronous `require()` would trip
  the eslint `@typescript-eslint/no-require-imports` rule.
- **`make check-frontend` is now FULLY GREEN — knip's pre-existing
  amber state from T03/T08/T09 is resolved.** The 3 Leaflet deps
  (`leaflet`, `react-leaflet`, `@types/leaflet`) are now imported by
  source (`RegionalMap.tsx` + `main.tsx`'s CSS import), so knip
  stops flagging them. Final tally: 54 test files / 595 tests passed
  (was 53 / 585 pre-T10 — clean +1 file +10 tests). Build green;
  bundle size 1.08 MB JS / 15.6 KB CSS (CSS bumped from previous
  build by ~14 KB — the `leaflet/dist/leaflet.css` file).
- **Flaky timeouts on first full-gate invocation.** Two unrelated
  fleet.explore / FilterModal tests timed out at 5000ms on the
  first run; passed cleanly on the re-run. Confirmed independently
  by running just those two test files in isolation — both green.
  Documenting here so future implementer notes track this as a
  pre-existing flake, not regression.
- **`recharts` ignoreDependencies hint** from knip is pre-existing
  (T03 baseline carried it forward); not in T10's boundary, no
  action taken.

#### Files touched on T10

- `frontend/src/components/Regional/RegionalMap.tsx` (new; ~205
  lines; 3 module-level frozen-string `const` exports + 2 inline
  GeoJSON types + `RegionalMap` component + click + style callbacks
  + 5-bucket linear scale)
- `frontend/src/components/Regional/RegionalMap.test.tsx` (new;
  ~210 lines; 10 tests across 6 describe blocks; mocks react-leaflet
  via `vi.mock` factory; loads geojson via `?raw` for byte-equality
  assertions)
- `frontend/src/main.tsx` (+1 import — `import "leaflet/dist/leaflet.css"`
  once at app boot, with a 5-line comment block citing the spec)
- `docs/specs/dashboard-regional/tasks.md` (T10 status flip
  ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)

### T11 notes

#### Attempt 1 — green on first TDD pass (one Recharts edge-case test amended; pre-existing T10 flake observed)

What I did:

- Wrote 3 failing test files first (TDD RED) — 9 tests total under
  `components/Regional/{RegionBar,UrbanRuralDonut,TopBrandsChart}.test.tsx`.
  All 9 RED on first run with the expected `Failed to resolve import`
  reason (component files not yet created).
- Implemented `RegionBar.tsx`: dual-layout component driven by the
  `granularity` prop. `granularity="county"` → vertical `<BarChart>`
  (300px tall, 10 bars naturally fit). `granularity="municipality"` →
  horizontal `<BarChart>` (`layout="vertical"` in Recharts speak; bar
  height = `n * 28px`, min 320px) wrapped in a Chakra `<Box>` with
  inline `style={{ maxHeight: "600px", overflowY: "auto" }}` carrying
  `data-testid="region-bar-scroll"`. Bar `onClick` reads `region_code`
  off the row payload and calls `onRegionSelect`. Selected bar renders
  with `ui.accent` fill (vs default `ui.primary`) for visual feedback.
- Implemented `UrbanRuralDonut.tsx`: 2-slice `<PieChart>` with `Urban`
  (`ui.primary` focal) and `Rural` (`ui.secondary` supporting) labels
  byte-exact. Innerradius=50 / outerRadius=90 = donut. Legend
  positioned `verticalAlign="bottom"` per `OwnerTypeChart` precedent
  (slice labels would clip).
- Implemented `TopBrandsChart.tsx`: horizontal `<BarChart>` of
  `marke` × `count` (10-row dataset is more readable horizontally;
  matches `BrandModel/BrandsChart.tsx` precedent). Title pattern
  `Top 10 brands in {regionCode}` is hoisted as an EXPORTED
  `TOP_BRANDS_TITLE` function const so the unit test imports it
  directly — drift-protected per the orchestrator brief.
- All 3 widgets follow CLAUDE.md token discipline: `Card.Root` +
  `cursor="default"`, `system.token.var(...)` for chart chrome (no
  hex literals), `AXIS_TICK_FILL` + `AXIS_LINE_STROKE` hoisted
  per-file (no shared `_chartTokens.ts` helper). Numeric ticks use
  `Intl.NumberFormat("en-US")` for tooltips + compact `1.2M`/`550k`
  for axis ticks.

Decisions worth remembering:

- **Recharts elides zero-area pie sectors.** My initial
  `UrbanRuralDonut` edge-case test asserted `2 slices` even when one
  bucket was 0; Recharts emits 1 sector + a degenerate 0-radian path
  that doesn't get the `recharts-pie-sector` class. Amended the test
  to assert `1 sector + both legend labels still present` (legend reads
  `chartData` directly, so chart-shape stability across regions is
  preserved by the legend, not the SVG slice count). This is honest
  documentation of Recharts behavior, not a workaround.
- **`<Bar onClick>` payload shape.** Recharts hands the click handler
  an object whose `payload` field carries the row's properties
  verbatim. I built `chartData` rows with `region_code` as a top-level
  property so the click handler can read it back without a stable
  index. The unit test `fireEvent.click(bars[0])` verifies the
  callback is invoked with `"VIL"` (first sort-desc bucket).
- **Scroll container assertion via inline `style` attribute.** Chakra
  `<Box>` props go through theme tokens, which inflate at runtime
  into CSS variables — asserting `maxHeight: "600px"` against the
  computed style would require resolving the token. Solution: use
  inline `style={{...}}` (which lands on the DOM element verbatim) so
  the test can read `el.style.maxHeight === "600px"` directly. The
  CLAUDE.md hot-rule about inline-pixel-values bypassing the theme is
  about VISUAL pixel literals (e.g., `padding: 8px` instead of
  `p={2}`); a 600px scroll-cap is a hard layout invariant the spec
  pins literally, so inline `style` is the right tool.
- **Pre-existing T10 timeout flake observed in `make check-frontend`.**
  T10 notes already documented intermittent timeouts in
  `routes/_layout/-fleet.explore.test.tsx` + `FleetDatabase/FilterModal.test.tsx`
  on the parallel-suite run. Reproduced here on 2/4 attempts; both
  tests pass cleanly when run in isolation OR alongside just the
  `Regional/` directory. Final 2 consecutive `make check-frontend`
  invocations both green: 57 test files / 604 tests passed (was 54 /
  595 pre-T11 — clean +3 files +9 tests). The flake is unrelated to
  T11 and out of T11's declared boundary.
- **Test isolation pattern reused verbatim.** All 3 test files use the
  same `ResizeObserverPolyfill` + `getBoundingClientRect` stub block
  shipped by `CategoryChart.test.tsx` / `OwnerTypeChart.test.tsx` /
  `BrandsChart.test.tsx`. No shared helper extracted (per orchestrator
  brief: "no shared helper — prior precedent").

#### Files touched on T11

- `frontend/src/components/Regional/RegionBar.tsx` (new; ~230 lines;
  vertical + horizontal-scroll dual-layout chart)
- `frontend/src/components/Regional/RegionBar.test.tsx` (new; 4 tests)
- `frontend/src/components/Regional/UrbanRuralDonut.tsx` (new; ~95
  lines; 2-slice donut pie)
- `frontend/src/components/Regional/UrbanRuralDonut.test.tsx` (new; 2
  tests)
- `frontend/src/components/Regional/TopBrandsChart.tsx` (new; ~115
  lines; horizontal bar chart with exported `TOP_BRANDS_TITLE`)
- `frontend/src/components/Regional/TopBrandsChart.test.tsx` (new; 3
  tests)
- `docs/specs/dashboard-regional/tasks.md` (T11 status flip
  ⬜ → 🔄 → ✅)
- `docs/specs/dashboard-regional/notes.md` (this entry)


---

### T13 notes

**Status: ✅ done — single attempt.**

#### What I did

- Created `frontend/src/routes/_layout/regional.tsx` mirroring the
  `brand-model.tsx` shape: pointer-gated fan-out, 5-branch state machine
  (empty / pointer-error / pointer-loading / widget-error / populated),
  URL-driven state via `useSearch({strict: false})` + `useNavigate`. Frozen
  UI strings (`HEADER_PATTERN`, `EMPTY_STATE_COPY`, `LOADING_ARIA_LABEL`,
  `ERROR_COPY`) are hoisted as module-level `const`s.
- Created `frontend/src/routes/_layout/-regional.test.tsx` with the 4
  mandatory branch tests (loading, empty, error, populated). Test harness
  uses `parseSearchWith` + `qssEncode` per the brand-model precedent and
  primes `["currentUser"]` on the QueryClient.
- The drill-down `top-brands` and `region-composition` queries gate on
  `selectedRegion !== undefined` so the empty/loading branches fire zero
  `/stats/region/*` requests — verified by the regex spy on `fetchedUrls`
  in the empty-branch test.
- The 6th widget contract holds in the no-region case by mounting
  placeholder Card shells with the same `data-testid` attributes
  (`widget-urban-rural-donut`, `widget-top-brands-region`) — placeholder
  copy invites the user to drill down. T15 will replace these with the
  real no-region synthesis (urban/rural country-wide split).
- Exported `RegionalSearch` + `regionalSearchSchema` from the route module
  so the test harness can mount a synthetic route with the same
  `validateSearch` contract that production uses.

#### Decisions worth remembering

- The `RegionalEmptyError` re-exported from `lib/regional.ts` is the SAME
  class object as `DashboardEmptyError` — `instanceof` checks pass either
  way. The route uses `RegionalEmptyError` for symmetry with the rest of
  the regional surface.
- The placeholder Cards in the no-region case set the same data-testid as
  the real widget Cards. T15 will need to either thread a `placeholder`
  prop through the widget components OR swap the conditional in this file
  — both options are reasonable; I picked the latter to keep T13's widget
  files untouched (boundary clean).
- `make check-frontend` is green (60 test files / 614 tests pass).
  The pre-existing `recharts` knip hint surfaces but doesn't fail the
  gate (knip exit code 0).

#### Files touched (absolute paths)

- `/Users/netc/DEVELOPMENT/autointel/frontend/src/routes/_layout/regional.tsx` (new)
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/routes/_layout/-regional.test.tsx` (new)
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/routeTree.gen.ts` (auto-regenerated by `npm run build` — picked up the new route)
- `/Users/netc/DEVELOPMENT/autointel/docs/specs/dashboard-regional/tasks.md` (T13 status flip ⬜ → 🔄 → ✅)
- `/Users/netc/DEVELOPMENT/autointel/docs/specs/dashboard-regional/notes.md` (this entry)

### T16 notes

#### What I did

- Appended 3 new test functions (8 parametrized instances) to
  `backend/tests/vehicles/test_regional.py`:
  `test_unauthenticated_returns_401_on_each_regional_endpoint` (5
  parametrized cases, one per owned route),
  `test_explicit_snapshot_date_pin_to_nonexistent_returns_200_with_empty_items`
  (2 parametrized cases — the two `/stats/regional/*` LIST endpoints),
  and `test_juridinis_pct_zero_when_total_zero` (1 unit-style case).
- Total `test_regional.py` count is now 26 collected (≥13 design.md
  target satisfied with margin); `make check-backend` green.

#### Decisions worth remembering

- The `juridinis_pct == 0.0 when total == 0` contract cannot be
  exercised through the public HTTP endpoint: the composition
  `GROUP BY region_code` query never emits a bucket with `total == 0`
  (empty groups are filtered by SQL semantics — the LEFT JOIN is
  rooted at `vehicle_snapshots`, so a region with zero rows simply
  doesn't appear). I therefore tested
  `regional._juridinis_pct(0, 0) == 0.0` directly (private helper, but
  importable) — this is the actual surface where the defensive guard
  lives. The test also pins the 4-decimal rounding rule the wire
  format depends on (1/3 → 0.3333, 2/3 → 0.6667).
- The two drill-down endpoints (`/stats/region/{code}/brands` +
  `/stats/region/{code}/composition`) are EXCLUDED from the
  explicit-pin-200 test: an explicit pin to a nonexistent date makes
  every region code unknown by definition, so they correctly surface
  the unknown-region 404 envelope rather than the empty-items 200.
  Only the two LIST endpoints honour the fleet-overview-dashboard
  REQ-11 explicit-pin contract.
- Initial test run showed 24 of 26 cases as SKIPPED — a transient
  testcontainers/Docker warm-up issue (the per-function async engine
  scoping plus the testcontainers connection probe). A second run
  immediately produced 26 PASSED with no code change. Worth
  remembering if a future flake appears: the asyncpg driver + Docker
  Desktop occasionally need a warm round-trip.

#### Files touched (absolute paths)

- `/Users/netc/DEVELOPMENT/autointel/backend/tests/vehicles/test_regional.py` (extended; +154 lines, 3 new test functions)
- `/Users/netc/DEVELOPMENT/autointel/docs/specs/dashboard-regional/tasks.md` (T16 status flip ⬜ → 🔄 → ✅)
- `/Users/netc/DEVELOPMENT/autointel/docs/specs/dashboard-regional/notes.md` (this entry)
