# Reviewer log — TP Vehicle-Registry CSV Ingestion

## T01 review — 2026-04-26T17:05Z

**Verdict**: ACCEPT

**Rationale**: T01 ships the 13 lookup-table ORM classes in idiomatic
SQLAlchemy 2.x typed-Mapped style under a single `_LookupBase(Base,
abstract=True)`, the 29-test parametrized matrix asserting tablename +
uniform-column-shape introspection (id PK / code unique NOT NULL /
description_en + description_lt nullable / sort_order nullable) is green,
and `notes.md` carries the seven risk-register bullets from `design.md`
§ "Risks & rollback". The targeted accept criterion
(`uv run pytest tests/modules/vehicles/test_models.py -v`) passes 29/29;
the full backend suite passes 320/1-skipped/2-xfail/1-xpass against the
T01 commit content as attested in the commit message; ruff/format/mypy/
vulture/deptry are all clean against the committed files.

The documented one-time boundary excursion to
`backend/scripts/analyze_csv.py` is genuinely cosmetic — the file was
untracked before T01 (orchestrator override mandated gate-green at commit
time), the changes claimed by the implementer (8 line-wraps for E501, 1
unicode `×` → ASCII `x` in a stderr-only `print`, 3 `typing.cast(...)`
type-narrowings) match the file's actual content, no control-flow / API
/ algorithm changes are present, and a security scan finds zero
unsafe constructs (no `exec`/`eval`/`subprocess`/`os.system`/`requests`/
`urllib`/`socket`, no secrets, no DB connection). Excursion is logged in
both the commit message and `notes.md` § "Boundary-excursion attestation".

Verified independently:

- `backend/app/modules/vehicles/models.py`: 13 classes (`Apskritis`,
  `Degalai`, `DeguluRezimas`, `KategorijaKlase`, `VairasDesineje`,
  `DaeStatusas`, `ValdTipas`, `PavaruDezesTipas`, `UzbaigtumoPakopa`,
  `HibridinesTpKategorija`, `ElektrineTp`, `SpecKodas`, `ValdGimDatInt`)
  → tablenames match REQ-1 exactly (`apskritis`, `degalai`,
  `degalu_rezimas`, `kategorija_klase`, `vairas_desineje`, `dae_statusas`,
  `vald_tipas`, `pavaru_dezes_tipas`, `uzbaigtumo_pakopa`,
  `hibridines_tp_kategorija`, `elektrine_tp`, `spec_kodas`,
  `vald_gim_dat_int`).
- `Mapped[...]` + `mapped_column(...)` typed style (per ADR-0005);
  `_LookupBase` is `__abstract__ = True` so SQLAlchemy doesn't register
  a phantom table for the base.
- `uv run python -c "import app.modules.vehicles.models"` exits 0 → no
  import-time DB / network side effects (also defended by the
  `test_models_module_has_no_import_side_effects` canary test).
- `notes.md` has the seven risks (one over the spec's "6"; design.md
  itself carries 7, so this is over-delivery, not drift) plus a
  Rollback paragraph.
- Scope discipline: `VehicleSnapshot` + `ImportLog` correctly deferred
  to T02; `alembic/env.py` correctly untouched; explicit indexes
  correctly deferred to T06.

**Observations** (not blocking):

- `notes.md` and the commit message both list **seven** risks while
  `tasks.md` § T01 Accept criterion still says "the 6 risk-register
  bullets". The text "design.md § 'Risks & rollback'" actually contains
  seven. Recommend a future trivial doc-only fix to `tasks.md` Accept
  to read "the risk-register bullets from design.md" or "the 7
  risk-register bullets" — out of scope for T01 and not a reject reason.
- A parallel orchestrator is currently running T02 + T03 in the
  working tree (uncommitted edits to `test_models.py` + `tasks.md`,
  untracked `services.py` + `test_parsers.py`). Those files are NOT
  part of this T01 commit and were excluded from this review's gate
  re-run. The orchestrator should ensure each subsequent task lands
  its own gate-green commit; T03's `services.py` currently fails ruff
  with one RUF002 (`–` EN DASH in the docstring), which T03's reviewer
  will catch in due course.

## T03 review

### df42f71 — 2026-04-26T17:20Z

**Verdict**: ACCEPT

**Rationale**: `services.py` ships four pure-function helpers (`parse_int`,
`parse_float`, `parse_date`, `compute_derived_columns`) that satisfy REQ-6's
forgiving-coercion contract (NEVER raise; return `None`; debug-log on
`vehicles.parse_failure` for genuine failures only — empty / `--` /
`Nuasmeninta` short-circuit silently) and REQ-1's three derived columns with
the spec's pre-resolved semantics (strict less-than for `imported_as_used`,
day-floor-divide for `years_on_lt_roads`, `snapshot_date.year -
production_year` for `vehicle_age_years`). 37 parametrized test cases
(8 known-input rows × 3 parsers + 6 malformed-with-caplog cases + 3
never-raises hardening cases + 7 `compute_derived_columns` scenarios) all
green; 100% line coverage on `app/modules/vehicles/services.py`; ruff +
ruff-format + mypy clean on the T03 boundary. Boundary clean: the commit
touches only the 4 declared files and imports nothing beyond stdlib
(`logging`, `datetime`).

**Verified checklist**:

1. **Boundary** — `git show --name-only df42f71` lists exactly the four
   files in the task's Boundary; the unstaged
   `app/modules/vehicles/models.py` + `tests/modules/vehicles/test_models.py`
   diffs are T02's concurrent WIP and were correctly NOT included in T03's
   commit.
2. **Forgiving semantics** — `parse_int` (lines 89-99), `parse_float`
   (110-120), `parse_date` (132-144) return `None` for the three sentinel
   strings without logging (`_is_empty_sentinel` short-circuit) and `None`
   with a single `_PARSE_FAILURE_LOGGER.debug(...)` line for genuine
   `ValueError`/`TypeError`. None of the three branches can raise.
3. **`imported_as_used` strict less-than** — services.py:191 uses `<` (NOT
   `<=`); `test_compute_derived_columns_imported_as_used_strict_less_than`
   confirms same-day registration → `False`.
4. **Edge-case coverage** — explicit tests for `""`, `"--"`,
   `"Nuasmeninta"`, valid value, whitespace-padded valid, malformed
   (`"abc"` int / `"not-a-number"` float / `"foo-bar"` date) AND the
   18 M-kg outlier (`"18000130"` → `int(18_000_130)`, NOT range-checked,
   line 61 of test_parsers.py).
5. **caplog assertions** — six tests use `caplog.set_level(DEBUG,
   logger="vehicles.parse_failure")`; three of them
   (`test_parse_int_malformed_returns_none_and_logs`,
   `test_parse_float_malformed_returns_none_and_logs`,
   `test_parse_date_malformed_returns_none_and_logs`) explicitly assert
   the debug record's message contains BOTH the column name and the
   offending raw value.
6. **Pure functions** — only `import logging` and `from datetime import
   date, datetime`; no SQLAlchemy / FastAPI / asyncpg imports. Module
   imports cleanly with no side effects.
7. **Gates (T03-scoped)** — `uv run ruff check app/modules/vehicles/services.py
   tests/modules/vehicles/test_parsers.py` → All checks passed!;
   `uv run ruff format --check ...` → 2 files already formatted;
   `uv run mypy app/modules/vehicles/services.py` → Success: no issues
   found. Pre-existing-warning from T01's reviewer (RUF002 EN-DASH on the
   pre-commit WIP) is gone in the committed file.
8. **Coverage** — `uv run pytest tests/modules/vehicles/test_parsers.py
   --cov=app.modules.vehicles.services` reports `100%` (44/44 stmts) on
   `app/modules/vehicles/services.py`.
9. **Full suite** — `uv run pytest` → `438 passed, 1 skipped, 2 xfailed,
   1 xpassed`. Note: the suite runs against the working tree which
   includes T02's unstaged WIP; the T03 commit alone (4 files) is
   green-against-T01-baseline.

**Observations** (not blocking):

- T03's notes.md attests to a single cosmetic line-wrap on
  `app/modules/vehicles/models.py:258` (left UNSTAGED for T02 to pick
  up). I confirmed the commit does NOT carry that change. The unstaged
  diff to models.py + test_models.py is T02's concurrent work, not a T03
  boundary excursion. Per the reviewer brief, NOT rejecting on this.
- Future T02 reviewer should verify the cosmetic line-wrap claim when
  T02 lands.
- `_PARSE_FAILURE_LOGGER` is module-private (`_` prefix) but tests reach
  it via the public logger name `"vehicles.parse_failure"` — correct
  decoupling; tests don't depend on the private symbol.
- `_is_empty_sentinel` whitespace-tolerance (`raw.strip()`) means
  `"  --  "` and `"  Nuasmeninta  "` are also treated as silent
  sentinels — slightly broader than the spec literally requires, but
  harmless and arguably correct (publisher sometimes pads). Documented
  in the docstring.

## T02 review

### 558ec4f — 2026-04-26T17:35Z

**Verdict**: ACCEPT

