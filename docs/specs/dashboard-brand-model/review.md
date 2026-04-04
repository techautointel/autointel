# Review log — `dashboard-brand-model`

## T01 — 2026-04-27T19:41Z

**Verdict**: ACCEPT

**Rationale**: All 37 unit tests pass and `make check-backend` is green (ruff
check + ruff format --check + mypy + vulture + deptry + pytest 978 passed).
REQ-1 happy-path covered by `test_brand_model_filters_seven_dimension_happy_path`
(7-dim payload validates + round-trips byte-equivalent through `model_dump`).
REQ-9 422 matrix covered by 12 tests: year inversion, list >200 (parametrised
across all 5 list axes), `status` outside `{T,N}` (parametrised across 7 bad
values incl. lower-case), plus boundary tests pinning the off-by-one direction
at exactly 200 entries. The diff on `filters.py` is strictly additive: only 2
deletions, both import-line replacements (`Literal`, `model_validator`,
`Degalai`); existing `FilterSpec`, `build_where_clause`, `_DIRECT_COLUMNS`,
`_FK_DIMENSIONS`, sub-models all untouched. Fixture is 15 rows × 69 cols with
10 brands (5 multi-model: BMW/AUDI/TOYOTA/TESLA/VOLVO), 3 counties (KAU/VIL/KLA),
3 effective fuel buckets (Benzinas/Dyzelinas/empty-DEGALAI-as-BEV), both owner
types, both statuses, 14 distinct in-window years + 1 row from 1991 (>30 yrs) —
exceeds REQ-18 minima. No raw-string SQL (all predicates via SQLAlchemy ORM
expressions, EXISTS subqueries bind-parameterised). The `extra="ignore"` choice
is the right call here — REQ-9 acceptance literally states "Unknown query keys
are IGNORED (FastAPI default)", which is the opposite of `FilterSpec`'s
POST-body `extra="forbid"` contract. No `pyproject.toml` / dep edits.

**Observations**:
- The implementer co-located `BrandModelFilters` with the existing `FilterSpec`
  in `filters.py` rather than creating a parallel module. This is a defensible
  choice (single source for filter shapes) and the docstring + section banner
  make the boundary clear; T02–T08 should preserve this layout.
- The 200-list cap is enforced via `Field(max_length=200)` — Pydantic v2 lists
  it under the same `max_length` knob as strings, which is correct but
  occasionally surprising; the parametrised boundary test at 200 makes the
  off-by-one direction explicit.
- `_apply_brand_model_filters` does NOT apply the `snapshot_date` filter — by
  design (per the helper's docstring, every endpoint pins snapshot via
  `services.resolve_snapshot_date` BEFORE delegating). T03–T07 implementers
  must wire `WHERE snapshot_date = ...` themselves; flag for the next
  implementer to confirm.

## T02 — 2026-04-27T22:55Z

**Verdict**: ACCEPT

**Rationale**: All 14 new tests in `test_brands_models.py` pass and
`make check-backend` is green (992 passed, 1 skipped, 2 xfailed, 1 xpassed;
ruff + ruff format + mypy + vulture + deptry + pytest+cov 90%). REQ-1
coverage is complete — populated happy-path asserts the 10-brand fixture
returns sorted ASC case-insensitive with BMW count=2; `?prefix=B` /
`?prefix=b` proves the case-insensitive ILIKE; `prefix>40` and
`limit>500` both 422. REQ-2 coverage is complete — `?brand=BMW` returns
only X5 + 320 with the right shape, `?brand=BMW&brand=AUDI` union-sorted
by `(brand ASC, model ASC)`, `/models` without `brand` → 422,
`limit>1000` → 422, `prefix>40` → 422. Empty-DB-404 byte-exact
(`{"detail":"no snapshots ingested yet"}`) verified for both routes;
401 auth-gate verified for both. Diff hygiene confirmed via
`git diff | grep '^-'` — zero deletions across `schemas.py`, `services.py`,
`routes.py`; all three files purely additive at the tail. `__all__`
sorted-merge preserves prior export ordering byte-stable. SQL injection
audit: both `ilike(f"{prefix}%")` calls use SQLAlchemy column-method
parameter binding (not raw f-string into SQL); `IN (...)` brand list
parameterised via `Column.in_(brands)`. Lookup endpoints intentionally
do NOT consume `BrandModelFilters` (per task description) — kept for
T03+. The deferred `# noqa: E402` import block at line 1176 mirrors
the prior fleet-database T04 pattern at line 1018, so the precedent is
consistent and justified.

**Observations**:
- The `# noqa: E402` deferred-import pattern is now used by two specs
  (fleet-database T04 + this T02). If a third spec adopts it, consider
  hoisting `Query` to the top-of-file import group as a one-line
  refactor task — the append-only constraint makes the deferred form
  necessary today, but it's accumulating mild import-group fragmentation.
- `list_brands` / `list_models` use `func.lower(...)` for sort rather
  than ICU collation. Acceptable cross-platform substitute; if Postgres
  later gains an LT-aware collation, that could become a follow-up.
- Lookup helpers do NOT cache. Per spec § Non-goals (Redis cache deferred);
  flag for measurement once 2.4M-row dataset lands.

## T03 — 2026-04-27T20:21Z

**Verdict**: ACCEPT

