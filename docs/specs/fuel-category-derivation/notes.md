# Implementation notes — fuel-category-derivation

> Appended by implementer / debugger during the autonomous loop. One section
> per task. Risk register seeded at T01 start.

## Risk register (from design.md § "Risks & rollback")

1. **SQL/Python drift** — migration backfill SQL drifts from
   `compute_fuel_category` Python implementation. Mitigation:
   `test_fuel_category_migration.py` (T03) byte-equivalence assertion.
2. **Precedence ordering reversal** — e.g. trailer with `ELEKTRINE_TP=Y`
   misclassified as `electric` if `no_engine` doesn't fire FIRST.
   Mitigation: REQ-6 acceptance demands per-bucket precedence-edge tests;
   T01's parametrized matrix covers each.
3. **Lithuanian collation `ė` quirks** — `petrol_gas` substring match
   against `'Gamtinės_dujos'` (with `ė`) may fail at the SQL `LIKE` layer.
   Mitigation: T03 byte-equivalence test inserts a fixture row with the
   exact code; if SQL diverges swap to `ILIKE` or explicit code list.
4. **Frontend type-rename cascade** — `FuelStatItem` field rename may
   break chart consumers that hard-coded the old field names. Mitigation:
   T06 boundary explicitly includes the chart consumer file(s);
   `make check-frontend` (tsc) catches any missed rename at compile time.
5. **2.33M-row UPDATE perf** — backfill on local Postgres may exceed the
   2-min alarm threshold. Mitigation: this UPDATE only writes two new
   un-indexed columns; T04 records actual wall-time.
6. **`'ice_unspecified'` reads opaquely on chart** — ~1.13M rows in this
   bucket. Mitigation: API response includes `fuel_category_description_en`
   from `_FUEL_CATEGORY_DESCRIPTIONS`; frontend MAY surface it.
7. **Dashboard regression** — fleet-overview's existing by-fuel test
   fixtures populate `DEGALAI` and assert `degalai_code` strings.
   Mitigation: T06 updates assertions to new field names + new bucket
   distribution.

## Attempt log

- T01 attempt 1 — PASS
- T02 attempt 1 — PASS
- T03 attempt 1 — PASS
- T05 attempt 1 — PASS
- T06 attempt 1 — PASS
- T07 attempt 1 — PASS

### T01 notes

- Added `compute_fuel_category(*, kategorija_klase_code, elektrine_tp_code,
  hibridines_tp_kategorija_code, degalai_code, darbinis_turis,
  galia_elektr) -> tuple[FuelCategory, FuelCategorySource | None]` pure
  helper to `backend/app/modules/vehicles/services.py` per the orchestrator
  override's keyword-only signature. Helper sits next to
  `compute_derived_columns` above the `# --- REQ-13 / REQ-3: hash composition`
  marker. Added the `FuelCategory` / `FuelCategorySource` `Literal` aliases
  + `_FUEL_CATEGORY_DESCRIPTIONS: dict[FuelCategory, str]` constant
  (canonical English-prose description per bucket — used by T06).
- Added 33 parametrized tests in `tests/modules/vehicles/test_parsers.py`
  covering 31 precedence-matrix cases + closed-set whitelist membership +
  description-coverage. Matrix exceeds the 16-case target via per-bucket
  positive + edge cases (bucket 1 alone has 7 cases — O1/O2/O3/O4 positives
  + 3 precedence edges). The Lithuanian collation `Gamtinės_dujos`
  positive case is included (case 7d).
- Followed the orchestrator's atomicity override: `_build_row_dict` now
  invokes `compute_fuel_category(...)` but discards the result via
  `_fuel_cat, _fuel_src = ...`. T02 will flip the discards to
  `out["fuel_category"] = ...` after the ORM columns ship. This keeps the
  T01 commit independently revertable (mirrors vehicle-age-fallback T01 →
  T02).
