# Review: Vehicle Age Fallback Hierarchy

> Independent reviewer verdicts appended per task. The orchestrator does
> not flip a task to ✅ without an ACCEPT here.

## T01 review

## T01 — 2026-04-25T08:30Z

**Verdict**: ACCEPT

**Rationale**: `compute_derived_columns` widened correctly to a 4-tuple `(vehicle_age_years, vehicle_age_years_source, years_on_lt_roads, imported_as_used)`; the if/elif ladder mirrors the planned SQL CASE branch order with source labels from the closed set `{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt', None}`; the 8-bucket parametrized matrix exhaustively covers presence combinations; `years_on_lt_roads` / `imported_as_used` semantics are byte-identical to data-ingestion-tp; `_build_row_dict` intentionally discards the new source value via `_source` per the T01/T02 atomicity override; all callers (only `_build_row_dict` + `test_parsers.py`) updated; `tests/modules/vehicles/` (438 tests) green, ruff clean, mypy clean.

**Observations**:
- The `_build_row_dict` docstring at services.py:764 still reads "3 derived columns from compute_derived_columns" — this is technically correct *for the current commit* (only 3 keys are written into the row dict), but T02 should bump the count to 4 when it stops discarding the source value. The implementer's notes already flag this as a T02 follow-up.
- Test ID format from `ids=lambda v: v if isinstance(v, str) and "-" in v else repr(v)` produces verbose test names with `datetime.date(...)` repr included; functional, just noisy in pytest output. Not a blocker.
- The notes mention RUF002 caught Unicode multiplication sign `×` (U+00D7) in docstrings — replacement to ASCII `x` is correct and consistent with project style.

## T02 review

## T02 — 2026-04-25T10:35Z

**Verdict**: ACCEPT

**Rationale**: `vehicle_age_years_source: Mapped[str | None] = mapped_column(Text, nullable=True)` declared in `VehicleSnapshot` adjacent to `vehicle_age_years` (models.py:367) with `Text` import added; class docstring captures REQ-5's per-row read-shape contract verbatim; `_build_row_dict` replaces the T01 `_source` discard with `out["vehicle_age_years_source"] = source` (services.py:803); `test_models.py` column-count bumped 77→78, derived-nullable test extended, and a dedicated `test_vehicle_snapshots_age_source_column_shape` asserts Text + nullable + python_type-is-str + no defaults + not-PK; the perf-test `information_schema_to_sa` mapping correctly maps `text → text` (was `text → varchar`) so the new Text column round-trips without coercing onto String columns. Targeted gates green: `tests/modules/vehicles/test_models.py` 111 passed; ruff + mypy clean on the touched files; full `make check-backend` green (730 passed, +1 over the T01 baseline). Accept-criterion python one-liner exits 0.

**Observations**:
- The boundary expansion to `services.py` and `test_stream_ingest_perf.py` was orchestrator-authorised per the T01 follow-up note and the perf test's hard-coded `len(column_names) == 77` assertion; both edits are minimal and tightly scoped (3-line code change in services.py, 2 mapping/count fixes in the perf test) — no scope creep.
- `test_migration_file.py::test_vehicle_snapshots_has_three_derived_columns` is correctly left untouched: that test asserts against the **historical** initial migration text (which is a frozen artifact); T03 of this spec will create a NEW revision file containing the new column, so the historical assertion stays valid as-is. Matches the implementer's notes and is consistent with T03's task description ("create — generated via `alembic revision -m...`").
- The perf-test mapping fix is forward-compatible: any future SA `Text` column will round-trip correctly via `text → text` while existing `String` columns continue via `character varying → varchar`. Nice catch.
- Security: no SQL injection surface (column added via SA `mapped_column`, no raw concatenation); no PII / "Nuasmeninta" handling impacted (additive nullable Text); no secrets in diff; no path-traversal vectors; no XSS surface (model-only change).

## T03 review

## T03 — 2026-04-27T10:40Z

**Verdict**: ACCEPT

**Rationale**: The migration `4f0a9c75db47_vehicle_age_fallback_source_column.py` correctly (a) adds `vehicle_age_years_source` (`sa.Text()`, `nullable=True`) via `op.add_column`, (b) runs `op.execute(UP_BACKFILL_SQL)` on a 3-tier `CASE WHEN` whose branch ordering (`gamybos_metai → pirm_reg_data → pirm_reg_data_lt → ELSE NULL`) is byte-equivalent to `compute_derived_columns`' Python if/elif ladder, (c) uses the exact source-string literals `'gamybos_metai'`, `'pirm_reg_data'`, `'pirm_reg_data_lt'` (no drift), and (d) downgrades by running `DOWN_BACKFILL_SQL` FIRST (restoring the strict-`gamybos_metai` semantic with `ELSE NULL` and zero mention of `pirm_reg_data*`) and THEN `op.drop_column`. SQL bodies are module-level constants imported byte-identically by the test, so production and test exercise the same string. `down_revision = "a278cfc66b69"` correctly chains off the data-ingestion-tp head. All 7 targeted tests pass (10-row truth-table, sentinel overwrite, DOWN restore + DROP COLUMN, structural assertions, CASE-WHEN ordering equivalence, DOWN-strict-only, revision chain). `make check-backend` green (737 passed, 1 skipped, 2 xfailed, 1 xpassed; +7 over T02 baseline). `alembic check` exits non-zero with `Target database is not up to date` — expected per the brief because T04 hasn't applied the migration yet.

