# Review — fleet-database

## T01 review verdict

**ACCEPT** — implementer's claims fully verified; T01 may flip to ✅ in `tasks.md`.

## Findings

- (observation) **Test count + gate**: `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v` → **54 passed in 0.04s** (matches implementer claim). `make check-backend` → ruff check + ruff format --check + mypy + vulture + deptry + pytest all GREEN; **901 passed, 1 skipped, 2 xfailed, 1 xpassed**. Project coverage 89%; new `app/modules/vehicles/filters.py` module 98% covered.

- (observation) **Boundary respected**: only the 4 files in T01's Boundary were modified by this task. `git diff --stat` shows pre-existing parallel-session unstaged edits in `routes.py`, `stats.py`, and 5 frontend chart files which all pre-date T01 — `git diff backend/app/modules/vehicles/routes.py` contains ZERO `fleet-database` / `FilterSpec` / `VehiclesQueryRequest` references, confirming T01 did not bleed into those files.

- (observation) **Append-only on `schemas.py`**: `git diff backend/app/modules/vehicles/schemas.py | grep ^@@` shows two hunks. Hunk 1 (lines 215-220) is a docstring edit on `StatsByFuel` referencing `StatsByPowertrain` / `StatsByEmissionStandard` — this is parallel-session content (pre-T01). Hunk 2 (line 335 onward) is the long insertion: lines 338-789 are parallel-session emissions-widgets schemas (also pre-T01 unstaged), and lines 790-985 are the T01 fleet-database additions (`# fleet-database T01` marker confirmed at line 790; first T01 class `MarkeAggregateRow` at line 813). T01 strictly appended at the file tail; the parallel-session middle was untouched.

- (observation) **TDD-first plausible by structure**: `test_filters.py` imports symbols (`ALLOWED_FILTER_KEYS`, `OPERATOR_REGISTRY`, `ContainsFilter`, `EqFilter`, `FilterSpec`, `InFilter`, `RangeFilter`) that exist only in `filters.py`; the regression-pin test `test_filter_spec_extra_forbid_is_load_bearing` and the parametrised "extra-key" coverage assert REQ-1's exact 422 boundary. No git-time-ordering possible (no commit yet) — TDD-first verified by structure.

- (observation) **Operator registry correctness**: 14 dimensions in `ALLOWED_FILTER_KEYS` exactly mirror the 14 keys in `OPERATOR_REGISTRY` (cross-checked by `test_operator_registry_covers_every_dimension`). Per-dim operator sets match design.md § "FilterSpec shape (Pydantic)" verbatim — `marke/komercinis_pav/kategorija_klase_code/apskritis_code/savivaldybe/fuel_category/kilmes_salis/spalva → {"in"}`, `vald_tipas_code → {"in", "eq"}`, `dae_statusas_code → {"eq"}`, `gamybos_metai/rida/galia/pirm_reg_data_lt → {"gte", "lte"}`, `komercinis_pav → {"contains"}`. Each entry pinned by parametrised `test_operator_registry_per_dim_contract`.

- (observation) **`extra="forbid"` invariant**: `FilterSpec.model_config` carries `extra="forbid"` (line 152). All 4 sub-models (`InFilter`, `EqFilter`, `ContainsFilter`, `RangeFilter`) likewise carry `extra="forbid"`. Pinned by `test_filter_spec_extra_forbid_is_load_bearing`.

- (observation) **`in` field alias**: confirmed `Field(alias="in", min_length=1)` on `InFilter.in_` (line 66) with `populate_by_name=False` (line 61). Round-trip verified at runtime: `FilterSpec.model_validate({'marke': {'in': ['BMW', 'AUDI']}})` parses cleanly; `model_dump(by_alias=True)` re-emits `{'marke': {'in': ['BMW', 'AUDI']}}`; sending `{'marke': {'in_': [...]}}` raises `ValidationError`.

- (observation) **`gamybos_metai` bounds**: typed sub-class `GamybosMetaiRangeFilter(RangeFilter)` enforces `1900 ≤ v ≤ 2100` via `@field_validator` on `gte` / `lte`. Runtime verified: 1899 and 2101 both raise `ValidationError`; 1900 and 2100 are accepted (inclusive); 2020/2026 happy path works.