- `make check-backend` GREEN: 818 passed, 1 skipped, 2 xfailed, 1 xpassed.
  All 6 stages pass (ruff check / ruff format --check / mypy / vulture /
  deptry / pytest --cov).
- Surprise: `_str_or_none` is the right way to feed lookup-coded fields
  (KATEGORIJA_KLASE / ELEKTRINE_TP / HIBRIDINES_TP_KATEGORIJA / DEGALAI)
  into the helper from `_build_row_dict` because those are LOOKUP-FK
  columns (resolved via `lookup_ids`), not part of `_STRING_COLUMNS`.
  Reading them from `raw` and applying `_str_or_none` is the same shape
  the lookup-FK path already uses upstream.

### T02 notes

- Added two derived columns to `VehicleSnapshot` adjacent to the
  `vehicle_age_years_source` sibling:
  ```
  fuel_category: Mapped[str | None] = mapped_column(Text, nullable=True)
  fuel_category_source: Mapped[str | None] = mapped_column(Text, nullable=True)
  ```
  Both Text + nullable + no default. Closed-set whitelists are
  documented inline + in the class docstring; whitelist enforcement is
  application-layer (no Postgres ENUM) per the precedence-ladder pattern
  inherited from `vehicle-age-fallback`.
- Flipped `_build_row_dict` from T01's discard
  (`_fuel_cat, _fuel_src = compute_fuel_category(...)`) to real
  assignments (`out["fuel_category"] = ...`,
  `out["fuel_category_source"] = ...`). Bumped the docstring's "4
  derived columns" count to "6 derived columns".
- Updated incidental column-count references inside services.py (the
  T12-mitigation comment block above `_DEFAULT_BATCH_SIZE = 400`):
  77 -> 78 -> 80 columns. Sanity-check: `400 x 80 = 32000` ≤ `32 767`
  asyncpg cap, ~2% headroom. Any further column addition will require
  dropping the batch size below 400.
- Test changes:
  - `test_models.py`: bumped `78 -> 80` column-count assertion;
    extended `test_vehicle_snapshots_derived_columns_nullable` to
    cover both new columns; added new
    `test_vehicle_snapshots_fuel_category_columns_shape` per the
    REQ-2 acceptance contract (Text, nullable, no defaults, no PK,
    `python_type is str`).
  - `test_stream_ingest_perf.py`: bumped the parity-test sanity
    assertion `78 -> 80` and updated the surrounding docstring
    + the "78 columns" decorative comment.
- `make check-backend` GREEN: 819 passed (baseline 818 + 1 new test),
  1 skipped, 2 xfailed, 1 xpassed. All 6 stages pass (ruff check / ruff
  format --check / mypy / vulture / deptry / pytest --cov).
- Inline accept-criterion check: `python -c "from
  app.modules.vehicles.models import VehicleSnapshot; ..."` exits 0 —
  both columns nullable + python_type is str.
- Architectural sanity: the perf-path `column_order` / `column_types`
  lists in `services.py` are derived from
  `VehicleSnapshot.__table__.columns` so the two new columns auto-pick-up
  in the COPY pipeline with zero further code change. T05 will verify
  this against an end-to-end ingest.
- Surprise: ruff format wanted to reflow the test_models.py module
  docstring (no semantic change, just a single auto-format pass).
  Applied via `uv run ruff format`; the gate is now green.

### T03 notes

- Generated revision `f4f825345ec7_fuel_category_derivation.py` via
  `cd backend && uv run alembic revision -m "fuel category derivation"`
  and hand-edited the body. `down_revision = "4f0a9c75db47"` chains off
  the vehicle-age-fallback head; the new revision becomes the head once
  T04 applies it.
