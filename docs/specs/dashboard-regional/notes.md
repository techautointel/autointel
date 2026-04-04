# Implementation notes — dashboard-regional

Appended by implementer/debugger. One section per task.

---

### T01 notes

**Status: BLOCKED — boundary conflict needs planner refinement.**

#### Attempt 1 — boundary / spec conflict discovered before TDD test was written

While loading context for T01 I discovered a hard URL-path collision between
the spec's REQ-1 and an existing endpoint shipped by the prior
`dashboard-brand-model` spec.

**The collision (verbatim):**

- `dashboard-regional` REQ-1 asks for
  `GET /api/v1/vehicles/stats/by-region?granularity=county`.
- `backend/app/modules/vehicles/routes.py:1635` already defines
  `@router.get("/stats/by-region", response_model=StatsByRegion,
  response_model_exclude_defaults=True)` for `dashboard-brand-model` REQ-6.
  The handler accepts `Annotated[BrandModelFilters, Query()]` (model_config
  `extra="ignore"`) and returns a `StatsByRegion` envelope with shape
  `{snapshot_date, items: [{apskritis_code, apskritis_description_en,
  count}, ...], applied_filters?: {...}}` — county-only, filter-aware.

**Why I cannot satisfy T01 inside the declared boundary:**

1. FastAPI / Starlette matches routes by path + method, NOT by query
   parameter shape. I empirically confirmed this with a one-shot
   reproduction (`uv run python -c "..."`): when two `@router.get('/foo')`
   handlers exist, the FIRST registered handler wins for every request
   regardless of the query string. The second handler is unreachable.
2. Therefore appending a new `@router.get("/stats/by-region")` AFTER the
   existing one in `routes.py` would compile + start, but the new handler
   would never be invoked. The T01 happy-path test
   (`test_by_region_county_happy_path`) calls
   `GET /vehicles/stats/by-region?granularity=county` — that request
   would route to the existing brand-model handler and return the
   filter-aware envelope, NOT the new dashboard-regional envelope.
3. Inserting the new handler BEFORE the existing one makes my new
   handler win for ALL `/stats/by-region` requests — which BREAKS the
   ~10 existing tests in
   `backend/tests/vehicles/test_brand_model_stats.py` that assert the
   filter-aware envelope shape (no `granularity` field, has
   `apskritis_code` not `region_code`, supports `applied_filters` echo,
   honors brand/fuel/region/owner/status filters, etc.). Those tests
   currently exercise the live route via httpx; they would all fail.
4. The hot-spot reminder in the task brief is explicit:
   `routes.py` and `schemas.py` are append-only — do NOT reorder,
   rename, or refactor any existing exports. Modifying the existing
   `get_stats_by_region` handler / `StatsByRegion` schema to absorb the
   new shape (e.g. dispatching on `granularity` presence) is a refactor
   of an existing export and is therefore out-of-bounds. Adding a
   sibling handler at the same URL is unreachable per (1)–(2).

The conflict is not solvable inside T01's boundary; it requires a
spec/design decision that lives one level up.

#### Specific evidence

- `backend/app/modules/vehicles/routes.py:1635-1699` — existing
  `get_stats_by_region` handler (filter-aware, county-only, brand-model
  dashboard).
- `backend/app/modules/vehicles/schemas.py:1299-1338` — existing
  `RegionStatItem` + `StatsByRegion` schemas (uses `apskritis_code`,
  not `region_code`; no `granularity` field).
- `backend/app/modules/vehicles/schemas.py:1416,1426` — both names live
  in `__all__`.
- `backend/tests/vehicles/test_brand_model_stats.py:1051-1230` — ~6 live
  tests exercising the existing route + envelope.
- The new design.md (lines 173-176, 296) declares a NEW
  `StatsByRegion` schema with fields
  `{snapshot_date, granularity, items: [{region_code,
  region_description_en, count}]}` — class-name + URL collision with
  the existing one.

#### Resolution paths that need planner input (NOT chosen by implementer)

The planner has at least four viable refinements. Picking among them is
out of the implementer's scope:

1. **Re-URL the new endpoint** — e.g.
   `GET /stats/regional/by-region?granularity=...` (keeps the old route
   alive for the brand-model dashboard, sidesteps Starlette's first-
   match rule, and does NOT touch any existing test). This is the
   smallest-blast-radius change and would also rename the new
   `RegionCountItem` / `StatsByRegion` schemas to avoid class collision
   in `__all__`.
2. **Unify the two endpoints under one handler** — replace the existing
   `get_stats_by_region` with a dispatch handler that returns the
   filter-aware envelope when any `BrandModelFilters` axis is populated,
   and the new dashboard-regional envelope when `granularity` is
   present. Requires migrating the brand-model dashboard's frontend
   client + ~10 tests; non-trivial.
3. **Deprecate + rename the existing route** — rename the brand-model
   handler to `/stats/brand-model/by-region` (or similar), migrate its
   callers (`frontend/src/lib/brand-model.ts` + tests), then mount the
   new dashboard-regional handler at the freed `/stats/by-region` URL.
4. **Replace the existing route** — remove the brand-model handler
   entirely and rely on the new endpoint for both dashboards, accepting
   the loss of `BrandModelFilters` integration on the regional axis. By
   far the largest blast radius.

Per CLAUDE.md "Hard rules" + the implementer brief's `Boundary conflict
— needs planner refinement` instruction, I am stopping here without
writing any code or test, marking T01 ❌ blocked, and returning control
to the orchestrator. No files outside `docs/specs/dashboard-regional/`
were modified on this attempt.

#### Files touched on attempt 1

- `docs/specs/dashboard-regional/tasks.md` — T01 status flipped
  ⬜ → 🔄 → ❌ blocked.
- `docs/specs/dashboard-regional/notes.md` — this file (created).

No backend or frontend source files, no schema/route edits, no fixture
file. Tree is clean of code changes from this attempt.

#### Resolution applied (orchestrator, 2026-04-28)

Took resolution path #1 (re-URL the new endpoint). Updated `spec.md`, `design.md`, and `tasks.md` via search/replace:
- URL: `/stats/by-region` → `/stats/regional/by-region`
- URL: `/stats/by-region/composition` → `/stats/regional/composition`
- Schema: `StatsByRegion` → `StatsRegionalByRegion`
- Schema: `StatsByRegionComposition` → `StatsRegionalComposition`
- Schema: `RegionCountItem` → `RegionalCountItem`
- Schema: `RegionCompositionItem` → `RegionalCompositionItem`

The other regional endpoints (`/stats/region/{region_code}/brands`, `/stats/region/{region_code}/composition`) use a distinct `/stats/region/` prefix and don't collide. T01 unblocked; re-invoking implementer.