- (observation) **Re-export**: `from app.modules.vehicles.schemas import FilterSpec` succeeds and resolves to the same class as `from app.modules.vehicles.filters import FilterSpec` (`schemas==filters: True` at runtime — not a wrapper class). The `# noqa: E402` on the schemas-side import is justified (module-tail re-export pattern).

- (observation) **No scope creep**: `filters.py` contains NO `build_where_clause` (T02 only); NO route handler; NO `queries.py` file created; NO frontend file touched. Only T01's appropriate scope (Pydantic shapes + 14-key whitelist + operator registry + sub-model classes) is shipped.

- (observation) **Security / style**: zero SQL string interpolation (T01 is data-shape only — no SQL emission yet). Zero secrets / passwords / tokens / api_keys committed (`grep` clean). Zero bare `except:` blocks. All `FilterSpec` fields are `Optional[<sub-model>]`. Type hints present on `_check_year_bounds` validator. Public `__all__` list exposes the 7 expected symbols. `ruff format --check` confirms style consistency. `vulture` reports no dead code. `deptry` reports no dependency issues. `mypy` reports no issues across all 66 source files.

- (observation) **Notes.md content**: 5 risks captured verbatim from design.md § "Risks & rollback" (parallel-session diff hygiene; deploy-ordering on `extra="forbid"`; worst-case query perf unverified; `contains` seq-scan on `komercinis_pav`; route-path uncertainty + DataTable reuse). T01 PASS verdict appended with a per-attempt log + decisions/surprises section + acceptance-check log.

- (observation, follow-up) **`min_length=1` on `InFilter.in_` and `ContainsFilter.contains`**: implementer added a non-spec'd defensive check rejecting empty arrays / strings. This is a sensible guardrail (avoids degenerate `IN ()` / `ILIKE '%%'` in T02) but exceeds the strict T01 contract. The `notes.md` documents this decision. Acceptable; no action needed but flagged for T02 awareness.

## Re-run results

- `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v` → **54 passed in 0.04s**.
- `make check-backend`:
  - `ruff check` → All checks passed.
  - `ruff format --check` → 151 files already formatted.
  - `mypy` → Success: no issues found in 66 source files.
  - `vulture` → no findings.
  - `deptry` → Success! No dependency issues found.
  - `pytest --cov` → **901 passed, 1 skipped, 2 xfailed, 1 xpassed in 95.99s**.

Sign-off: reviewer agent · 2026-04-27

---

## T02 review verdict

**ACCEPT** — implementer's claims fully verified; T02 may flip to ✅ in `tasks.md` (already done by implementer).

## T02 findings

- (observation) **Test count + gate**: `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v` → **69 passed in 0.14s** (matches implementer claim — 54 T01 + 15 T02). `make check-backend` → ruff check + ruff format --check + mypy + vulture + deptry + pytest all GREEN; **922 passed, 1 skipped, 2 xfailed, 1 xpassed in 121.59s**. Project coverage 90%; `app/modules/vehicles/filters.py` 97% covered (3 uncovered lines are the documented `# pragma: no cover` defensive paths in `_direct_column_predicate` / `_fk_dimension_predicate` / `build_where_clause`).

- (observation) **Boundary respected**: only the 3 declared T02 boundary files touched (`filters.py`, `test_filters.py`, `notes.md` — note: `schemas.py` was T01-only). No `queries.py` was created (correctly deferred to T03); no `routes.py` modifications by T02; no frontend file touched. The pre-existing parallel-session unstaged hunks in `routes.py`, `schemas.py` middle, `stats.py`, and 5 frontend chart files predate T02 and were not modified.

- (observation) **All 14 dimensions dispatched, no overlap**: programmatic verification — `_DIRECT_COLUMNS` has 10 entries (`marke`, `komercinis_pav`, `spalva`, `kilmes_salis`, `savivaldybe`, `fuel_category`, `gamybos_metai`, `rida`, `galia`, `pirm_reg_data_lt`); `_FK_DIMENSIONS` has 4 entries (`apskritis_code`, `dae_statusas_code`, `kategorija_klase_code`, `vald_tipas_code`); union covers all 14 `ALLOWED_FILTER_KEYS`; intersection is empty. No silent dropped dimension. `build_where_clause` iterates `ALLOWED_FILTER_KEYS` and dispatches via the partition.