- `upgrade()` adds two `sa.Text()` nullable columns (`fuel_category` +
  `fuel_category_source`) via `op.add_column`, then runs the
  `UP_BACKFILL_SQL` module-level constant (a single `UPDATE
  vehicle_snapshots vs SET ... FROM (SELECT ... LEFT JOIN <lookups>) sub
  WHERE vs.snapshot_date = sub.snapshot_date AND vs.row_hash =
  sub.row_hash` form). The CASE-WHEN ladder in the subquery mirrors
  `compute_fuel_category`'s if/elif chain line-by-line:
  no_engine → electric (elektrine_tp) → electric (galia_elektr) →
  hybrid → diesel → petrol → petrol_gas → ice_unspecified → unknown.
- `downgrade()` is the additive-reversal: two `op.drop_column` calls in
  reverse-declaration order (`fuel_category_source` first, then
  `fuel_category`). No DOWN_BACKFILL_SQL constant needed because the
  migration is purely additive — there is no pre-existing column data
  to restore on rollback.
- Chose the LEFT-JOIN-in-subquery SQL form (orchestrator override)
  rather than the `IN (SELECT ...)` form sketched in design.md §
  "Backfill SQL". Both forms are semantically equivalent on the locked
  precedence ladder; the JOIN form is the single-pass shape the
  orchestrator prescribed for clarity. Postgres' planner converts both
  to hash joins against the tiny lookup tables (≤30 rows total) — not
  nested-loop hot paths even on the 2.33M-row snapshot.
- Authored 7 tests in
  `tests/modules/vehicles/test_fuel_category_migration.py` covering:
  (1) per-row UP correctness across all 8 buckets + 7 precedence edges
  (16 fixture rows total — 1 each for buckets 1/2/9, 2 for buckets
  3/4/5/6/7, 1 for bucket 8 with sentinel "--"); (2) sentinel
  overwrite check; (3) byte-equivalence: every fixture row's SQL
  output equals `compute_fuel_category(...)` Python helper output;
  (4) DOWN drops both columns from `information_schema.columns`;
  (5) structural assertions on the migration file (UP_BACKFILL_SQL
  constant, two `op.add_column` + two `op.drop_column` calls,
  sa.Text() type, both column names mentioned);
  (6) `down_revision = "4f0a9c75db47"` chain assertion;
  (7) CASE-WHEN branch order assertion via anchor-substring index
  comparison + presence of all 6 source-label literals + Lithuanian
  `Gamtinės_dujos` precedence anchor.
- The Lithuanian-collation fixture row (`Gamtinės_dujos` with the `ė`
  character) classifies as `petrol_gas` from the SQL `LIKE
  '%Gamtinės_dujos%'` branch — confirms risk #3 (collation quirks) is
  not an actual issue for the testcontainer Postgres 16 default
  collation. T04's live-DB sanity check will re-confirm against the
  prod-flavoured Postgres.
- `cd backend && uv run alembic check` exits 255 with "Target database
  is not up to date" — expected per the orchestrator override (this
  is the additive-migration-not-yet-applied state; T04 owns the apply
  step).
- `make check-backend` GREEN: 826 passed (819 baseline + 7 new tests),
  1 skipped, 2 xfailed, 1 xpassed. All 6 stages pass (ruff check / ruff
  format --check / mypy / vulture / deptry / pytest --cov).
- One ruff S608 warning required `# noqa: S608` on a single
  f-string-formatted INSERT against an internal whitelist dict
  (`table_name` is a hardcoded literal from the test's own `lookups`
  dict — not user input). The narrow noqa scope avoids broadening the
  whitelist for unrelated SQL injection vectors.
- Did NOT run `cd backend && uv run alembic upgrade head` — that's
  T04's explicit step.

### T04 notes

- (empty)

### T05 notes

- **Perf-path auto-pickup CONFIRMED.** The COPY-based ``stream_ingest``
  derives ``column_order`` and ``column_types`` from
  ``VehicleSnapshot.__table__.columns`` (services.py L2507-2510). T02
  added ``fuel_category`` + ``fuel_category_source`` to the ORM model;
  these columns therefore auto-pick-up in the COPY pipeline with zero
  further code change. The existing ``test_stream_ingest_equivalence``
  cross-pipeline test loops over every column in
  ``VehicleSnapshot.__table__.columns`` and asserts twin equality between
  the legacy and perf paths — so any future divergence between the two
  paths on the new columns would already be caught. T05 adds two
  end-to-end ingest tests that pin the *correctness* of the values
  written by both pipelines (not just their equivalence) on a 5-bucket
  fixture coverage matrix.
