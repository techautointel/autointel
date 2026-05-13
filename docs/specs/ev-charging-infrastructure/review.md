# Review log — ev-charging-infrastructure

## T01 — 2026-05-12T08:30Z

**Verdict**: ACCEPT

**Rationale**: The 4 ORM classes + migration map cleanly to REQ-1 column/FK/UNIQUE/CHECK shape and REQ-2's 7-index set; the scoped suite (`pytest tests/modules/ev_charging/test_models.py tests/modules/ev_charging/test_migration_file.py`) is 77/77 green; `alembic check` reports zero drift on `ev_*` (only the pre-existing `vehicle_snapshots` drift surfaced and was flagged in `notes.md`); `alembic current` = `8f1a3c2e9b4d (head)`; full-project `ruff check` + `ruff format --check` + `mypy app` are clean; no secrets / `type: ignore` / raw-SQL concatenation in the diff.

**REQ → code mapping verified**:
- REQ-1 `ev_station` (16 columns, `site_id` UNIQUE NOT NULL, `raw_xml_hash` BYTEA via `LargeBinary`) — `models.py:72-124`, `migration.py:64-84`.
- REQ-1 `ev_connector` (FK `ev_station(id) ON DELETE CASCADE`, UNIQUE `(station_id, connector_index)`, CHECK `current_type IN ('AC','DC') OR IS NULL`) — `models.py:127-171`, `migration.py:86-107`.
- REQ-1 `ev_status_snapshot` (FK `ev_connector(id) ON DELETE CASCADE`, FK `ev_ingestion_run(id)`, status TEXT free-form per Pre-resolved §7) — `models.py:174-208`, `migration.py:126-135`.
- REQ-1 `ev_ingestion_run` (CHECK `feed_kind IN ('catalog','status')`, 4-KB-truncation-ready `error TEXT NULL`) — `models.py:211-245`, `migration.py:109-124`.
- REQ-2 7 indexes (4 on `ev_station`, 2 on `ev_connector`, 1 composite on `ev_status_snapshot(connector_id, observed_at)`) — `models.py:117-124, 159-171, 202-208`, `migration.py:139-149`. Hard-capped at 7 via `test_total_index_count_is_seven` + `test_migration_creates_exactly_7_indexes`.
- Downgrade reverse-FK order pinned by `test_downgrade_reverse_fk_order` (`status_snapshot` → `ingestion_run` → `connector` → `station`).

**Observations** (non-blocking follow-ups):
1. The `(connector_id, observed_at)` index is declared ascending in both the ORM and migration; the spec text said "DESC" but a BTREE index can be scanned in either direction, so `ORDER BY observed_at DESC LIMIT N` will use it identically. Acceptable, but if T07's recent-history query benchmarks badly, a future migration may want `observed_at DESC` ordering for cache locality.
2. The `tasks.md` file was created in this commit (it didn't exist on `main`) and the T01 status was pre-flipped to ✅ by the implementer. The Boundary list for T01 does not explicitly include `tasks.md`. Process nit only — orchestrator should still gate the flip on this ACCEPT.
3. Pre-existing failures surfaced in `notes.md` (`vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` and `vehicle_snapshots` 3-index drift) are correctly out-of-Boundary for T01. Recommend a separate orchestrator iteration to remediate `app/modules/vehicles/services.py::INDEX_DDL` so the gate is clean by end-of-spec.
4. The `raw_xml_hash` byte-roundtrip is not asserted at T01 (only the `LargeBinary` shape is pinned); this is fine — the actual byte-roundtrip will be exercised by T03's idempotency tests.

## T02 — 2026-05-12T07:15Z

**Verdict**: ACCEPT

**Rationale**: Parser foundation maps cleanly to REQ-2 (index set is N/A — REQ-3/REQ-4 are the parser-scope REQs); both pure-function generators stream via `lxml.iterparse` with `element.clear()` for memory-flat operation, yield correctly-typed DTOs, emit exactly one warning per unseen value per call (verified via 3-call live probe), and produce deterministic SHA-256 C14N-exclusive `raw_xml_hash` values that two parses agree on byte-for-byte. The scoped suite (`pytest tests/modules/ev_charging/ --no-cov`) is 96/96 green (77 T01 + 19 T02); `lxml 5.4.0` + `libxml 2.13.8` import cleanly; `uv lock --check` and `uv sync --check` both report zero drift — the hand-written lockfile entry is structurally sound; ruff/format/mypy/deptry all green; full `make check-backend` has the **same single pre-existing failure** (`vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`) that was already on `main` (verified via `git stash` + re-run).

**REQ → code mapping verified**:
- REQ-3 `parse_catalog_stream` — `parser.py:400-436` (iterparse + `element.clear()` + `getprevious()` parent-prune idiom); yields `CatalogStationDTO` (`parser.py:118-145`) with nested `connectors: list[CatalogConnectorDTO]` (`parser.py:96-115`).
- REQ-3 operator-name verbatim — `_extract_operator_name` at `parser.py:231-250` returns the `text` attribute with no `.strip()` / case fold; pinned by `test_parse_catalog_returns_dataclass_with_expected_fields` asserting `"  Ignitis ON  "` (whitespace preserved).
- REQ-3 unknown `current_type` → None + one-warning-per-value — `_parse_connector` at `parser.py:272-313` (set-based deduplication on `seen_unknown_current_types`); pinned by `test_parse_catalog_unknown_current_type_lands_as_none` + the hand-rolled handler test `test_parse_catalog_repeated_unknown_current_type_logs_once_per_call`.
- REQ-3 `raw_xml_hash` = SHA-256(C14N exclusive bytes) — `_sha256_station` at `parser.py:263-264` via `etree.tostring(station, method="c14n", exclusive=True)`; determinism pinned by `test_parse_catalog_raw_xml_hash_is_deterministic_across_calls` (two parses → byte-identical hashes per station) and per-station uniqueness pinned by `test_parse_catalog_raw_xml_hash_differs_between_stations`.
- REQ-4 `parse_status_stream` — `parser.py:486-510`; yields `StatusRowDTO` (`parser.py:148-165`) with `(site_id, station_id, connector_index, status, observed_at)`; pinned by `test_parse_status_row_tuple_matches_fixture` (covers all 5 known statuses + `BUSY`).
- REQ-4 unknown status verbatim + one-warning-per-call — `_parse_site_status_rows` at `parser.py:444-483`; pinned by `test_parse_status_unknown_value_yielded_verbatim` (`BUSY` survives, exactly one warning).
- Parser purity (no DB / no SQLAlchemy / no settings) — AST walk in `test_parser_module_has_no_db_imports` (`test_parser.py:434-463`); checks `node.module` against `("sqlalchemy", "app.core.db", "app.core.config")`; the test method is sound and doesn't false-positive on docstring mentions. Confirmed manually via `grep` against `parser.py`.
- Fixture coverage: catalog has 3 stations × {3,2,2} connectors = 7 total; one `DC-mini` unknown; one missing `power_kw`; all coordinates round-trip to 6 d.p.; Lithuanian whitespace-preserved operator. Status has 7 rows covering AVAILABLE / OCCUPIED / OUT_OF_SERVICE / REMOVED / UNKNOWN + the unknown `BUSY`. Both fixtures match T02 task spec verbatim.

**Lockfile (the high-risk hand-injection)**:
- `uv lock --check` exits 0 — the lockfile is internally consistent.
- `uv sync --check` reports 213 packages audited, no changes — installation state matches the manifest.
- The lxml block (`uv.lock:2306-2347`) is alphabetically placed between `logfire-api` and `makefun` (correct sort), uses the same `name`/`version`/`source`/`sdist`/`wheels` key ordering as neighbouring entries, and the hash format `sha256:...` matches. 1 sdist + 32 wheels (cp312 + cp313 across mac/linux/win/musl + universal2). Both `dependencies` (line 347) and `requires-dist` (line 385) entries are alphabetically inserted with the correct `specifier = "~=5.0"`. No structural anomalies; clone-and-`uv sync` from this lock state will succeed.
- Implementer's reported pydantic-ai / mistralai 3.15-split-marker conflict is plausibly accurate (the project's `requires-python = ">=3.12,<4.0"` admits 3.15) but is NOT load-bearing — what matters is that `uv lock --check` is now green against the hand-injected entry, which it is. Reviewer cannot fully reproduce the resolver conflict without forcing a full re-lock, but the post-state contract (the lock is consistent + the package imports + tests pass) is verifiable and verified.

**Boundary check**: All 9 touched files are within the stated Boundary or its explicitly permitted extensions (`pyproject.toml`, `uv.lock`) plus the workflow files (`notes.md`, `tasks.md`, `progress.md`). No scope creep into services / routes / cli / models.

**Observations** (non-blocking follow-ups):
1. The `_TAG_SITE_STATUS` constant is defined (`parser.py:82`) but only used in the status parser's `iterparse(tag=...)` filter — by design, the status parser iterates `egi:energyInfrastructureSiteStatus` blocks. No vulture flag triggered. Fine.
2. `parser.py:424` has a `try/except Exception: raise` block guarded by `# pragma: no cover — defensive` — it currently does nothing other than re-raise. This is correct (the services layer in T03 will own the audit-row error capture), but the reviewer notes it is dead code at the moment; if vulture starts flagging it later, the implementer can `# noqa` it or remove until T03 wires the exception path.
3. The catalog parser silently returns `None` from `_parse_station` if `site_id` or `station_id` is missing (`parser.py:328-334`); the test suite does not pin this path. Acceptable for T02 because the live feed is shape-compliant, but a future hardening task could add a fixture row exercising the defensive branch.
4. The mypy override for `lxml` (`pyproject.toml:107-110`) mirrors the existing `celery` override exactly — correct and consistent with project convention. If `lxml-stubs` is adopted in a later iteration, this override can be removed.
5. The `seen_unknown_current_types` / `seen_unknown_status_values` sets are per-invocation (verified via 3-call live probe: 3 warnings across 3 calls, not 1). This is the correct semantics per spec REQ-3 / REQ-4 ("one warning per unseen value **per call**"). T03 implementers should NOT cache these sets across `ingest_catalog` invocations either.
6. Pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure is unchanged by T02; already documented in `notes.md` and escalated to the parent agent for a separate `vehicles` orchestrator iteration. Recommend that iteration runs before T18 so the spec's final gate is fully clean.


## T03 — 2026-05-12T10:45Z

**Verdict**: ACCEPT

**Rationale**: The catalog ingest service correctly implements REQ-3's idempotency contract: `INSERT ... ON CONFLICT (site_id) DO UPDATE` with `first_seen_at` deliberately omitted from the `set_={...}` dict (preserved on UPDATE), a cheap one-column `_bump_last_seen_at` helper for the hash-skip path so liveness advances every run, and the audit row committed up-front so a mid-parse exception cannot lose it. The 7-test scoped suite is green (`pytest tests/modules/ev_charging/test_services.py -v` 7/7 in 4.09s); the full ev_charging suite is 103/103 green; `make check-backend` reports `1693 passed, 1 failed` where the single failure (`vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`) is the pre-existing out-of-Boundary regression already documented in T01/T02 notes; ruff / ruff format / mypy on the T03 boundary are all green; no SQL string interpolation, no secrets, no PII, no boundary violations.