- (observation) **All 7 required T02 description test cases covered**: (1) `marke.in = ["BMW","AUDI"]` → `test_build_where_clause_marke_in` asserts `"vehicle_snapshots.marke IN ('BMW', 'AUDI')"`; (2) `dae_statusas_code.eq = "T"` → `test_build_where_clause_dae_statusas_code_eq_uses_lookup_fk` asserts both `"dae_statusas.code = 'T'"` and `"dae_statusas.id = vehicle_snapshots.dae_statusas_id"`; (3) `komercinis_pav.contains = "M3"` → `test_build_where_clause_komercinis_pav_contains` asserts `"vehicle_snapshots.komercinis_pav ILIKE '%%M3%%'"` (doubled `%` is a literal-binds rendering artefact, not on-the-wire SQL — documented in test docstring); (4) `gamybos_metai.gte/lte = 2020/2026` → `test_build_where_clause_gamybos_metai_range` asserts both `>= 2020` and `<= 2026`; (5) `pirm_reg_data_lt.gte = "2024-01-01"` → `test_build_where_clause_pirm_reg_data_lt_gte_date` asserts `"vehicle_snapshots.pirm_reg_data_lt >= '2024-01-01'"`; (6) Multi-dim conjunction → `test_build_where_clause_multi_dim_combines_with_and` asserts both predicates plus top-level `AND`; (7) Empty `FilterSpec()` → `test_build_where_clause_empty_spec_returns_true` asserts compiled SQL strips to `"true"`. Bonus coverage: `apskritis_code`, `kategorija_klase_code`, `vald_tipas_code` (both `eq` and `in` flavours), `savivaldybe` and `fuel_category` (verifying direct-column path, not FK), `gamybos_metai` single-bound, and the type-contract `isinstance(expr, ColumnElement)` assertion.

- (observation) **`build_where_clause` signature**: `def build_where_clause(spec: FilterSpec) -> ColumnElement[bool]`. Type hints present. Pure function (no DB session, no I/O, no module-level state mutation). The pure-function discipline is documented in the docstring and pinned by structure (function takes only `spec`, returns only the expression).

- (observation) **EXISTS scalar subquery for FK-keyed dimensions**: confirmed by reading the test SQL assertions (`dae_statusas.id = vehicle_snapshots.dae_statusas_id` + `dae_statusas.code = 'T'` both inside an `EXISTS (SELECT 1 FROM <lookup> WHERE ... AND ...)` shape). Composability claim verified — `select(VehicleSnapshot).where(build_where_clause(spec))` requires NO additional `.join()` calls because EXISTS pulls the lookup table inside the subquery FROM list, not the parent's. The decision rationale (composability, NULL-FK semantics, planner-friendliness, pure-function discipline) is documented at length in `notes.md` § "T02 notes" / § "FK-keyed dimension SQL shape — DECISION: EXISTS scalar subquery" so T03's aggregations + T04's row query will reuse it consistently.

- (observation) **No SQL injection vector**: zero string-concatenation SQL; zero `.format(...)` SQL; zero raw-string template SQL. The five f-strings in `filters.py` are: 1 validator error message (line 157), 1 ILIKE bind value `f"%{sub_model.contains}%"` (line 329 — passed as a parameterized bind via `column.ilike(...)`, NOT spliced into SQL text), 3 type/key error messages (lines 348/387/444). The ILIKE pattern is the canonical safe pattern; SQLAlchemy bind-parameterizes it. `literal_binds=True` is used ONLY in test compilation, never in production code.

- (observation) **Registry-driven approach (no hard-coded `if/elif`)**: `_DIRECT_COLUMNS` and `_FK_DIMENSIONS` registries are the single source of truth for "which dimension lives in which family". `build_where_clause` iterates `ALLOWED_FILTER_KEYS` and dispatches via `dim_name in _DIRECT_COLUMNS / _FK_DIMENSIONS`. Adding a 15th dimension is a one-entry edit in one of the two registries (plus a Pydantic field on `FilterSpec`) — matches the design.md mitigation-1 for risk #2 (FilterSpec rigidity).