- **Fixture coverage extended.** ``conftest.py``'s ``_FIXTURE_ROWS``
  grew from 17 → 20 rows. Added rows: SCHMITZ trailer
  (``KATEGORIJA_KLASE='O3'`` → ``no_engine``/``kategorija_klase`` —
  with stray ``DARBINIS_TURIS=2000`` precedence-edge bait), LEXUS
  RX 450h (``HIBRIDINES_TP_KATEGORIJA='NOVC-HEV'`` → ``hybrid``/
  ``hibridines_tp_kategorija`` — with stray ``DEGALAI='Benzinas'``
  precedence-edge bait), LADA NIVA (``DEGALAI='--'`` AND
  ``DARBINIS_TURIS='1690'`` → ``ice_unspecified``/``darbinis_turis``).
  The existing fixture already covered ``diesel`` (Passat) and
  ``electric`` (Tesla — ``ELEKTRINE_TP='Y'`` precedes the stray
  ``HIBRIDINES_TP_KATEGORIJA='OVC-HEV'``).
- **Two new integration tests added** (1 per ingest path):
  - ``test_stream_ingest_legacy_populates_fuel_category`` in
    ``test_cli_ingest.py`` — asserts ``fuel_category`` +
    ``fuel_category_source`` on 5 buckets via the legacy ORM path.
  - ``test_stream_ingest_populates_fuel_category`` in
    ``test_stream_ingest_perf.py`` — same 5-bucket assertion via the
    perf COPY pipeline.
- **``_ROW_HASH_FIELDS`` comment extended** to reaffirm the REQ-4
  idempotency contract: ``fuel_category`` + ``fuel_category_source``
  are NOT in the hash, mirroring the comment vehicle-age-fallback added
  for ``vehicle_age_years_source``. Re-ingesting a snapshot from before
  this spec lands is still a clean no-op via
  ``ON CONFLICT (snapshot_date, row_hash) DO NOTHING``. The existing
  ``test_stream_ingest_legacy_idempotent_on_second_run`` and
  ``test_stream_ingest_idempotency`` tests transitively confirm this on
  the new fixture.
- ``make check-backend`` GREEN: 828 passed (baseline 826 + 2 new tests),
  1 skipped, 2 xfailed, 1 xpassed. All 6 stages pass (ruff check / ruff
  format --check / mypy / vulture / deptry / pytest --cov).
- Surprise: none. The wiring did all the right things automatically:
  ``_build_row_dict`` was already populating the keys (T02), and the
  perf path's ``column_order`` / ``column_types`` lists are derived from
  ``VehicleSnapshot.__table__.columns`` so no code change was needed in
  ``services.py`` beyond the comment update on ``_ROW_HASH_FIELDS``. T05
  is purely a TDD verification step — the contract was already correct;
  the tests now pin it against future drift.

### T06 notes

- **Backend reshape.** `stats_by_fuel` in `backend/app/modules/vehicles/stats.py`
  was rewritten from a `LEFT JOIN degalai` lookup-keyed `GROUP BY` to a direct
  `GROUP BY VehicleSnapshot.fuel_category` (no joins on the hot path). Items
  list is ALWAYS 8 entries in fixed `_FUEL_CATEGORY_BUCKETS_ORDER` order
  (no_engine, electric, hybrid, diesel, petrol, petrol_gas, ice_unspecified,
  unknown) — chose fixed order over count-desc to mirror the
  `stats_by_age` / `stats_by_powertrain` / `stats_by_emission_standard`
  precedent and keep visual stability of the chart across snapshots
  (REQ-5 design § "Stats endpoint"). Zero-count buckets included.
  `fuel_category_description_en` populated from
  `services._FUEL_CATEGORY_DESCRIPTIONS` after the SQL returns
  (canonical English-prose strings frozen at T01).
