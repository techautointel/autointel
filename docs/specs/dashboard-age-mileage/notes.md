### T06 notes

- Matrix endpoint mounted at `GET /api/v1/vehicles/stats/age-mileage-matrix`.
  Single `GROUP BY (age_bucket, mileage_bucket)` query against
  `vehicle_snapshots` with NULL `RIDA` filtered at the WHERE stage; rectangular
  42-cell list assembled in Python via dict-of-(age, mileage) zero-fill.
- **Spec arithmetic resolution**: REQ-4 acceptance pins
  `len(items) == 42` (= 7 age x 6 mileage). The spec text "INCLUDING the
  Unknown mileage column to keep the matrix rectangular at 7 x 6 = 42" is
  internally inconsistent (7 mileage incl. Unknown ≠ 6). The schema
  docstring (T02) had also assumed 7x7=49 on the wire — it is now stale
  but harmless. T06 ships 7x6=42 via a module-private
  `_MATRIX_MILEAGE_AXIS` (= MILEAGE_BUCKETS_ORDER minus "Unknown"); the
  outer axis stays the full AGE_BUCKETS_ORDER incl. "unknown".
- T08 is where the shared `_age_bucket_case_expr()` extraction lives —
  the age CASE here is duplicated inline from `stats_by_age` per task
  guidance.
- Attempts: 1.