- (observation) **TDD-first plausible by structure**: T02's 15 new tests reference symbols introduced in this commit's filters.py edits — `build_where_clause` import (line 44), `_compile_sql` helper using literal-bind Postgres rendering, and assertions tied to the implementer-chosen EXISTS shape (e.g. `"dae_statusas.id = vehicle_snapshots.dae_statusas_id"` only emerges from the EXISTS form). No git history to bisect, but the structure confirms tests were designed-against the new implementation, not retrofitted.

- (observation) **No scope creep**: `filters.py` adds `build_where_clause` + 2 private dispatch helpers + 2 module-level dispatch dicts. NO route handler, NO aggregation logic, NO `queries.py` file, NO frontend file. Pure T02 scope.

- (observation) **Style / safety**: type hints present on all functions and module constants. No bare `except`. No hardcoded secrets / tokens / passwords (`grep` clean). `__all__` updated to expose `build_where_clause` + `GamybosMetaiRangeFilter`. Docstrings on all public callables and the two private dispatch helpers (rationale-rich, explaining the *why* — particularly the EXISTS-vs-JOIN decision). The `# pragma: no cover` markers on defensive branches are appropriate (unreachable given the registry partition + Pydantic discriminated unions).

- (observation) **`notes.md` content**: T02 section contains: (a) attempt log, (b) full FK-keyed-dimension SQL-shape decision with the two candidate forms + 4-bullet rationale (composability, NULL-FK, Postgres planner, pure-function discipline), (c) explicit reuse contract for T03/T04, (d) surprises section documenting the literal-binds `%%` artefact + `RangeFilter` empty-bound semantics + module-private dispatch helpers, (e) acceptance check log with full `make check-backend` output, (f) PASS verdict.