- **Schema reshape.** `FuelStatItem` field set changed from
  `{degalai_code: str, degalai_description_en: str | None, count: int}`
  to `{fuel_category: str, fuel_category_description_en: str, count: int}`.
  `description_en` is now non-nullable since every bucket has a canonical
  description. `StatsByFuel.items` envelope unchanged in shape — only
  the row schema's fields differ.
- **Routes docstring.** `get_stats_by_fuel` docstring updated with a one-line
  fuel-category-derivation REQ-5 reshape note. No code change in the route
  handler — `FuelStatItem(**row)` construction works against the new dict
  keys returned by the helper.
- **Tests updated/added.** Replaced
  `test_stats_by_fuel_returns_per_fuel_counts_after_ingest` with
  `test_stats_by_fuel_returns_per_fuel_category_counts_after_ingest`
  (asserts new field names + 8-bucket fixed order + verbatim
  `_FUEL_CATEGORY_DESCRIPTIONS` mapping). Added
  `test_stats_by_fuel_returns_8_bucket_distribution` per-bucket regression:
  inline 8-row CSV fixture (one row engineered per bucket via the
  precedence ladder) → response surfaces all 8 buckets with count=1
  each. End-to-end ingest path → SQL `GROUP BY fuel_category` → API
  response.
- **Frontend rename cascade.** `FuelStatItem` interface in
  `frontend/src/lib/dashboard.ts` updated; `description_en` is now `string`
  (non-nullable). 3 sites consume the type directly:
  - `lib/dashboard.test.ts` (sample payload + type-shape assertion)
  - `components/FleetOverview/FuelChart.tsx` (data mapping line — pure
    surgical rename; preserved the parallel session's styling changes
    via targeted Edit, not Write)
  - `components/FleetOverview/FuelChart.test.tsx` (8-row test input
    instead of the prior 5-row to mirror the new 8-bucket contract)
  Two route-level test files also reference the old field names in
  fixture payloads (NOT touched by parallel work):
  `routes/_layout/-fleet-overview-flow.test.tsx` and
  `routes/_layout/-index.test.tsx`. Updated their `BY_FUEL_PAYLOAD`
  literals to the 8-bucket fixed-order shape; surgical edits avoided
  the parallel session's POWERTRAIN / EMISSION_STANDARD additions.
- **Boundary conflict mitigation.** Per the orchestrator's CRITICAL
  warning, the parallel `fleet-overview-emissions-widgets` session's
  un-staged changes were NOT touched: `FuelChart.tsx`'s parallel
  styling diff (theme tokens, formatTick helper) preserved verbatim
  via targeted `Edit` rather than `Write`; only the data-mapping line
  (`item.degalai_description_en ?? item.degalai_code` →
  `item.fuel_category_description_en`) and the file's leading comment
  block were touched. Verified the parallel diff did NOT touch the
  same lines via `git diff` inspection BEFORE editing.
- **Gate.** `make check-backend` GREEN (829 passed = 828 baseline + 1 new
  test; ruff / ruff format / mypy / vulture / deptry / pytest --cov all
  pass). `make check-frontend` GREEN (188 passed across 26 test files;
  eslint / prettier --check / tsc / knip / vitest all pass — jsdom CSS
  parse warnings are noise from Chakra Card recipes and not test
  failures).
- **Surprise.** mypy initially flagged
  `_FUEL_CATEGORY_DESCRIPTIONS[label]` as an invalid index because
  `_FUEL_CATEGORY_BUCKETS_ORDER` was typed `tuple[str, ...]` while the
  dict's keys are the closed-set `FuelCategory` `Literal`. Fixed by
  importing the `FuelCategory` alias under `TYPE_CHECKING` and
  retyping the constant as `tuple[FuelCategory, ...]`. The closed-set
  type now propagates through the comprehension without a runtime
  cast.