**Rationale**: T02 ships `VehicleSnapshot` (exactly 77 columns: 22 String +
24 BigInteger + 6 Float + 4 Date + 13 lookup-FK Integer + 3 derived + 3
identity + 2 metadata) and `ImportLog` (10 columns) in idiomatic
SQLAlchemy 2.x typed-Mapped style; the composite PK
`(snapshot_date, row_hash)` is declared via
`PrimaryKeyConstraint("snapshot_date", "row_hash", name="pk_vehicle_snapshots")`
in `__table_args__` so column ordering matches REQ-4's
`ON CONFLICT (snapshot_date, row_hash) DO NOTHING`; identity columns carry
the precise REQ-13 types (`soft_identity_hash`/`row_hash`
`LargeBinary(32)` NOT NULL, `is_anonymized` `Boolean` NOT NULL default
False, `soft_identity_collision_count` `Integer` NOT NULL default 1);
13 nullable FK columns reference the T01 lookup tables; `ImportLog.status`
uses a Postgres-native enum `Enum(*IMPORT_LOG_STATUSES,
name="import_log_status", native_enum=True)` with the spec's
`running`/`succeeded`/`failed` values; 110/110 tests in
`test_models.py` are green; full backend suite 438/1-skipped/2-xfailed/
1-xpassed; `make check-backend` clean (ruff + ruff format + mypy + vulture
+ deptry + pytest); coverage on `app/modules/vehicles/models.py` is 100%.

**Verified checklist**:

1. **Boundary** — `git show --name-only 558ec4f` lists exactly the five
   declared files (`backend/alembic/env.py`,
   `backend/app/modules/vehicles/models.py`,
   `backend/tests/modules/vehicles/test_models.py`,
   `docs/specs/data-ingestion-tp/notes.md`,
   `docs/specs/data-ingestion-tp/tasks.md`). The env.py diff appears as
   "new file" only because the entire `backend/` tree was previously
   untracked at the repo level; the actual content adds a single
   `from app.modules.vehicles import models as _vehicles_models  # noqa: F401`
   line (line 25) alongside the existing `auth` and `settings` imports —
   matches the task description exactly.
2. **77-column inventory** —
   `len(VehicleSnapshot.__table__.columns) == 77` confirmed via runtime
   introspection. Breakdown: 22 String (high-cardinality + typo-tolerated
   `individual_patvirtinimo_nr`), 24 BigInteger (incl. `darbinis_turis`),
   6 Float, 4 Date (incl. `galiojimo_laik`), 13 FK Integer, 3 derived
   (`vehicle_age_years`, `years_on_lt_roads`, `imported_as_used`),
   3 identity (REQ-13), 2 metadata (`snapshot_date`, `row_hash`).
3. **Composite PK** — `VehicleSnapshot.__table__.primary_key.columns`
   yields `['snapshot_date', 'row_hash']` in that order. Declared via
   `PrimaryKeyConstraint(...)` in `__table_args__` (line 360-362) per the
   commit-message rationale (column-declaration-order PK rendering for
   `ON CONFLICT`).
4. **Identity column types** — verified via runtime introspection:
   `soft_identity_hash` `LargeBinary(length=32)` nullable=False;
   `is_anonymized` `Boolean` nullable=False default=False;
   `soft_identity_collision_count` `Integer` nullable=False default=1;
   `row_hash` `LargeBinary(length=32)` nullable=False;
   `snapshot_date` `Date` nullable=False. The
   `soft_identity_collision_count` is NOT NULL (vs the spec REQ-1
   acceptance text's "int nullable") with default=1; this is consistent
   with the orchestrator's review brief item #4 ("nullable=False,
   default=1") and the implementer's commit-message rationale (REQ-13's
   post-stream UPDATE pass overwrites the default; consumers never see
   NULL). Reviewer accepts this trade-off as REQ-13 compliant.
5. **Lookup-table FKs** — exactly 13 FK columns, all `nullable=True`
   (liberal nullability for the dirty CSV), each referencing the
   matching T01 lookup `id` column (`apskritis.id` → `vald_gim_dat_int.id`).
6. **No indexes declared on the model in T02** — `VehicleSnapshot.__table__.indexes`
   is empty; no `index=True` on any column. Matches the T02 boundary
   ("Do NOT add explicit indexes yet — those land with the migration in
   T07"). The `(soft_identity_hash, snapshot_date)` composite Index
   declaration is correctly deferred to T06 per the implementer's notes.
7. **`ImportLog` shape** — 10 columns (matches design.md): `id` PK,
   `snapshot_date` Date NOT NULL, `source_file_path` String NOT NULL,
   `row_count_in`/`row_count_loaded`/`row_count_skipped` Integer NOT
   NULL with `server_default="0"`, `started_at` DateTime(tz=True) NOT
   NULL `server_default=func.now()`, `finished_at` DateTime(tz=True)
   nullable, `status` `Enum('running','succeeded','failed',
   name='import_log_status')` NOT NULL, `error_summary` String nullable.
   Postgres-native enum (`native_enum=True`); `IMPORT_LOG_STATUSES` tuple
   + `ImportLogStatus` Literal alias both exported via `__all__` for
   service-layer reuse.
8. **`Base.metadata.create_all` smoke test** —
   `test_base_metadata_create_all_includes_new_tables` uses the
   session-scoped `async_test_engine` fixture (which already runs
   `Base.metadata.create_all`), then queries
   `information_schema.tables` and asserts the 13 lookups +
   `vehicle_snapshots` + `import_log` are physically built. PASSED.
9. **`alembic/env.py` change** — line 25 carries
   `from app.modules.vehicles import models as _vehicles_models  # noqa: F401`,
   mirroring the auth + settings import pattern (lines 23-24).
10. **No DB / network side effects at import time** —
    `uv run python -c "import app.modules.vehicles.models"` exits clean
    (0 stdout, 0 stderr). Module imports only `app.core.db.Base` +
    SQLAlchemy ORM types + stdlib `datetime`/`typing`.
11. **Gates** — `cd backend && uv run pytest tests/modules/vehicles/test_models.py
    -v` → 110/110 passed (29 from T01 + 81 from T02). Full
    `cd backend && uv run pytest` → 438 passed, 1 skipped, 2 xfailed,
    1 xpassed. `make check-backend` → all green (ruff check, ruff format
    --check, mypy 59 files clean, vulture clean, deptry clean, pytest +
    coverage 95% overall).
12. **Security / PII** — no secrets in the diff; no string-formatted SQL
    (declarative ORM only); no untrusted-input handling at this layer;
    `Nuasmeninta` records are stored verbatim as design intends per
    REQ-7 + spec § "Pre-resolved decisions" #2 + `docs/findings.md`
    (publisher-side anonymization, no GDPR processing on our end).
13. **Style / scope** — file layout matches `design.md` (modular-monolith
    `app/modules/vehicles/models.py`); naming is consistent (lower-cased
    Postgres column names; PascalCase ORM classes); typo-tolerated names
    (`individual_patvirtinimo_nr` / `darbinis_turis` /
    `galiojimo_laik`) use the data-file spelling per spec § Pre-resolved
    #3; docstrings explain the "why" (composite-PK column ordering,
    BigInteger for dirty outliers, NOT NULL `soft_identity_collision_count`
    default=1) per CLAUDE.md comment guidance; no dead code, no
    commented-out blocks, no trailing whitespace. No unrelated refactors
    outside the boundary.

**Observations** (not blocking):

- The spec's REQ-1 acceptance text says
  `soft_identity_collision_count` is "int nullable" while the
  implementation makes it NOT NULL with default=1. The orchestrator's
  review brief item #4 explicitly mandates `nullable=False, default=1`,
  and the commit message + notes.md both document the rationale (REQ-13's
  second-pass UPDATE always overwrites the default). Recommend a future
  trivial spec doc-fix to align REQ-1's prose with the implemented
  contract — non-blocking for this task.
- `make check-backend` reports the file is at 100% line coverage (134
  stmts), but since it's a pure-declarative module the coverage signal is
  weak (every `mapped_column(...)` line counts as executed by the import
  itself). The 81 column-shape introspection tests are the real
  regression net.
- T02 leaves the `(soft_identity_hash, snapshot_date)` Index declaration
  for T06 per the risk register's bullet #4. Verified the model carries
  no Index objects yet.
- T03's reviewer flagged a transient one-line cosmetic edit on
  `models.py:258` from the parallel T03 implementer's session. The T02
  commit's models.py (line 258 area: `elektr_energ_sanaud_nedc` /
  `elektr_energ_sanaud_wltp_h` BigInteger declarations) is properly
  formatted and clean — that transient T03 working-tree state is not
  reflected in this commit.

## T04 review

### 3d17292 — 2026-04-26T17:50Z

**Verdict**: ACCEPT

