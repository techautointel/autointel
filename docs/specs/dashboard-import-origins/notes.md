# dashboard-import-origins notes

### T06 notes

- Implemented `services.stats_brand_by_origin` with 3 round-trips: top-10
  brand picker (count desc, MARKE asc), top-5 origin picker (NULL/empty
  excluded), per-(marke, kilmes_salis) GROUP BY filtered to top-10 brand
  set. Python rollup buckets out-of-top-5 origins (incl. NULL/empty) into
  `Other` per brand; per-brand `counts` always carry the stable key set
  `[*top_origins, "Other"]`.
- Mounted `GET /api/v1/vehicles/stats/brand-by-origin` on the existing
  vehicles router; empty-DB-404 contract reuses `resolve_snapshot_date`.
- Surprise: ruff RUF002/RUF003 flagged `×` (multiplication sign) in
  comments/docstrings — replaced with ASCII `x` across new code and the
  T06 test block.
