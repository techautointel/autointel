# polish-data-quality — implementer notes

Per-task implementer notes are kept in ``tasks.md`` under the "Implementation notes"
section (one ``### T<NN> notes`` block per task). This file is the standalone notes
sink and currently mirrors the T10 entry below for the autonomous-loop's resume-from
discoverability protocol.

## T10 notes

See ``tasks.md`` § "T10 notes" for the canonical record. Summary:

- Added one final integration test ``test_polish_data_quality_end_to_end`` exercising
  REQ-1 + REQ-2 + REQ-4 against both refreshed fixtures on two distinct snapshot
  dates. REQ-5/6/7 are covered by other tests + the end-of-spec gate.
- Backend gate: 1384 passed, **1 pre-existing failure**
  ``tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant``
  unrelated to this spec (verified by ``git stash`` test on clean HEAD).
- Frontend gate: GREEN — 833 tests across 84 files.
- One in-boundary collateral fix: ``npx prettier --write`` on
  ``frontend/src/routes/_layout/-fleet.explore.test.tsx`` to fix a T09 formatting
  drift the frontend gate caught. Pure whitespace, no behavioral change.

## Pre-existing test failure (out of scope)

``backend/tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant``
fails on clean HEAD with:

```
AssertionError: INDEX_DDL names diverged from VehicleSnapshot.__table_args__:
    in DDL but not model: set()
    in model but not DDL: {'ix_vehicle_snapshots_snap_marke',
                           'ix_vehicle_snapshots_snap_marke_model'}
```

The two extra ``__table_args__`` indexes were added by an upstream spec but the
``INDEX_DDL`` constant in the perf-loader module wasn't kept in sync. Recommend
filing as a follow-up task in the originating spec's tracker (likely
``fleet-overview-dashboard`` or a sibling add-index task — confirm via ``git log``
on ``backend/app/modules/vehicles/models.py``).