- **Ruff format follow-up.** The newly-added `tmp_path` parameter on
  `test_stats_by_fuel_returns_8_bucket_distribution` triggered a
  one-pass reformat of the test file (no semantic change).

### T07 notes

- Final-gate cross-REQ verification. `make check-backend` GREEN (829
  passed, 1 skipped, 2 xfailed, 1 xpassed; ruff check / ruff format / mypy /
  vulture / deptry / pytest --cov all pass; coverage 92%).
  `make check-frontend` GREEN (188 tests across 26 test files; eslint /
  prettier --check / tsc / knip / vitest all pass; coverage 93.64%
  statements / 78.97% branches / 96.55% functions).
- Live `/stats/by-fuel` API call against the running dev server confirms
  the 8-bucket shape lands end-to-end with `fuel_category` +
  `fuel_category_description_en` keys instead of the previous
  `degalai_code` + `degalai_description_en`. See
  "## Live API verification" below for the captured payload.
- Dev DB currently holds only 14 rows from a fresh test-fixture
  re-seed (snapshot 2026-01-01) rather than the 2.33M backfilled
  rows captured under T04 — that's expected: the test fixtures get
  truncated/replaced during ongoing test work in this session. The
  load-bearing artifacts are: (a) the migration is at HEAD
  `f4f825345ec7` (`uv run alembic current` confirms), (b) the schema
  has the new columns, (c) the API serves the 8-bucket shape, (d)
  the T04 § "Backfill sanity check" section already captured the
  2.33M-row distribution against the real January 2026 snapshot.
- No regressions; no deviations from design.

## Final verification — fuel-category-derivation

### Per-REQ verification matrix

| REQ | Spec contract | Test / artifact |
|---|---|---|
| REQ-1 | `compute_fuel_category(row)` 8-bucket pure helper with locked precedence | 33 parametrized cases in `tests/modules/vehicles/test_parsers.py::test_compute_fuel_category_*` (all 8 buckets + precedence edge cases + closed-set whitelist + description coverage) |
| REQ-2 | Two new `Text`/nullable columns on `vehicle_snapshots` (78 → 80) | `tests/modules/vehicles/test_models.py::test_vehicle_snapshots_fuel_category_columns_shape` + extended `test_vehicle_snapshots_derived_columns_nullable` + 80-column count assertion |
| REQ-3 | Alembic migration with single-UPDATE backfill (CASE-WHEN mirrors Python) + reversible DOWN | `tests/modules/vehicles/test_fuel_category_migration.py` (7 tests, 16 fixture rows; byte-equivalence Python↔SQL; DOWN drops both columns) PLUS T04 live-DB apply (10m 34s; 8-bucket distribution captured under "## T04 backfill sanity check") |
| REQ-4 | Both ingest paths populate the new columns; row_hash unchanged | `test_cli_ingest.py::test_stream_ingest_legacy_populates_fuel_category` (legacy ORM path) + `test_stream_ingest_perf.py::test_stream_ingest_populates_fuel_category` (perf COPY path) + existing `test_stream_ingest_equivalence` cross-pipeline parity loop + `_ROW_HASH_FIELDS` unchanged comment |
| REQ-5 | `/stats/by-fuel` returns 8-bucket distribution grouped by `fuel_category` | `test_stats.py::test_stats_by_fuel_returns_per_fuel_category_counts_after_ingest` + `test_stats_by_fuel_returns_8_bucket_distribution` (per-bucket regression with engineered fixture row per bucket) |
| REQ-6 | `make check-backend` + `make check-frontend` green | Both gates green this run (829 backend / 188 frontend tests pass) |

### Gate output (T07 run, 2026-04-27)

| Gate | Tests | Status |
|---|---|---|
| `make check-backend` | 829 passed, 1 skipped, 2 xfailed, 1 xpassed (108s) | exit 0 |
| `make check-frontend` | 188 passed (26 test files) | exit 0 |

### Live API verification

