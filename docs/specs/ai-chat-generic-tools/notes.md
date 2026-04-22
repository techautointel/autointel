# ai-chat-generic-tools — implementer notes

## T09 notes

- Generated migration `backend/alembic/versions/d5d40605c2cd_ai_generic_tools_indexes.py`
  via `cd backend && uv run alembic revision -m "ai_generic_tools_indexes"` (head was
  `59183c000fa9`; new head is `d5d40605c2cd`).
- Verified column names against `backend/app/modules/vehicles/models.py`:
  `snapshot_date` (Date NOT NULL), `dae_statusas_id` (FK -> `dae_statusas.id`),
  `marke` (String), `pirm_reg_data_lt` (Date), `keb_pavadinimas` (String) — all present
  on `VehicleSnapshot`.
- Used `op.execute(sa.text("CREATE INDEX CONCURRENTLY ..."))` /
  `op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ..."))` inside
  `op.get_context().autocommit_block()` per the task instruction so each statement
  runs outside an implicit transaction (CONCURRENTLY requirement).
- Downgrade uses `IF EXISTS` so a partial-failed concurrent build can still be
  rolled back without manual cleanup of the half-built index.
- Did NOT execute `alembic upgrade` / `downgrade` per HUMAN-GATED policy in
  CLAUDE.md and the task description.
- Gates run on the migration file only: `ruff check` + `ruff format --check` +
  `mypy` — all green. `alembic heads` confirms the file parses cleanly and is the
  new head.

### T09 follow-up — index migration pending

The following three composite indexes are defined in
`backend/alembic/versions/d5d40605c2cd_ai_generic_tools_indexes.py` but have NOT
been applied. The user (or orchestrator with explicit grant) must apply them
out-of-band before T10 / before the AI chat tools land in production:

1. `ix_vehicle_snapshots_snap_status_marke`
   on `vehicle_snapshots (snapshot_date, dae_statusas_id, marke)`
2. `ix_vehicle_snapshots_snap_pirm_reg_data_lt`
   on `vehicle_snapshots (snapshot_date, pirm_reg_data_lt)`
3. `ix_vehicle_snapshots_snap_keb_pavadinimas`
   on `vehicle_snapshots (snapshot_date, keb_pavadinimas)`

**Command for the user (HUMAN-GATED):**

```sh
cd backend && uv run alembic upgrade head
```

Each index is built `CONCURRENTLY` (no write lock on `vehicle_snapshots`); expect
~30 s per index against the 2.33M-row table, so the upgrade should take roughly
1.5 minutes total. Rollback (if needed) is `cd backend && uv run alembic
downgrade -1`, which issues `DROP INDEX CONCURRENTLY IF EXISTS` for each.