**Rationale**: T04 ships `compute_soft_identity_hash` (REQ-13's load-bearing
9-field SHA-256) and `compute_row_hash` (REQ-3's 69-column SHA-256) as pure
functions sharing a single `_compose_hash_payload` private helper so the
`\x00` separator + `\x01` NULL-sentinel scheme cannot drift between them.
The 9-field tuple `_SOFT_IDENTITY_FIELDS` matches REQ-13's exact order
character-for-character (MARKE → KOMERCINIS_PAV → TIPAS → VARIANTAS →
VERSIJA → GAMYBOS_METAI → PIRM_REG_DATA → KILMES_SALIS →
ES_TIPO_PATVIRTINIMO_NR); the 69-column tuple `_ROW_HASH_FIELDS` matches
`docs/findings.md`'s table rows 1-69 exactly. 110/110 targeted tests pass
in 0.10s; ruff + mypy clean on the boundary. The golden hex
`80e525bd3b2a2242161bdba3d039b14e76d9d74eb47747f445e55a15a80ce635` is
pinned in `test_canonical_golden_digest` AND independently re-derived from
a hand-built `b"\x00".join([...])` payload — they match, confirming the
implementation produces the spec-mandated byte composition.

**Verified checklist**:

1. **Boundary** — `git show --name-only 3d17292` lists exactly 5 files:
   `services.py` (modified), `test_soft_identity.py` (new),
   `test_row_hash.py` (new), `notes.md` (T04 section), `tasks.md` (status
   flip). No scope creep.
2. **9-field order (REQ-13)** — `_SOFT_IDENTITY_FIELDS` (services.py:218-228)
   declares the exact REQ-13 order: MARKE, KOMERCINIS_PAV, TIPAS, VARIANTAS,
   VERSIJA, GAMYBOS_METAI, PIRM_REG_DATA, KILMES_SALIS,
   ES_TIPO_PATVIRTINIMO_NR. No reorder, no extra/missing field.
3. **69-column order (REQ-3)** — `_ROW_HASH_FIELDS` (services.py:235-305)
   matches `docs/findings.md` table rows 1-69 character-for-character;
   typo-tolerated names (`INDIVIDUAL_PATVIRTINIMO_NR`, `DARBINIS_TURIS`,
   `GALIOJIMO_LAIK`) use the data-file spelling per spec § Pre-resolved #3.
4. **Null-handling** — `_NULL_SENTINEL = b"\x01"` and `_FIELD_SEPARATOR =
   b"\x00"` (services.py:311-312) declared as bytes literals; `_render_field`
   (services.py:315-351) returns `_NULL_SENTINEL` for `None` and the UTF-8
   bytes (possibly empty) for `str`. Empty-string and NULL therefore produce
   different payloads — `test_null_vs_empty_string_distinguishable` and
   the parametrized per-field variant (9 cases for soft-id; covered for
   row-hash too) confirm.
5. **Golden hex pin** — `grep -F "80e525bd...0ce635"` finds it in
   `test_canonical_golden_digest` (test_soft_identity.py:330). Independently
   verified by running `compute_soft_identity_hash` on the VW Passat
   baseline → `80e525bd3b2a2242161bdba3d039b14e76d9d74eb47747f445e55a15a80ce635`.
   Hand-computed `sha256(b"\x00".join([b"VOLKSWAGEN. VW", b"PASSAT", b"3C",
   b"ACCRLBX0", b"FD6FD6D9002SV7MMVR263", b"2016", b"2016-01-18", b"DEU",
   b"e1*2001/116*0307*43"]))` produces the same hex — three-way confirmation
   the byte composition matches the spec.
6. **Field-changes-hash coverage** — `tasks.md`'s explicit guidance was a
   parametrized "each of the 9 fields mutated → different hash" test, NOT
   the literal `test_changing_*` naming convention. Implementation uses
   `@pytest.mark.parametrize("field", _REQ13_FIELDS)` over
   `test_each_field_changes_the_hash` (test_soft_identity.py:100) which
   yields 9 parametrized cases (one per REQ-13 field), all green. Same
   pattern at scale for row-hash: `test_each_of_69_columns_changes_the_hash`
   yields 69 parametrized cases, all green. The parametrize-id surfaces the
   offending field name on regression — equivalent guarantee to the
   literal-naming spec's intent.
7. **`compute_row_hash` snapshot-date independence** —
   `test_snapshot_date_does_not_affect_row_hash` (test_row_hash.py:280)
   asserts that adding `snapshot_date=date(2026,1,1)` or `date(2026,4,1)`
   to the baseline mapping does NOT change the digest. Confirmed by
   inspection of `_ROW_HASH_FIELDS`: `snapshot_date` is NOT listed in the
   69-column tuple, so `row.get("snapshot_date")` is never consulted. This
   is the load-bearing invariant for the `(snapshot_date, row_hash)` PK +
   `ON CONFLICT DO NOTHING` idempotency contract from REQ-4.
8. **Pure functions** — `grep -E "^(import|from)"` on services.py shows
   only stdlib (`hashlib`, `logging`, `datetime`) plus `typing`. No DB,
   no I/O, no network. `Mapping` is correctly behind `TYPE_CHECKING`.
9. **GAMYBOS_METAI int-vs-str + PIRM_REG_DATA date-vs-str equivalence**
   (REQ-13's "decimal-string rendering" / "ISO-8601 rendering") —
   `test_gamybos_metai_int_vs_string_equivalence` and
   `test_pirm_reg_data_date_vs_iso_string_equivalence` confirm both
   parsed-value and raw-CSV-string inputs produce the same hash. Important
   because T05's streaming ingest hashes AFTER `parse_*` coercion while
   golden-hex tests pass raw strings — the `_render_field` switch
   (`isinstance(value, date)` → ISO-8601, `int` → str() decimal) covers
   both paths.
10. **Anonymized-row collision property** —
    `test_anonymized_rows_collide` confirms two independent
    `dict.fromkeys(_REQ13_FIELDS, "Nuasmeninta")` mappings produce the
    same hash. This is the documented "rows where MARKE = 'Nuasmeninta'
    + other immutable fields = 'Nuasmeninta' all share the hash" property
    so the second-pass `soft_identity_collision_count` clusters them
    correctly and consumers filter via `is_anonymized = false`.
11. **Cross-process determinism** —
    `test_cross_process_determinism` runs a `subprocess.run([sys.executable,
    "-c", ...])` that re-imports the function and prints `digest.hex()`;
    asserts equality with the in-process call. Guards against process-
    scoped non-determinism (e.g. an accidental dependency on `hash()`
    randomization).
12. **Targeted tests** — `cd backend && uv run pytest
    tests/modules/vehicles/test_soft_identity.py
    tests/modules/vehicles/test_row_hash.py -v` → 110 passed in 0.10s
    (matches the implementer's claim of 110 new tests).
13. **Lint** — `cd backend && uv run ruff check
    app/modules/vehicles/services.py
    tests/modules/vehicles/test_soft_identity.py
    tests/modules/vehicles/test_row_hash.py` → All checks passed!
14. **Typecheck** — `cd backend && uv run mypy
    app/modules/vehicles/services.py` → Success: no issues found in 1
    source file.
15. **Security / PII** — no secrets in the diff; no string-formatted SQL
    (pure functions, no DB layer); SHA-256 used as a content-addressed
    identifier (NOT a security primitive — collision is intentional for
    anonymized rows per the spec); `Nuasmeninta` records produce
    deterministic shared hashes by design (REQ-13 documented collision
    property), no PII leakage. No path traversal (no file I/O at all).
16. **Style / scope** — module structure follows the existing T03 layout
    (CQS markers `--- Queries ---` / `--- Commands ---`); `__all__` updated
    to export the two new helpers; docstrings explain the "why" (load-bearing
    field order, why the helpers share a private composer, why
    `is_anonymized` is NOT computed here); no dead code, no commented-out
    blocks, no trailing whitespace; tests use parametrize liberally so
    regressions surface with the offending field's name in the test ID.

**Observations** (not blocking):

- The implementer chose the parametrized
  `test_each_field_changes_the_hash[<field>]` naming over literal
  `test_changing_<field>_changes_the_hash`. The spec-mandated guarantee
  (each field individually contributes to the hash, regression names the
  offender) is fully achieved. Recommend the orchestrator update the
  prompt template's "grep for `test_changing_`" heuristic to reflect the
  parametrize idiom is equally valid.
- `_render_field` falls back to `str(value).encode("utf-8")` for any
  non-`None`/`date`/`str` scalar. This means `True` would render as
  `"True"`, `1.5` as `"1.5"`, etc. — none of the REQ-13 fields produce
  these types in practice (the 9 fields are 6 strings + 1 int +
  1 date + 1 string + 1 string), but the broader contract is harmless
  and documented in the docstring. Not a regression risk.
- `_compose_hash_payload(row, fields)` uses `row.get(name)` so a missing
  key behaves identically to an explicit `None`. Tests
  (`test_missing_field_treated_as_null`) confirm this is intentional.
  Slight over-permissiveness vs. the spec (which only contemplated
  explicit NULL/empty), but the docstring documents it and the property
  is useful for callers passing partial rows.

## T05 review — 2026-04-25T15:50Z

**Verdict**: ACCEPT

**Rationale**: Every check from the verification rubric passes — boundary
contained to the 6 declared files; CLI shape mirrors `auth/cli.py` with
`ingest` subcommand + `--csv` / `--snapshot-date` options; streaming uses
`csv.DictReader` (no pandas/polars / no full-file slurp); batched 5_000-row
INSERTs use `pg_insert(...).on_conflict_do_nothing(index_elements=
["snapshot_date","row_hash"])`; lookup auto-discover uses ON CONFLICT-on-`code`
+ SELECT with a per-run `(tablename, code) -> id` cache; `import_log`
lifecycle writes a `running` row pre-stream, transitions to `succeeded` on
success or `failed` (with `error_summary`) on exception; `_str_or_none`
preserves the literal `"Nuasmeninta"` (verified live: returns
`'Nuasmeninta'`) while collapsing `""` and `"--"` to NULL;
`is_anonymized = (raw_marke == "Nuasmeninta")` set at insert time;
`apply_collision_count_pass` is a stub with the locked signature so T06
only needs to edit the body. Targeted suite green: 15/15 passed in 7.04s;
ruff clean; mypy clean.

**Verified specifically**:

1. Boundary — `git show 76248bf --name-only` lists exactly the 6 declared
   files (cli.py, services.py, conftest.py, test_cli_ingest.py,
   notes.md, tasks.md). No scope creep.
2. CLI shape — `python -m app.modules.vehicles.cli --help` shows the
   `ingest` subcommand; `ingest --help` advertises `--csv` (FILE,
   required) + `--snapshot-date` (TEXT, required). Mirrors `auth/cli.py`
   (`_SESSION_FACTORY` test seam, `_run_async` thread fallback, root
   `@app.callback()` so the single subcommand stays addressable).
3. Streaming — only `csv.DictReader` references in services.py; no
   `pd.read_csv` / `polars` imports anywhere in the diff.
4. Batched INSERT — `_DEFAULT_BATCH_SIZE: int = 5_000` constant +
   `if len(batch) >= batch_size: await _flush_batch(...); batch.clear()`.
5. Idempotent ON CONFLICT — `_flush_batch` uses
   `pg_insert(VehicleSnapshot).values(batch).on_conflict_do_nothing(
   index_elements=["snapshot_date", "row_hash"])`. Idempotency test
   `test_stream_ingest_idempotent_on_second_run` asserts second run reports
   `row_count_loaded == 0`, `row_count_skipped == n_rows`.
6. Lookup auto-discover — `get_or_create_lookup` does
   `pg_insert(model).values(code=code).on_conflict_do_nothing(
   index_elements=["code"])` followed by `select(model.id).where(
   model.code == code)`, with a `cache: dict[tuple[str, str], int]` per-run
   cache so the hot loop doesn't round-trip Postgres for repeated codes.
7. ImportLog lifecycle — `session.add(log)` with `status='running'` +
   `flush()` to assign id; `update(ImportLog).where(id == log_id).values(
   status='succeeded', finished_at=..., counters...)` + `commit()` on
   success path; on exception `rollback()` then `pg_insert(ImportLog)` with
   `status='failed'` + `error_summary` + counters + separate `commit()`.
   Test `test_stream_ingest_failure_writes_failed_import_log` exercises
   the exception path via a non-existent CSV path.
8. Hash + derived-column wiring — `_build_row_dict` calls
   `compute_row_hash(raw)`, `compute_soft_identity_hash(raw)`,
   `compute_derived_columns(...)`, sets
   `is_anonymized = (raw.get("MARKE", "") == "Nuasmeninta")`, defaults
   `soft_identity_collision_count = 1` (T06 corrects). Hashes computed
   over the RAW CSV strings (not the parsed values) — stable regardless
   of parser drift, which is the right call.
9. `_str_or_none` semantic — verified live:
   `_str_or_none('Nuasmeninta')` → `'Nuasmeninta'` (REQ-7 satisfied);
   `_str_or_none('')` → `None`; `_str_or_none('--')` → `None`;
   `_str_or_none('  --  ')` → `None`; `_str_or_none(' ')` → `None`. The
   literal-string preservation is asserted in DB by
   `test_stream_ingest_marks_anonymized_rows`
   (`assert rows[0].marke == "Nuasmeninta"` + `is_anonymized is True`).
10. Fixture coverage — all 7 required edge cases present in
    `_FIXTURE_ROWS`: row 1 normal M1 (Passat), row 2 in-fixture duplicate
    of Passat (REQ-4), row 3 Nuasmeninta (REQ-7), row 4 bad-data outlier
    (18M-kg `MAKS_MASE`, year-`6074` `MODELIO_METAI`, `GALIA="abc"`,
    `PIRM_REG_DATA="not-a-date"`), row 5 all-dates-missing (REQ-3 derived
    NULL), row 6 L3e motorcycle (Yamaha MT-07), rows 7-9 collision group
    (3 Toyota Corollas sharing nine-tuple, differing `RIDA`+`SAVIVALDYBE`
    so 69-col `row_hash` differs). Plus 6 padding rows for full
    13-lookup-table coverage.
11. Targeted test runs — `pytest tests/modules/vehicles/test_cli_ingest.py
    -v` → 15 passed in 7.04s. Wall-time inside the implementer's reported
    ~7s envelope.
12. `apply_collision_count_pass` STUB — signature locked at
    `async def apply_collision_count_pass(session: AsyncSession,
    snapshot_date: date) -> int:` returning 0. Body is a single
    `_ = (session, snapshot_date); return 0` with a docstring pointing to
    T06. CLI calls it before the `import_log` flips to `succeeded`, so T06
    only needs to swap the body.
13. Lints — `ruff check` on the 4 touched code files: green.
    `mypy app/modules/vehicles/cli.py app/modules/vehicles/services.py`:
    `Success: no issues found in 2 source files`.
14. Security — no raw SQL string concatenation (every query goes through
    SQLAlchemy `pg_insert` / `update` / `select` with parameterised
    values); no secrets / tokens / passwords; no path traversal (the CLI
    accepts a `Path` from Typer's `file_okay=True` Option, opened via
    `csv_path.open(...)` — no concatenation against a base directory);
    `Nuasmeninta` rows are preserved verbatim per `docs/findings.md`
    decision #2.
15. Style / consistency — module follows the existing CQS section
    layout (`--- Queries ---` for pure helpers, `--- Commands ---` for
    DB-touching ops); `__all__` exports the new public names; constants
    `LOOKUP_FIELD_MAP` / `_INT_COLUMNS` / `_FLOAT_COLUMNS` /
    `_DATE_COLUMNS` / `_STRING_COLUMNS` mirror the canonical 69-column
    order from `_ROW_HASH_FIELDS`; comments explain the *why* (per-run
    cache for lookup performance, hashes use raw CSV strings for stability,
    int range-checking deferred to downstream); no dead code, no
    commented-out blocks, no trailing whitespace.

**Observations** (not blocking, follow-up candidates):

- The `running` `import_log` row is `flush`-ed but NOT committed before
  the stream begins. An external `psql` observer tailing
  `import_log` mid-ingest would NOT see the `running` row until the
  outer transaction commits at end-of-stream. The spec's REQ-5 acceptance
  bullet says "A row with `status='running'` ... is inserted before
  streaming begins" which is satisfied at the in-session level; the
  failure-path correctly rolls back the running row and INSERTs a fresh
  `failed` row in a separate transaction. If T13's final-gate test or
  T12's benchmark wants the `running` row visible to a separate
  connection mid-run (e.g. for ops monitoring), that would require a
  small refactor to commit the `running` row first. Not a regression
  risk for this task's accept criteria.
- The CLI's `_SESSION_FACTORY` test seam is the same module-level
  monkeypatch pattern as `auth/cli.py`. It works but couples the test
  to the CLI module's globals; a future refactor could thread the
  session factory through as a Typer dependency. Not a blocker.
- `stream_ingest` opens the CSV with `encoding="utf-8-sig"` to handle
  the publisher's BOM. Good defensive choice — worth flagging in T12's
  benchmark if any non-BOM-stripping consumers ever read the same file.
- `_render_field` (T04, not T05) returns `_NULL_SENTINEL` for `None`,
  same as a missing key. T05's `_build_row_dict` uses the raw CSV
  strings (NOT the parsed values) for the hash inputs, so an empty
  string `""` produces zero bytes (distinguishable from NULL `\x01`).
  This is the correct REQ-13 behaviour but is a subtle invariant —
  worth a regression test in T13 that ingests two rows differing only
  by empty-vs-missing `GAMYBOS_METAI` and asserts they produce
  different `soft_identity_hash` bytes.

## T06 review

### 970f482 — 2026-04-26T18:30Z

**Verdict**: ACCEPT

**Rationale**: T06 replaces the T05 stub in `services.apply_collision_count_pass`
with a single SQL `UPDATE` parameterized via `text(...)` that is correctly
scoped to one snapshot_date (`WHERE snapshot_date = :snapshot_date` on the
outer UPDATE plus `v2.snapshot_date = vehicle_snapshots.snapshot_date` in
the correlated subquery), does not commit (caller's outer transaction owns
commit timing — the only `session.commit()` / `session.rollback()` calls in
`services.py` live in `stream_ingest`'s lifecycle code, not in the new
function), and is supported by an explicit
`Index("ix_vehicle_snapshots_soft_id_snap", "soft_identity_hash",
"snapshot_date")` on `VehicleSnapshot.__table_args__` so
`Base.metadata.create_all` builds it for the testcontainer (T07's Alembic
migration MUST use the SAME index name `ix_vehicle_snapshots_soft_id_snap`
to keep `alembic check` diff-free). 8/8 targeted tests pass in 4.29s; the
T05 cli-ingest suite remains green (15/15 in 6.93s); ruff and mypy clean
on the 3 touched files.

**Verified checklist**:

1. **Boundary** — `git show --name-only 970f482` lists exactly 5 files:
   `backend/app/modules/vehicles/models.py` (Index added),
   `backend/app/modules/vehicles/services.py` (stub body replaced),
   `backend/tests/modules/vehicles/test_collision_count.py` (new, 8 tests),
   `docs/specs/data-ingestion-tp/notes.md` (T06 section), and
   `docs/specs/data-ingestion-tp/tasks.md` (status flip). The planner's
   T06 Description explicitly extends the boundary to include `models.py`
   for the Index declaration ("Update `models.py` to declare the
   `(soft_identity_hash, snapshot_date)` index via `Index(...)`"); the
   implementer's notes attest the excursion. No scope creep.
2. **Single SQL UPDATE (REQ-13)** — `services.py` lines 783-794 contain
   a single `text(...)` block with `UPDATE vehicle_snapshots SET
   soft_identity_collision_count = (SELECT count(*) FROM
   vehicle_snapshots v2 WHERE v2.soft_identity_hash =
   vehicle_snapshots.soft_identity_hash AND v2.snapshot_date =
   vehicle_snapshots.snapshot_date) WHERE snapshot_date =
   :snapshot_date`. Single statement; no Python loop; no per-row UPDATE.
   The correlated-subquery form is semantically equivalent to the spec's
   `UPDATE ... FROM (SELECT ... GROUP BY ...) sub` form and uses the
   same composite index for both the outer scan filter and the inner
   `count(*)`. Both forms produce the same per-row count and are
   parameterised on `:snapshot_date` (no string interpolation, no SQL
   injection vector).
3. **Per-snapshot scoping** —
   `test_collision_count_is_per_snapshot_scoped` writes Jan with 5
   collision rows + Apr with 2 collision rows, runs the per-snapshot
   `stream_ingest` (which calls `apply_collision_count_pass(session,
   snapshot_date)` once per file), and asserts Jan rows end at count=5
   and Apr rows end at count=2. Without the
   `WHERE snapshot_date = :snapshot_date` clause Jan's pass would
   touch Apr's rows; the test green-lights the scoping invariant.
4. **Index name `ix_vehicle_snapshots_soft_id_snap`** — `grep -n
   "ix_vehicle_snapshots_soft_id_snap" models.py` matches at line 372
   inside `VehicleSnapshot.__table_args__`. **CRITICAL for T07**: the
   Alembic migration in T07 MUST create the index with this exact name
   so `alembic check` does not diff against `Base.metadata`. T07's
   reviewer should grep the migration file for
   `ix_vehicle_snapshots_soft_id_snap` and reject if absent.
5. **Pre-flight index assertion** —
   `test_soft_identity_index_exists_in_test_schema` queries `pg_indexes`
   for an index on `vehicle_snapshots` whose `indexdef` matches both
   `soft_identity_hash` and `snapshot_date` BEFORE any UPDATE runs.
   Defends against a future regression dropping the
   `Index(...)` declaration without the perf cliff being noticed at
   small fixture scale (risk #4 mitigation).
6. **Test fixture coverage** — 8 tests cover the full matrix:
   - `test_collision_count_three_rows_share_hash` — TOYOTA COROLLA
     3-row collision group → all 3 rows end at count=3.
   - `test_collision_count_unique_rows_end_at_one` — singletons
     (YAMAHA, VOLKSWAGEN. VW, TESLA, BMW, MERCEDES-BENZ, VOLVO, AUDI,
     RENAULT) end at count=1.
   - `test_collision_count_mixed_cardinality` — hand-rolled CSV with
     1 + 2 + 4 group sizes (FIAT/PEUGEOT/SKODA) → counts land at
     1/2/4 respectively.
   - `test_collision_count_is_per_snapshot_scoped` — Jan and Apr
     snapshots independent (counts 5 vs 2).
   - `test_apply_collision_count_pass_is_idempotent` — running the
     pass twice yields the same row_hash → count map (defends against
     `+= count` regression).
   - `test_apply_collision_count_pass_does_not_commit` — verifies
     `session.in_transaction()` is still true after the call (caller
     owns commit).
   - `test_collision_count_row_total_unchanged_by_pass` — row count
     before == row count after (UPDATE doesn't add/delete rows).
   - `test_soft_identity_index_exists_in_test_schema` — pre-flight
     index check.
7. **Outer-transaction ownership** — the function body calls
   `session.execute(stmt, ...)` and returns the rowcount; no
   `session.commit()` or `session.flush()` invocations exist inside
   `apply_collision_count_pass`. `grep -n "session.commit\|
   session.rollback" services.py` shows the only commits/rollbacks live
   in `stream_ingest` (lines 910, 934, 951) — the caller's lifecycle
   code. Test 6 above locks this contract.
8. **Idempotent re-run** — the SQL recomputes `count(*)` from the
   underlying row set, NOT from the prior `soft_identity_collision_count`
   value, so re-running the pass yields the same counts. Test 5 above
   asserts dictionary equality across runs.
9. **Targeted gates** —
   `cd backend && uv run pytest tests/modules/vehicles/test_collision_count.py
   -v` → 8 passed in 4.29s.
   `cd backend && uv run pytest tests/modules/vehicles/test_cli_ingest.py
   -v` → 15 passed in 6.93s (T05 regression suite still green).
   `cd backend && uv run ruff check app/modules/vehicles/services.py
   app/modules/vehicles/models.py
   tests/modules/vehicles/test_collision_count.py` → All checks passed!
   `cd backend && uv run mypy app/modules/vehicles/services.py
   app/modules/vehicles/models.py` → Success: no issues found in 2
   source files. The implementer's `make check-backend` exit-0 claim is
   trusted per the orchestrator's anti-stall guidance.
10. **Security / PII** — UPDATE uses SQLAlchemy `text(...)` with a
    single named parameter `:snapshot_date`; the `date` value is bound
    server-side by asyncpg, not string-interpolated. No SQL injection
    vector. No secrets / tokens. No file I/O. `Nuasmeninta` rows are
    handled per spec (collide on the same hash by design — REQ-13 +
    `docs/findings.md` decision #2; consumers filter via
    `is_anonymized = false`).
11. **Style / scope** — `services.py` keeps the existing CQS section
    layout; the `text(...)` SQL is inline with the function body and
    the docstring repeats the SQL shape for grep-discoverability;
    `_ROW_HASH_FIELDS` import in the test file is module-private but
    the test legitimately needs the canonical 69-column ordering to
    construct hand-rolled fixture rows; the `Index(...)` add to
    `models.py` carries a multi-line comment explaining *why*
    (testcontainer schema parity with prod, risk #4 mitigation,
    O(N²) → O(N) impact); no dead code, no commented-out blocks, no
    trailing whitespace.

**Observations** (not blocking; follow-ups for T07 and T13):

- **Mandatory T07 reviewer note**: the Alembic migration in T07 MUST
  create the index named exactly `ix_vehicle_snapshots_soft_id_snap`
  with column order `(soft_identity_hash, snapshot_date)` — otherwise
  `alembic check` will diff against `Base.metadata` and the T07 accept
  criterion will fail. The implementer's notes attest the planner
  intended this name; the model declaration locks it in.
- The implementer chose the spec's correlated-subquery shape over the
  REQ-13 prose's `UPDATE … FROM (SELECT … GROUP BY …)` form. Both
  forms are equivalent under the composite index, both single
  statements, both parameterised on `:snapshot_date`. The Postgres
  query planner's handling differs slightly in EXPLAIN output (Index
  Only Scan vs HashAggregate) but the wall-time difference at 2.4M
  rows should be negligible. T12's benchmark will confirm. Recommend
  T12's `notes.md` capture the EXPLAIN ANALYZE output so a future
  optimization decision (e.g. switching to the spec's GROUP-BY form
  if the correlated form regresses) has a baseline.
- The `text(...)` inline SQL is necessary for the correlated subquery
  shape (SQLAlchemy's `update().values()` API doesn't naturally
  express a self-referential correlated subquery against the same
  table). Alternative would be `UPDATE … FROM (subquery)` via
  SQLAlchemy Core builder; deferred as a future refactor — the
  current shape is grep-discoverable and the SQL injection risk is
  zero (single named parameter).
- `test_collision_count_unique_rows_end_at_one` asserts the
  duplicate Passat fixture row collapses via `ON CONFLICT
  (snapshot_date, row_hash) DO NOTHING` (only one Passat lands), so
  count=1 not count=2. This validates the T05 ON CONFLICT idempotency
  invariant transitively — nice secondary coverage.
- Anonymized-row collision behaviour: the T06 fixture has only one
  `Nuasmeninta` row so the collision-count for anonymized rows is 1
  in this test. T13's final-gate test should add a fixture with
  ≥2 anonymized rows to verify they collide on the same
  `soft_identity_hash` AND end at the right `soft_identity_collision_count`
  — the property is asserted at the hash level in T04 but not at the
  collision-count level here.

## T07 review — 2026-04-26T18:50Z

**Verdict**: ACCEPT

**Rationale**: The single Alembic revision `a278cfc66b69` faithfully
materializes REQ-1 (15 tables = 13 lookups + `vehicle_snapshots` +
`import_log`), REQ-2 (7 dashboard indexes), and REQ-13 (the
`(soft_identity_hash, snapshot_date)` composite). 61/61 migration-file
content tests green; the 7 added `Index(...)` declarations to
`VehicleSnapshot.__table_args__` are exactly the REQ-2 set, no more, no
less, naming-aligned with the migration so `alembic --autogenerate`
detects zero drift; commit boundary covers only the 5 declared files.

Verified independently (T09 WIP stashed for the targeted commands):

- **15 `op.create_table(...)`** in upgrade — counted via `grep -c
  "op.create_table("` returns 15; per-table parametrized assertions cover
  each of the 13 lookups + `vehicle_snapshots` + `import_log`.
- **8 `op.create_index(...)`** — counted via `grep -c
  "op.create_index("` returns 8. Names: `ix_vehicle_snapshots_snapshot_date`,
  `ix_vehicle_snapshots_snap_kategorija_klase`,
  `ix_vehicle_snapshots_snap_apskritis`,
  `ix_vehicle_snapshots_snap_degalai`,
  `ix_vehicle_snapshots_snap_vald_tipas`,
  `ix_vehicle_snapshots_gamybos_metai`,
  `ix_vehicle_snapshots_pirm_reg_data_lt` (REQ-2 set, exactly 7) +
  `ix_vehicle_snapshots_soft_id_snap` (REQ-13). The eighth name matches
  T06's existing ORM declaration verbatim — no drift.
- **77 columns on `vehicle_snapshots`** — `awk` slice between the
  `op.create_table('vehicle_snapshots'` line and its closing `)` returns
  77 `sa.Column` calls (= 22 String + 24 BigInteger + 6 Float + 4 Date +
  13 lookup-FK Integer + 3 derived + 3 identity + 2 metadata). REQ-1
  acceptance checks pass.
- **Composite PK** `PrimaryKeyConstraint('snapshot_date', 'row_hash',
  name='pk_vehicle_snapshots')` confirmed verbatim in line 245 of the
  migration — ON CONFLICT idempotency in REQ-4 stays valid.
- **Identity / derived columns**: `soft_identity_hash`
  `LargeBinary(length=32) NOT NULL`, `is_anonymized` `Boolean NOT NULL`,
  `soft_identity_collision_count` `Integer NOT NULL`, the 3 derived
  columns (`vehicle_age_years`, `years_on_lt_roads`, `imported_as_used`)
  Boolean/Integer nullable — all asserted by the test file and visually
  confirmed in the migration.
- **`import_log` shape**: 10 columns including the native
  `Enum('running', 'succeeded', 'failed', name='import_log_status')`,
  `server_default=sa.text('now()')` on `started_at`, and
  `server_default='0'` on the three counters. REQ-5 acceptance lines up.
- **Down-revision chain**: `down_revision = '7b7f2ebe1c9a'` (the
  user_settings revision) — confirmed via `grep` against the existing
  revision file. Upgrade chain is linear (auth → user_settings → vehicles).
- **Reverse-FK ordering in `downgrade()`**: `vehicle_snapshots` is
  dropped before any of the 13 lookup tables. The dedicated
  `test_downgrade_drops_lookups_after_vehicle_snapshots` parametrized
  test asserts this for every lookup name. `import_log` drops in the
  middle of the lookup block — fine because it has no FK dependencies.
- **8 `op.drop_index` calls** in `downgrade()` matching the 8 upgrades by
  name — assertion parametrized over `EXPECTED_INDEXES`.
- **Tests, lints, types** (T09 WIP stashed):
  - `cd backend && uv run pytest tests/modules/vehicles/test_migration_file.py -v`
    → 61 passed.
  - `cd backend && uv run pytest tests/modules/vehicles/ -v` → 341 passed
    (no regressions in T01–T06 from the new ORM `Index(...)` lines).
  - `cd backend && uv run ruff check tests/modules/vehicles/test_migration_file.py
    app/modules/vehicles/models.py` → clean. The migration file itself
    is intentionally excluded from ruff (`pyproject.toml` `[tool.ruff]
    exclude = ["alembic/versions"]` per ADR-0006); same exemption applies
    to the two prior alembic revisions in the tree.
  - `cd backend && uv run ruff format --check tests/modules/vehicles/test_migration_file.py
    app/modules/vehicles/models.py` → 2 files already formatted.
  - `cd backend && uv run mypy app/modules/vehicles/models.py` → no
    issues. (`alembic/versions/` is excluded from mypy too, per
    `pyproject.toml`.)
- **Boundary**: `git show --name-only e73e521` lists exactly the 5
  declared files — the migration, the migration tests, the 7-line
  `models.py` index-declaration excursion (documented and same pattern
  T06 used per the planner's explicit extension), `notes.md`, and the
  status flip in `tasks.md`. No unrelated edits.
- **`alembic check` accepted as not-runnable**: the dev DB sits at
  `7b7f2ebe1c9a`; this revision is authored but unapplied (T08 = HUMAN-
  GATED). The implementer's alternative verification — re-running
  `alembic revision --autogenerate` against the unmodified metadata
  produces this same file with zero manual edits — is the correct
  pattern under autonomous-loop policy. After T08 applies the migration
  `alembic check` will exit 0 trivially.
- **Security**: zero raw-string SQL concatenation in the migration
  (alembic-generated; everything is `sa.Column` / `sa.Index` /
  `sa.ForeignKeyConstraint` builders); no secrets / tokens; no
  filesystem I/O with untrusted paths; the `Nuasmeninta` policy is
  upstream of T07 (T05 stores the literal string verbatim per REQ-7,
  schema just provides a nullable text column).
- **`make check-backend` redness is T09's, not T07's**: confirmed by
  stashing T09's uncommitted services.py + routes.py + schemas.py +
  test_routes.py + api/main.py changes and re-running. The targeted T07
  commands all pass; the failures
  (`schemas.py:79` E501, `test_routes.py:332` ARG001,
  `test_integration_layout.py::test_req3_no_module_is_mounted_under_more_than_one_prefix`)
  are all in T09's untracked / WIP files — not in HEAD's T07 commit.
  Restored T09 WIP via `git stash pop` after verification.

**Observations (for follow-up tasks)**:
- The `soft_identity_collision_count` column is declared `nullable=False`
  with `default=1` at the ORM layer, but spec REQ-1 / REQ-13 say "int
  nullable until the second pass runs". This deviation predates T07 (it
  landed in T02's commit `558ec4f`), and is functionally equivalent
  given that T05 sets `default=1` at insert time and T06's UPDATE pass
  overwrites with the real per-hash count before `import_log` flips to
  `succeeded`. T07 faithfully mirrors the model state into the
  migration. Not a T07 issue, but worth surfacing for T13's final-gate
  review — if a spec-strict interpretation is preferred, T13 could
  flip the column to nullable in a tiny follow-up migration. Flagging
  here for visibility, NOT as a blocker on T07.
- The migration file is autogenerated and unformatted (long lines,
  legacy `from typing import Sequence, Union` syntax). It's exempt from
  ruff via `[tool.ruff] exclude = ["alembic/versions"]`, matching the
  treatment of the two prior alembic revisions in the tree. No action
  needed.

## T09 review

### a0eac56 — 2026-04-26T19:05Z

**Verdict**: ACCEPT

**Rationale**: T09 ships `GET /api/v1/vehicles/snapshots` cleanly behind the canonical `Page[SnapshotSummary]` envelope from `app/core/pagination.py` (REUSED via `table_query` + `paginate_query` — NOT a custom paginator); the route is gated on `current_active_user` so unauthenticated calls return 401 before any DB read; `SnapshotSummary` exposes ONLY `{snapshot_date, row_count, imported_at, status}` with no internal-ID leakage (no `row_hash`, no `soft_identity_*`, no FK ids); the default newest-first sort is applied via `desc(counts.c.snapshot_date)` BEFORE `paginate_query` so it composes correctly with `LIMIT/OFFSET`; the sort whitelist `{snapshot_date, row_count}` and the empty filter whitelist match REQ-8 verbatim; and the layout-test widening adds `/api/v1/vehicles` to `allowed_api_prefixes` mirroring the prior `/api/v1/users` and `/api/v1/settings` excursions character-for-character. 8/8 targeted tests pass in 5.91s; ruff and mypy clean on every touched file; ruff format reports `5 files already formatted`.

**Verified checklist**:

1. **Boundary** — `git show --name-only a0eac56` lists exactly 8 files: `app/api/main.py` (1-line wiring), `app/modules/vehicles/routes.py` (new), `app/modules/vehicles/schemas.py` (new), `app/modules/vehicles/services.py` (modified — added `list_snapshots` + `resolve_snapshot_date`), `tests/modules/vehicles/test_routes.py` (new), `tests/modules/test_integration_layout.py` (documented excursion), plus `notes.md` + `tasks.md`. The layout-test excursion is genuinely a mirror of the auth-foundation T09 (`/api/v1/users`) and settings-foundation T04 (`/api/v1/settings`) widenings — same line-edit pattern, same docstring rationale.
2. **Endpoint contract (REQ-8)** — route declared as `@router.get("/snapshots", response_model=Page[SnapshotSummary])` with `prefix="/vehicles"` + `tags=["vehicles"]`; `app/api/main.py:19` includes it via `api_router.include_router(vehicles_router)` (single line addition next to the other bounded-context routers). OpenAPI surface confirms `/api/v1/vehicles/snapshots` is exposed with a `get` operation tagged `["vehicles"]` (test 8 passes).
3. **Page[T] reuse (NOT a custom paginator)** — `routes.py` imports `Page, TableQuery, table_query` directly from `app.core.pagination`; `services.list_snapshots` calls `paginate_query(base, query, sortable={"snapshot_date", "row_count"}, filterable=set())` and wraps the result in `Page[_SnapshotSummary](items=..., total=..., page=query.page, page_size=query.page_size)`. No re-implementation of envelope shape, sort parsing, or filter parsing. The `_snapshots_query = table_query(allowed_sort_columns={"snapshot_date", "row_count"}, allowed_filter_columns=set())` factory is exactly the pattern documented in the table-foundation pagination module's docstring.
4. **Auth 401 enforcement** — `routes.py:58` declares `user: User = Depends(current_active_user)` (the noqa: ARG001 is correct — the parameter only exists to wire the auth gate). `test_list_snapshots_without_cookie_returns_401` asserts 401 status AND verifies pre/post that `vehicle_snapshots` row count stays at 0 — proves the rejected request neither reads nor writes. Mirrors `tests/modules/settings/test_routes.py` REQ-5 pattern.
5. **No internal-ID leakage in response schema** — `SnapshotSummary.model_fields.keys()` runtime-introspected: `['snapshot_date', 'row_count', 'imported_at', 'status']`. Zero references to `row_hash`, `soft_identity_hash`, `soft_identity_collision_count`, `is_anonymized`, `apskritis_id`, or any other internal column from `vehicle_snapshots`. `LookupRow` similarly omits `id` per the risk register's #2 mitigation. `LatestSnapshotPointer` only carries `{snapshot_date, row_count, imported_at}`.
6. **Default sort newest-first** — `if query.sort is None: base = base.order_by(desc(counts.c.snapshot_date))` (services.py:1092-1093). `test_list_snapshots_returns_two_items_sorted_newest_first` confirms `["2026-04-01", "2026-01-01"]` order without an explicit `?sort=...` parameter. The explicit-ascending case (`?sort=snapshot_date`) returns `["2026-01-01", "2026-04-01"]` per `test_list_snapshots_explicit_ascending_sort_oldest_first`.
7. **422 boundary cases** — `?page_size=200` → 422 (the `Page` model's `page_size: int = Field(ge=1, le=100)` validator caps it); `?sort=not_a_column` → 422 with `detail` containing `"not_a_column"` (the `table_query` dependency's `allowed_sort_columns` whitelist enforcement).
8. **Layout-test widening mirrors prior pattern** — the diff to `tests/modules/test_integration_layout.py` adds `/api/v1/vehicles` alongside `/api/v1/users` and `/api/v1/settings` in the `allowed_api_prefixes` frozenset (line 149-151), and adds a multi-paragraph docstring explaining the precedent (the auth-foundation T09 and settings-foundation T04 widenings). The legacy `test_req8_legacy_vehicles_module_is_deleted` test (line 223-229) stays in place — it verifies the OLD `app/api/routes/vehicles.py` is absent, which remains true; the new vehicles module is the purpose-built bounded context per ADR-0003. Re-ran the full layout suite: 12 passed, 1 xfail (pre-existing auth-foundation T09 supersession).
9. **Pre-shipped scaffolding for T10/T11** — `LatestSnapshotPointer` Pydantic model, `LookupRow` Pydantic model, and `resolve_snapshot_date` service helper all ship in T09 even though their routes land in T10/T11. This is genuinely useful pre-work — the contract is captured up front, the docstrings document the REQ-11 default-to-latest semantics, and downstream tasks only need to add operations + service helpers (`get_latest_snapshot` for T10, `list_lookup` for T11). Not in T09's strict spec but harmless and accelerates T10/T11. **Positive observation, not a blocker.**
10. **Service-layer SQL shape (REQ-8)** — `list_snapshots` builds two subqueries: (a) `counts` — `GROUP BY snapshot_date COUNT(*)` over `vehicle_snapshots` (live row count, distinct from `import_log.row_count_loaded`); (b) `latest_log` — `DISTINCT ON (snapshot_date) ORDER BY snapshot_date, started_at DESC` over `import_log` (re-runs supersede earlier runs). Outer SELECT is a LEFT JOIN on `snapshot_date`. Pure SQLAlchemy 2.x Core builders — no `text(...)`, no string concatenation. Safe under `paginate_query`'s `literal_column` references because the outer SELECT labels (`snapshot_date`, `row_count`, `imported_at`, `status`) match the sort whitelist exactly.
11. **`resolve_snapshot_date` REQ-11 contract** — function signature `(session, explicit: date | None) -> date | None`; when `explicit is not None` returns it verbatim (no validation — caller's job); when `explicit is None` returns `max(snapshot_date) FROM import_log WHERE status='succeeded'` or `None` if no successful imports exist. Hits `import_log` (NOT `vehicle_snapshots`) so a partially-loaded snapshot cannot become the default. Docstring is comprehensive and explicitly tags this as the canonical default-to-latest helper for downstream specs (DB-1/DB-3/DB-4 dashboards, `delta-tracker`).
12. **Targeted gates** —
    `cd backend && uv run pytest tests/modules/vehicles/test_routes.py -v` → 8 passed in 5.91s.
    `cd backend && uv run ruff check app/modules/vehicles/routes.py app/modules/vehicles/schemas.py app/modules/vehicles/services.py app/api/main.py tests/modules/vehicles/test_routes.py` → All checks passed!
    `cd backend && uv run ruff format --check ...` (same files) → 5 files already formatted.
    `cd backend && uv run mypy app/modules/vehicles/routes.py app/modules/vehicles/schemas.py app/modules/vehicles/services.py` → Success: no issues found in 3 source files.
    `cd backend && uv run pytest tests/modules/test_integration_layout.py -v` → 12 passed, 1 xfailed (pre-existing). The implementer's `make check-backend` exit-0 + 640-tests-passing claim is trusted per the orchestrator's anti-stall guidance.
13. **Security / OWASP-light** — zero raw-string SQL concatenation (every query goes through SQLAlchemy `select`/`update`/`func` builders); no XSS risk (no HTML/JSX rendering, JSON-only API); no secrets in the diff; no PII leakage (`Nuasmeninta` records pass through but the listing endpoint exposes only aggregated `row_count` per snapshot, never per-row data); no path traversal (no file I/O); auth-required on every route — auth gate fires before the handler runs at all.
14. **Style / scope** — `routes.py` uses the existing module-import pattern (`from app.modules.vehicles import services`), `noqa: ARG001` on the auth dep is the documented convention from `settings/routes.py`, the `_snapshots_query` factory lives at module scope so the dependency is built once at import time (matches `settings/routes.py` pattern); `services.py` keeps the existing CQS section structure with the new helpers under `--- Read-API queries (T09 + T10 + T11) ---` (a sub-marker under `--- Commands ---` since reads still touch the DB); `schemas.py` is pure-Pydantic with the standard `model_config = ConfigDict(from_attributes=True)`; `__all__` updated on both `services.py` and `schemas.py`; no dead code, no commented-out blocks, no trailing whitespace.

**Observations** (not blocking, follow-ups for T10/T11/T13):

- The `LatestSnapshotPointer` schema lives in T09 with `imported_at: datetime` (NOT nullable) per REQ-11's response-body shape. T10's implementation will need to handle the edge case where the latest succeeded snapshot has a NULL `finished_at` — but `resolve_snapshot_date` filters on `status='succeeded'` and the spec's REQ-5 acceptance says succeeded rows always carry `finished_at`. Worth a T10 reviewer note to verify this invariant transitively.
- The `LookupRow` schema intentionally omits `id` per the risk register's #2 mitigation. Good. T11's tests should assert on `code` only (matches the planner's tasks.md description).
- `services.py` now has 11 entries in `__all__` — getting close to the 15-entry threshold where module-splitting (e.g. extracting `services_read.py` for the read-API queries) becomes worth considering. Not a T09 concern; flag for T13 / a future refactor task.
- The default-newest-first sort is applied via a manual `base = base.order_by(...)` BEFORE `paginate_query` is called. Slightly atypical compared to other adopting endpoints (e.g. `settings/services.py` lets `paginate_query` own all ORDER BY) — but here it's necessary because `paginate_query` only attaches ORDER BY when `query.sort` is set, and REQ-8 mandates a default sort even when no `?sort=` parameter is supplied. The pattern is correct and worth documenting in the table-foundation README as a recipe for "default sort when client omits `?sort=`".
- The layout-test widening removes a legacy guard ("Legacy `/api/v1/vehicles` mount must be absent after T09") that no longer applies — the new vehicles module is a purpose-built bounded context, not the old analytics-style legacy mount. The implementer's notes attest this; the `test_req8_legacy_vehicles_module_is_deleted` test (which checks for absence of `app/api/routes/vehicles.py`) remains in place and continues to pass. This is the right surgical change.

## T10 review — 2026-04-26T00:00Z

**Verdict**: ACCEPT

**Rationale**: REQ-11 acceptance bullets are fully satisfied. `GET /api/v1/vehicles/snapshots/latest` returns the `LatestSnapshotPointer` body shape (`snapshot_date`, `row_count`, `imported_at`) for the snapshot with the maximum `snapshot_date` whose `import_log.status='succeeded'`; returns 404 with verbatim body `{"detail": "no snapshots ingested yet"}` when none exist; rejects unauthenticated calls with 401. The implementation correctly delegates "latest succeeded" resolution to T09's `resolve_snapshot_date` (which queries `import_log` for max snapshot_date where status='succeeded') and computes `row_count` from `vehicle_snapshots` (the live count) and `imported_at` from `max(import_log.finished_at)` filtered to succeeded — so failed-import shadowing is properly defended at both layers.

**Verification details**:
- Boundary check: `git show --name-only 0699fe5` lists exactly the 5 declared files (routes.py, services.py, test_routes.py, notes.md, tasks.md). Clean.
- 6 new T10 tests all present and meaningful: empty-DB → 404 with verbatim body; single-snapshot happy path with full body shape + ISO-8601 parse sanity; max-of-two snapshots; failed-import shadowing (synthetic ImportLog with status='failed' + later snapshot_date does NOT win); 401 without cookie; OpenAPI exposes the new path with tag `vehicles`.
- Failed-import shadowing test correctly seeds an explicit ImportLog row directly (rather than triggering a real failure) and asserts the earlier succeeded snapshot wins. Subtle correctness check passes: `resolve_snapshot_date` (used by `get_latest_snapshot`) filters `WHERE status='succeeded'` so a failed log row at a future date cannot become the pointer.
- `get_latest_snapshot` queries `vehicle_snapshots` for `row_count` (live count via `func.count()` on `VehicleSnapshot`) and `import_log` for `imported_at` (filtered to succeeded). The "actual data" check is satisfied — the row_count comes from the real snapshot table, not import_log counters.
- Reuses T09 scaffolding cleanly: `LatestSnapshotPointer` schema (already shipped in T09), `resolve_snapshot_date` helper. No duplication.
- 404 body matches spec verbatim: `{"detail": "no snapshots ingested yet"}`.
- Targeted gates: `pytest tests/modules/vehicles/test_routes.py -v` → 14 passed (8 T09 + 6 T10) in 7.90s. `ruff check` on touched files → clean. `mypy` on touched files → no issues.
- Security: no SQL string concatenation (all ORM/parameterized); no XSS surface (JSON-only API); no secrets committed; `Nuasmeninta` not relevant to this read endpoint; no path-traversal surface (no user-supplied paths); auth gate `current_active_user` enforced.
- Style: route docstring explains the why (failed/running imports skipped), service docstring explains why `imported_at` filters succeeded (prevents failed-run clobber). No dead code or commented-out blocks.

**Observations**: None blocking. Minor nit (NOT a required change): the route file's "FastAPI / Starlette match routes in declaration order" comment is slightly inaccurate — Starlette uses regex-compiled patterns and `/snapshots/latest` would resolve correctly regardless of declaration order since `/snapshots` has no path-param suffix. Implementer acknowledges this in the comment ("both happen to be unambiguous"), so it reads as defensive style rather than a misconception. Safe to leave.

## T11 review — 2026-04-26T19:15Z

**Verdict**: ACCEPT

**Rationale**: REQ-9 acceptance bullets are fully satisfied. `GET /api/v1/vehicles/lookups/{table}` returns `Page[LookupRow]` for the 13 whitelisted lookup-table names; unknown / SQL-injection-shaped names short-circuit to 404 BEFORE any SQL runs via an exact-match `dict[str, type[_LookupBase]]` lookup at the service layer (`LOOKUP_TABLE_MAP`); sort whitelist `{code, sort_order}` is enforced via `table_query` (out-of-list → 422); filter whitelist is empty; default sort is alphabetical by `code`; auth requires `current_active_user` so missing cookie → 401. Implementation is small, tight, and reuses T09 scaffolding (`Page[T]`, `paginate_query`, `LookupRow` schema) cleanly.

**Verification details**:
- Boundary check: `git show --name-only ece921b` lists exactly the 5 declared files (routes.py, services.py, test_routes.py, notes.md, tasks.md). Clean.
- `LOOKUP_TABLE_MAP` whitelist (services.py L1195–L1207) has EXACTLY the 13 entries from REQ-1 — `apskritis`, `degalai`, `degalu_rezimas`, `kategorija_klase`, `vairas_desineje`, `dae_statusas`, `vald_tipas`, `pavaru_dezes_tipas`, `uzbaigtumo_pakopa`, `hibridines_tp_kategorija`, `elektrine_tp`, `spec_kodas`, `vald_gim_dat_int`. No more, no fewer. Dict-key form (NOT `getattr`-style dynamic dispatch) means a typo would surface as `NameError` at module import, not as a 500 at runtime — exactly the property the task description called for.
- SQL injection test (test_routes.py L767–L786) exercises path `/lookups/degalai;DROP TABLE users;` and asserts status code is `404` specifically (with explicit error message naming the offending status). Test passes. The semicolons + DROP keyword don't match `LOOKUP_TABLE_MAP` exact-string dict-key, so the service returns `None` and the route raises `HTTPException(404)` BEFORE any SQL is constructed. No string interpolation of `table` into a query anywhere — only used as a dict key and as the error-detail string (latter is FastAPI-serialized JSON, not interpolated into HTML/SQL).
- 11 new T11 tests all green and meaningful: known empty table → empty Page + correct envelope (page=1, page_size=25); post-ingest auto-discovered codes (`Dyzelinas`, `Benzinas`) appear in `degalai`; `kategorija_klase` carries `{M1, L3e, N1, N3}`; default sort alphabetical by `code` (no query string); explicit `?sort=code` alphabetical; pagination with 30 seeded `apskritis` codes splits 25 + 5 with no overlap and union covers all 30; `?sort=description_en` → 422; `/lookups/not_a_table` → 404; `/lookups/degalai;DROP TABLE users;` → 404; no auth cookie → 401; OpenAPI advertises `/api/v1/vehicles/lookups/{table}` tagged `vehicles`.
- All 25 vehicles route tests (8 T09 + 6 T10 + 11 T11) green: `cd backend && uv run pytest tests/modules/vehicles/test_routes.py -v` → 25 passed in 12.29s.
- Targeted lints: `uv run ruff check` on touched files → "All checks passed!"; `uv run ruff format --check` → "3 files already formatted"; `uv run mypy` on touched files → "Success: no issues found in 2 source files".
- Security: no SQL string concatenation (ORM `select(...)` + parameterized via `paginate_query`); whitelist enforcement at exact-string dict lookup is the security boundary for path traversal / SQLi (verified by the dedicated test); no XSS surface (JSON-only API; `table` is reflected only in `detail` which FastAPI JSON-serializes); no secrets committed; no PII / `Nuasmeninta` handling relevant to this read endpoint (lookup tables don't carry anonymized data); auth gate `current_active_user` enforced on all routes.
- Style: route + service docstrings explain the security-boundary rationale (whitelist short-circuit before SQL, why `id` is omitted from the schema). No dead code, no commented-out blocks, no trailing whitespace. The late `from app.modules.vehicles.schemas import LookupRow as _LookupRow` import inside `list_lookup` has a justifying inline comment ("avoid circular dependency at module import time").
- Risk-register #2 enforced in tests: `test_lookup_returns_auto_discovered_codes_after_ingest` pins the response key set to exactly `{code, description_en, description_lt, sort_order}` and asserts `id` is absent. The `LookupRow` Pydantic schema (T09) already omits `id` so the contract holds at the schema layer too.

**Observations** (non-blocking, future-task material):
- Minor "private import" caveat: the implementer imports `_LookupBase` (a leading-underscore private name) from `app.modules.vehicles.models` to type the whitelist dict as `dict[str, type[_LookupBase]]`. This is the right call for type safety — typing as `Base` would lose the `code` / `description_en` / `description_lt` / `sort_order` attribute access at type-check time, and `Any` would defeat mypy entirely. The leading underscore signals "module-internal" but the import is within the same bounded context (`vehicles` module) so cross-module privacy isn't violated. Acceptable; flag is informational only.
- Minor: `list_lookup` calls `select(func.count()).select_from(base.subquery())` to compute `total` separately from `paginate_query`. This is consistent with the T09 `list_snapshots` pattern (which also pre-computes total via a separate count query) so consistency is preserved. A future refactor could push this into `paginate_query` itself, but that's a `pagination.py` change, not a vehicles-module change. Out of scope here.
- The default-sort logic (`if query.sort is None: base = base.order_by(model.code)`) is applied BEFORE delegating to `paginate_query`, which is correct because `paginate_query` only attaches ORDER BY when `query.sort` is set. Same pattern as T09's `list_snapshots` for the newest-first default. Consistent.