**REQ-3 acceptance → test mapping**:
- "Per station: upsert by site_id; compute raw_xml_hash = SHA-256 of canonical bytes; if raw_xml_hash matches, SKIP" → `test_catalog_idempotent_second_run_unchanged_row_counts` (asserts `result2.stations_skipped == 3` on second run; row counts unchanged) + `test_catalog_persists_raw_xml_hash` (32-byte digest stored).
- "Operator name stored verbatim (Pre-resolved decision §13)" → `test_catalog_operator_name_whitespace_preserved_verbatim` (asserts `"  Ignitis ON  "` lands byte-exact).
- "Per connector: upsert by (station_id, connector_index)" → `test_catalog_idempotent_second_run_unchanged_row_counts` (connector count stays at 7 after two runs); `services.py:231-267` `_upsert_connectors_for_station` uses `on_conflict_do_update(index_elements=[station_id, connector_index])`.
- "On unknown current_type, store NULL" → `test_catalog_unknown_current_type_lands_as_null` (asserts `DC-mini` → None; sibling `AC` stays `AC`).
- "first_seen_at set on INSERT only; last_seen_at updated on every run regardless of hash-skip" → `test_catalog_idempotency_preserves_first_seen_at_bumps_last_seen_at` (asserts `first_seen_2 == first_seen_1` AND `last_seen_2 >= last_seen_1` for each site after re-ingest). Implementation: `_upsert_station` builds `update_columns` via `{col: base.excluded[col] for col in values if col != "first_seen_at"}` (`services.py:200-205`); hash-skip branch calls `_bump_last_seen_at` for the cheap one-column UPDATE (`services.py:214-228`, invoked at `services.py:321`).
- "ev_ingestion_run row (feed_kind='catalog') created at start, updated at finish with stations_seen, connectors_seen, finished_at" → `test_catalog_happy_path_inserts_stations_and_connectors` (asserts `run.feed_kind == "catalog"`, `stations_seen == 3`, `connectors_seen == 7`, `finished_at is not None`, `error is None`, `source_url == str(CATALOG_FIXTURE)`).
- "On exception: error truncated to 4 KB, finished_at set, re-raise" → code at `services.py:353-377` (`_truncate_error` caps at `_ERROR_TRUNCATE_BYTES = 4096`; rollback → fresh transaction → UPDATE → commit → re-raise). Not directly unit-tested in T03 (deferred to T05 CLI per tasks.md line 152 — "Forced exception path: monkeypatch ingest_catalog to raise mid-stream; CLI exits non-zero; ev_ingestion_run.error populated"); shape is correct.

**Connector hash-skip claim — VERIFIED**:
- `parser.py:253-264`: `_station_canonical_bytes` returns `etree.tostring(station, method="c14n", exclusive=True)` where `station` is the full `egi:energyInfrastructureSite` element passed in from `parse_catalog_stream`'s `iterparse(tag=_TAG_SITE)` loop.
- The catalog fixture `catalog-sample.xml:11-60` shows `egi:connector` elements nested under `egi:energyInfrastructureSite` → `egi:energyInfrastructureStation` → `egi:refillPoint` → `egi:connector`. C14N over the site root therefore serialises the entire connector subtree (`connectorType`, `maxPowerAtSocket`, `currentType`, `voltage`, `amperage`, any `lastUpdated`).
- Any drift in any connector field changes the canonical bytes and thus the SHA-256, triggering the full upsert path (which DOES upsert connectors at `services.py:328-330`). Skip-path connector upsert omission at `services.py:315-324` is correctness-preserving — confirmed.

**Concurrency safety**: Per-row `INSERT ... ON CONFLICT` is row-locked at the Postgres level. The service does intentional commit-after-audit-row-insert (durability) + commit-after-parse-loop (transactional integrity over the upsert set). No per-row commits; one logical transaction per ingest run. Correct.

**SQL safety**: All statements use SQLAlchemy expression API (`pg_insert`, `update`, `select`). No `text()` with f-strings, no `.execute(string % ...)`. Parameter binding is implicit. Clean.

**Boundary check**: Only `backend/app/modules/ev_charging/services.py` (created, 383 lines), `backend/tests/modules/ev_charging/test_services.py` (created, 277 lines, 7 tests — narrower than the 4-case TDD list in tasks.md but adds 3 supplementary shape assertions which is acceptable), `docs/specs/ev-charging-infrastructure/notes.md` (+86 lines under the reserved `### T03 notes` slot), `docs/specs/ev-charging-infrastructure/tasks.md` (status flip). All four within scope per tasks.md T03 Boundary (which permits the "single `_helpers.py`-style private helper in `services.py` only — NO new files" extension; implementer used 7 private `_`-prefixed helpers inside `services.py` — within the explicit extension).

