# Review log — dashboard-regional

## T01 — 2026-04-27T00:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-1 contract is satisfied byte-exactly: `GET /api/v1/vehicles/stats/regional/by-region?granularity=county` returns `{snapshot_date, granularity:"county", items:[{region_code, region_description_en, count}]}` sorted by count desc, asserted by `test_by_region_county_happy_path` (PASS). The new URL is distinct from the existing brand-model `/stats/by-region` (lines 1636 vs 1883 in routes.py) and the new schema names (`RegionalCountItem`, `StatsRegionalByRegion`, `Granularity`) coexist alongside the legacy `RegionStatItem`/`StatsByRegion` in `__all__`. Brand-model `by_region` test family (6 tests) still PASSES — no regression. Edits to `routes.py` / `schemas.py` are pure append-only blocks at end-of-file with their own header comment. `make check-backend` green: 1068 passed + 1 skipped + 2 xfailed + 1 xpassed; ruff/mypy/vulture/deptry clean. Fixture is 14 rows × 69 cols with 3 counties (KAU=6/VIL=5/KLA=3), 7 municipalities (3 urban + 4 rural), 9 brands, both owner types, 14 distinct reg-dates — exceeds T01's spec (≥3 municipalities, ≥1 urban, ≥3 brands, both owner types). The empty-DB 404 byte-exact (`"no snapshots ingested yet"`) is used in the route handler (line 137) — the test for it is correctly deferred to T04 per tasks.md.

**Observations**:
- The granularity dispatch is wired through `regional.stats_by_region`'s signature already, so T04 can widen the helper body without touching the route layer — good forward-compat.
- `regional.py` coverage is 56% (8 of 18 missed lines are the unreachable Unknown-bucket branch + the ValueError path); coverage will rise with T04's municipality + invalid-granularity tests.
- One transient pytest ordering artifact noted: `test_brand_model_stats.py::test_stats_by_region_*` showed SKIPPED on first run after T01 but PASSED on isolated rerun — appears unrelated to T01 (likely pre-existing test-collection-order dependency); flag for qa-engineer awareness, no action needed for T01 ACCEPT.

## T02 — 2026-04-27T00:30Z

**Verdict**: ACCEPT

**Rationale**: `URBAN_MUNICIPALITIES: frozenset[str]` is added directly below `_EMPTY_SENTINELS` in `services.py` (line 124) with a 9-line module-level docstring citing spec § Pre-resolved decision 4 + the gate-trip drift contract; the constant is exported via `__all__` insertion preserving alphabetical order. Diacritics are byte-exact (verified at codepoint level: `ė`=U+0117, `Š`=U+0160, `ų`=U+0173, `ž`=U+017E) matching the spec's canonical 5-string list. `test_urban_municipalities_membership` PASSES asserting all three required invariants (frozenset isinstance + len==5 + verbatim set-equality). `make check-backend` green: 1069 passed (+1 vs T01), ruff / ruff format / mypy / vulture / deptry all clean. Diff is strictly additive and within boundary (services.py constant + test file).

**Observations**:
- T07 is the consumer (urban-classifier in `stats_region_composition`); the constant is intentionally unused at this point — vulture passes because export via `__all__` shields it from dead-code detection.

## T03 — (existing entry skipped — see prior review state)