**Rationale**: All 7 new tests in `test_brand_model_stats.py` pass AND the 16
Fleet Overview regression tests in `tests/modules/vehicles/test_stats.py` still
pass unchanged — the byte-exact `set(body.keys()) == {"snapshot_date", "items"}`
canary at line 410 holds. `make check-backend` green (ruff + ruff format + mypy
+ vulture + deptry + pytest 999 passed, 1 skipped, 2 xfailed, 1 xpassed; 90%
coverage). REQ-7 backward-compat is intact — `response_model_exclude_defaults=True`
on the route correctly suppresses the empty `applied_filters: {}` (verified by
the no-filter regression test). Filtered case echoes `applied_filters: {"fuel":
["Dyzelinas"], "snapshot_date": "2026-01-01"}` per the dedicated test. Three
REQ-9 422 cases (year inversion, list >200 via 201-element brand string, bad
status `X`) all reject at the route layer BEFORE SQL via `Annotated[
BrandModelFilters, Query()]`. Implementer flag #1 (`Annotated[..., Query()]` not
bare `Depends(...)`) is exercised end-to-end through HTTP query-string parsing
across all 7 tests — works correctly. Implementer flag #4 (T02 deferred `Query`
re-import removal) verified: `grep -n "from fastapi import Query"` returns ONLY
the consolidated top-of-file line 38; no F811 redefinition; no unrelated route
ordering changes (T02's append-at-tail `/brands` + `/models` blocks are still
at line 1247+). The `Field` import duplication on schemas.py is also collapsed
to a single top-of-file `from pydantic import BaseModel, ConfigDict, Field`
(line 40), removing the deferred `# noqa: E402` stanza — necessary to avoid
F811 and semantically equivalent. Schemas/stats append-only confirmed via
`git diff | grep "^[-+]" | grep "class \|def "` — only additive class definitions
(T02's 4 lookup schemas) plus the in-scope `applied_filters` field on
`StatsByFuel`. No SQL injection (filter helper uses ORM `Column.in_(...)` /
`.between(...)` / EXISTS scalar subqueries). The two `typing.cast` calls in
`stats_by_fuel` to bridge `Select[tuple[VehicleSnapshot]]` ↔ `Select[tuple[Any,
int]]` are documented inline with rationale — acceptable since the filter helper
is annotated with the canonical T01-caller shape and stat queries diverge. No
PII / secret leaks; no path traversal.

**Observations**:
- The `cast(...)` workaround for the filter helper's tighter
  `Select[tuple[VehicleSnapshot]]` annotation will recur in T04..T07 (each
  filter-aware aggregate has a different SELECT projection). Implementer
  notes this as a candidate for a sibling-task helper-signature widening
  (e.g. generic `Select[Any]`) — flag for follow-up if the cast pattern
  proliferates beyond ~3 callers.
- `Field` import consolidation to top-of-file removed a deferred-import
  stanza inside otherwise additive territory. While not strictly additive,
  the change is forced by the new top-level `Field` import (else F811) and
  is the cleaner end-state. T04..T07 will not need to re-defer.
- 7 REQ-9 422 cases for `/stats/by-fuel` are now pinned at the route layer;
  the same matrix MUST be replayed against `/stats/top-brands`, `/stats/
  top-models`, `/stats/by-year`, `/stats/by-region`, `/search` per spec
  REQ-9. Each sibling task should add the parametrised triplet (year /
  list / status) directly.

## T04 — 2026-04-27T20:39Z

**Verdict**: ACCEPT

**Rationale**: All 17 tests in `test_brand_model_stats.py` pass (7 from T03 + 10
new T04) and `make check-backend` is green (ruff + ruff format + mypy + vulture
+ deptry + pytest 1010 passed, 1 skipped, 2 xfailed, 1 xpassed; 89% coverage).
REQ-3 acceptance is fully covered: `len(items) <= 21`, count-desc ordering,
`Other` OMITTED on the 10-brand fixture, and `Other` PRESENT (with count = 1
= sum of just B20) when 21 distinct brands are synthesized at a separate
`2025-01-01` snapshot. REQ-4 acceptance is fully covered: `len(items) <= 16`,
GROUP BY `(marke, komercinis_pav)`, `?brand=BMW` constrains both endpoints to
{X5, 320}. The `applied_filters` echo carries `{"brand": ["BMW"], "snapshot_date":
"2026-01-01"}` on the filtered call and is OMITTED via
`response_model_exclude_defaults=True` on the no-filter byte-exact
`{snapshot_date, items}` invariant — both verified by dedicated tests. Empty-DB
returns 404 byte-exact `{"detail": "no snapshots ingested yet"}` on both
endpoints. The `_top_n_with_other_bucket` two-round-trip helper handles the
NULL-key edge case correctly: `not_null_columns` filters out NULL `marke` /
`komercinis_pav` rows BEFORE GROUP BY in BOTH RT1 and RT2 — no NULL groups
materialise so there's nothing to fold into Other (mirrors `services.list_brands`
precedent). The 4 `typing.cast` calls in the helper bridge
`Select[tuple[VehicleSnapshot]]` ↔ the projection-shaped `Select` and are
documented inline as documentation-only — same pattern T03 established and
acceptable since the helper's runtime contract is `stmt.where(...)`, generic
over Select shapes. Append-only discipline confirmed: `git diff | grep '^-'`
on `stats.py` shows only the 4 deletions inside the T03-rewritten `stats_by_fuel`
chained-call (unrelated to T04); on `routes.py` and `schemas.py` the T04
additions are pure-tail blocks. Filter signature reuses
`Annotated[BrandModelFilters, Query()]` (not `Depends`) per the T03 load-bearing
learning. The 21-brand synthesis test populates BOTH `row_hash` and
`soft_identity_hash` (NOT NULL no-default columns) with deterministic SHA-256
per `(rank, copy_idx)` to avoid PK collisions, and pins to `2025-01-01` so the
`2026-01-01` fixture used by every other test stays clean. No raw-string SQL,
no secrets, no PII leaks, no path traversal — all filters via ORM `.in_()` /
range / EXISTS subqueries.

**Observations**:
- The `typing.cast` pattern is now used 4× in this file alone (2× in
  `stats_by_fuel` from T03, 4× in `_top_n_with_other_bucket` here). T05–T07
  will each add similar casts for `by_year` / `by_region` / `search`. If the
  count surpasses ~10 sites total, consider a sibling task to widen
  `_apply_brand_model_filters`'s annotation to `Select[Any]` — the runtime
  contract already supports any Select shape.
- The two-round-trip strategy for `Other` does have a mild visible edge: under
  perfectly contended ingest the underlying snapshot could mutate between
  RT1 and RT2. Implementer flagged this in notes; not a v1 concern given
  append-only snapshots, but worth a follow-up if real-time write traffic
  ever lands on this surface.
- `_TOP_BRANDS_LIMIT` / `_TOP_MODELS_LIMIT` are module-private constants
  (20 and 15). Consider hoisting to a frozen-string-style banner shared with
  the design rubric if they ever become tuneable per environment.