**Observations**:
- Security: SQL bodies are static literal strings — no interpolation, no f-strings, no `%s` substitution; `op.execute(CONST)` only. No SQL injection surface. No secrets / PII / path-traversal / XSS implications (DDL + UPDATE on already-trusted columns).
- Scope: all 4 touched files within boundary (`backend/alembic/versions/4f0a9c75db47_*.py` new; `backend/tests/modules/vehicles/test_age_fallback_migration.py` new; `docs/specs/vehicle-age-fallback/{notes,tasks}.md` documentation). No unrelated refactors.
- Structural test (`test_migration_file_has_required_structure`) is whitespace-and-quote-agnostic via collapsed-whitespace + multi-form substring match — robust against ruff-format churn on future maintenance.
- DOWN ordering note in the docstring (UPDATE first, then DROP COLUMN) is correctly mirrored by both the `downgrade()` body (lines 107-108) and `test_down_backfill_restores_strict_gamybos_semantic` (executes DOWN UPDATE before the DROP). REQ-2 acceptance "schema in a shape the previous Alembic head expects" is satisfied.
- The migration test inserts via raw SQL (avoiding the ORM) so it stays robust to any future ORM changes; `_add_age_source_column_if_missing` is defensive (no-op when `Base.metadata.create_all` already added it via the T02 ORM declaration) so the test starting state is consistent.
- T04 (HUMAN-GATED apply against the live 2.33M-row dev DB) is the explicit follow-up, with the morning-override authorising the orchestrator to auto-run `alembic upgrade head` per `tasks.md` § T04. No action needed in this review.

## T05 review

## T05 — 2026-04-27T11:15Z

**Verdict**: ACCEPT

**Rationale**: Both ingest paths now exercise `vehicle_age_years_source` end-to-end on all 4 source tiers (tier-1 `gamybos_metai` via VW Passat=10y, tier-2 `pirm_reg_data` via INFINITI=7y, tier-3 `pirm_reg_data_lt` via JAGUAR=8y, tier-4 NULL via OPEL). The legacy path test calls `stream_ingest_legacy` and the perf-path test calls `stream_ingest` (services.py:2442) — auto-pickup verified end-to-end without any production-code change beyond a comment block on `_ROW_HASH_FIELDS` reaffirming the REQ-4 idempotency contract (derived columns NOT part of the row hash). The `column_order = [c.name for c in VehicleSnapshot.__table__.columns]` derivation (services.py:2147-2149) plus the `_sqlalchemy_to_psycopg_type` `Text → 'text'` mapping (T02) plus `_build_row_dict` writing the key (T02) compose to make COPY pickup automatic. Targeted gates green: `pytest -k vehicle_age_years_source` 2/2 passing in 4.21s, `ruff check` clean on all 4 touched files. Full `make check-backend` GREEN (739 passed = 737 baseline + 2 new). All 6 commit-listed files within boundary; services.py diff is comment-only (8 added lines, all comment); fixture rows 16-17 fill the tier-2/tier-3 gap (existing rows 1=VW tier-1 and row 5=OPEL tier-4 already covered the endpoints).

**Observations**:
- Cross-pipeline equivalence is auto-covered by the existing `test_stream_ingest_equivalence` which loops over `VehicleSnapshot.__table__.columns` — the new column joins the loop transparently.
- Idempotency preserved: existing `test_stream_ingest_*_idempoten*` tests still green with the larger fixture, confirming `_ROW_HASH_FIELDS` is unchanged and the new fixture rows produce stable hashes.
- Security: no SQL injection surface (SQLAlchemy ORM throughout; COPY column list derived from `__table__.columns`, not user input); no secrets, no PII / Nuasmeninta handling impacted (test fixtures use synthetic INFINITI / JAGUAR rows that don't exercise the anonymized branch); no path-traversal (CSV path comes from `tp_fixture_csv` factory).
- The two new tests use slightly different import styles (`from sqlalchemy import select as sa_select` in perf vs the file-level `select` import in cli_ingest) — purely a local-naming choice, not a defect.
- Code quality: docstrings exhaustively spell out the 4 tier expectations row-by-row, matching the implementer's reviewer-friendly style. No dead code, no commented-out blocks, no trailing whitespace.