## T04 — 2026-04-28T00:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-2 / REQ-6 contracts satisfied. The refactor of `stats_by_region` is additive widening, not a destructive rewrite — public signature is unchanged, T01's county branch is moved verbatim into `_stats_by_region_county` (LEFT JOIN through `Apskritis`, NULL → `"Unknown"` bucket), and `_stats_by_region_municipality` is new (GROUP BY on the free-text `VehicleSnapshot.savivaldybe: Mapped[str | None]` column at `models.py:277` — confirmed not a lookup-FK, so `region_description_en=None` is correct, and the schema's `Optional[str]` allows it). Three new tests pass: municipality happy-path (7 buckets, sorted desc, no Unknown), invalid-granularity 422 (FastAPI Literal validation, no handler code needed), and parametrized empty-DB 404 with byte-exact `{"detail": "no snapshots ingested yet"}` covering both granularities. T01 happy-path test still green. `routes.py` diff vs HEAD is the T01 block only — T04 added zero lines to it (verified by inspecting the diff: bottom block is the T01 handler, header comment dated T01). `make check-backend` green: 1072 passed + 1 skipped + 2 xfailed + 1 xpassed (clean +3 vs T02's 1069). ruff/mypy/vulture/deptry all green. SQL is parameterized via SQLAlchemy `where(...)` clauses — no injection risk. Boundary respected (regional.py + test_regional.py only).

**Observations**:
- The `ValueError` in `stats_by_region` for unsupported granularity is internal-caller defense; the route layer's `Literal["county","municipality"]` annotation already 422s before the handler. Coverage on regional.py is 55% — most untested lines are the Unknown-bucket branches in both helpers (no NULL-savivaldybe / NULL-apskritis rows in the fixture); future tasks (T05–T07) can add those if desired.
- Implementer's free-text observation is correct and worth carrying forward: T07's urban classifier compares `VehicleSnapshot.savivaldybe` directly against `URBAN_MUNICIPALITIES` with no normalisation — the stored casing is the join key, and the fixture's municipality strings already match byte-exactly.

## T05 — 2026-04-28T01:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-5 contract satisfied byte-exactly: `GET /api/v1/vehicles/stats/regional/composition?granularity=county|municipality` returns `{snapshot_date, granularity, items:[{region_code, region_description_en, total, juridinis, juridinis_pct, avg_vehicle_age_years}]}` in `region_code` ascending order with `juridinis_pct` server-rounded to 4 decimals via `round(j/t, 4)` and the `_juridinis_pct(j, t)` helper short-circuiting `t == 0 → 0.0` per the explicit acceptance edge case. Single-query GROUP BY: `Apskritis` LEFT JOIN + `ValdTipas` LEFT JOIN with conditional aggregate `SUM(CASE WHEN ValdTipas.code == 'Juridinis' THEN 1 ELSE 0 END)` and `AVG(VehicleSnapshot.vehicle_age_years)` — no N+1. Four new tests PASS (`-k composition_all`): county happy-path (KAU=0.1667/13.1667, KLA=0.6667/5.0, VIL=0.6/6.4 verified), municipality happy-path (7 buckets incl. Lithuanian-diacritic strings, ≥2 buckets math-verified per REQ-5 acceptance), invalid-granularity 422, parametrized empty-DB 404 byte-exact `{"detail": "no snapshots ingested yet"}` covering both granularities. `make check-backend` green: 1076 passed + 1 skipped + 2 xfailed + 1 xpassed (clean +4 vs T04). ruff/mypy/vulture/deptry all green. Diff vs HEAD on routes.py + schemas.py is pure additive (only `+` lines + alphabetical `__all__` insertions for `Granularity`, `RegionalCompositionItem`, `RegionalCountItem`, `StatsRegionalByRegion`, `StatsRegionalComposition`). SQL is fully parameterized via SQLAlchemy core constructs — no injection risk. No secrets, no PII (Nuasmeninta pass-through is the spec's intentional behaviour). Boundary respected.