`GET /api/v1/vehicles/stats/by-fuel` against the running dev server (auth via
`POST /api/v1/auth/login` cookie) returned the new 8-bucket envelope —
verified end-to-end. Captured payload (current dev DB has 14 fixture rows;
the SHAPE is the load-bearing payoff, not the counts):

```json
{
  "snapshot_date": "2026-01-01",
  "items": [
    {"fuel_category": "no_engine",       "fuel_category_description_en": "No engine (trailer)",   "count": 0},
    {"fuel_category": "electric",        "fuel_category_description_en": "Pure electric",         "count": 2},
    {"fuel_category": "hybrid",          "fuel_category_description_en": "Hybrid",                "count": 2},
    {"fuel_category": "diesel",          "fuel_category_description_en": "Diesel",                "count": 4},
    {"fuel_category": "petrol",          "fuel_category_description_en": "Petrol",                "count": 4},
    {"fuel_category": "petrol_gas",      "fuel_category_description_en": "Petrol / gas",          "count": 0},
    {"fuel_category": "ice_unspecified", "fuel_category_description_en": "ICE — fuel unspecified", "count": 0},
    {"fuel_category": "unknown",         "fuel_category_description_en": "Unknown",               "count": 2}
  ]
}
```

Items list is always 8 entries in fixed precedence order
(`no_engine` → `electric` → `hybrid` → `diesel` → `petrol` →
`petrol_gas` → `ice_unspecified` → `unknown`); zero-count buckets
included for visual stability of the chart across snapshots.

### Before / after distribution comparison