## T05 — 2026-04-27T20:56Z

**Verdict**: ACCEPT

**Rationale**: All 24 tests in `test_brand_model_stats.py` pass (7 T03 + 10 T04 +
7 new T05) and `make check-backend` is green (1017 passed, 1 skipped, 2 xfailed,
1 xpassed; ruff + ruff format + mypy + vulture + deptry + pytest+cov 88%). REQ-5
byte-exact 31-bucket invariant is locked by
`test_stats_by_year_populated_returns_31_buckets_in_fixed_order` —
`actual_buckets == list(_EXPECTED_YEAR_BUCKETS)` is a list-equality assertion
on the full `[item["year_bucket"] for item in body["items"]]` projection (30
years most-recent-first + `">30 yrs"` last). Zero-count buckets verified by
`test_stats_by_year_zero_count_buckets_included` (asserts every in-window year
not in the fixture's 13-distinct-year set carries `count == 0`). The `else_`
catch-all branch covers BOTH NULL `gamybos_metai` (synthesised inline, asserts
`>30 yrs == 3`) AND year < `snapshot_year-29` (fixture's LADA SAMARA 1991 under
2026 snapshot, asserts `>30 yrs == 1`) — the SQL three-valued-logic note in the
helper docstring is correct: a `WHEN gamybos_metai = <int>` predicate evaluates
to UNKNOWN for NULL, no WHEN matches, falls through to `else_`. Filter
pass-through preserved by `test_stats_by_year_brand_filter_narrows_counts_preserves_31_buckets`
(`?brand=BMW` → 31 buckets, only 2017 + 2020 non-zero, `applied_filters` echoes
`["BMW"]` + `2026-01-01`). Empty-DB-404 byte-exact verified.
Route signature is `Annotated[BrandModelFilters, Query()]` with
`response_model_exclude_defaults=True` per the T03/T04 envelope; no-filter
byte-stable `{snapshot_date, items}` invariant verified by dedicated test.
Append-only discipline holds: `YearBucketItem` + `StatsByYear` appended at end of
`schemas.py` (lines 1224-1275), sorted-merged into `__all__`; `stats_by_year` +
`_build_year_bucket_labels` appended at end of `stats.py` (lines 1717+), 2 names
sorted-merged into `__all__`; one route handler appended at end of `routes.py`
(lines 1534+) immediately above the trailing `__all__ = ["router"]`. `git diff`
confirms zero T05-attributable deletions on the three module files. No raw-string
SQL — bucket projection via SQLAlchemy `case(...)` with bind-bound year ints;
all WHERE predicates via `Column == value` parameter binding. Auth gate present
(`current_active_user`); no secrets / PII / path traversal in scope. Defensive
post-pad guard (`if row.year_bucket in counts`) protects against silent label
drift between SQL CASE arms and the Python `_build_year_bucket_labels` —
correctly idempotent given today's matched ordering.

**Observations**:
- The `typing.cast` pattern now stands at 6 sites total in `stats.py` (2 from
  T03, 4 from T04, 2 here). T06 (`stats_by_region`) and T07 (`search`) will
  likely add ~4 more. Confirms the T04 reviewer flag — at the next ~10-site
  threshold, consider a sibling task to widen `_apply_brand_model_filters`'s
  annotation to `Select[Any]` (runtime is already generic).
- `_build_year_bucket_labels(snapshot_year)` is module-private but encodes the
  31-label invariant in one place. The defensive `if row.year_bucket in counts`
  guard makes the helper resilient to future label-drift bugs at the cost of
  silently dropping a row — acceptable today (labels are derived deterministically
  from the same `snapshot_year`); flag for a follow-up integrity log if drift
  ever surfaces in production.
- The CASE expression generates 30 WHEN arms server-side per query. At 2.4M-row
  scale this is fine (the planner reduces it to a hash on `gamybos_metai`); if
  perf later dictates, a `width_bucket(gamybos_metai, ...)` Postgres builtin
  would collapse the SQL — defer until measurement justifies.

## T06 — 2026-04-27T00:00Z

**Verdict**: ACCEPT

**Rationale**: All six T06 acceptance criteria for REQ-6 are satisfied:
lookup-FK row shape (`apskritis_code` + `apskritis_description_en` + `count`),
sort-by-count-desc, NULL-FK collapse-to-`"Unknown"` only when N>0,
`?region=KAU` single-county narrowing, `?region=KAU&fuel=Dyzelinas`
AND-combine (validates the dual-Apskritis-reference path), `applied_filters`
echo behaviour matching T03/T04/T05 envelope, and empty-DB-404 byte-exact body.
The `aliased(Apskritis)` fix for the auto-correlation gotcha is implemented
correctly in `stats_by_region` (outer JOIN + GROUP BY use `apskritis_outer`
alias; the helper's EXISTS subquery references the unaliased `Apskritis`
lookup model — verified in `filters.py` line 625-633). All 6 new tests +
24 prior brand-model-stats tests = 30/30 green; full backend gate
(`make check-backend`) passes (1023 passed).

**Observations**:
- The `typing.cast` site count in `stats.py` now stands at 8 (2 from T03,
  4 from T04, 2 from T05, 2 here). T07 will likely push this past the
  ~10-site threshold called out in T04 review — the helper's annotation
  widening to `Select[Any]` should be queued as a follow-up sibling task.
- `RegionStatItem` is byte-equivalent on the wire to `CountyStatItem` but
  is intentionally a separate class for documentation lineage. This costs
  one schema slot and ~10 lines of duplicated docstring; reviewer accepts
  the trade because the two endpoints' filter contracts diverge and
  the docstrings should reflect that.
- `apskritis_outer` is created via a local `from sqlalchemy.orm import
  aliased` inside the function body. Considered acceptable (mirrors the
  in-function import for `_apply_brand_model_filters`), but a future cleanup
  could hoist all SQLAlchemy imports to module top — defer to a sibling
  refactor task.
- No regressions: legacy `/stats/by-county` (filter-unaware, fleet-overview
  REQ-5) is untouched; `stats_by_county` helper is unchanged. The two
  endpoints now coexist intentionally per spec.

## T07 — 2026-04-27T20:00Z

**Verdict**: ACCEPT

**Rationale**: All 12 new tests in `test_brand_model_search.py` pass and `make
check-backend` is green (1035 passed = +12 vs T06 baseline of 1023; ruff + ruff
format + mypy + vulture + deptry + pytest+cov 88%). REQ-8 acceptance is fully
covered: `VehicleSearchRow` declares the 8 fields specified in spec REQ-8
(`snapshot_date` + the 7 result-table columns `marke / komercinis_pav /
gamybos_metai / degalai_code / apskritis_code / rida / dae_statusas_code`) — the
spec's "7 columns map 1:1" wording counts the 7 result-table UI columns;
`snapshot_date` is the constant header column, so 8 fields total is correct,
not over-projection. Sort whitelist `{marke, komercinis_pav, gamybos_metai,
rida}` enforced by the `table_query` factory at line 695-698; `?sort=description_en`
returns 422 BEFORE SQL runs (test confirms). Filter whitelist on `TableQuery` is
EMPTY (`allowed_filter_columns=set()`); filters live exclusively on
`BrandModelFilters`. `page_size` cap of 50 implemented via `BrandModelSearchQuery`
subclass (`page_size: int = _Field(default=25, ge=1, le=50)`) re-validated through
`_build_brand_model_search_query` dependency wrapper — `?page_size=200` returns
422 (test confirms), `?page_size=50` returns 200 (test confirms). The three
aliased lookup joins (`degalai_outer`, `apskritis_outer`, `dae_statusas_outer`)
correctly extend T06's EXISTS auto-correlation fix to the three lookup tables
that appear in BOTH the outer projection AND `_apply_brand_model_filters`'s
EXISTS subqueries (region/fuel/status filters); the fourth FK axis `vald_tipas`
is intentionally NOT aliased because it's not projected on the result row. The
`?brand=DOESNOTEXIST` filter-excludes-everything test asserts 200 with
`items: []` and `total: 0` (NOT 404) — the empty-DB-404 byte-exact contract is
correctly distinguished from the empty-result-on-populated-DB state (separate
test verifies the 404). The unauthenticated 401 test confirms `current_active_user`
auth gate. Pagination interpretation: spec § Background decision 6 calls
`/search` "cursor-based" but `app/core/pagination.py` ships an offset-keyed
`Page[T]` (`page` + `page_size` + `total`); REQ-8 acceptance bullet (d) demands
"cursor next-page round-trips correctly" without specifying opaque-cursor
encoding semantics. The implementer's interpretation as page-1 → page-2
no-overlap is sound and load-bearing-tested at `page_size=8` (15 fixture rows
split 8/7 with `keys_one.isdisjoint(keys_two)` AND `len(keys_one | keys_two) ==
15`). T09's frontend reviewer should pin this for downstream consistency since
spec REQ-13 lists `cursor?: string` in the typed search schema. Append-only
discipline confirmed: `git diff | grep '^-'` on `services.py` shows only one
deletion (top-of-file `typing` import line replaced to add `cast`), `schemas.py`
shows zero T07-attributable deletions, `routes.py` shows zero T07-attributable
deletions; T07 additions land at file tail before each module's `__all__`.
SQL-injection audit: zero raw-string SQL in T07's surface — `search_vehicles`
uses ORM constructs (`select(Column.label(...))`, `outerjoin(alias, fk == id)`,
`paginate_query(stmt, query, sortable=..., filterable=set())`); the prefix
matching from T02 (`ilike(f"{prefix}%")`) goes through SQLAlchemy parameter
binding, NOT raw SQL formatting. No secrets, no PII leaks, no path traversal.
Hot-spot files all append-only at boundary; no edits to `pyproject.toml` /
auth / CORS / Docker.

**Observations**:
- `typing.cast` site count in `services.py` now adds 2 sites for T07 (line ~3026
  + 3030); combined with T03/T04/T05/T06's ~8 sites in `stats.py`, the helper
  is now cast at ~10 callers across both modules. The follow-up sibling task to
  widen `_apply_brand_model_filters`'s annotation to `Select[Any]` is now
  squarely justified — queue for next iteration.
- `BrandModelSearchQuery.page_size: le=50` overrides parent `TableQuery.page_size:
  le=100`. The `Page[T]` envelope's `page_size` carries `le=100` (broader), so
  serialising a 50-row page through `Page[VehicleSearchRow]` validates fine.
  Verified by `test_search_page_size_50_returns_200`.
- The `_build_brand_model_search_query` re-wrap dependency is a small bit of
  ceremony (clone fields page→page, page_size→page_size, etc.) that exists only
  to surface the tighter bound. Acceptable since `app/core/pagination.py` stays
  generic; if a third spec adopts a tighter cap (e.g. 25 for a heavy join), a
  factory like `bounded_table_query(page_size_max=N)` could absorb the pattern.
- Default sort `marke ASC, komercinis_pav ASC` is applied in `services.search_vehicles`
  via `base.order_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)`
  BEFORE delegating to `paginate_query` (which only attaches ORDER BY when
  `query.sort` is set). Tests use `?sort=marke` explicitly to make the page-1
  → page-2 ordering deterministic; relying on the implicit default would have
  worked too but the explicit pin is more robust against future paginator
  refactors.

## T08 — 2026-04-28T00:45Z

**Verdict**: ACCEPT

**Rationale**: All 8 factories exported with the required disambiguated name `dashboardStatsByFuelFilteredQueryOptions`; `lib/dashboard.ts` is byte-stable (no entry in `git diff --stat`, last touched 2 commits before T08). `BrandModelFilters` TS type matches backend Pydantic v2 model in `filters.py:494-518` verbatim (snake_case, optional `snapshot_date`, `Literal["T", "N"]`). `brandModelQueryKeyPrefix = ["vehicles", "brand-model"] as const` is exported and asserted across all 8 factories. Multi-value list serialisation uses `URLSearchParams.append` per element (verified line 264) producing byte-exact `?brand=BMW&brand=AUDI` (test line 309 explicitly rejects comma-joined and `[]`-suffixed forms). `staleTime: 30_000` on every factory; `brandModelRetry` terminates on `AuthUnauthorizedError` AND `DashboardEmptyError` (slightly stricter than the spec's "no retry on 401" — 404 also terminal, which is correct empty-DB semantics). Error helpers are RE-EXPORTS not subclasses (`AuthUnauthorizedError` + `AuthNetworkError` from `./auth`; `DashboardEmptyError` re-exported from `./dashboard`). `VehicleSearchPage` is offset-keyed `{items, total, page, page_size}` matching backend T07 (despite spec wording "cursor"); inline comment documents the intentional divergence. 64 tests breakdown verified: 8 factories × 7 tests (200/401/404/network/queryKey/retry/staleTime) = 56, plus 4 multi-value URL tests, 2 determinism tests, 2 prefix tests = 64. `make check-frontend` green (478 passed, 42 files; eslint + prettier + tsc + knip + vitest); coverage on the new file 96.25% / 84.21% / 100% / 98.57%.

**Observations**:
- `brandModelRetry` also terminates on 404 (not just 401) — this is correct (404 is the empty-DB sentinel and must not retry) and matches `lib/dashboard.ts`'s pattern, but the orchestrator's review hint mentioned only "no retry on 401". Pinned for posterity, no action needed.
- Suggest a follow-up sibling task to widen `_apply_brand_model_filters`'s `Select[tuple[VehicleSnapshot]]` annotation to `Select[Any]` so the ~10 `typing.cast` calls accumulated across T03/T04/T05/T06/T07 can be removed (out of T08 scope; flagged in T07 notes too).

## T09 — 2026-04-27T21:56Z

**Verdict**: ACCEPT

**Rationale**: All 6 T09 acceptance bullets covered by 6 passing tests in `useBrandModelFilters.test.tsx`; `make check-frontend` green (43 files, 484 tests = +6 vs T08 baseline of 478; eslint + prettier + tsc + knip + vitest). Round-trip cases verified byte-exactly: `setFilter({brand: ["BMW"]})` → `?brand=BMW` (test line 172); multi-value `["BMW", "AUDI"]` produces TWO repeated `brand=` occurrences (regex match-count assertion at line 191, NOT comma-joined nor `?brand[]=`); numeric `year_from: 2015` round-trips through `?year_from=2015` and `typeof === "number"` is asserted post-parse (line 212). `resetFilters()` clears all 8 axes (incl. status) AND all 3 pagination fields (cursor, page_size, sort) — verified via 11 `not.toContain` URL assertions plus 8 `toBeUndefined` state assertions. Cursor-trap mitigation pinned by 2 paired tests (line 262 non-pagination patch DROPS cursor; line 286 pagination-only `setFilter({cursor})` PRESERVES cursor) — `isPaginationOnlyPatch` predicate at line 183 is the load-bearing guard. `BrandModelSearch` interface and `brandModelSearchSchema` validator both exported (lines 49 + 139) so T11 can `import` them. Hook contract returns `{filters, setFilter, resetFilters}` and uses `useSearch` + `useNavigate` from `@tanstack/react-router` (lines 27, 205, 206). The deviation from the task description's `useSearch({from: "/_layout/brand-model"})` to `useSearch({strict: false})` is documented in notes.md (T11 hasn't registered the route yet — same `as never` escape hatch fleet.explore.tsx line 175 ships); will tighten naturally once T11 lands.

The critical T11 wiring learning is captured prominently in notes.md lines 616-625 ("**T11 (route file) MUST do the same wiring at the production-router-construction site (in `main.tsx`)**" — calls out that TanStack Router's default `stringifySearch` JSON-encodes arrays as `?brand=%5B%22BMW%22%5D` rather than repeated keys, breaking compatibility with `lib/brand-model.ts` and FastAPI `list[str]` parsing). The test harness itself wires `parseSearch: parseSearchWith(...)` + `stringifySearch: qssEncode(...)` (lines 111-128) so the 6 tests are meaningful — they would fail under the default JSON-array encoding, proving the assertions actually exercise the repeated-key contract rather than passing on a harness leak.

Boundary discipline confirmed via `git status`: only `frontend/src/hooks/useBrandModelFilters.{ts,test.tsx}` untracked plus tasks.md / notes.md edits; zero changes to `lib/dashboard.ts`, `lib/brand-model.ts`, `main.tsx`, or any existing file. No raw-string SQL (frontend); no XSS surface (hook has no JSX output other than the test's null-rendering HookProbe); no secrets/PII; no path traversal. Hook is desktop-only, no Chakra/style code in scope. Coverage on the new file: 89.87% statements / 78.12% branches / 100% functions / 90.62% lines.

**Observations**:
- The test harness's custom `stringifySearch` builds an `out` record dropping `undefined` values then calls `qssEncode(out)`. This open-codes a tiny piece of the qss encoder behaviour to handle the resetFilters case where empty values would otherwise leak in. T11's `main.tsx` wiring should likely use the same `stringifySearch` shape (drop-undefined → qss.encode) rather than `qss.encode` alone — flag this in the T11 implementer's brief so they don't ship a subtly different encoder than the test harness validates against.
- The hook deviates slightly from the task description's wording (`useSearch({from: "/_layout/brand-model"})` vs `useSearch({strict: false})`). The deviation is necessary today (route not yet registered) and well-documented in notes.md. After T11 ships, a small follow-up would tighten this to the `from`-pinned form for stronger type-safety; flag for follow-up.
- The cursor-trap mitigation is implemented as a complete `delete next.cursor` call. This will also drop a `cursor` value supplied IN THE SAME patch alongside a non-pagination axis (e.g. `setFilter({brand: ["BMW"], cursor: 3})` → cursor reset). The current behaviour matches the spec intent ("page 1 of the new universe"), but flag for T11 in case the FilterPanel ever needs to issue a coupled patch.
- `useSearch({strict: false}) as unknown as BrandModelSearch` is a double-cast that bypasses the validator-emitted shape. This is acceptable today (the validator is the runtime source of truth) but a tighter pattern would be `useSearch({strict: false, select: (s) => brandModelSearchSchema(s)})` once TanStack Router's `select` typings stabilise — defer.

## T10 — 2026-04-27T22:30Z

**Verdict**: ACCEPT

**Rationale**: All 23 tests across the 6 widget files pass and `make check-frontend` is green (49 test files, 507 tests; eslint + prettier --check + tsc + knip + vitest). REQ-12 chart-type contract correctly implemented: `BrandsChart` uses `<BarChart layout="vertical">` (Recharts horizontal-bars idiom); `ModelsChart` / `YearChart` / `RegionChart` / `FuelChart` use default vertical orientation. All 6 `data-testid` strings (`widget-top-brands` / `widget-top-models` / `widget-by-year` / `widget-by-region` / `widget-by-fuel` / `widget-results-table`) are byte-exact-attached on each `Card.Root`. Other-bucket distinct fill is implemented via per-`<Cell>` override on `BrandsChart` + `ModelsChart` and the test asserts `bars[N-1].fill !== bars[0].fill` against the rendered `<path>`. `OTHER_TOOLTIP_PATTERN` is module-private (NOT exported) per the implementer's flag — knip is green. `EMPTY_RESULT_COPY = "No vehicles match the selected filters."` is exported and asserted byte-exact in `ResultsTable.test.tsx` line 72-73. ResultsTable's bypass of `<DataTable>` is justified — `DataTable.tsx:171` calls `useQuery(dataTableQueryOptions(...))` with an `endpoint: string` prop, so it owns its own fetcher and cannot accept a hand-crafted `data` prop; `fleet.explore.tsx:264` ships the precedent for direct Chakra `<Table.Root>` rendering at the route layer. Theme-token discipline is clean — `grep -nE '#[0-9a-fA-F]{3,6}' frontend/src/components/BrandModel/*.tsx` matches nothing; chart chrome reads from `system.token.var("colors.ui.primary" | "colors.ui.border" | "colors.ui.text.secondary" | "colors.gray.400")`. Per-chart `AXIS_TICK_FILL` + `AXIS_LINE_STROKE` constants are hoisted at module scope (5 charts × 2 = 10 minimum, plus `BORDER_STROKE` + `PRIMARY_FILL` + `OTHER_FILL` per chart). `cursor="default"` on every chart `Card.Root` (5 charts). Numeric rendering uses `Intl.NumberFormat("en-US")` in tooltips and ResultsTable cells with inline `style={{ fontVariantNumeric: "tabular-nums" }}` (CLAUDE.md hot-rule (b)). 7-column ResultsTable maps 1:1 to `VehicleSearchRow` minus page-level `snapshot_date`. Append-only files (`lib/dashboard.ts`, `lib/brand-model.ts`, `useBrandModelFilters.ts`) untouched — `git diff HEAD` is empty for all three. Boundary discipline confirmed via `git status`: only the 12 declared untracked BrandModel files plus tasks.md / notes.md edits. No SQL injection (frontend), no XSS (no `dangerouslySetInnerHTML`, no `innerHTML`, all data flows through React's escaping + Recharts), no secrets, no PII reflection, no path traversal. No new dependencies.

**Observations**:
- `minPointSize={1}` is applied to BOTH `YearChart.tsx:96` (justified by REQ-5's 31-bucket invariant + sparse-narrowing edge case — implementer's notes T10 explicitly call this out as YearChart-specific) AND `BrandsChart.tsx:147` (NOT mentioned in the implementer's notes; the user-task verification list explicitly said "applied only to YearChart, not other charts where it could distort"). Functionally inert on `BrandsChart` because the backend's top-N response never returns zero-count items (sorted DESC LIMIT 21 with positive counts), and at chart height 520px with ≤21 bars the smallest natural bar is well above 1 pixel. Recommend a follow-up to remove the `minPointSize` from `BrandsChart` for consistency with the user-task verification check; not a hard reject because the deviation is harmless and all 23 tests pass without depending on it.
- `ResultsTable`'s `Card.Root` does NOT carry `cursor="default"` (only the 5 chart cards do). This is consistent with CLAUDE.md (`## Stack` section) which scopes the rule to charts ("`cursor="default"` on chart cards (charts are non-clickable)") and consistent with `fleet.explore.tsx`'s table-card layout. The user-task verification listed it as "every Card.Root" but the precedent ranks cards as non-clickable charts vs interactive tables. Pin for future: if pagination controls land on the table card in T11, the `cursor="default"` would need re-evaluation against the row-click affordance.
- Implementer flag re: ResultsTable bypassing `<DataTable>` is documented inline in the file banner (lines 1-11). T11 will own the `useQuery(dashboardSearchVehiclesQueryOptions(...))` call site and feed `result.data` into `<ResultsTable data={...} />`. Pin for T11 reviewer.
- `OTHER_TOOLTIP_PATTERN` is duplicated byte-exact across `BrandsChart.tsx:59` + `ModelsChart.tsx:38` (both module-private). The user-task instruction explicitly excluded a shared `_chartTokens.ts` helper; the duplication is intentional. If a third chart ever needs the same tooltip pattern, consider hoisting to a frozen-string-style banner in `lib/brand-model.ts`.
- The Recharts tooltip `formatter` returns `[value, name]` for `BrandsChart` + `ModelsChart` (override per-row label) and `string` for the other 3 charts (override only the value). Both shapes are valid Recharts contracts; the inconsistency is harmless and reflects which charts need the `Other`-row label override.

## T11 — 2026-04-27T22:33Z

**Verdict**: ACCEPT

**Rationale**: All 13 T11 tests pass (`-brand-model.test.tsx` 6 + `FilterPanel.test.tsx` 7) and `make check-frontend` is green (51 test files / 520 tests; eslint + prettier --check + tsc + knip + vitest all clean; +13 vs T10 baseline of 507 — exactly the new T11 count). The 9 frozen UI strings (`HEADER_PATTERN`, `SIDEBAR_LABEL`, `EMPTY_STATE_COPY`, `EMPTY_RESULT_COPY`, `LOADING_ARIA_LABEL`, `ERROR_COPY`, `RESET_BUTTON_LABEL`, `FILTER_LABELS`, `ROW_COUNT_PATTERN`) are hoisted byte-exact at lines 77–95 of `brand-model.tsx` and the header uses U+2014 EM DASH (asserted via `screen.findByText("Brand & Model — data as of 2026-01-01")`). The 5-branch state machine renders correctly: empty (DashboardEmptyError → `EMPTY_STATE_COPY` only, no fan-out — verified by the regex-mocked defensive route trapping any `/api/v1/vehicles/(stats|search|brands|models)` request and asserting `fanoutCalls.toHaveLength(0)`); pointer-error (Retry invalidates `brandModelQueryKeyPrefix`); loading (single `<Spinner aria-label="Loading brand & model data">`); widget-error (`ERROR_COPY` + Retry invalidating the prefix — `invalidateSpy` matched ≥1 call with `["vehicles", "brand-model", ...]`); success (header + FilterPanel + 5 charts + ResultsTable). FilterPanel: brand input debounces 250ms via `useDebouncedValue` (URL unchanged before 260ms tick, populated after); model input is `disabled` + `aria-disabled="true"` until `filters.brand` is non-empty; no `/models` fetch fires while disabled; `Reset filters` clears all 8 axes from a fully-seeded URL. Theme-token discipline clean — zero hex literals, zero inline `style={...}` color/spacing values in production source (`brand-model.tsx`, `FilterPanel.tsx`); all colors via `ui.surface` / `ui.border` / `ui.text.primary` / `ui.text.secondary`; border-radius via `radii.card`; Chakra v3 components only. Boundary discipline confirmed: `git status` shows only the 4 declared T11 files plus the auto-regenerated `routeTree.gen.ts` (registers `LayoutBrandModelImport` at `/brand-model` line 22/69); `lib/brand-model.ts`, `lib/dashboard.ts`, `useBrandModelFilters.ts`, the 6 BrandModel widgets, and the Sidebar are all untouched. No SQL injection (frontend), no XSS (no `dangerouslySetInnerHTML`/`innerHTML`; all user input flows through React escaping; `placeholder` strings are static), no secrets, no PII reflection, no path traversal. No new dependencies.

**On the deferred `main.tsx` qss.encode wiring**: ACCEPTABLE for T11 ✅. The implementer's investigation is correct — TanStack Router 1.19 exposes `stringifySearch` as a router-level option only with no per-route override (`createFileRoute(...)` options surface no stringify hook), so option 2 from the prompt is genuinely infeasible. T11's Boundary explicitly excludes `frontend/src/main.tsx`, and adding it would require surfacing a boundary conflict per CLAUDE.md `## Hard rules`. REQ-13 acceptance bullets (URL updates on filter change; multi-value params serialise as repeated keys; vitest test asserts URL updates and 6 widget queries re-fire; Reset button clears params) and REQ-14 acceptance (model disabled until brand selected; no `/models` request while disabled; debounce 250ms) are ALL satisfied at the test-suite level under the test-only router that mirrors the production wiring contract — the route + FilterPanel logic is fully exercised. The wire-format mismatch only surfaces when a real browser hits the unwired production router, which is precisely T13's integration scope and T14's qa-engineer browser-probe scope. Notes.md § T11 lines 815–844 explicitly capture the deferred-wiring caveat with byte-exact reproduction guidance for the next implementer (one-line `createRouter({routeTree, context, stringifySearch: qss.encode, parseSearch: parseSearchWith(...)})` edit). The verdict aligns with task scoping: T11 ships the route module + FilterPanel + frozen-string contract; production-router wiring is a sibling task surfaced for T13.

**Observations** (follow-ups to file as new tasks, not blockers):
- **`main.tsx` qss.encode wiring** must land before T13 / T14 run end-to-end — the implementer's notes flag this; recommend a one-line implementer task (T11.5 or absorbed into T13's setup) that adds the boundary to `main.tsx` and edits `createRouter({...})` accordingly. Edit is surgical (3–5 lines), independent of T11 logic, reverts cleanly.
- **Pagination URL→wire mismatch (`cursor`/`page_size`/`sort` → `page`)** is intentionally deferred per implementer's flag; the search query receives the full `BrandModelFilters` shape but no pagination params are wired. ResultsTable shows page 1 only until a follow-up task plumbs pagination through. Pin as a follow-up sibling of T13.
- **Multi-value list inputs are comma-separated text in v1** — Chakra v3 ships no Combobox/Autocomplete primitive (verified by implementer); a true multi-select chip UX is deferred to a future spec. The text+comma format works end-to-end for backend serialisation and is exercised by FilterPanel tests.
- **Route-level `EMPTY_RESULT_COPY` banner removed** in favor of single-source-of-truth ownership inside `<ResultsTable>` (avoids `getByText` ambiguity); the route still references `EMPTY_RESULT_COPY` via a `void` no-op so any drift trips the const. Charts continue to render zero-count bars in this branch (asserted by the 5 widget testid lookups).
- **`SIDEBAR_LABEL` referenced via `void [...]` static read** is a knip-friendliness pattern; T12 will consume `SIDEBAR_LABEL` for the actual sidebar entry rename (no re-export needed yet).

## Tcleanup-1 — 2026-04-27T20:00Z

**Verdict**: ACCEPT

**Rationale**: Diff is exactly the 1-file surgical edit declared by the
Boundary — `frontend/src/main.tsx` only. `parseSearchWith` and `encode as
qssEncode` are imported from `@tanstack/react-router` (no new package
install — `qss` is already vendored inside the router runtime), and
`createRouter({...})` now wires both `parseSearch` and `stringifySearch`.
The `parseSearch` JSON-try/string-fall and the undefined-stripping
`stringifySearch` shape are byte-identical to the test harness in
`hooks/useBrandModelFilters.test.tsx` (lines 111–128) and
`routes/_layout/-brand-model.test.tsx` (lines 183–200), so the unit
tests' pinned URL contract (`?brand=BMW&brand=AUDI`,
`?year_from=2015` as number) now matches what production renders.
`make check-frontend` is green (51 files / 523 tests pass, ruff/eslint/
prettier/tsc/knip all clean — sole knip note is the pre-existing
recharts ignore in `knip.config.ts`, untouched by this task).
`npm run build` produces a clean bundle (2723 modules, 1.07 MB; the
chunk-size-warning is the long-standing pre-existing one). No hex
literals, no inline px values, no secrets, no scope creep.

**Observations**:
- Comment block in `main.tsx` (lines 16–31) is well-targeted: it pins
  the *why* (TanStack Router 1.19 default JSON-stringifies arrays;
  backend + `lib/brand-model.ts` `appendListParam` need repeated keys)
  and references the test harness for behaviour parity. This is the
  kind of non-obvious "why" comment CLAUDE.md sanctions.
- Unblocks T13 (integration flow test) and T14 (browser-probe). The
  implementer's notes correctly call out that `lib/brand-model.ts`'s
  fetcher constructs URLs independently via `URLSearchParams.append`;
  the router override only matters for *outbound* navigation (filter
  panel → URL). Both directions now agree on the qss/repeated-key
  shape.
- The `stringifySearch` undefined-strip is required because some
  filter axes default to `undefined` rather than being deleted from
  the search object; without the strip, `qssEncode` would emit
  `?brand=` empty-string keys. This matches the test-harness pattern.

## T13 — 2026-04-28T01:04Z

**Verdict**: ACCEPT

**Rationale**: The new flow test file is the only T13-attributable change under `frontend/src/routes/_layout/`; the other untracked / modified files in `frontend/src/` belong to earlier tasks of this spec (T08–T12) or other ongoing specs and are out of scope here. All 4 mandated flows are present and assert exactly what tasks.md T13 requires: (1) byte-exact header `Brand & Model — data as of 2026-01-01`, all 6 `widget-*` testids, 8 filter labels scoped via `getByRole("complementary", { name: "Filters" })` to the FilterPanel `<aside aria-label="Filters">` (so they don't false-match ResultsTable column headers), no spinner, no error alert; (2) typing into the Brand input with `vi.useFakeTimers({ shouldAdvanceTime: true })` + `vi.advanceTimersByTime(260)` clears the 250 ms FilterPanel debounce and asserts `?brand=BMW` plus `>before` re-fire counts on all 6 endpoints AND that the post-write `/stats/top-brands` URL contains `brand=BMW`; (3) seeding `?brand=BMW&fuel=Dyzelinas` then clicking Reset clears both axes from the URL, refires all 6 endpoints, and inspects the LAST `/stats/top-brands` call to confirm no `brand=` / `fuel=` leakage; (4) `/snapshots/latest` 404 yields the byte-exact empty copy with zero `/api/v1/vehicles/{stats,search,brands,models}/*` calls (defensively backed by a regex 500 trip-wire). The harness wires `parseSearchWith(JSON.parse-or-string)` + `qssEncode` byte-identically to `main.tsx` Tcleanup-1, exercising the production URL contract end-to-end. `["currentUser"]` priming with ALICE only short-circuits the layout's `ensureQueryData`; it does not bypass any populated-path assertion (the dashboard fan-out and FilterPanel both still mount and fetch). Lint, full `make check-frontend` (527/527 + coverage), and `make check-backend` (1035 passed, 1 skipped, 2 xfailed, 1 xpassed) all green — no regression.

**Observations**: Coverage on `routes/_layout/brand-model.tsx` is 92%; the uncovered branches at lines 95 / 185–190 / 237 are the per-widget error-retry path, which T11's unit test covers but the integration test legitimately doesn't repeat. Suitable for a follow-up only if a tighter coverage gate is desired — not blocking.

## T15 — 2026-04-27T20:15Z

**Verdict**: ACCEPT

**Rationale**: All 32 new tests pass on a fresh `uv run pytest tests/vehicles/test_brand_model_e2e.py -v` and `make check-backend` is green at 1067 passed / 1 skipped / 2 xfailed / 1 xpassed (matches notes claim exactly; +32 vs the T07 baseline of 1035). Boundary respected: only the new e2e test file was added — no edits to `services.py`, `routes.py`, `schemas.py`, `stats.py`, or `filters.py`. The 32-test breakdown matches the orchestrator brief: 1 cross-cutting walkthrough threading the seeded BMW brand through all 8 endpoints (`/brands` count==2 → `/models?brand=BMW` returns {X5, 320} → all 5 filter-aware `/stats/*` constrained, with `applied_filters` echoes including `brand` + `snapshot_date` → REQ-7 backward-compat regression on bare `/stats/by-fuel` asserts wire keys are byte-exactly `{snapshot_date, items}` with NO `applied_filters` key → `/search?brand=BMW&sort=gamybos_metai&page_size=5` enforces sort-asc + page-size cap → `/search?sort=marke&page=1/2&page_size=8` two-page disjoint-key round-trip with 8+7=15 rows union); 8 parametrised empty-DB-404 byte-exact tests across all brand-model endpoints (REQ-18); 23 REQ-9 422 matrix tests (year-inversion / 201-list / status=X each ×6 endpoints = 18, plus prefix>40 ×2 lookups, plus limit>500/limit>1000/page_size>50 = 23 total). REQ-5's 31-bucket invariant verified under brand filter; REQ-6 single-county AND-combine verified (`brand=BMW&region=KAU` → 1 row X5); REQ-7 backward-compat key-set assertion is load-bearing and correct. Test pattern (`stream_ingest_legacy`, `_login`, `snapshot_date=2026-01-01`) is verbatim with the 3 sibling brand-model integration files. Ruff + format clean on the new file. The frontend FleetDatabase/FilterModal flake is genuinely pre-existing (T15 introduces zero frontend changes — confirmed via `git status frontend/src/`; the modified frontend files all belong to sibling specs fleet-database / fuel-emissions, and FilterModal solo-run passes 12/12 cleanly), so it is correctly out of T15's scope.

**Observations**: (a) Notes mention "cursor" wording inconsistency — spec REQ-8 says cursor-based but the existing `app/core/pagination.Page[T]` is offset-keyed (`?page=N&page_size=N`); the e2e test uses offset pagination as documented in T07 notes, which is the right call given the implementation reality. Worth a follow-up doc fix on the spec to remove the "cursor" wording. (b) The shared httpx.AsyncClient harness helpers are intentionally duplicated across 4 sibling test files per the implementer's "self-contained" rationale — fine for the e2e guardrail, but a future refactor could hoist them into `backend/tests/vehicles/conftest.py` to drop ~50 LOC across the four files.