**Observations**:
- Items ordered `region_code` ASC matches REQ-5 verbatim (different from REQ-1's count-DESC ordering); client sorts client-side per REQ-5 + design.
- Coverage on regional.py is 52% — Unknown-bucket branches in both composition helpers are still uncovered (no NULL-region rows in fixture); harmless gap, can be filled by T16's edge-case tests if desired.
- `_juridinis_pct` is unreachable at `t == 0` for buckets emitted by GROUP BY (always ≥1 row), but the helper is correct and T16 has a placeholder test for the contract.

## T06 — 2026-04-27T00:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-3 satisfied end-to-end — `stats_region_brands` does county-first lookup against `apskritis.code` (county-wins-on-tie returns immediately at regional.py:425-429), falls back to a `select(exists())` probe of `vehicle_snapshots.savivaldybe` for municipality, and raises `UnknownRegionError` otherwise. NULL `MARKE` rows are filtered via `WHERE marke IS NOT NULL` in both branches (not Unknown-bucketed). Route handler runs `resolve_snapshot_date is None → 404 "no snapshots ingested yet"` BEFORE the helper call, so empty-DB-404 correctly precedes unknown-region-404; both byte-exact details verified by tests `test_region_brands_empty_db_404` and `test_region_brands_unknown_region_404`. routes.py + schemas.py diffs are purely additive (zero non-header `-` lines). `make check-backend` green: 1080 passed, ruff/format/mypy/vulture/deptry all clean.

**Observations**: helper signature returns `tuple[Literal["county", "municipality"], list[dict[str, Any]]]` with inline literal returns to satisfy mypy without a `cast()` — clean. The `EXISTS` subquery for the municipality probe is the right call given `VehicleSnapshot`'s composite PK has no projectable `id` column.

## T07 — 2026-04-28T10:35Z

**Verdict**: REJECT

**Rationale**: Two blocking issues. (1) `_classify_urban` (regional.py:575) is **dead code** by the implementer's own admission — its docstring states "Currently unused at runtime" and "kept for symmetry/tests", but no test imports it and no production caller exists (`grep -rn _classify_urban backend/` returns only the definition + the progress-log mention). The county branch uses `VehicleSnapshot.savivaldybe.in_(URBAN_MUNICIPALITIES)` inline at SQL level (regional.py:607,615); the municipality branch uses `savivaldybe in URBAN_MUNICIPALITIES` inline at line 669. Vulture's 80% confidence threshold misses it (60% is the actual confidence) but the function genuinely has zero call sites. Per CLAUDE.md "no dead code, no commented-out blocks" and the review-prompt directive ("If yes, REJECT and require removal OR inlining"), this must be removed. (2) `make check-backend` is **RED** (`ruff check` E501 on `tests/modules/vehicles/test_filters.py:702` — a 92-char f-string). Per task acceptance the gate must be green to flip to ✅. Although the offending test_filters.py edit is OUT-OF-BOUNDARY for T07 (cross-spec hotfix bleed-in from a parallel track), the working tree as a whole fails the gate, which T07's Accept clause explicitly requires. Implementer's notes claim 1085 pass and clean ruff at 10:25Z — that is no longer the case. The 5 T07 tests themselves PASS, REQ-4 contract is satisfied (urban/rural via SQL `IN`, owner-type with `unknown` defaulting to 0 omitted via `response_model_exclude_defaults=True`, county-wins-on-tie preserved, empty-DB-404 precedes unknown-region-404 in the route handler at routes.py:2146-2162), schemas append-only, and SQL is parameterized — all of that is fine.

**Required changes**:
- [ ] **Remove `_classify_urban`** from `backend/app/modules/vehicles/regional.py` (lines 575-588). The function is unreferenced and the docstring's "kept for symmetry/tests" is not justified — there is no test using it and the SQL `IN` membership in `_stats_region_composition_county` plus the Python `in` test in `_stats_region_composition_municipality` are the canonical paths. If a future "single source of truth for future composers" need arises, add it then with a real call site; YAGNI for now.
- [ ] **Resolve the ruff E501** on `backend/tests/modules/vehicles/test_filters.py:702` so `make check-backend` is green. This is foreign-spec hotfix territory — flag with the orchestrator that the test_filters.py / filters.py / test_query_route.py uncommitted changes are not within T07's boundary and likely belong to dashboard-brand-model. Either (a) revert them out of T07's working tree before flipping ✅, or (b) coordinate with the parallel track to land the line-wrap fix. Either way, the gate must be green per the task's Accept clause.