The morning-session pain point — Fleet Overview by-fuel chart shows ~60%
of vehicles in a `"--"` bucket — is resolved. Comparison is captured
against the live 2.33M-row January 2026 snapshot under T04 of this
notes file (the dev DB has since been re-seeded with test fixtures, so
the live API currently shows the 14-row test slice; the schema +
endpoint shape is what's load-bearing, and that ships correctly).

| Metric | Before (T04 baseline, `degalai_id`) | After (`fuel_category`) |
|---|---:|---:|
| Total rows | 2,333,665 | 2,333,665 |
| Largest bucket | `"--"` ≈ 60% (~1.40M) | `ice_unspecified` 44.1% (1,029,824) |
| Buckets surfaced | ~12 lookup-keyed (`--`, `Dyzelinas`, `Benzinas`, etc., dominated by `"--"`) | 8 deterministic categories with English-prose descriptions |
| Diesel bucket | ~626k under `Dyzelinas` lookup | 626,635 under `diesel` |
| Petrol bucket | ~222k under `Benzinas` | 222,261 under `petrol` |
| Trailers | folded into `"--"` (no engine info from publisher) | 236,064 cleanly under `no_engine` |
| Hybrids | folded into `"--"` (`HIBRIDINES_TP_KATEGORIJA` ignored) | 121,267 under `hybrid` |
| EVs | folded into `"--"` (`ELEKTRINE_TP=Y` ignored) | 26,164 under `electric` |
| Petrol+gas | folded into `"--"` (`Suskystintos_dujos` etc. lost) | 53,935 under `petrol_gas` |
| ICE-unspecified (combustion, fuel label sparse) | folded into `"--"` | 1,029,824 under `ice_unspecified` |
| True unknown residual | folded into `"--"` | 17,515 under `unknown` |

The `"--"` slab (≈60%) is replaced by 8 honestly-attributed buckets, and the
two information-rich subsets are now first-class:

1. ~903k vehicles with confidently-known combustion fuel
   (`diesel` + `petrol` + `petrol_gas`) — full parts-demand precision possible.
2. ~147k powertrain-different vehicles (`hybrid` + `electric`) where
   combustion-engine parts don't apply.

### Verdict

**SPEC COMPLETE.** All 6 REQs satisfied. Both gates green. End-to-end
behavior validated against the live API.

### Handoff: future `fuel-prediction-llm` spec

The `'ice_unspecified'` bucket — **1,029,824 rows on the January 2026
snapshot** — is the explicit LLM-prediction target for the follow-up
`fuel-prediction-llm` spec. These vehicles have a confirmed combustion
engine (`DARBINIS_TURIS > 0`) but no clean publisher fuel label, so
petrol-vs-diesel classification needs an LLM (Gemini Flash, per
features.md backlog) over make/model/displacement/year features. That
spec will populate a separate `fuel_category_predicted` column,
strictly additive on top of the deterministic `fuel_category` shipped
here (per the spec's "Relationship to `fuel-prediction-llm`" section).
The deterministic 8-bucket shape is the spec-stable substrate; the LLM
layer never overwrites it.

## T04 backfill sanity check — 2026-04-27 dev DB

**Migration applied**: `4f0a9c75db47 → f4f825345ec7` ("fuel category derivation").
**Wall-time**: 10m 34s. Longer than vehicle-age-fallback's 3m 11s because the backfill UPDATE includes 4 LEFT JOINs to lookup tables (`kategorija_klase`, `elektrine_tp`, `hibridines_tp_kategorija`, `degalai`) compared to the simpler date-arithmetic CASE-WHEN of vehicle-age-fallback. The CASE evaluation per row is heavier; the JOIN cardinality is correct (no row multiplication; one matching row per FK in the lookup tables).
**Alembic head after**: `f4f825345ec7` (verified).

### `fuel_category` distribution

| Bucket | Count | % of 2.33M |
|---|---:|---:|
| `ice_unspecified` | 1,029,824 | 44.1% |
| `diesel` | 626,635 | 26.8% |
| `no_engine` | 236,064 | 10.1% |
| `petrol` | 222,261 | 9.5% |
| `hybrid` | 121,267 | 5.2% |
| `petrol_gas` | 53,935 | 2.3% |
| `electric` | 26,164 | 1.1% |
| `unknown` | 17,515 | 0.8% |

### `fuel_category_source` distribution

| Source | Count |
|---|---:|
| `darbinis_turis` | 1,029,824 |
| `degalai` | 902,831 |
| `kategorija_klase` | 236,064 |
| `hibridines_tp_kategorija` | 121,267 |
| `elektrine_tp` | 26,158 |
| NULL (truly unknown) | 17,515 |
| `galia_elektr` | 6 |

### What this unblocks for the parts-demand model

- **Diesel (626k)** + **petrol (222k)** + **petrol_gas (54k)** = ~903k vehicles with a confidently-known combustion fuel — full parts-demand precision possible (different oil filters, spark plugs vs glow plugs, exhaust components, etc.).
- **ice_unspecified (1.03M)** — combustion engines but petrol-vs-diesel unknown. Common engine-side parts can still be derived (oil filters, alternator belts, cooling components). Petrol-vs-diesel-specific parts (e.g., glow plugs, AdBlue) need the `fuel-prediction-llm` follow-up spec.
- **hybrid (121k)** + **electric (26k)** = ~147k vehicles where parts demand is fundamentally different (battery cells, regenerative-braking components, motor-related parts) and combustion-engine parts don't apply.
- **no_engine (236k)** — trailers; brake/axle parts only.
- **unknown (18k)** — too sparse a residual to model; can be excluded from any part-by-part forecasting.

### What this means for the dashboard

The `/api/v1/vehicles/stats/by-fuel` endpoint (currently grouping by `degalai_id`) needs to switch to grouping by `fuel_category` per REQ-5 — that's T06. After T06, the chart will replace its single 60% `"--"` bar with 8 meaningful slices. The morning's concern is resolved.

### Cross-reference

- The spec's 8-bucket precedence ladder is implemented in `services.py:compute_fuel_category` (T01 of this spec).
- The backfill UPDATE in `alembic/versions/f4f825345ec7_*.py` mirrors the precedence line-by-line.
- The byte-equivalence test `test_up_backfill_matches_python_helper_byte_for_byte` (T03 of this spec) guards drift.
