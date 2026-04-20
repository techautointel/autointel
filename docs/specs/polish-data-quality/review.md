# Review log — polish-data-quality

## T04 — 2026-04-29T00:00Z

**Verdict**: ACCEPT

**Rationale**: `stats_by_production_year` now GROUP BYs the SQL-level expression `literal(snapshot_date.year) - VehicleSnapshot.vehicle_age_years` (correct three-valued-logic NULL routing — NULL operand → NULL → shared helper's first WHEN routes to "Unknown"); the 33-bucket envelope shape is preserved (sibling helpers `_stats_by_year_histogram`, `_year_histogram_buckets`, `stats_by_first_lt_reg_year` are byte-untouched, confirmed via diff); 4 production_year tests pass (envelope, distinctness, empty-DB byte-exact body, original T01 RED→GREEN); ruff + ruff-format clean; boundary held to the two declared files.

**Observations**:
- The in-boundary T01 fix was warranted and minimal: under snapshot_year=2026 the histogram window is 1996..2026, so a row with raw `gamybos_metai=1990` always landed in `">30 yrs"` overflow — the original `by_bucket["1990"] == 0` was a latent KeyError masked by the earlier RED assertion failing first. Replacing it with `by_bucket[">30 yrs"] == 0` is the semantically-correct regression guard. Still keeps Row B's in-window `"2020"` guard intact.
- Docstring update correctly cites ADR-0028 and explains the SQL three-valued-logic NULL→Unknown contract.
- `test_age_mileage_stats.py` will drift on 1+ production-year assertions (LADA NIVA's NULL `GAMYBOS_METAI` row now derives `vehicle_age_years=8` via tier 3 and lands in `"2018"` instead of `"Unknown"`) — explicitly T07's responsibility per the lean-mode plan, not a T04 reviewer concern.
- No security surface change: no SQL string concatenation (literal-int subtraction via SQLAlchemy expression), no PII exposure, no untrusted-path I/O, no secrets.

## T06 — 2026-04-29T00:00Z

**Verdict**: ACCEPT

**Rationale**: `_classify_origin_bloc()` helper encodes the ADR-0025 4-bucket decision tree byte-exact (Domestic → EU → Non-EU → Unknown, top-down, mutually exclusive in practice — Domestic predicate requires `KILMES_SALIS` NULL/empty, so it can never overlap with EU/Non-EU); the 5 sibling origin helpers, `EU_MEMBER_ISO3` frozenset membership, `_BLOC_ORDER`, and the `stats_origin_bloc_breakdown` envelope/post-pad logic are all byte-untouched (verified via `git diff` hunk inspection — only 3 hunks: comment refresh at L149, helper insertion at L3766, single-line `bucket_expr = _classify_origin_bloc()` swap at L3868); 4 new origin_bloc tests pass + all 19 `test_stats_origins.py` tests pass under the flipped `_FIXTURE_BLOC_COUNTS = {Domestic: 2, EU: 10, Non-EU: 10, Unknown: 1}` distribution, which I independently re-derived from `sample-origins.csv` row-by-row (LTU passthroughs AUDI A4 + NISSAN QASHQAI → Non-EU, RENAULT CLIO + TOYOTA COROLLA → Domestic via registration-date predicate, OPEL ASTRA → Unknown because `PIRM_REG_DATA != PIRM_REG_DATA_LT`); ruff + ruff-format clean on all 3 touched files; boundary held to declared files; empty-DB-404 byte-exact `{"detail": "no snapshots ingested yet"}` confirmed.

**Observations**:
- The `test_origin_bloc_breakdown_ltu_routes_to_non_eu` test is the load-bearing Decision-4 regression guard (single seeded row with `KILMES_SALIS='LTU' AND pirm_reg_data_lt=None`), correctly asserting Non-EU=1 AND Domestic=0 + sanity-checking EU=0 and Unknown=0. This is the test that would have caught a regression to the pre-ADR-0025 `KILMES_SALIS == 'LTU' → Domestic` shortcut.
- Implementer's note that `test_origin_bloc_breakdown_domestic_nonzero` is a slightly weak guard against the OLD rule (Domestic=2 happens to also hold under the old LTU=Domestic rule) is honest and accurate; the LTU-passthrough test carries the genuine pre/post-ADR-0025 contract.
- No security surface change: SQL CASE built via parameterized SQLAlchemy expressions (no raw string concatenation), no PII exposure (the bucket label is a fixed enum string, not user input), no untrusted-path I/O, no secrets.
- `# type: ignore[no-untyped-def]` on `_classify_origin_bloc()` matches the file's existing convention for inline `case`/`func` builders; can be tightened later if the team standardizes on `ColumnElement[str]` annotations module-wide.
- Out-of-T06-scope (not a regression): the working tree carries unrelated edits in `chat/tools.py`, `ai-chat-generic-tools` spec/tasks, `test_generic_filters.py`, and `docs/progress.md`. None overlap with T06's boundary; orchestrator should ensure the T06 commit is scoped to the 3 declared files only.
