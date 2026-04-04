# 0001 — Use Postgres 16 as primary database

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

The platform must ingest ~2.4M vehicle records (~1GB CSV) from `Atviri_TP_parko_duomenys.csv`, support monthly incremental re-imports with snapshot history (DL-1, DL-2), and serve aggregation-heavy dashboards (fleet overview, brand/model drill-down, regional distribution, fuel/emissions, age/mileage histograms — DB-1 through DB-6) plus a dynamic query builder (QB-1) over a set of indexed columns. `docs/features.md` already narrows the database choice to "PostgreSQL (production) or SQLite (MVP/dev)" and enumerates required indexes on `MARKE`, `KOMERCINIS_PAV`, `GAMYBOS_METAI`, `SAVIVALDYBE`, `APSKRITIS`, `DAE_STATUSAS`, `VALD_TIPAS`. Future work will add traffic-intensity time series, EV charging, and geographic data (DL-3), which benefits from rich types and extensions.

## Decision

Use PostgreSQL 16.x as the single primary database for both development and production, accessed via SQLModel + Alembic from the FastAPI backend.

Version pinned to the 16.x line (not 15, not 17) to match the existing `docker-compose.yml` baseline and to get logical replication / monitoring improvements already stabilized in 16. A single engine across dev and prod eliminates "works on SQLite, breaks on Postgres" drift that the MVP/prod split in `features.md` would otherwise introduce.

## Consequences

### Positive

- One SQL dialect across dev, CI, and prod — no dual-engine test matrix.
- Scales comfortably past the 2.4M-row baseline; partitioning and `BRIN` indexes are available if import snapshots grow large.
- Rich types (`JSONB`, arrays, `tsvector`, `PostGIS` later) unlock AI-1/AI-3 recommendation features and DL-3 geographic sources without a re-platform.
- Window functions and `GROUPING SETS` fit the dashboard aggregation workload directly.

### Negative / tradeoffs

- Heavier local-dev footprint than SQLite (Docker container required; ~200MB image).
- Contributors must run `docker compose up db` before tests; no zero-dependency "just clone and run" path.
- Schema migrations are mandatory (Alembic) even for throwaway prototypes.

### Neutral

- Locks us into relational modeling for the vehicle registry; analytical-only workloads would not benefit from columnar storage at this scale (~1GB) but may in future if row count grows 10x.
- Version upgrades (16 → 17) will require an explicit ADR and a dump/restore or `pg_upgrade` step.

## Alternatives considered

- **SQLite for MVP, Postgres for prod** (explicitly offered in `features.md` DL-1): rejected because dual-engine support doubles test surface, and SQLite lacks the concurrent-writer story needed for monthly re-imports running alongside dashboard queries. The convenience win does not justify the drift risk on a 17-month contract.
- **DuckDB** as an embedded analytical engine: rejected because the workload is not read-only analytics — DL-2 requires mutable snapshot history with foreign keys, and the platform also serves transactional API reads with pagination (QB-1). DuckDB remains a candidate for a future read-replica / OLAP-side ADR if aggregation latency becomes a bottleneck.
- **MySQL / MariaDB**: rejected because Postgres has materially better support for `JSONB`, window functions, and the `PostGIS` extension we will likely need for DL-3 (EV charging locations, regional heatmaps in DB-3), and the team's existing SQLModel + Alembic tooling targets Postgres first-class.

## References

- `docs/scope.md` — F1 Data Aggregation, F2 Analytics & Forecasting
- `docs/features.md` — DL-1, DL-2, DL-3, DB-1…DB-6, QB-1, Technical Requirements → Database
- `docs/findings.md` — CSV schema and row count driving index choices
