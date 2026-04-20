# Review log — polish-data-quality

## T04 — 2026-04-29T00:00Z

**Verdict**: ACCEPT

**Rationale**: `stats_by_production_year` now GROUP BYs the SQL-level expression `literal(snapshot_date.year) - VehicleSnapshot.vehicle_age_years` (correct three-valued-logic NULL routing — NULL operand → NULL → shared helper's first WHEN routes to "Unknown"); the 33-bucket envelope shape is preserved (sibling helpers `_stats_by_year_histogram`, `_year_histogram_buckets`, `stats_by_first_lt_reg_year` are byte-untouched, confirmed via diff); 4 production_year tests pass (envelope, distinctness, empty-DB byte-exact body, original T01 RED→GREEN); ruff + ruff-format clean; boundary held to the two declared files.

**Observations**:
- The in-boundary T01 fix was warranted and minimal: under snapshot_year=2026 the histogram window is 1996..2026, so a row with raw `gamybos_metai=1990` always landed in `">30 yrs"` overflow — the original `by_bucket["1990"] == 0` was a latent KeyError masked by the earlier RED assertion failing first. Replacing it with `by_bucket[">30 yrs"] == 0` is the semantically-correct regression guard. Still keeps Row B's in-window `"2020"` guard intact.
- Docstring update correctly cites ADR-0028 and explains the SQL three-valued-logic NULL→Unknown contract.
- `test_age_mileage_stats.py` will drift on 1+ production-year assertions (LADA NIVA's NULL `GAMYBOS_METAI` row now derives `vehicle_age_years=8` via tier 3 and lands in `"2018"` instead of `"Unknown"`) — explicitly T07's responsibility per the lean-mode plan, not a T04 reviewer concern.
- No security surface change: no SQL string concatenation (literal-int subtraction via SQLAlchemy expression), no PII exposure, no untrusted-path I/O, no secrets.