- (observation) **`tasks.md` status**: T02 already flipped to ✅ done by implementer (line 108). Verified per process (orchestrator flips on reviewer ACCEPT — implementer pre-flipping is acceptable in this codebase given the `feedback_no_auto_commits` policy + the implementer's PASS verdict in notes.md preceding this review).

- (observation, follow-up) **`%%` rendering artefact in test assertion**: `test_build_where_clause_komercinis_pav_contains` asserts the doubled-percent form (`'%%M3%%'`) which is a `literal_binds=True` Postgres-dialect rendering quirk, not on-the-wire SQL. The test docstring documents this clearly. Future T03 tests using `_compile_sql` should be aware. Acceptable — the runtime behaviour is unchanged and the assertion is correct against the chosen rendering surface.

## T02 re-run results

- `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v` → **69 passed in 0.14s**.
- `cd backend && make check-backend`:
  - `ruff check` → All checks passed.
  - `ruff format --check` → 151 files already formatted.
  - `mypy` → Success: no issues found in 66 source files.
  - `vulture` → no findings.
  - `deptry` → no dependency issues.
  - `pytest --cov` → **922 passed, 1 skipped, 2 xfailed, 1 xpassed in 121.59s**; project coverage 90%; `filters.py` 97% covered.
- 14-dim dispatch coverage cross-check (programmatic): `_DIRECT_COLUMNS` (10) ∪ `_FK_DIMENSIONS` (4) = `ALLOWED_FILTER_KEYS` (14); intersection is empty. No silent dropped dimension.

Sign-off: reviewer agent · 2026-04-27

---

## T03 review verdict

**ACCEPT** — implementer's claims fully verified; T03 may stay ✅ in `tasks.md` (already flipped by implementer).

## T03 findings

- (observation) **Test count + gate**: `cd backend && uv run pytest tests/modules/vehicles/test_queries.py -v` → **9 passed in 3.97s** (matches implementer claim). `make check-backend` → ruff + ruff format --check + mypy + vulture + deptry + pytest all GREEN; **931 passed, 1 skipped, 2 xfailed, 1 xpassed in 108.48s**. Project coverage 90%; new `app/modules/vehicles/queries.py` 97% covered (the 2 uncovered lines are the documented `# pragma: no cover` KeyError → ValueError re-raise path that T04's route layer will exercise).

- (observation) **Boundary respected**: only the 3 declared T03 boundary files were modified by this task — `backend/app/modules/vehicles/queries.py` (CREATED), `backend/tests/modules/vehicles/test_queries.py` (CREATED), `docs/specs/fleet-database/notes.md` (modified, T03 section + 5 worst-case SQL strings). `git status` shows the parallel-session unstaged edits in `routes.py`, `schemas.py` middle, `stats.py`, and 5 frontend chart files all predate T03. `git diff backend/app/modules/vehicles/routes.py | grep -i query|fleet` returned ZERO matches — T03 did NOT bleed into the route file. `git diff backend/app/modules/vehicles/stats.py | grep -i query|fleet` returned only parallel-session emissions-widgets content (no T03 leakage). Schemas.py middle hunks remain parallel-session content (T03 did not touch them).

- (observation) **TDD-first plausible by structure**: `test_queries.py` imports `query_vehicles` and `AGGREGATION_REGISTRY` from `queries.py`; without that module, all 9 tests fail at import time. The 4 aggregation registry-key strings (`"total"`, `"by_marke_top_20"`, `"by_fuel_category"`, `"by_apskritis"`) are referenced from the test directly — the registry shape is design-driven, not retrofitted. No git history to bisect, but structure confirms tests were designed-against the implementation.

- (observation) **All 9 required T03 description test cases covered**: (1) `total` on unfiltered fixture → 13 rows confirmed by `test_total_aggregation_returns_row_count_for_snapshot`. (2) `by_marke_top_20` with 3 makes → 3 rows desc by count (BMW=5 first, then AUDI/MERCEDES-BENZ=4 in tie-break-agnostic order) confirmed by `test_by_marke_top_20_returns_makes_in_count_desc_order`. (3) `by_fuel_category` returns 8 rows in canonical bucket order (`no_engine`, `electric`, `hybrid`, `diesel`, `petrol`, `petrol_gas`, `ice_unspecified`, `unknown` — matches `_FUEL_CATEGORY_BUCKETS_ORDER`); zero-count buckets included; English descriptions surface; confirmed by `test_by_fuel_category_returns_8_canonical_buckets`. (4) `by_apskritis` with 2 counties → VIL=7 first, KAU=6 second confirmed by `test_by_apskritis_returns_counties_in_count_desc_order`. (5) Filter `marke ∈ {BMW}` reduces total to 5 + per-county/per-fuel correct breakdown confirmed by `test_aggregations_respect_filter_clause`. (6) Orchestrator returns full dict shape (8 expected keys) confirmed by `test_query_vehicles_returns_full_response_shape`. (7) Orchestrator only computes requested aggregations confirmed by `test_query_vehicles_only_computes_requested_aggregations`. (8) Pagination strict-partition (page-1=5, page-2=5, page-3=3, no overlap, union=13) confirmed by `test_query_vehicles_pagination_second_page` — note: pinned via partition property rather than literal "rows 6-10" so the test is robust to year-tie-break ordering (better than the spec's literal phrasing). (9) Default sort `-gamybos_metai` desc by year confirmed by `test_query_vehicles_default_sort_is_descending_year` (years strictly non-increasing, first=2025 max, last=2018 min).

- (observation) **AGGREGATION_REGISTRY shape**: programmatic verification — `sorted(AGGREGATION_REGISTRY.keys()) == ['by_apskritis', 'by_fuel_category', 'by_marke_top_20', 'total']`. Exactly the 4 v1 names. KeyError on unknown name confirmed at runtime; orchestrator translates to `ValueError(f"unknown aggregation: {name}")` for T04's HTTP-422 path (line 443-446). The `# pragma: no cover` annotation is appropriate (T04 covers it).

- (observation) **`_AggregationFn` Protocol pins the uniform signature**: confirmed at line 87-95 — every registry entry must accept `(session, where_clause, snapshot_date)` keyword-positional and return `list[dict] | int`. Mypy renders the signature with named parameters in error messages — small win on readability for v2 additions.

- (observation) **Canonical fuel-category order reused**: `_by_fuel_category` imports `_FUEL_CATEGORY_BUCKETS_ORDER` from `stats.py` (line 58) and `_FUEL_CATEGORY_DESCRIPTIONS` from `services.py` (line 55) — a SINGLE source of truth shared with the existing `stats_by_fuel` helper. Zero-count buckets included via `dict.fromkeys(_FUEL_CATEGORY_BUCKETS_ORDER, 0)` initialisation (line 202). Defensive NULL-fuel collapse into `"unknown"` bucket (line 204) — matches the precedent in `stats.stats_by_fuel`. Test asserts the exact 8-bucket sequence at line 348-359 of `test_queries.py`.

- (observation) **FK-keyed reuse / EXISTS-form filter composability**: `_by_apskritis` LEFT JOINs to `apskritis` for the `code` + `description_en` projection (line 257-258); the WHERE clause's `apskritis_code` filter (when present) emits an independent EXISTS subquery from T02's `_fk_dimension_predicate` — the join and the EXISTS subquery are orthogonal per the T02 design contract. Same pattern in `_build_row_page_query` (lines 361-367): three LEFT JOINs to `apskritis` / `dae_statusas` / `kategorija_klase` for the row projection, and the same shared WHERE clause. The orchestrator builds the WHERE clause ONCE at line 436 and reuses it across all aggregations + the row-page query (lines 447, 459, 465). Pure-function discipline preserved.

- (observation) **Pagination math**: `total_pages = ceil(total / page_size) if total > 0 else 0` at line 470. Test verifies 13 rows / 5 per page → 3 total pages. Last-page remainder (3 rows) handled correctly. `OFFSET = (page - 1) * page_size` at line 372.

- (observation) **Default sort `-gamybos_metai` + stable secondary sort on `row_hash`**: confirmed at lines 330-345 of `queries.py`. The leading `-` flips to descending (line 330). The secondary sort on `VehicleSnapshot.row_hash` (line 345) is sensible and load-bearing — `row_hash` is part of the composite PK `(snapshot_date, row_hash)` per `models.py:439` (`PrimaryKeyConstraint("snapshot_date", "row_hash", name="pk_vehicle_snapshots")`), so it's already indexed and uniquely determines a row within the snapshot. The pagination test (`test_query_vehicles_pagination_second_page`) exercises this — without the tiebreaker, the strict-partition assertion would flake on the 13-row fixture (multiple 2025-year and 2024-year ties). Implementer flagged this as an intentional design decision; the rationale is correct + documented at line 339-345.

- (observation) **`resolve_snapshot_date` integration**: `query_vehicles` at line 419 calls `await resolve_snapshot_date(session, snapshot_date)`. When the caller pins a date, it passes through verbatim. When unpinned and no successful imports exist, `resolve_snapshot_date` returns `None` and the orchestrator returns a well-formed empty-data dict (lines 425-434) — leaving the route layer (T04) to translate the unpinned-empty-DB case to HTTP 404 per the byte-exact `/stats/*` contract. This delegation is correct.

- (observation) **Top-level `total` redundancy is intentional + REQ-3-justified**: the orchestrator runs a small `SELECT count(*)` query at lines 455-461 unconditionally, backing both the top-level `total` field and the `total_pages` math. When the caller ALSO requests `"total"` in the aggregations list, this is a duplicate query (the registry's `_total_aggregation` callable runs again at line 447). Implementer flagged this as intentional — the alternative (omitting top-level `total` when the aggregation isn't requested) would break REQ-3's response shape contract ("`THE SYSTEM SHALL return ... 'total' ..."`). Accept this duplicate. If perf shows the duplicate count materially, a future optimisation can short-circuit (`if "total" in aggregations: top-level total = aggregations_result["total"]`) without changing the wire shape. The duplicate is bounded — each query is a single COUNT(*) scan over the same WHERE-filtered set, so the second hits warm buffers.

- (observation) **No SQL injection**: zero string-formatted SQL; zero `.format(...)` SQL; zero raw-string template SQL in `queries.py`. The 1 f-string in this file is the `ValueError` message at line 445 (`f"unknown aggregation: {name}"`) — error string only, never spliced into SQL. All WHERE/GROUP BY/ORDER BY/LIMIT/OFFSET clauses are parameterised via SQLAlchemy's expression API. The shared WHERE clause is the same EXISTS-bound expression from T02 (already audited in T02 review). `literal_binds` is NOT used in this module — runtime SQL stays parameterised end-to-end.

- (observation) **Worst-case SQL captured for T13**: 5 sections in `notes.md` § "T03 notes" / § "Worst-case query — captured for T13": (a) `total`, (b) `by_marke_top_20`, (c) `by_fuel_category`, (d) `by_apskritis`, (e) row-page. Each is a verbatim postgresql-dialect compile of the orchestrator's emitted SQL with `marke ∈ {BMW}` + `gamybos_metai ∈ [2015, 2024]` + `apskritis_code = KAU` filter active. The implementer's note at line 372-378 explains the `apskritis_1` alias is a documentation-time artefact (the EXISTS subquery's correlation is resolved at runtime statement compilation, not the documentation `compile()` call). T13 will EXPLAIN ANALYZE these strings against the dev DB.

- (observation) **No scope creep**: zero route handler in `queries.py` (correctly deferred to T04). Zero frontend file touched. `schemas.py` not modified (T01 already added the schemas). `filters.py` not modified (T02 already added `build_where_clause`). The test fixture seeds `apskritis` / `dae_statusas` / `kategorija_klase` / `vald_tipas` lookup-table rows directly via ORM construction — the `vald_tipas` seeding is forward-compatible with T04's row projection but doesn't bleed any T04 logic into T03.

- (observation) **Style / safety**: type hints on every function signature. `_AggregationFn` Protocol over `Callable[..., Awaitable[...]]` is justified for IDE/mypy ergonomics. No bare `except`. No hardcoded secrets / tokens / passwords (`grep -i password|secret|token|api_key` clean across `queries.py` + `test_queries.py`). No trailing whitespace. No TODO/FIXME comments. Module-level `__all__` exposes exactly the 2 public symbols (`AGGREGATION_REGISTRY` and `query_vehicles`). The 4 aggregation callables are module-private (leading `_`). All comments explain *why* not *what* (e.g. line 339-345 on the `row_hash` tiebreaker rationale, line 449-454 on the duplicate-total decision). Docstrings rationale-rich for every public callable.

- (observation) **`notes.md` content**: T03 section contains: (a) attempt log + PASS verdict, (b) decisions/surprises subsection covering 5 design calls (stable secondary sort key, top-level `total` redundancy, sort axis whitelist deferred to T04, no `vald_tipas` join in row-page query, `_AggregationFn` Protocol over bare Callable), (c) worst-case-query subsection with all 5 SQL strings verbatim for T13, (d) acceptance check log with full `make check-backend` output. Tasks.md `Implementation notes § T03 notes` entry references the full notes.md content.

- (observation, follow-up) **Sort axis collapsed to `gamybos_metai` regardless of caller's sort string**: at line 333-336, `_build_row_page_query` ignores any sort axis other than `gamybos_metai`, only honouring the leading `-` for direction. Implementer flagged this as a v1 simplification deferred to T04's request envelope's Pydantic validator (the schema layer is the right place for the whitelist). Acceptable for T03 — the sort-axis whitelist is a route-layer concern; T04 will lock the v1 default at the schema layer. Tracked in implementer's notes.md § "Sort axis whitelist deferred to T04".

- (observation, follow-up) **`Any` return-type on `_build_row_page_query`**: line 316 declares `-> Any`. Could be tightened to `Select` once the implementer is happy with mypy's inference cost. Minor; acceptable for v1.

## T03 re-run results

- `cd backend && uv run pytest tests/modules/vehicles/test_queries.py -v` → **9 passed in 3.97s**.
- `make check-backend`:
  - `ruff check` → All checks passed.
  - `ruff format --check` → 153 files already formatted.
  - `mypy` → no issues found in 67 source files.
  - `vulture` → no findings.
  - `deptry` → no dependency issues.
  - `pytest --cov` → **931 passed, 1 skipped, 2 xfailed, 1 xpassed in 108.48s**; project coverage 90%; `queries.py` 97% covered.
- Registry shape cross-check (programmatic): `AGGREGATION_REGISTRY` keys = `['by_apskritis', 'by_fuel_category', 'by_marke_top_20', 'total']` (4 v1 names exactly).
- Worst-case SQL captured: 5 sections present in `notes.md` (`total`, `by_marke_top_20`, `by_fuel_category`, `by_apskritis`, row-page).

Sign-off: reviewer agent · 2026-04-27