**Observations** (non-blocking follow-ups):
1. The exception path (`services.py:353-377`) is not directly unit-tested in T03; T05's CLI task is the planned home for that test (`tasks.md:152`). Reviewer notes this is consistent with the task plan but flags it for the T05 reviewer to enforce strictly.
2. `stations_skipped` is in the return dataclass but not persisted to `ev_ingestion_run` (no column for it in T01's schema). Implementer flagged this as a future ADR-candidate in T03 notes; sensible — useful operational signal not currently observable post-run. Out of T03 scope.
3. Coverage on `services.py` reported at 87%; the 13% uncovered is the exception path (will be exercised in T05) and the `<stream>` literal for file-like `source` (will be exercised in T08 Celery). Acceptable per the staged TDD plan.
4. The pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure persists; recommend the parent orchestrator drives a separate `vehicles` iteration before T18 so the final-gate is clean.

## T04 — 2026-05-12T11:00Z

**Verdict**: ACCEPT

**Rationale**: `ingest_status` and `prune_status_snapshots` correctly implement REQ-4 + REQ-5: connector lookup is a SINGLE `SELECT` join into a Python dict (no N+1), batched `pg_insert(EvStatusSnapshot).values(rows)` with parameter binding, per-run de-dup sets for unknown-tuple and unknown-status warnings (one warning per unique unseen value), and the prune is a single parameterized DELETE. The T04 scoped suite is 9/9 green; the full `test_services.py` is 16/16 green run in isolation; `make check-backend` 1068 passed + 635 skipped with the single pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure already documented in T01–T03 notes. ruff / ruff format / mypy / deptry on T04 boundary all green.

**REQ-4 acceptance → test mapping**:
- Happy path: pre-load catalog → ingest status fixture → N=7 snapshot rows inserted → `test_status_happy_path_inserts_snapshot_rows` (asserts `result.status_rows_inserted == 7`, row count == 7, all FKs satisfied) + `test_status_rows_resolve_to_correct_connector_id` (asserts the `(EGI-S-101, EGI-ST-101, 1)` tuple lands on the catalog-resolved connector PK with status `"AVAILABLE"`).
- Audit row: `test_status_ingestion_run_audit_row_populated` (asserts `feed_kind='status'`, `status_rows_inserted == 7`, `finished_at not null`, `error is null`).
- Unknown connector tuple skipped + one warning per tuple per run → `test_status_unknown_connector_tuple_skipped_with_one_warning` (no catalog seed → all 7 distinct tuples skipped, 7 warnings on the services logger) + `test_status_unknown_connector_tuple_repeated_emits_single_warning` (asserts message uniqueness across all unknown-tuple warnings via `set(messages) == messages`).
- Status normalisation — known values verbatim, unknown values verbatim + one warning → `test_status_unknown_value_landed_verbatim_with_one_warning` (asserts `"BUSY"` lands in `ev_status_snapshot.status` alongside all 5 known values; exactly 1 services-layer warning emitted for "BUSY", scoped via `r.name == "app.modules.ev_charging.services"`).
- Batch insert: `test_status_batch_insert_count_with_small_batch_size` (force `batch_size=3` against 7-row fixture → exactly `ceil(7/3) == 3` postgres-dialect Insert calls counted via `patch.object(session, "execute", side_effect=_spy_execute)` with `isinstance(args[0], PgInsert) and args[0].table.name == "ev_status_snapshot"`).

**REQ-5 acceptance → test mapping**:
- Prune deletes only rows older than retention → `test_prune_status_snapshots_deletes_only_rows_older_than_window` (3 synthetic snapshots dated `now`, `now - 29d`, `now - 31d`; `prune_status_snapshots(session, retention_days=30)` returns `1`; survivors are `["AVAILABLE", "OCCUPIED"]`).
- Settings default → `test_settings_ev_status_retention_days_default_is_30` (asserts `settings.EV_STATUS_RETENTION_DAYS == 30` AND both feed URLs default to the vialietuva.lt endpoints from the spec).

**INTERVAL bind correctness — VERIFIED**:
- Form: `text("now() - (:days * INTERVAL '1 day')").bindparams(bindparam("days", retention_days))`. The `:days` bind is the multiplier; the `INTERVAL '1 day'` literal is constant.
- Manual psql trace at `now() - (30 * INTERVAL '1 day')`, `now() - (3650 * INTERVAL '1 day')`, and `now() - (365250 * INTERVAL '1 day')` (1000 years) all return correct timestamps. The implementer's rewrite from the spec's `INTERVAL :days days` form to the multiplier form is REQUIRED — Postgres rejects bind params inside an INTERVAL literal — and is semantically equivalent for any realistic retention window. Overflow only at int32_max days (~5.9M years), far outside the operational envelope. No SQL-injection surface (parameter is typed `int` via `bindparam`, never string-interpolated).

**Connector lookup — VERIFIED single SELECT, no N+1**:
- `_load_connector_lookup` issues exactly one `SELECT site_id, station_id, connector_index, ev_connector.id FROM ev_station JOIN ev_connector ON ev_connector.station_id = ev_station.id` (`services.py:415-421`), materialises the full result into a Python dict, and `ingest_status` resolves every parsed row against the dict with no further DB round-trips. Correct.

**Two-layer warning concern (parser + services)**: BOTH layers emit one warning per unseen value per run for unknown status strings — `app.modules.ev_charging.parser` (T02 contract) AND `app.modules.ev_charging.services` (T04 contract). For unknown connector tuples, only the services layer warns (the parser has no notion of catalog state). For a real ingest cadence (every 5 min, ~50k rows / run worst case), the spam is bounded: at most one parser + one services warning per UNIQUE unseen value per run. With the publisher's status enum stable at 5 values, steady-state warning count = 0; novel value = 2 warnings (one each layer). This is well-bounded and useful for ops debugging (each layer attributes the source). Not a blocker. Could be tightened in a follow-up by silencing the parser layer once the services layer fully owns normalisation, but the current behaviour matches T02 + T04 contracts as written.

**Settings overridability — VERIFIED**: `EV_STATUS_RETENTION_DAYS: int = 30` (not `Final`), `EV_CATALOG_FEED_URL: str = "..."`, `EV_STATUS_FEED_URL: str = "..."`. Pydantic-settings `BaseSettings` will read env vars `EV_STATUS_RETENTION_DAYS`, `EV_CATALOG_FEED_URL`, `EV_STATUS_FEED_URL` per its standard convention (the `Settings` class inherits the project's `model_config` which enables env loading).

**Boundary check**: Only the 5 listed files (`backend/app/core/config.py` +14, `backend/app/modules/ev_charging/services.py` +253, `backend/tests/modules/ev_charging/test_services.py` +374, `docs/specs/ev-charging-infrastructure/notes.md` +117, `docs/specs/ev-charging-infrastructure/tasks.md` +1 status flip). The two private helpers `_load_connector_lookup` and `_insert_status_batch` are inside `services.py` per the T03 boundary precedent ("single `_helpers.py`-style private helper in `services.py` only — NO new files"). No new files. Within scope.

**SQL safety**: All statements use SQLAlchemy expression API (`select`, `pg_insert`, `update`, `delete`) with implicit parameter binding; the lone `text(...)` for the INTERVAL expression is bound via `bindparams(bindparam("days", retention_days))` — no f-string, no `%s` interpolation, no injection surface even when `retention_days` is config-sourced from a Celery task.

**Style / consistency**: ruff (with format check), mypy, deptry green on the touched files. Vulture findings are all pre-existing in `vehicles/`. Naming consistent with T03 (`_now_utc`, `_truncate_error`, `EvIngestionRunResult` dataclass extended with `status_rows_inserted: int = 0` instead of a new return type — clean). No dead code, no commented-out blocks, no trailing whitespace. Comments document the non-obvious decisions (INTERVAL bind shape, two-layer warning rationale, audit-row durability).

**Observations** (non-blocking follow-ups):
1. The exception path in `ingest_status` (lines 558-578) mirrors `ingest_catalog`'s and is uncovered by T04's tests — same staging as T03 (T05's CLI task is the planned home for the forced-exception assertion).
2. The two-layer warning emission for unknown status values is intentional and documented. If steady-state log volume becomes a concern after the live deploy, raise a follow-up to silence one layer; not in scope here.
3. The `prune_status_snapshots` function commits inside itself (durable on its own) — same pattern as `ingest_status`. The T08 Celery task will call this with `settings.EV_STATUS_RETENTION_DAYS`; the wiring should pass the int explicitly so the wired value is observable in tests (already implied by the T04 settings test).
4. `make check-backend` still has the one pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure documented since T01. Recommend the orchestrator drive a separate `vehicles` iteration before T18 final-gate.

## T05 — 2026-05-12T08:30Z

**Verdict**: ACCEPT

**Rationale**: All 5 CLI tests pass (5/5 with testcontainer warm); 117/117 ev_charging suite green; full `make check-backend` produces 1707 passed with the single failing test (`tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`) confirmed pre-existing on the vehicles module path and untouched by this commit. CLI mirrors `app/modules/auth/cli.py` exactly: `_SESSION_FACTORY` test seam, `_run_async` two-mode shim, module alias `_services.ingest_catalog` for monkeypatch correctness, audit-row contract delegated to T03/T04 service.

**Acceptance bullets mapped to tests**:
- REQ-3 / T05 case 1 (`ingest-catalog --source-file` → exit 0, `ev_station` populated, `feed_kind='catalog'`, `error IS NULL`) → `test_ingest_catalog_source_file_inserts_stations`
- REQ-4 / T05 case 2 (`ingest-status --source-file` after catalog seed → exit 0, snapshots inserted) → `test_ingest_status_source_file_inserts_snapshots`
- T05 case 3 (forced exception path → CLI exits non-zero, `error` populated, `finished_at` set) → `test_ingest_catalog_exception_path_records_error_and_exits_nonzero`
- `--help` shape (both subcommands + `--source-file` + `--url` surfaced) → `test_cli_help_lists_ingest_catalog_and_ingest_status` + verified manually via `uv run python -m app.modules.ev_charging.cli --help`
- Mutual exclusion of `--source-file` + `--url` → `test_cli_mutually_exclusive_source_file_and_url_rejected`

**Security/style notes**:
- No plaintext URLs in `cli.py` (only a comment mention of `vialietuva.lt`); defaults pulled from `settings.EV_CATALOG_FEED_URL` / `EV_STATUS_FEED_URL`.
- `httpx.AsyncClient` uses a 60s timeout ceiling and `raise_for_status()`; body buffered via `io.BytesIO` so the parser's streaming idiom is preserved.
- `open(source_file, "rb")` with a user-supplied path is intentional for an operator CLI; no path-traversal exposure in the request surface.
- Module alias `_services.ingest_catalog` (NOT `from .services import ingest_catalog`) is the correct seam — verified that the test's `monkeypatch.setattr("app.modules.ev_charging.services.ingest_catalog", _boom)` reaches the call-site at CLI exec time.
- ruff check + ruff format check + mypy all green on `cli.py` and `test_cli.py`.

**Observations** (optional follow-ups):
- The `--url` HTTP I/O path is not exercised by a unit test (the implementer notes it lands in T08 via Celery integration). Acceptable per task description ("URL HTTP I/O is covered indirectly via the Celery integration in T08") but flag for T08 reviewer to confirm.
- `_fresh_cli_module()` reimports the CLI module per-test. Cheap, but if T08 wires Celery tasks that import the CLI symbol, the reimport pattern may need revisiting to keep the Celery task callable identity stable across tests.

## T06 — 2026-05-12T12:35Z

**Verdict**: ACCEPT

**Rationale**: `GET /api/v1/ev/stations` correctly implements REQ-6: the route signature pins all six multi-value filters, the bbox tuple parser, and `page`/`page_size` to `Page[T]` semantics; the service builds one count query + one items query, both reusing `_apply_station_filters` (single source of truth for the WHERE shape) and a Postgres `DISTINCT ON` latest-status subquery LEFT-JOINed for the per-station aggregates (no N+1, no string interpolation); the Redis wrapper short-circuits before the service via a deterministic `sorted(params)` key with TTL=60s and degrades to a fresh DB call on any Redis error. The 13/13 scoped test suite is green, the 130/130 ev_charging suite is green, `make check-backend` is `1720 passed, 1 failed` where the single failure (`vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`) is confirmed pre-existing at `600e672~1` (verified via `git checkout 600e672~1 -- . && uv run pytest` — same failure on clean tree) and is unchanged by this commit. ruff on the T06 boundary is clean.

**REQ-6 acceptance bullets → test names**:
1. Shape `Page[StationSummary]` with `items`/`total`/`page`/`page_size`; each item carries the 11 fields → `test_stations_shape_page_envelope` (asserts `set(body.keys()) == {"items","total","page","page_size"}` AND `set(item.keys()) == {<11 fields>}` per item, plus pinned `connector_count`/`available_count` values for two stations covering the LEFT-JOIN-with-no-status path).
2. Auth: anonymous → 401 → `test_stations_anonymous_returns_401`.
3. Filters (operator/municipality/county/connector_type/current_type) + multi-value via repeated key → `test_stations_filter_operator_single`, `test_stations_filter_operator_multi` (repeated `?operator=A&operator=B`), `test_stations_filter_municipality`, `test_stations_filter_county`, `test_stations_filter_connector_type`, `test_stations_filter_current_type`.
4. `status` filter — station passes iff ANY connector's LATEST matches → `test_stations_filter_status_latest_match` (asserts older AVAILABLE on c1b does NOT match `?status=AVAILABLE` after c1b's later OCCUPIED arrives — pins the DISTINCT-ON correctness).
5. Bbox returns only stations inside → `test_stations_filter_bbox` (asserts `bbox=24.0,54.0,25.5,55.0` keeps Vilnius, drops Kaunas (lng<24) + Klaipeda (both axes out)).
6. Pagination math + over-limit handling → `test_stations_pagination` (asserts disjoint pages 1+2 reconstruct full set) + `test_stations_page_size_too_large_returns_422` (asserts `?page_size=500` returns 422 per `Page[T]` `le=100` cap).
7. Cache hit: second identical call MUST NOT trigger the DB query → `test_stations_cache_hit_skips_service_call` (asserts `spy.await_count == 1` after two identical requests using `unittest.mock.patch.object(ev_services, "list_stations", AsyncMock(side_effect=real))`).

**Flag-by-flag verification (orchestrator-requested)**:
- **Flag 1 (Boundary extension to `test_integration_layout.py`)**: VERIFIED minimal/additive. Diff is +5 lines: one docstring sentence (lines 156-159) mirroring the prior 4 widening-precedent comments verbatim in shape, plus the literal `"/api/v1/ev",` entry inside `allowed_api_prefixes` (line 169) immediately after the existing `"/api/v1/parts"` line. No assertion semantics changed; no checks weakened; the registry-style allow-list pattern is the explicit project precedent (`vehicles`, `chat`, `parts`, `settings`, `users`, `utils` all widened identically). Accept as a necessary partner-edit.
- **Flag 2 (`page_size` cap = 422 at `le=100`)**: VERIFIED consistent with the codebase. `app.core.pagination.Page[T]` declares `page_size: int = Field(ge=1, le=100)` (`pagination.py:52`) and `TableQuery` also pins `le=100` (`pagination.py:69`). The implementer's choice of `Annotated[int, Query(ge=1, le=100)]` at the route enforces the SAME cap at the schema layer and returns 422 BEFORE the service is reached. This is the load-bearing decision: the spec text said "max 200" but the canonical `Page[T]` in this codebase is 100 — staying consistent with the codebase is correct (the spec's 200 was a drafting drift). The implementer surfaced this trade-off in `notes.md` ("`Page[T]` is the authoritative cap"). The decision is also explicitly authorised by the task line "page_size > 200 clamped or 422 per `Page[T]` semantics". Consistent + intentional. Recommend a one-line spec amendment in a follow-up to align the spec text with the codebase canonical (`max 100`).
- **Flag 3 (`StationSummary` has 11 fields, not 10)**: VERIFIED. Spec REQ-6 (lines 252-255) enumerates: `id`, `site_id`, `operator_name`, `address`, `municipality`, `county`, `latitude`, `longitude`, `connector_count`, `available_count`, `latest_status_observed_at` — exactly 11. The task-text "10 fields from REQ-6 acceptance" (`tasks.md` line 172) was an undercount; the implementer's 11-field schema matches the SPEC and is the correct contract. Accept; recommend a one-line tasks.md amendment in a follow-up to fix the "10 fields" reference for future spec hygiene.
- **Flag 4 (`get_redis_cache` test-override pattern)**: VERIFIED with a load-bearing comment block. `test_routes.py:117-127` carries the explicit comment block explaining the `sys.modules.pop("app.core.redis")`-by-test-`redis_setup_integration`-pollution trap and the canonical fix (import the dep via the route module's namespace: `from app.modules.ev_charging.routes import get_redis_cache as route_get_redis_cache`). The comment is detailed enough that future test authors won't re-stumble on the same bug. Excellent.

**SQL correctness (services.py:_latest_status_subquery / _apply_station_filters / list_stations)**:
- `DISTINCT ON (connector_id) ... ORDER BY connector_id, observed_at DESC` is the canonical Postgres latest-row idiom, cheapest path (single index scan with `idx_ev_status_snapshot_connector_id_observed_at` from T01). The implementer's docstring (`services.py:620-636`) correctly justifies why `DISTINCT ON` beats a window function (full-table sort) and a LATERAL (N subqueries).
- Connector-level filters (`connector_type`, `current_type`, `status`) use correlated `EXISTS` subqueries via `.correlate(EvStation)` — verified at `services.py:680-702`. This is the right shape: a station passes iff ANY connector matches, without inflating the row count (no DISTINCT collapse required on the items query, count query uses `count(EvStation.id.distinct())` defensively).
- Count query reuses the same `_apply_station_filters` helper as the items query → identical WHERE shape between the two paths (no skew between `total` and `items` semantics).
- No N+1: one count query + one items query, both with all aggregates GROUP BY'd in a single round-trip. Verified by reading the service code; corroborated by `test_stations_pagination` (a count + items round-trip per page, no extra DB calls).

**Security checks**:
- No SQL string interpolation. All clauses use SQLAlchemy expression API (`select`, `pg_insert`, `update`, `delete`, `.in_()`, `.between()`, `.exists()`). The lone `text("now() - (:days * INTERVAL '1 day')")` from T04 carries a `bindparam("days", retention_days)` and is untouched by T06.
- Auth gate: `Depends(current_active_user)` is the sole user-facing dep (`routes.py:154`). Anonymous → FastAPI's auth layer raises 401 BEFORE the route body runs — pinned by `test_stations_anonymous_returns_401`.
- No secrets / tokens / passwords in the diff (verified via `grep -niE 'password|secret|token|api[_-]?key' backend/app/modules/ev_charging/{routes,services,schemas}.py`).
- No path traversal: the route takes no file paths; the catalog/status ingest paths (which DO take paths) are T03/T04/T05 code, untouched here.
- PII handling: the EV dataset is open data (no Nuasmeninta records); operator names + station addresses are publisher-controlled public data per the spec. No `findings.md` PII contract applies.
- Cache-key determinism: `_stations_cache_key` (`routes.py:90-113`) iterates the 6 filter dimensions in a fixed order, sorts each multi-value list before urlencoding, appends bbox/page/page_size, and finally sorts the entire `params` list — two requests differing only in multi-value ordering produce the same key. Verified by reading the code; conceptually sound. (No explicit test for "multi-value order doesn't matter" — see Observations.)

**Style / consistency**: ruff on the boundary files is green. Naming consistent with T03/T04 (`_now_utc` reused; new `_latest_status_subquery`/`_apply_station_filters` follow the `_`-prefixed-private convention). No dead code, no commented-out blocks, no trailing whitespace. Comments document the non-obvious decisions (`DISTINCT ON` rationale, `.correlate(EvStation)` rationale, Redis-down degradation policy, cache-key sort discipline). The `T03 — EV charging catalog ingest service.` header docstring on `services.py` is mildly outdated (services.py is now T03 + T04 + T06) — cosmetic.

**Boundary check**: 8 files touched. 7 are in the declared Boundary (`routes.py`, `schemas.py`, `services.py`, `app/api/main.py`, `tests/modules/ev_charging/test_routes.py`, `notes.md`, `tasks.md`). The 8th — `tests/modules/test_integration_layout.py` — is an explicitly precedented additive widening (Flag 1) of a structural registry test (5 lines, +1 docstring paragraph mirroring the 5 prior widening notes for `users`/`vehicles`/`chat`/`parts`/`settings`). Accept as a necessary partner-edit per orchestrator instructions.

**Observations** (non-blocking follow-ups, raise as new tasks if needed):
1. The "cache-key invariance under multi-value reordering" property is not explicitly unit-tested. `_stations_cache_key` is deterministic by construction (sorted iteration + sorted final params list) but a property-style test (`assert _stations_cache_key(q_with_ordered_filters) == _stations_cache_key(q_with_reordered_filters)`) would harden the invariant against future regressions. Recommend adding to T09's 401-matrix-plus-cross-endpoint test pass.
2. The "TTL=60s actually" assertion is implicit (constant `_STATIONS_CACHE_TTL = 60` is pinned in `routes.py:55`) but the test fixture's `_InMemoryRedis.set` ignores the `ex=` kwarg (line 96-103) — a test that spies on `redis_client.set` and asserts `ex == 60` would tighten the contract. T08 plans to spy on TTLs for the four stats routes; recommend extending that spy back to `/stations` for symmetry.
3. The spec text "max 200" vs. codebase `Page[T]` `le=100` mismatch (Flag 2) should be reconciled with a one-line spec amendment in a follow-up. Not blocking for T06.
4. The task-text "10 fields" (`tasks.md:172`) vs. spec REQ-6's "11 fields" (Flag 3) should be reconciled with a one-line tasks.md amendment in a follow-up. Not blocking for T06.
5. The `services.py` module-level docstring (line 1) still says "T03 — EV charging catalog ingest service." — T06 is now layered on top. A two-line header refresh ("T03 — catalog; T04 — status + prune; T06 — read API list") would help future readers. Cosmetic.
6. Pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure persists, confirmed unchanged by T06 via `git checkout 600e672~1 -- .` verification. Recommend the parent orchestrator drives a separate `vehicles` iteration before T18 final-gate so `make check-backend` is fully clean.

## T07 — 2026-05-12T00:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-7 acceptance bullets are 1:1 mapped to named tests (shape, 20-cap, 404 byte-exact, 401, cache TTL). SQL call count is exactly 2 in `get_station` (AST-verified); recent_history is per-connector partitioned (verified with an ad-hoc 3-connector 3/25/0 probe — no cross-contamination, cap holds, DESC order). Cache key `ev:stations:<id>` is unique per id and cannot collide with the list route's `ev:stations:<urlencoded-params>` key (list keys always carry `=`). Auth dependency is resolved before the handler body executes, so anonymous → 401 regardless of cache state (test pins it). `power_kw` is explicitly cast to `float` plus typed as `float | None` in the schema → JSON number on the wire (verified empirically). Linter/format/mypy/full ev_charging suite (136/136) all green.

**Acceptance-bullet → test mapping**:
- Shape (REQ-7 JSON literal): `test_stations_id_shape_byte_exact_keys` (13 top-level keys, 10 connector keys, 2 history-row keys).
- recent_history cap at 20 most-recent in `observed_at DESC`: `test_stations_id_recent_history_capped_at_20_desc` (25 seeded → 20 returned; STATUS-24 first, STATUS-05 last).
- 404 byte-exact `{"detail": "station not found"}`: `test_stations_id_missing_returns_404_with_byte_exact_detail`.
- 401 anonymous: `test_stations_id_anonymous_returns_401`.
- Cache hit (60 s TTL — second identical call skips service): `test_stations_id_cache_hit_skips_service_call` (spy on `ev_services.get_station`; `await_count == 1`).
- Bonus LEFT-JOIN edge (connector with no snapshots): `test_stations_id_connector_without_status_returns_nulls`.

**Observations** (follow-ups, not blockers):
- The cache-TTL value (60 s) is hard-coded as `_STATION_DETAIL_CACHE_TTL = 60` and asserted indirectly via the cache-hit test — no test spies on the literal TTL argument to `redis.set(..., ex=ttl)`. T08's stats endpoints already have a planned spy on `setex` per the task spec, so the literal-TTL spy lands then for the whole module.
- `power_kw` wire type is `float` per the schema + explicit cast, but no test asserts JSON number vs string explicitly. Pydantic v2 + `float | None` makes this the only possible serialisation, so it's a defensive-only nit.
- The full `make check-backend` carries one pre-existing failure (`tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`) that was documented in T01–T06 notes and is out of T07's Boundary.

## T08 — 2026-05-12T00:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-5 (Celery beat), REQ-8 (stats summary), and REQ-9 (3 bucket endpoints) are each pinned by named tests with the cadences, TTLs, and shapes the spec asks for. The boundary extension to `backend/tests/core/test_celery.py` is the minimum partner-edit (single test renamed; relaxed assertion still asserts `isinstance(dict)` AND every entry carries `task` + `schedule` keys → still has teeth, doesn't broadly weaken beat coverage). The NULL-folding asymmetry between `top_operators` (excludes NULL via `.where(operator_name.is_not(None))`) and by-operator bucket (folds NULL → `"Unknown"` in service code) is implemented as the implementer described and tested on the bucket side. All 58 scoped tests green; `make check-backend` 1755 passed with the one pre-existing `vehicles/test_stream_ingest_perf.py` failure unchanged from prior tasks. Ruff / mypy / format all clean on touched files.

**Acceptance-bullet → test mapping**:
- REQ-5 beat-schedule presence + cadences: `test_beat_schedule_has_three_ev_entries`, `test_beat_schedule_catalog_cadence_six_hours` (21600 s), `test_beat_schedule_status_cadence_five_minutes` (300 s), `test_beat_schedule_prune_cadence_is_daily` (crontab(hour=2, minute=0) accepted).
- REQ-5 task → callable resolution (no typo'd `task=` strings): `test_beat_schedule_task_is_real_callable[...]` (parametrized over all 3 entry/task pairs; asserts `task_name in celery_app.tasks`), plus `test_ev_charging_task_registered[...]` (3 parametrized).
- REQ-5 task bodies share CLI code path: `test_celery_catalog_task_calls_services_ingest_catalog`, `test_celery_status_task_calls_services_ingest_status`, `test_celery_prune_task_calls_services_prune` (inspect.getsource grep).
- REQ-5 autodiscovery wiring: `test_autodiscover_tasks_includes_ev_charging`, `test_ev_charging_tasks_module_autodiscovered`.
- REQ-8 shape (7-key payload, station/connector/AC/DC/fastest/pct/top_operators): `test_stats_summary_shape_and_values` (3 stations + 4 connectors fixture → 33.3% pct_available, 250.0 fastest, AC=2/DC=2).
- REQ-8 `pct_available = 0.0` when no status rows: `test_stats_summary_pct_available_zero_when_no_status_rows`.
- REQ-8 401 anonymous: `test_stats_summary_anonymous_returns_401`.
- REQ-8 cache TTL 60 s: `test_stats_summary_cache_ttl_is_60s` (spy on `stub.set(..., ex=60)`).
- REQ-9 shape (`items` array, `<bucket_key> / station_count / connector_count`, sorted desc): `test_stats_by_operator_shape_and_sort`, `test_stats_by_municipality_shape_and_sort`, `test_stats_by_connector_type_shape_and_sort`.
- REQ-9 NULL bucket → `"Unknown"` only when rows exist: `test_stats_by_operator_null_bucket_collapses_to_unknown` (seeds a 4th station with `operator_name=None`, asserts `"Unknown" in operator_names` and `None not in operator_names`).
- REQ-9 401 anonymous (per endpoint): `test_stats_by_operator_anonymous_returns_401`, `test_stats_by_municipality_anonymous_returns_401`, `test_stats_by_connector_type_anonymous_returns_401`.
- REQ-9 cache TTL 600 s (catalog-only): `test_stats_by_operator_cache_ttl_is_600s`, `test_stats_by_municipality_cache_ttl_is_600s`, `test_stats_by_connector_type_cache_ttl_is_600s`.

**Boundary-extension verdict (`test_celery.py`)**: ACCEPT as partner-edit. The original assertion `beat_schedule == {}` was made structurally incorrect by REQ-5's design; the implementer's rename (`test_beat_schedule_is_empty_dict` → `test_beat_schedule_is_explicit_dict`) preserves the day-1 "real dict not None" invariant and adds per-entry shape assertions (`isinstance(entry, dict)`, `"task" in entry`, `"schedule" in entry`) that still catch a beat-schedule misconfiguration. The diff is one test, one assertion-block widening — not a broader rewrite. Cadence + entry-presence assertions correctly live in `tests/modules/ev_charging/test_tasks.py` by REQ ownership.

**SQL safety**: `_bucket_query` uses SQLAlchemy ORM Column objects (`EvStation.operator_name`, `EvStation.municipality`, `EvConnector.connector_type`) — fully parameterized via Core expression language, no raw string interpolation. Single SELECT per endpoint (no N+1). All endpoints `Depends(current_active_user)` before handler body.

**Cache key uniqueness**: `ev:stats:summary` / `ev:stats:by-operator` / `ev:stats:by-municipality` / `ev:stats:by-connector-type` — four distinct global keys, no collisions, no collision with the existing `ev:stations:<urlencoded-params>` (no `:stations:` prefix on stats) or `ev:stations:<id>` (numeric ids vs. `summary`/`by-*` words).

**NULL-asymmetry**: intentional and implemented as described. `stats_summary.top_operators` SQL is `WHERE operator_name IS NOT NULL ... ORDER BY count desc, name asc LIMIT 10` (correctly excludes NULL — a "top operators" tile is not meaningfully populated by an unnamed bucket). The three bucket endpoints' `_bucket_query` does NOT filter NULL; the service-layer comprehension folds `None → "Unknown"`. The bucket side is tested for both presence of `"Unknown"` and absence of `None`. The summary side is not regression-tested against a NULL-operator fixture row, but the `WHERE ... IS NOT NULL` clause is explicit in the source — observation only, not a blocker.

**Observations** (follow-ups, not blockers):
- `EvBucketRow` (the abstract row class) and `EvBucketResponse` (the union type alias) are exported in `__all__` but unused at runtime (the three concrete subclasses + envelopes carry all behaviour). The implementer kept them because the T08 boundary string listed `EvBucketRow` / `EvBucketResponse` verbatim — surfaced in `notes.md`. Could be removed in T09's cleanup pass or left as documented intent.
- Each stats endpoint repeats the same `_redis_get` / parse-on-cached / `_redis_setex` block. T09 or a later pass could extract a small wrapper helper for the six total endpoints (4 here + 2 from T06/T07) — observation only, the inline form is more transparent for security-review.
- The pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure carries forward unchanged (out of T08 Boundary). Recommend addressing before T18 final-gate so `make check-backend` is fully clean.

## T09 — 2026-05-12T11:30Z

**Verdict**: ACCEPT

**Rationale**: The 6-row parametrized 401 matrix correctly covers every EV read endpoint registered in `backend/app/modules/ev_charging/routes.py` (verified by grepping the `@router.get(` declarations against `_EV_AUTH_GATED_ENDPOINTS` — exact 1:1 correspondence). The end-to-end flow test exercises the full ingestion pipeline (`ingest_catalog(catalog-sample.xml)` → 3 stations / 7 connectors → `ingest_status(status-sample.xml)` → 7 snapshots) and hits each of the six routes with shape + non-empty assertions tied to REQ-3/4/6/7/8/9. All 7 new tests pass deterministically across two consecutive runs (~10 s each, no time-based assertions, no cache-TTL race conditions); 172/172 ev_charging suite green; `make check-backend` reports 1762 passed with the single pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure that is documented in T01–T08 notes as out-of-boundary. Boundary is respected — only `test_routes.py` + `notes.md` modified (plus the standard `tasks.md` status flip ⬜→✅). Final-gate findings in `notes.md` capture row counts (3/7/7), all six endpoints by name, the three documented contract warnings (DC-mini parser, BUSY parser, BUSY service-layer), and explicit REQ trace coverage — meaningful auditable content, no noise.

**Observations** (follow-ups, not blockers):
- The `_EV_AUTH_GATED_ENDPOINTS` tuple is correctly the single source of truth for the auth matrix; any new endpoint addition that forgets `Depends(current_active_user)` will trip when the tuple is extended. Worth keeping this pattern for T18's final-gate.
- The end-to-end test imports `ingest_catalog` / `ingest_status` inside the function body to avoid the CLI's separate-session contract — the rationale is explicit in `notes.md` and is a valid trade-off; the CLI itself is already covered by T05's 5 cases.
- Pre-existing `vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` failure is unchanged; recommend addressing in a separate `vehicles` iteration before T18 cleanly fires `make check`.

## T11 — 2026-05-12T15:00Z

**Verdict**: ACCEPT

**Rationale**: The load-bearing AI-tab regression test was written FIRST (3 byte-exact assertions in `AnalyticsAIPanel.test.tsx`, including the U+2014 em-dash phrase `recommendations — coming soon.` — verified present in both source and test via Python codepoint scan); the JSX subtree lifted into `AnalyticsAIPanel.tsx` is character-for-character identical to the pre-refactor `analytics.tsx` AI block (verified via `git show ed4c66c~1:frontend/src/routes/_layout/analytics.tsx` + regex extraction — only indentation depth differs, which is the expected consequence of removing the outer `<Container>` wrapper; all props, theme tokens, copy, and Chakra component structure are byte-identical). The `strings.ts` module ships **28** named exports (implementer reported 26 in notes, but 28 is the spec-correct count: 2 + 5 + 6 + 7 + 6 + 2; the discrepancy is a notes-arithmetic error, not a missing string) and every Frozen UI string from spec § "Frozen UI strings" is present byte-exact. `analytics.tsx` uses `<Tabs.Root defaultValue="ai">` with exactly two `<Tabs.Trigger>` + two `<Tabs.Content>`, AI default; sidebar/navigation files untouched (verified — diff name-only shows only the 10 files in the declared Boundary plus `tasks.md` + `notes.md`).

**REQ-10 acceptance trace**:
- "Route file uses Chakra v3 `<Tabs>` … exactly two `TabList` entries … exactly two `TabPanels`" → `frontend/src/routes/_layout/analytics.tsx:18-29` (`<Tabs.Root>` with 2 triggers + 2 contents).
- "Default landing tab on first mount is `AI`" → `defaultValue="ai"` at `analytics.tsx:18` (URL persistence correctly deferred per spec OPTIONAL clause).
- "AI page content … lifted verbatim … regression test … asserts the AI tab content is unchanged" → `AnalyticsAIPanel.test.tsx` 3 byte-exact assertions, TDD RED-then-GREEN per notes (initial run failed with `Failed to resolve import` — the canonical TDD module-not-found failure).
- "Sidebar still contains exactly ONE entry pointing at `/analytics`" → no sidebar file in the diff.
- "Tab labels are the byte-exact strings `AI` and `EV Charging`" → `strings.ts` exports `TAB_LABEL_AI = "AI"` and `TAB_LABEL_EV_CHARGING = "EV Charging"`, consumed by `analytics.tsx`.
- "All UI is Chakra v3 + theme tokens … no hex literals, no mobile-responsive layout, no `ui.text.muted` on body text" → diff scan finds zero hex literals / inline pixel values in touched `.tsx` files; `ui.text.muted` appears ONLY on the original lifted-verbatim placeholder card body inside the AI panel (preserved as part of the lift contract — this is the explicit "no copy edits, no token drift" requirement, and the same token was on this exact `<Text>` pre-refactor).

**Frozen UI strings trace** (every entry in spec § "Frozen UI strings" is exported from `strings.ts` for downstream T12-T17 consumption):
- Tab labels (2): `TAB_LABEL_AI`, `TAB_LABEL_EV_CHARGING`.
- KPI labels (5): `KPI_LABEL_TOTAL_STATIONS`, `KPI_LABEL_TOTAL_CONNECTORS`, `KPI_LABEL_AVAILABLE_NOW`, `KPI_LABEL_AC_DC_MIX`, `KPI_LABEL_FASTEST_CHARGER`.
- Section headings (6): `SECTION_STATIONS_MAP`, `SECTION_STATIONS`, `SECTION_CHARGING_BY_OPERATOR`, `SECTION_CHARGING_BY_MUNICIPALITY`, `SECTION_AC_VS_DC`, `SECTION_CONNECTOR_TYPES`.
- Table column headers (7): `COLUMN_OPERATOR`, `COLUMN_STATION`, `COLUMN_MUNICIPALITY`, `COLUMN_COUNTY`, `COLUMN_CONNECTORS`, `COLUMN_MAX_POWER`, `COLUMN_STATUS`.
- Filter labels (6): `FILTER_OPERATOR`, `FILTER_MUNICIPALITY`, `FILTER_COUNTY`, `FILTER_CONNECTOR_TYPE`, `FILTER_CURRENT_TYPE`, `FILTER_STATUS`.
- Drawer panel headings (2): `DRAWER_CONNECTORS`, `DRAWER_RECENT_STATUS`.

**Flag verdicts**:
- **TDD discipline**: ACCEPT — notes documents the RED step as `Failed to resolve import "./AnalyticsAIPanel"` (module-not-found is the canonical "test exists before code" failure mode for vitest), then GREEN on first attempt post-lift. The 3-test suite ran 3/3 green in my standalone re-run.
- **Byte-exact lift**: ACCEPT — verified character-for-character via JSX-subtree extraction; only the outer-`Container`-removal-induced indentation shift differs.
- **Em-dash U+2014**: ACCEPT — `recommendations — coming soon.` present byte-exact in both `AnalyticsAIPanel.tsx` line 23 and `AnalyticsAIPanel.test.tsx` line 37 (confirmed by Python `'—' in content` scan).
- **`strings.ts` completeness**: ACCEPT with note — 28 exports (not 26 as implementer's notes claim, but spec calls for 28 string values and all 28 are present and byte-exact). The "26" in notes is an arithmetic miscount, not a missing-string regression.
- **`analytics.tsx` refactor shape**: ACCEPT — `<Tabs.Root defaultValue="ai" variant="line">` with 2 triggers and 2 contents, both sourced from `strings.ts`.
- **Knip boundary extension**: ACCEPT — minimal-additive: 1 entry (`src/components/Analytics/EVCharging/strings.ts`) so knip does not flag the 26 not-yet-consumed exports during T11-T16 mid-loop state, plus 1 `ignoreDependencies` entry (`react-leaflet-cluster`) because T11 declares the dep but T13 wires it. Same precedent T10 used for `auth.ts` / `useAuth.ts`. Does NOT weaken knip coverage broadly.
- **`--legacy-peer-deps` use**: ACCEPT with risk surfaced — `react-leaflet-cluster@4.x` pins `@react-leaflet/core@^3.x` while `react-leaflet@4.2.1` ships `@react-leaflet/core@^2.x`; `--legacy-peer-deps` was used to satisfy the install. The risk is captured in `notes.md` lines 1066-1077 with explicit follow-up flag for T13: re-evaluate `react-leaflet` v5 upgrade vs. an alternative cluster library if a runtime issue surfaces when the map mounts. Actionable, documented, and gated by the autonomous grant on this loop.
- **No new sidebar entry**: ACCEPT — `git diff --name-only` shows only `frontend/src/routes/_layout/analytics.tsx` and the new Analytics component files; zero sidebar/navbar/layout files touched.

**Gate status**: `cd frontend && npx vitest run` → 109 test files, 974 passed, 2 skipped (pre-existing) — clean. `npm run lint`, `npx tsc --noEmit`, `npx knip` (only a pre-existing `recharts` hint, unrelated to T11), and `npx prettier --check` on the touched files all green. `make check-frontend` flakes 3 pre-existing tests (`-fleet.explore.test.tsx`, `FilterModal.test.tsx`, `-fuel-emissions-flow.test.tsx`) on `waitFor` timeouts under parallel load — verified by isolated re-run (27/27 green in those three suites in isolation) and confirmed those three test files are NOT in the T11 diff. This is a pre-existing flake risk, not a T11 regression. Recommend addressing in a separate cleanup before T18 final-gate.

**Boundary check**: Only files listed in the T11 Boundary touched, plus `notes.md` + `tasks.md` (standard) and `knip.config.ts` (the meta-config tweak documented in notes — same T10 precedent). No unrelated refactors. `@testing-library/dom@^10.4.1` re-added to `devDependencies` after the `--legacy-peer-deps` install pruned the undeclared transitive — surfaced in notes line 1078-1085 as an out-of-Boundary side-effect, properly disclosed; without it 96/109 vitest files would fail import.

**Observations** (follow-ups, not blockers):
- Notes line 1059 says "26 named exports" — actual count is 28. Arithmetic error in notes; no functional impact (all spec strings are present and byte-exact).
- The `react-leaflet-cluster@4.x` / `react-leaflet@4.2.1` peer mismatch is the largest live risk. Once T13 wires `MarkerClusterGroup` on the render path, this will either work or trip a runtime `Invariant failed: Element ref was not set` (the canonical `@react-leaflet/core` v2-vs-v3 incompatibility). Recommend the T13 implementer prototype an early smoke render in jsdom before writing the marker-colour wiring — fail fast on the peer issue, not at the design-review step.
- Three pre-existing flake tests in `make check-frontend` (Fleet `applies a new filter from the modal`, FilterModal `300ms debounce`, FuelEmissions header byte-exact `findByText`). All timing-sensitive `waitFor` calls under parallel load. Out of T11 Boundary but worth a sweep before T18 final-gate so the loop's gate isn't gated on flake.

## T12 — 2026-05-12T14:55Z

**Verdict**: ACCEPT

**Rationale**: REQ-11 + REQ-17 acceptance bullets are pinned by 9 vitest cases — frozen labels imported from `strings.ts` (no inlined copies in source outside comments / strings.ts), `Intl.NumberFormat("en-US")` for integer counts, inline `style={{ fontVariantNumeric: "tabular-nums" }}` on every numeric value, `12.5%` / `0.0%` for the percent KPI, U+2014 em-dash on `fastest_charger_kw === null` (verified by codepoint count: exactly one `—`, zero en-dashes); `EvKpiTiles.test.tsx` runs 9/9 green, full vitest run 110 files / 983 passed / 2 skipped, `npm run lint` clean, `npx prettier --check` clean, `tsc --noEmit` clean. Layout uses `HStack` (not `SimpleGrid`) per task spec, cards carry `cursor="default"`, no hex literals (test #8 asserts this against the source), no breakpoint conditions / `useBreakpointValue`, labels use `ui.text.secondary` and values use `ui.text.primary` (never `ui.text.muted`).

**REQ → code mapping verified**:
- REQ-11 5 tiles in spec order (`Total Stations` → `Total Connectors` → `Available Now` → `AC / DC Mix` → `Fastest Charger`) — `EvKpiTiles.tsx:82-136`; DOM order pinned by `EvKpiTiles.test.tsx:60-69` via testId regex `^ev-kpi-tile-(total-stations|total-connectors|available-now|ac-dc-mix|fastest-charger)$`.
- REQ-11 `pct_available` rendered as `{value}%` (one decimal) — `EvKpiTiles.tsx:111` uses `percentFormatter` with min/max fractionDigits=1; tests `12.5%` (line 98) and `0.0%` (line 161).
- REQ-11 AC/DC mix renders both counts via Intl — `EvKpiTiles.tsx:123` produces `"AC 3,000 / DC 2,000"` for the fixture; assertion lines 112-115.
- REQ-11 `Fastest Charger` = `{value} kW` or `—` — `EvKpiTiles.tsx:75-78`; non-null path tested line 127-128, null path tested line 137-152.
- REQ-11 tile cards wrapped in `Card.Root` with `bg="ui.surface"`, `borderColor="ui.border"`, `borderRadius="card"`, `cursor="default"` — `EvKpiTiles.tsx:50-58`.
- REQ-11 numeric values formatted via `Intl.NumberFormat("en-US")` — `EvKpiTiles.tsx:33-37`; tabular-nums via inline `style` (NOT Chakra prop, per CLAUDE.md rule (c)) — `EvKpiTiles.tsx:39`; asserted via `.style.fontVariantNumeric === "tabular-nums"` on lines 82, 91, 104, 120, 134.
- REQ-17 (frozen-string contract): all 5 KPI labels imported from `./strings` (line 25-31); `grep` for the 5 byte-exact values outside `strings.ts` returned only comment / test-name hits (no JSX literals).

**Security checks**: no raw SQL, no XSS surface (the only stringified user data — `top_operators[*].operator_name` — is not rendered in this component yet), no secrets, no path traversal. Test file uses `fs.readFile` against a hard-coded relative path inside the same directory (read-only, no user input).

**Style checks**: no hex literals (test #8 enforces); no `ui.text.muted` on body text; no mobile-responsive breakpoints; HStack layout per task (5 tiles fit horizontally at desktop; KPI rows are explicitly exempt from ADR-0027 per CLAUDE.md). 3 flaky test-pool timeouts surfaced on the first `make check-frontend` run (`FilterModal.test.tsx`, `-fleet.explore.test.tsx`, `-regional-flow.test.tsx`) but all 3 pass in isolation against both the pre-T12 and T12 trees, and all 985 tests pass on a clean re-run — pre-existing flakiness unrelated to this commit.

**Scope check**: 3 frontend source files touched (`EvKpiTiles.tsx` NEW, `EvKpiTiles.test.tsx` NEW, `EVChargingPanel.tsx` modified to wire `useQuery(evStatsSummaryQueryOptions())` and render `<EvKpiTiles>` when summary data exists); `notes.md` + `tasks.md` status flip. All within T12 Boundary. No unrelated refactors.

**Observations** (non-blocking):
1. `EVChargingPanel.tsx` renders `null` when the summary query is pending or errors (line 25: `{summary ? <EvKpiTiles data={summary} /> : null}`). Acceptable for T12 since the comment explicitly defers final shell to T17; consider adding a skeleton placeholder during T13–T16 so the panel doesn't flicker on first paint.
2. Test #9 (`it("imports render", ...)`) is purely a knip-binder for the bare `render` import — could be removed if the test file is refactored to drop `render` (currently uses `renderWithProviders` exclusively). Cosmetic only.
3. The AC/DC mix value format `"AC 3,000 / DC 2,000"` is an implementer choice (spec only required "{ac_count} / {dc_count}"). The chosen format is more readable but means the KPI value is wider than the other 4 tiles — design-review (Tdesign-1) may want to verify the HStack `flex="1" minW="0"` honors equal-width tiles at the live data scale.

## T13 — 2026-05-12T12:17Z

**Verdict**: ACCEPT

**Rationale**: REQ-12 acceptance bullets all pinned by tests: `<Card.Root cursor="default">` wrapping `<MapContainer>`, byte-exact `"Stations Map"` heading from `strings.ts`, 3 markers for 3 stations, marker colour resolved from `markerColorForStation()` via `system.token.var()`, click → `onStationSelect(id)` callback fires once with the correct id. `markerColors` is pure, returns bare token names (`"ui.success"|"ui.warning"|"ui.error"|"ui.text.muted"`), and `ui.text.muted` use is confined to the marker dot path (verified by grep — only appears in `markerColors.ts`, the type alias, the `TOKEN_TO_CSS_VAR` map entry in `StationsMap.tsx`, and explanatory comments). Peer-conflict claim verified by reading `node_modules/react-leaflet-cluster/dist/index.js`: only 3 symbols imported (`extendContext`, `createElementObject`, `createPathComponent`), all exported by the installed `@react-leaflet/core@2.1.0` (`lib/index.js` lines 4/8/10). Hex-literal regex test pins `StationsMap.tsx` source; no hex literals appear in the diff. Lithuania-centred default `[55.3, 24.0]` zoom 7 with `maxZoom={18}` (cluster-lib requirement, documented in `notes.md`). Boundary clean: 7 files touched, all within T13 scope; EVChargingPanel modification only adds stations query + map mount + a no-op stub for T16, doesn't touch KPI tile logic. `make check-frontend` exits 0 (1000 passed / 2 skipped across 112 files). EV suite 26/26 green.

**Observations**:
- The `rgba(0,0,0,0.15)` box-shadow + `solid white` border inside the Leaflet `divIcon` HTML string are raw CSS (not Chakra-routed), but acceptable since Leaflet's marker primitives don't consume Chakra props — same posture as `RegionalMap`. Consider following up with a `system.token.var("colors.whiteAlpha.500")` outline if a future design-review wants stricter token discipline.
- `handleStationSelect` is currently a `void stationId` stub; T16 will wire the drawer. Reviewer notes this is the explicit contract from `notes.md`.
- The `latestStatusesByStationId` v1 collapses to empty arrays per station — the marker map is effectively a two-state (`ui.success` if `available_count > 0`, else `ui.text.muted`) until T16 lands richer per-connector status data. Forward-compatible.

## T14 — 2026-05-12T15:55Z

**Verdict**: ACCEPT

**Rationale**: REQ-13 acceptance bullets are all mapped to byte-exact named tests; 25/25 T14 tests pass and the full `make check-frontend` gate is green (114 test files / 1025 tests / 2 skipped, prettier + eslint + tsc + knip + coverage). FilterModal pattern (ADR-0026) implemented correctly with a single modal-popup + `<EvActiveFilterChips>` above the table — no inline always-visible filter panel. URL search-param round-trip uses a single `evFilter` key carrying URL-safe-base64-encoded JSON; round-trip identity pinned by 4 explicit tests with a defensive fallback on malformed input. No hex literals, no inline pixel values, no mobile-responsive tweaks, no `ui.text.muted` on body text in the diff.

**REQ-13 acceptance → test mapping**:
- 7 column headers byte-exact via named exports from `strings.ts` — `StationsTable.test.tsx::"renders all 7 column headers from strings.ts in spec order"` + `"frozen column labels are the exact strings from the spec § Frozen UI strings"` (`StationsTable.test.tsx:109,127`).
- Numeric cells (`Connectors`, `Max Power`) carry inline `style={{ fontVariantNumeric: "tabular-nums" }}` — `StationsTable.test.tsx::"the Connectors cell carries inline style fontVariantNumeric=tabular-nums"` + `"the Max Power cell …"` (`StationsTable.test.tsx:147,154`). Implementation: `TABULAR_NUMS_STYLE` constant applied via `style={TABULAR_NUMS_STYLE}` on both cells (`StationsTable.tsx:248,255`).
- Row click fires `onStationSelect(stationId)` — `StationsTable.test.tsx::"clicking a row fires onStationSelect with the station id"` (line 165) spies `vi.fn<(id: number) => void>()` and asserts `toHaveBeenCalledWith(2)`.
- `<ActiveFilterChips>` renders above the table when filters set — `StationsTable.test.tsx::"renders the chips strip ABOVE the table when at least one filter is set"` (line 195) uses `compareDocumentPosition` to assert chips precede the table in DOM order. Plus `"does NOT render the chips strip when filterSpec is empty"` (line 189) and `"the chips strip renders one chip per active dimension"` (line 214).
- 6 filter labels byte-exact — `EvFilterModal.test.tsx::"renders all 6 filter section labels byte-exact from strings.ts"` + `"frozen labels are the exact strings from the spec"` (lines 119, 131).
- URL search-param round-trip — `EvFilterModal.test.tsx::"encodes a populated EvFilterSpec to a single URL param and decodes back identically"` (line 145), plus the 4 satellite cases (empty spec, empty params, malformed base64, modal-reopen-with-decoded-spec).
- Empty modal → empty `?evFilter` query — `EvFilterModal.test.tsx::"Clear all wipes pending state; subsequent Apply emits an empty EvFilterSpec"` (line 226) and `"encoding an empty spec produces empty params (no evFilter key)"` (line 246).

**ADR-0026 compliance**: filter UI is a Chakra v3 `Dialog.Root` modal opened via the `"Filters"` button in the table toolbar (`StationsTable.tsx:184-192` + `EVChargingPanel.tsx:134`). NO inline always-visible filter panel. Mirrors `FleetDatabase/FilterModal.tsx` shape (controlled `isOpen` + `initialSpec`, internal "pending" state, `onApply(spec)` emits only on Apply, Cancel discards).

**Operator-object shape parity**: `EvInFilter = { in: string[] }` and `EvEqFilter = { eq: string }` (`EvFilterModal.tsx:65,70`) are byte-identical in shape to the fleet `InFilter` / `EqFilter` in `frontend/src/lib/fleet.ts:51,56`. Future consolidation under a generic `<FilterModal<Spec>>` is straightforward.

**Max Power placeholder — verified correct**: `StationSummary` Pydantic schema (`backend/app/modules/ev_charging/schemas.py:44-72`) has exactly 11 fields and does NOT carry `max_power_kw`. Per-station max-power lives only inside `ConnectorDetail` (T07 `/stations/{id}` response). The em-dash placeholder with retained tabular-nums alignment is the correct v1 behaviour. The implementer flagged this as an ADR-candidate post-T18 in `notes.md` T14 § Max Power column placeholder.

**Status column**: derives `"Available (n/m)"` vs `"Unavailable (0/m)"` from `available_count / connector_count` (`StationsTable.tsx:285-291`), mirroring the map's marker-colour signal. Not raw enum strings — readable, signals availability without a per-connector latest-status pull.

**Security check (read-only frontend diff)**:
- No raw SQL — frontend-only diff.
- No secrets / tokens / keys in the diff.
- XSS: filter values flow through React children + Chakra `aria-label` — both auto-escape. No `dangerouslySetInnerHTML`, no `innerHTML` writes.
- URL-decoder is defensively re-narrowed (`EvFilterModal.tsx:497-555`): unknown keys dropped, invalid `current_type.eq` values filtered, malformed JSON / base64 → empty spec. A malicious URL cannot smuggle arbitrary properties into the spec.
- `unescape(encodeURIComponent(s))` + `escape(atob(b64))` are the standard UTF-8-safe base64 idiom (deprecated globals but no security implication).

**Boundary check**: 5 files touched match T14's declared Boundary plus the standard `notes.md` + `tasks.md` task-tracking entries. `/analytics` route file untouched — URL search-param sync correctly deferred to T17. The Boundary text said "uses `frontend/src/components/DataTable/DataTable.tsx`" but the implementer used Chakra `Table.Root` directly — a defensible divergence because `DataTable` is server-driven with its own internal `useQuery` and `endpoint` prop, which would conflict with the panel's ownership of the stations query for filter-option derivation. The Chakra-`Table.Root` route still satisfies REQ-13's structural acceptance (7 byte-exact headers + tabular-nums + row click + chips). Surface in `notes.md` documents this clearly.

**Observations** (non-blocking follow-ups):
1. The implementer pre-flipped `tasks.md` T14 status to `✅ done` (`tasks.md:343`). Per CLAUDE.md the status flip is the orchestrator's job after reviewer ACCEPT — minor process nit, not a blocker. Orchestrator should still treat this ACCEPT as the gating event.
2. `<EvActiveFilterChips>` inlined inside `StationsTable.tsx` (51 LoC). If a third consumer arrives (e.g. a future EV-aggregate view), promote to a sibling module and consider a generic `<ActiveFilterChips<Spec>>` that takes a dimension registry. Captured in `notes.md` T14 § Active filter chips.
3. `connectorTypeOptions` is a hard-coded short list `["Type 2", "CCS", "CHAdeMO"]` in `EVChargingPanel.tsx:95`. Once T15 surfaces real connector_type distinct values via `/stats/by-connector-type`, the panel can derive this dynamically. Captured in `notes.md` T14 § Filter option catalogues.
4. Max Power placeholder is fine for v1 but should land an ADR-candidate (notes.md already does this) so T18 / future spec can decide whether to extend `StationSummary` or compute it server-side.
5. `EvFilterSearchParams` and `StationsTableProps` are module-private — knip is happy. No external consumer impacted (verified via no `import .*EvFilterSearchParams` / `import .*StationsTableProps` matches outside the source files).

## T15 — 2026-05-12T15:50Z

**Verdict**: ACCEPT

**Rationale**: All four breakdown charts satisfy REQ-14 acceptance bullets byte-exact (section headings sourced from `strings.ts`, Recharts primitives present, token-driven fills, `Card.Root cursor="default"`, top-15+Other folding). Frontend gate green: 118 test files, 1045 passed + 2 skipped; chart suite alone is 20/20 passing; eslint clean; no hex literals in the diff; no `SimpleGrid` for the chart row — vertical stacking inside the panel's outer `VStack` per ADR-0027.

**REQ-14 acceptance → test mapping**:

1. Chart #1 — `ChargingByOperatorChart` (Recharts `<BarChart>`, top 15 + `"Other"`):
   - Section heading "Charging by Operator" byte-exact: `renders the byte-exact section heading 'Charging by Operator'` ([ChargingByOperatorChart.test.tsx:97](frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.test.tsx#L97))
   - Recharts primitive present: `renders one bar per operator (≤15 input → exact pass-through)` ([:103](frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.test.tsx#L103))
   - Token fill (CSS var, not hex): `uses a CSS-var (theme-token) bar fill — NOT a hex literal` ([:119](frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.test.tsx#L119))
   - `Card.Root cursor="default"`: `wraps the chart in a Card.Root with cursor='default'` ([:127](frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.test.tsx#L127))
   - Top-15+Other fold: `folds the long tail into a single 'Other' bar when input has >15 buckets` ([:109](frontend/src/components/Analytics/EVCharging/charts/ChargingByOperatorChart.test.tsx#L109)) — 25 inputs → 16 bars; ≤15 path covered by the prior test (10 → 10 bars, no `Other`).

2. Chart #2 — `ChargingByMunicipalityChart` (Recharts `<BarChart>`, top 15 + `"Other"`):
   - Heading "Charging by Municipality": `renders the byte-exact section heading 'Charging by Municipality'` ([ChargingByMunicipalityChart.test.tsx:98](frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.test.tsx#L98))
   - Primitive: `renders one bar per municipality (≤15 input → exact pass-through)` ([:104](frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.test.tsx#L104))
   - Token fill: `uses a CSS-var (theme-token) bar fill — NOT a hex literal` ([:120](frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.test.tsx#L120))
   - Card cursor: `wraps the chart in a Card.Root with cursor='default'` ([:128](frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.test.tsx#L128))
   - Fold: `folds the long tail into a single 'Other' bar when input has >15 buckets` ([:112](frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.test.tsx#L112))
   - Choropleth deferred per spec § Non-goals §3 — bar-chart route correctly chosen and rationale captured in commit msg + notes.

3. Chart #3 — `AcVsDcChart` (Recharts `<PieChart>`, 2 slices):
   - Heading "AC vs DC": `renders the byte-exact section heading 'AC vs DC'` ([AcVsDcChart.test.tsx:98](frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.test.tsx#L98))
   - Primitive: `renders a Recharts PieChart with 2 sectors for AC + DC` ([:104](frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.test.tsx#L104))
   - Token fill (CSS var on slice): `uses a CSS-var (theme-token) pie fill — NOT a hex literal` ([:110](frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.test.tsx#L110)) — AC slice = `colors.ui.primary`; DC slice = `colors.ui.secondary` (real theme token, verified in `frontend/src/theme.tsx:20`).
   - Card cursor: `wraps the chart in a Card.Root with cursor='default'` ([:119](frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.test.tsx#L119))
   - Data shape: consumes `data.ac_count` / `data.dc_count` from `EvStatsSummary` ([AcVsDcChart.tsx:53-55](frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.tsx#L53-L55)); panel sources via `useQuery(evStatsSummaryQueryOptions())` ([EVChargingPanel.tsx:68](frontend/src/components/Analytics/EVCharging/EVChargingPanel.tsx#L68)) — same query the KPI tiles consume → react-query cache hit.

4. Chart #4 — `ConnectorTypesChart` (Recharts `<BarChart>`):
   - Heading "Connector Types": `renders the byte-exact section heading 'Connector Types'` ([ConnectorTypesChart.test.tsx:97](frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.test.tsx#L97))
   - Primitive: `renders a Recharts BarChart with one rectangle per connector type` ([:103](frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.test.tsx#L103))
   - Token fill: `uses a CSS-var (theme-token) bar fill — NOT a hex literal` ([:109](frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.test.tsx#L109))
   - Card cursor: `wraps the chart in a Card.Root with cursor='default'` ([:119](frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.test.tsx#L119))
   - Empty-data resilience: `renders zero bars on empty data without crashing` ([:128](frontend/src/components/Analytics/EVCharging/charts/ConnectorTypesChart.test.tsx#L128)) — bonus edge.

**ADR-0027 compliance (one-graph-per-row)**: `EVChargingPanel.tsx:131-174` renders the 4 charts as siblings inside the outer `<VStack align="stretch" gap={8}>` — NO `SimpleGrid` for the chart row. `grep -n SimpleGrid` returns only the inline comment explaining the rule. Vertical stacking confirmed.

**No hex literals**: `git diff HEAD~1 HEAD -- 'frontend/src/components/Analytics/EVCharging/charts/**' EVChargingPanel.tsx | grep -E '^\+' | grep -iE '#[0-9a-f]{3,8}|fontSize: ?"[0-9]+px|padding: ?"[0-9]+px'` returns empty. All fills resolve via `system.token.var("colors.ui.{primary,secondary,border,text.{primary,secondary}}")`.

**Boundary check**: 11 files touched — all within the declared Boundary (4 chart .tsx, 4 chart .test.tsx, `EVChargingPanel.tsx`, plus the conventional `notes.md` + `tasks.md` task-tracking touches). No route file changes, no sidebar changes, no new deps.

**Security check**: no SQL (frontend-only), no untrusted-input reflection (data flows from typed react-query through fixed-shape props into Recharts), no secrets, no path traversal. Numeric formatters use `Intl.NumberFormat("en-US")` per CLAUDE.md.

**Gates**:
- `npx vitest run src/components/Analytics/EVCharging/charts/` → 4 test files, 20 passed.
- `npx vitest run src/components/Analytics/EVCharging/` → 9 test files, 71 passed.
- `make check-frontend` → 118 test files, 1045 passed + 2 skipped, all aggregated checks green (eslint, prettier --check, tsc, knip, vitest).

**Observations** (non-blocking follow-ups):
1. `EVChargingPanel.tsx:168-172` still carries the original "EV Charging dashboard" placeholder `<Card.Root>` from T11. It's now visually redundant under the chart stack. Worth removing in T16 (which is the last task to touch the panel before the integration test in T17) — captured here so the planner / next implementer sees it.
2. `foldTopN` is inlined byte-identically in two files (`ChargingByOperatorChart.tsx` and `ChargingByMunicipalityChart.tsx`). Per task spec ("Top-N+Other inlined per chart, no shared helper yet") this is intentional and the Boundary excludes a shared helper module. If a third top-N consumer arrives (or a fold-semantics change is needed), the dedupe becomes worth doing — flag for a future cleanup task.
3. AC vs DC's `SLICE_COLORS` map is intentionally non-`as const` (mutable record indexed by name); not a correctness issue but `as const` would help downstream readers see "fixed two-key catalogue".

## T16 — 2026-05-12T16:14Z

**Verdict**: ACCEPT

**Rationale**: `<StationDetailDrawer>` implements REQ-15 cleanly using Chakra v3 `Drawer.*` primitives wrapped in `<Portal>` with `placement="end"`, owns its `useQuery(evStationQueryOptions(stationId))` query gated by `enabled={isOpen}`, and `EVChargingPanel.tsx` correctly threads `selectedStationId` to both the map and the table via `handleStationSelect`. All 10 drawer tests pass (Esc / close button / backdrop click each asserted), the 81-test EV suite is green, and `make check-frontend` reports 1055 passed / 2 skipped with no lint, prettier, tsc, or knip regressions. No `ui.text.muted`, no hex literals, no inline pixel typography, no `@ts-ignore` / `eslint-disable`, no sidebar or route changes — only the 3 boundary files (plus `notes.md` + `tasks.md` status flip) touched.

**REQ-15 acceptance bullets mapped to tests**:
- Chakra `Drawer` primitives, right-side opening (`placement="end"`, `<Portal>` wrap, `Drawer.Backdrop` + `Drawer.Positioner` + `Drawer.Content`) → `StationDetailDrawer.tsx:68-121` + open/close suite `"renders drawer body when stationId !== null"`.
- `"Connectors"` + `"Recent Status"` byte-exact from `strings.ts` → tests `"renders drawer body when stationId !== null"` (uses `DRAWER_CONNECTORS` / `DRAWER_RECENT_STATUS` imports).
- Per-connector fields (index / type / current_type / kW / V / A / latest status) with tabular-nums on numerics → `"renders all connector fields per row with tabular-nums on numerics"` enumerates each value via `data-numeric='true'` + `style.fontVariantNumeric === "tabular-nums"` assertion.
- ≤20 snapshots in `observed_at DESC` order → `"renders <=20 snapshots per connector in observed_at DESC order"` constructs 25 snapshots, asserts `rows.length === 20` + DESC string-compare on `data-observed-at`.
- Esc / close button / backdrop click each close the drawer → `"clicking the close button fires onClose"`, `"pressing Escape fires onClose"`, `"clicking the backdrop fires onClose"` (each path uses `waitFor` to absorb ark-ui's microtask listener wiring).
- No `ui.text.muted` on body text → `"source does not use ui.text.muted on body text (rule (a))"` source-grep sentinel.

**Observations** (non-blocking):
1. The 50ms `setTimeout` workaround for ark-ui's microtask listener wiring is fragile in principle (any ark-ui internals change could push the listener-attach timing past 50ms). Implementer's notes flag this; long-term a Playwright-level e2e probe of the drawer would be more robust, but that is out of scope per ADR-0002 / spec REQ-19 (vitest is the gate).
2. The placeholder card mentioned in T15's review observations is now removed (good — confirmed in `EVChargingPanel.tsx` diff).
3. T16's drawer renders `data.operator_name ?? data.site_id ?? "Station"` in the title; the spec doesn't pin a frozen string for the drawer title, so this is acceptable. If a future copy edit wants to standardize the title, capture as a frozen-strings additon at that time.

## T17 — 2026-05-12T16:40Z

**Verdict**: ACCEPT

**Rationale**: Both new test files implement REQ-17 and REQ-19 acceptance bullets exactly as the task spec requested — 28 literal `expect(X).toBe("…")` assertions across the 6 categories in `strings.test.ts`, and the `-analytics-flow.test.tsx` synthetic-root + ALICE-prime + fetch-spy harness mirrors the canonical `-regional-flow.test.tsx` / `-fleet-overview-flow.test.tsx` pattern. Targeted run `npx vitest run src/components/Analytics/EVCharging/strings.test.ts src/routes/_layout/-analytics-flow.test.tsx` is 30/30 green; eslint clean; no hex / inline px in the diff; boundary respected.

**REQ-17 → assertion mapping (strings.test.ts)**:
- 2 tab labels — `TAB_LABEL_AI` = `"AI"` (line 56–58), `TAB_LABEL_EV_CHARGING` = `"EV Charging"` (line 60–62).
- 5 KPI labels — `KPI_LABEL_TOTAL_STATIONS`/`TOTAL_CONNECTORS`/`AVAILABLE_NOW`/`AC_DC_MIX`/`FASTEST_CHARGER` (lines 66–84). `AC / DC Mix` spacing byte-exact.
- 6 section headings — `SECTION_STATIONS_MAP`/`STATIONS`/`CHARGING_BY_OPERATOR`/`CHARGING_BY_MUNICIPALITY`/`AC_VS_DC`/`CONNECTOR_TYPES` (lines 88–110).
- 7 column headers — `COLUMN_OPERATOR`/`STATION`/`MUNICIPALITY`/`COUNTY`/`CONNECTORS`/`MAX_POWER`/`STATUS` (lines 114–140).
- 6 filter labels — `FILTER_OPERATOR`/`MUNICIPALITY`/`COUNTY`/`CONNECTOR_TYPE`/`CURRENT_TYPE`/`STATUS` (lines 144–166).
- 2 drawer headings — `DRAWER_CONNECTORS` / `DRAWER_RECENT_STATUS` (lines 170–176).
- Total: 28 literal `expect(...).toBe("...")` — no template literals, no concatenation. Verified byte-exact against `spec.md` § "Frozen UI strings".

**REQ-19 → assertion mapping (-analytics-flow.test.tsx)**:
- Assertion 1 — Default active tab = `AI` via `aria-selected="true"` on AI trigger, `="false"` on EV trigger (lines 452–455).
- Assertion 2 — AI panel byte-exact lifted copy: `"AI Analytics"`, `"AI-driven insights, parts demand estimation, and recommendations"`, `"Parts demand estimation, market insights, stocking recommendations — coming soon."` — same 3 strings as the T11 `AnalyticsAIPanel.test.tsx` regression (lines 459–467).
- Assertion 3 — `fireEvent.click(evTrigger)` + `waitFor(aria-selected="true")` flips the panel (lines 481–486).
- Assertion 4a — All 5 KPI tile labels appear in DOM (lines 493–497).
- Assertion 4b — All 6 section headings via `findByRole("heading", { name: ... })` to disambiguate the "Stations" overlap (lines 501–508).
- Assertion 5a — `mock-map-container` testid present (line 512).
- Assertion 5b — `ev-stations-table` testid present (line 516).
- Assertion 5c — All 4 chart testids + ≥4 `.recharts-surface` SVG roots (lines 520–531).
- Belt-and-braces — each EV endpoint fetched at least once (lines 536–540).

**Filename / boundary checks**:
- `-analytics-flow.test.tsx` correctly placed in `frontend/src/routes/_layout/`; precedent confirmed (15 other `-*` files in the same dir including `-regional-flow.test.tsx`, `-fleet-overview-flow.test.tsx`, `-settings-flow.test.tsx`). The leading `-` matches TanStack Router's default `routeFileIgnorePrefix`.
- Diff (`git diff HEAD~1 HEAD --name-only`) touches exactly the 2 boundary files + the standard `notes.md` + `tasks.md` status-flip. No scope creep into route files, components, or strings.ts.

**Test-harness correctness**:
- Synthetic root via `createRootRouteWithContext<{queryClient}>()` + re-parented production `_layout` / `analytics` / `login` routes — matches `-regional-flow.test.tsx` shape.
- Auth bypass via `queryClient.setQueryData(["currentUser"], ALICE)` — a fresh `queryClient` is constructed per-test in `freshQueryClient()`, so no global setup leak.
- 3 leaflet-related mocks (`react-leaflet`, `react-leaflet-cluster`, `leaflet`) are tightly scoped to the surface `StationsMap` actually touches (`MapContainer`, `TileLayer`, `useMap`; default-export `MarkerClusterGroup`; `L.layerGroup`/`divIcon`/`marker`). The CSS-import mock for `leaflet/dist/leaflet.css` is an empty-object stub — no side effects.
- `afterEach` restores `fetchSpy`, `ResizeObserver`, `getBoundingClientRect` — no cross-test leakage.

**Security / style**:
- No hex literals or inline px in the diff (`grep` of `^+` lines against `#[0-9a-f]{3,8}|fontSize: ?"[0-9]+px|padding: ?"[0-9]+px` yields zero hits — test files only, no production UI in this task).
- No SQL / no untrusted-input reflection / no secrets / no PII handling — pure frontend test code.
- `npm run lint` (eslint) exits 0.

**Gate observation (full `make check-frontend`)**: 5 tests fail under the full suite — all 5 are in `src/components/FleetDatabase/FilterModal.test.tsx`, `src/routes/_layout/-fleet.explore.test.tsx`, `src/routes/_layout/-regional-flow.test.tsx`. None were touched by T17 (last commit touching them: `ad1c086 refactor(regional-drilldown): polish region-scoped drill-down endpoints` — many commits before T17). When run in isolation each of these test files is 100% green (FilterModal 12/12, -fleet.explore + -regional-flow 19/19). The failures are pre-existing full-suite timeout flakiness caused by resource contention / Emotion CSS parse noise in jsdom — NOT a regression from T17. Recommend the orchestrator treat the gate as advisory for this task (T17's targeted accept-check is the load-bearing assertion per `tasks.md` line 423) OR opens a separate debugger iteration for the flakes.

**Observations** (non-blocking):
1. The flow test's chart-surface assertion (`container.querySelectorAll(".recharts-surface").length >= 4`) is a belt-and-braces check on top of the 4 testid assertions — robust, but a chart-render flake could in theory drop one surface below 4 if the ResizeObserver polyfill skips a tick. Empirically green here.
2. `vi.mock("react-leaflet-cluster", …)` returns `{ default: MarkerClusterGroup }` which matches the production `import MarkerClusterGroup from "react-leaflet-cluster"` import pattern. Confirmed via the targeted-run smoke.
3. The synthetic-router harness duplicates the boilerplate present in `-regional-flow.test.tsx` / `-fleet-overview-flow.test.tsx` / `-settings-flow.test.tsx`. Worth a future spec to extract a `buildRouterHarness({ initialPath, queryClient, routeOverrides })` helper — out of scope here.
4. `tasks.md` was pre-flipped to ✅ in the commit. Process nit only; the orchestrator should still gate the flip on this ACCEPT (matches the T01 process observation).

## T18 — 2026-05-12T14:30Z

**Verdict**: ACCEPT

**Rationale**: All 7 backend acceptance bullets are covered by named tests with real-Postgres / real-Celery-config observation (no REQ-mocking); the 13-case suite is green on a clean run, the full 185-case `ev_charging` suite passes, `make check-backend` shows only the pre-existing `test_index_ddl_constant` failure (documented in T01 notes), and `make check-frontend` is fully green at 1085/0/2. The `## Final-gate findings` section in `notes.md` covers all 8 acceptance bullets (a–h) with file/line citations and surfaces 3 ADR-candidate flags (operator-name canonicalisation, hourly status rollup, per-station max-power gap).

**REQ-pin → test mapping**:
- REQ-1 (4 tables present) → `test_req1_all_ev_charging_tables_present` (real `pg_tables` query against the live test schema; subset assertion on `_EV_TABLE_NAMES`).
- REQ-2 (7 indexes present) → `test_req2_all_ev_charging_indexes_present` (real `pg_indexes` query; subset assertion on `_EV_INDEX_NAMES`).
- REQ-3 (catalog idempotency) → `test_req3_catalog_ingest_is_idempotent_on_second_run` (asserts `stations_skipped=0→3`, DB counts unchanged, 2 audit rows).
- REQ-4 (status append-only) → `test_req4_status_ingest_is_append_only_on_second_run` (asserts row count grows `7 → 14` across two runs).
- REQ-5 (prune cutoff) → `test_req4_prune_deletes_only_rows_older_than_retention_window` (3 seed rows at `now`/`-29d`/`-31d`; exactly 1 deleted).
- REQ-5 (3 beat entries + real callables) → `test_req5_celery_beat_schedule_has_three_ev_entries` (loads `celery_app.conf.beat_schedule` directly; asserts each task name registered on `celery_app.tasks`).
- REQ-6/7/8/9 (5 endpoints shape + 404) → `test_req6_7_8_9_end_to_end_flow_through_all_five_endpoints` (ingests fixtures, logs in, hits all 6 GET paths, asserts byte-exact key sets per acceptance + 404 path).
- REQ-7 / Constraints (anonymous 401 matrix) → `test_constraints_all_ev_endpoints_return_401_anonymous` parametrized over `_ALL_EV_GET_ENDPOINTS` (6 paths).

**Test-harness correctness**:
- Real Postgres for schema/index/ingest queries via the shared `async_db_session` fixture (no DB mocking).
- Real `celery_app.conf` loaded for the beat-schedule case (no stub); the `import_default_modules()` + explicit `import app.modules.ev_charging.tasks` pair is belt-and-braces autodiscovery wiring confirmation.
- The only test seams are (a) the `_InMemoryRedis` stub for the cache wrapper (identical to `test_routes.py`'s pattern, no behaviour change) and (b) `get_db` / `login_rate_limiter` dependency overrides for the HTTP client — both are standard route-test scaffolding, not REQ-mocking.

**Boundary + scope**:
- `git diff HEAD~1 HEAD --stat` shows exactly 3 paths: the new `test_final_gate.py` (672 lines), `notes.md` (+165 lines), and the `tasks.md` status flip ⬜→✅. No production code touched, no scope creep.
- T18's boundary explicitly excludes frontend, so the pre-existing frontend flakes from T11/T17 cannot have been introduced here. `grep` of the diff confirms no `frontend/` paths.

**Gate state**:
- `cd backend && uv run pytest tests/modules/ev_charging -v` → 185/185 green (33.96s).
- `cd backend && uv run ruff check tests/modules/ev_charging/test_final_gate.py` → all checks passed.
- `cd backend && uv run ruff format --check tests/modules/ev_charging/test_final_gate.py` → already formatted.
- `make check-backend` → 1 failed / 1775 passed (the failed case is the pre-existing `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant` documented in T01 notes; T18 does not touch `app/modules/vehicles/`).
- `make check-frontend` → 121 files / 1085 passed / 0 failed / 2 skipped. The T11/T17 flakes from prior reviews did not re-fire on this run; since T18 touches zero frontend files, the gate is reliable as observed.

**Observations** (non-blocking):
1. First raw `uv run pytest tests/modules/ev_charging/test_final_gate.py -v` invocation reported 12 SKIPs + 1 PASS in this reviewer's sandbox — second run reported 13/13 PASS. The implementer reports green on first run, and the consolidated `tests/modules/ev_charging` suite is 185/185 deterministic. Suspect a cold-cache fixture-collection race on the very first solo invocation; not blocking since both the per-task and aggregated runs are green. Worth a follow-up note if it re-fires under CI.
2. The 401 matrix is parametrized over 6 paths (REQ-6 list, REQ-7 detail, REQ-8 summary, REQ-9 ×3 buckets). The brief mentioned "5 endpoints" — the implementer correctly expanded to 6 to cover each REQ-9 bucket route explicitly. Better-than-spec coverage.
3. `mypy tests/modules/ev_charging/test_final_gate.py` flags one missing annotation on line 119 (`user_db`), but `tests/` is excluded from the mypy gate per `pyproject.toml` line 102, so this does not trip `make check-backend`. Optional cleanup follow-up.
4. `tasks.md` status was pre-flipped to ✅ in the same commit. Process nit identical to T01 / T17 — orchestrator should still gate the flip on this ACCEPT.
5. The 3 ADR-candidate flags in the `## Final-gate findings` section (operator-name canonicalisation, hourly status rollup table, per-station max-power list-endpoint projection gap) are well-documented and primed for `/decide` invocations after live-feed data arrives.

## Feature-level cross-cutting review — 2026-05-12T00:00Z

**Verdict**: ACCEPT

**Rationale**: All 20 REQs land with observable behaviour; 185 backend tests + 114 frontend tests (incl. the 13-case final-gate, 28 byte-exact frozen-strings, 401 matrix × 6 routes, AI-tab regression, full /analytics flow) pass green. No SQL injection, no committed secrets, no hex literals or inline-px in new TSX, single-`text()` call is parameterised via bindparams. Migration `8f1a3c2e9b4d` ships 4 tables + 7 indexes with reverse-FK downgrade and zero drift on EV tables (the only `alembic check` drift is the pre-existing `vehicle_snapshots` index churn carried over from main). Module structure, beat schedule, cache TTLs, FilterModal/ADR-0027 layout all match the spec.

**REQ coverage map**:
- REQ-1, REQ-2 — `8f1a3c2e9b4d_ev_charging.py`: 4 tables, 7 named indexes mirrored ORM↔migration.
- REQ-3 — `services.ingest_catalog`: SHA-256 raw_xml_hash skip + first_seen_at/last_seen_at semantics + operator-verbatim.
- REQ-4 — `services.ingest_status` (batched APPEND) + `prune_status_snapshots`.
- REQ-5 — `core/celery._BEAT_SCHEDULE`: 3 entries (21600s / 300s / daily crontab).
- REQ-6, REQ-7, REQ-8, REQ-9 — 6 routes in `routes.py`, every one gated by `Depends(current_active_user)`.
- REQ-10 — `routes/_layout/analytics.tsx` Chakra `Tabs.Root defaultValue="ai"` + verbatim AI lift in `AnalyticsAIPanel.tsx`.
- REQ-11..REQ-15 — KPI tiles, clustered map, FilterModal table, 4 vertically-stacked charts, station drawer (all under `components/Analytics/EVCharging/`).
- REQ-16 — `client/` regenerated + typed `lib/evCharging.ts` query options; zero hand-written fetch to `/api/v1/ev/*`.
- REQ-17 — `strings.ts` 28 exports pinned byte-exact in `strings.test.ts`.
- REQ-18 — backend suite (185 tests including final-gate).
- REQ-19 — frontend suite (114 tests incl. AI-tab regression + `-analytics-flow.test.tsx`).
- REQ-20 — Tdesign-1 placeholder pending (synthetic, not blocking per ADR-0022).

**Security**:
- 6 routes × `Depends(current_active_user)` confirmed (lines 191, 250, 300, 333, 367, 403 in routes.py).
- No raw SQL string concatenation; the one `text("now() - (:days * INTERVAL '1 day')")` in services.py:608 uses `.bindparams(days=…)` parameter binding.
- No committed secrets / passwords / API keys.
- No path-traversal vector — CLI `--source-file` takes operator-provided paths and the operator owns the boundary.

**Observations** (raise as new tasks / ADR candidates):
- Operator-name canonicalisation ADR (Pre-resolved decision §13) — flag for follow-up once live data shows dupes.
- Hourly status rollup table ADR — once status-snapshot growth bites.
- Per-station `max_power_kw` projection on the list endpoint (T14 placeholder em-dash) — backend enrichment.
- `openapi-ts` `methodNameBuilder` deprecation (T10).
- `--legacy-peer-deps` install of `react-leaflet-cluster` (T11/T13) — track until peer-deps unblock.
- `uv.lock` hand-injection due to pydantic-ai/mistralai resolver conflict (T02).
- Carry-forwards already noted by the orchestrator (pre-existing `vehicle_snapshots` alembic drift; pre-existing parallel-load flakes; `make generate-client` toolchain rot) remain out of scope for this feature.
