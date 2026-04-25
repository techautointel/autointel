# Design: AI Chat Generic Tools

> Realizes [spec.md](./spec.md). Written by `planner` agent. Extends
> the `ai-fleet-chat` feature (10 narrow tools shipped) by adding 4
> composable, filter-rich tools that together unlock ~90% of real
> user questions. Stays inside ADR-0024 Option A (bounded tools only,
> no SQL escape hatch).

## Approach

Add four new `pydantic_ai.Tool` callables — `get_count`,
`get_top_by_metric`, `get_time_series`, `get_distribution` — to the
existing `backend/app/modules/chat/tools.py` module, registered
alongside the 10 narrow tools (REQ-11; the 10 stay indefinitely). The
four tools share a single
`_build_generic_filters(snapshot_date, *, marke, modelis, year_from,
year_to, reg_date_from, reg_date_to, region, fuel, body_type,
owner_type, status, age_min, age_max, mileage_min, mileage_max,
include_zero_mileage, origin_country, origin_bloc) -> list[ColumnElement[bool]]`
helper so the SQL-clause emission is byte-identical across the tools
(REQ-5 acceptance). Three of the supplied filter axes
(`reg_date_*`, `body_type`, `status="all|active|deregistered"`,
`age_min/max`, `mileage_min/max`, `include_zero_mileage`) are NOT
covered by the existing `BrandModelFilters` helper — we add them
inside the new `_build_generic_filters` rather than widening the
existing helper, so the brand-model dashboard contract stays
unchanged. Vehicle-side aggregations the new tools require
(`avg_mileage`, `avg_age`, `avg_mileage_per_year`, `pct_older_than_N`,
`pct_active`, `import_rate`, body-type / registration-year time
series) are added as new public helpers in
`backend/app/modules/vehicles/generic_aggregates.py` (new module —
keeps `stats.py` and `regional.py` from ballooning further; mirrors
the precedent of `regional.py` carving out from `stats.py`). All
chart-shaped tools build a `ChartSpec` inside the tool body before
returning so any drift is caught at the validation boundary
(REQ-12 / REQ-13). The agent system prompt
(`backend/app/modules/chat/agent.py`) gains a "tool-selection rubric"
clause that names the four new tools as the preferred entry points
for filter-rich questions, pins the wall-clock relative-window
semantics (REQ-3 / Q6), explicitly mentions the `Nuasmeninta`
exclusion (REQ-8), and lists the canonical `KEB_PAVADINIMAS` body-
type values (Q11 — pinned by the T01 data-pull). Caching reuses the
existing per-helper Redis pattern with a deterministic
`(tool_name, sorted_args, snapshot_date)` key (REQ-10).

## Architecture

### Sequence — representative tool call

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend (ChatDrawer)
    participant R as POST /api/v1/chat
    participant A as Pydantic AI Agent (Gemini Pro)
    participant T as get_count tool
    participant H as _build_generic_filters
    participant V as vehicles.generic_aggregates.count_vehicles
    participant C as Redis cache
    participant DB as Postgres

    U->>FE: "How many BMWs in Kaunas?"
    FE->>R: POST {message, history}
    R->>A: agent.iter(...)
    A-->>R: reasoning frame ("Calling get_count...")
    A->>T: get_count(marke=["BMW"], region=["KAU"])
    T->>T: resolve snapshot_date (latest)
    T->>H: build predicates (region+marke+status=active, exclude Nuasmeninta)
    H-->>T: list[ColumnElement[bool]]
    T->>V: count_vehicles(session, snapshot_date, predicates)
    V->>C: GET cache key (tool=get_count, args=..., snapshot_date=...)
    alt cache hit
        C-->>V: cached int
    else cache miss
        V->>DB: SELECT COUNT(*) FROM vehicle_snapshots WHERE ...
        DB-->>V: int
        V->>C: SET key=int, TTL
    end
    V-->>T: int
    T-->>A: int
    A-->>R: text frame ("There are N BMWs in Kaunas...")
    R-->>FE: NDJSON frames
    FE->>U: rendered answer
```

### Class / module layout — new tool surface

```mermaid
classDiagram
    class chat_tools_py {
        +get_count(ctx, **filters) int
        +get_top_by_metric(ctx, group_by, metric, n, **filters) ChartSpec
        +get_time_series(ctx, metric, granularity, group_by, **filters) ChartSpec
        +get_distribution(ctx, buckets_of, group_by, **filters) ChartSpec
        -_build_generic_filters(...) list~ColumnElement~
        -_BODY_TYPE_NORMALIZER : dict
        -_KEB_PAVADINIMAS_VALUES : tuple~str~
        -_REGION_ALIASES : dict (existing)
        -_FUEL_ALIASES : dict (existing)
        -_OWNER_TYPE_ALIASES : dict (existing)
    }
    class generic_aggregates_py {
        +count_vehicles(session, snapshot_date, predicates) int
        +top_by_metric(session, snapshot_date, group_by, metric, n, predicates, **opts) list~dict~
        +time_series(session, snapshot_date, metric, granularity, group_by, predicates) list~dict~
        +distribution(session, snapshot_date, buckets_of, group_by, predicates) list~dict~
        +import_rate_denominator(session, snapshot_date, group_by, predicates_no_dates) dict~str,int~
    }
    class agent_py {
        +SYSTEM_PROMPT (extended with tool-selection rubric)
        +build_agent() Agent
    }
    class schemas_py {
        +ChartSpec (unchanged — multi-series via y_keys)
    }
    chat_tools_py --> generic_aggregates_py : queries
    chat_tools_py --> schemas_py : ChartSpec
    agent_py --> chat_tools_py : build_tools()
    generic_aggregates_py --> models_VehicleSnapshot : SELECT
```

## File plan

Files this feature creates or modifies. Absolute paths from repo
root. Grouped by phase. The 10 existing narrow tools and their tests
are untouched (REQ-11).

### Create — backend

- `/Users/netc/DEVELOPMENT/autointel/backend/app/modules/vehicles/generic_aggregates.py`
  — new module with the 5 new SQL helpers
  (`count_vehicles`, `top_by_metric`, `time_series`,
  `distribution`, `import_rate_denominator`). Mirrors the
  module-discipline of `regional.py` (no route imports; pure SQL
  emission against `VehicleSnapshot`).
- `/Users/netc/DEVELOPMENT/autointel/backend/tests/chat/test_generic_filters.py`
  — unit tests for `_build_generic_filters` (each filter axis,
  combined axes, `Nuasmeninta` exclusion, `RIDA=0` exclusion vs
  `include_zero_mileage`).
- `/Users/netc/DEVELOPMENT/autointel/backend/tests/chat/test_generic_tools.py`
  — unit tests per new tool, per metric, per `group_by`, per chart
  shape, against the existing `sample-brand-model.csv` fixture
  augmented with body-type / registration-date / status / mileage
  rows.
- `/Users/netc/DEVELOPMENT/autointel/backend/tests/chat/test_question_coverage.py`
  — integration smoke tests for the 20-row Question Coverage table
  (REQ acceptance), each row asserts a `FunctionModel`-stubbed agent
  picks the right tool with the right argument shape.
- `/Users/netc/DEVELOPMENT/autointel/backend/tests/vehicles/test_generic_aggregates.py`
  — unit tests for `generic_aggregates.py` (one query type per
  helper, against in-memory snapshot rows).

### Modify — backend

- `/Users/netc/DEVELOPMENT/autointel/backend/app/modules/chat/tools.py`
  — add `_KEB_PAVADINIMAS_VALUES` constant (T01 data pull),
  `_BODY_TYPE_NORMALIZER` (lowercase-keyed identity table for v1
  passthrough), `_build_generic_filters`, and the four new tool
  bodies. Extend `build_tools()` to register the 4 new tools
  (returns 14 total). Existing 10 tool functions and aliases stay
  byte-identical.
- `/Users/netc/DEVELOPMENT/autointel/backend/app/modules/chat/agent.py`
  — extend the `SYSTEM_PROMPT` constant with: (a) tool-selection
  rubric naming `get_count` / `get_top_by_metric` / `get_time_series`
  / `get_distribution` as preferred entry points for filter-rich
  questions; (b) wall-clock relative-window note ("'last 12 months'
  resolves to `datetime.utcnow()` at tool-call time"); (c) the
  Lithuanian `KEB_PAVADINIMAS` enum from the T01 data pull;
  (d) `Nuasmeninta` exclusion mention; (e) one or two few-shot
  examples ("How many BMWs in Kaunas" → `get_count(marke=["BMW"],
  region=["KAU"])`). No code-flow changes — only the prompt string.
- `/Users/netc/DEVELOPMENT/autointel/backend/app/modules/chat/schemas.py`
  — **no changes**. The existing `ChartSpec` shape covers
  multi-series line (`y_keys: list[str]`), stacked bar
  (`stacked=true`), and 2-D categorical cross-tabs (`stacked=true`
  with `x_key`+`y_keys` re-shaped per-tool). Re-validated by T08
  before close-out.

### Modify — backend (HUMAN-GATED — flagged, not run by implementer)

- `/Users/netc/DEVELOPMENT/autointel/backend/alembic/versions/<NNNN>_ai_generic_tools_indexes.py`
  — new migration adding three composite indexes (see "Index
  planning" below). T09 produces the migration file but does NOT run
  `alembic upgrade`. Implementer surfaces the recommendation in the
  task notes; the user runs the upgrade out of band.

### Notes / docs

- `/Users/netc/DEVELOPMENT/autointel/docs/specs/ai-chat-generic-tools/notes.md`
  — implementer scratchpad: T01 records the
  `KEB_PAVADINIMAS` distinct-value query result (the pinned
  Lithuanian body-type list). T10 records the live-Vertex smoke
  transcript for the 5 representative questions.

## Data model

No DB schema changes. v1 adds **no Postgres tables, no columns, no
ENUMs** — the four new tools query existing columns on
`vehicle_snapshots` (`marke`, `komercinis_pav`, `gamybos_metai`,
`pirm_reg_data_lt`, `keb_pavadinimas`, `apskritis_id`,
`degalai_id` / `fuel_category`, `vald_tipas_id`, `dae_statusas_id`,
`rida`, `kilmes_salis`).

The recommended **alembic migration** in T09 adds three composite
indexes (HUMAN-GATED — see "Index planning" below).

### SQL shape per metric

| Metric | SQL fragment | Notes |
|---|---|---|
| `count` | `COUNT(*)` over filtered rows | aggregate-only; no row identity |
| `avg_mileage` | `AVG(rida)` with `WHERE rida > 0` | `include_zero_mileage=true` drops the `rida > 0` guard (REQ-7) |
| `avg_age` | `AVG(snapshot_year - gamybos_metai)` | snapshot_year resolved from `snapshot_date`; rows with NULL `gamybos_metai` excluded |
| `avg_mileage_per_year` | `AVG(rida * 1.0 / NULLIF(snapshot_year - gamybos_metai, 0))` | guard against div-zero for current-year vehicles; `WHERE rida > 0` unless `include_zero_mileage=true` |
| `pct_older_than_N` | `100.0 * COUNT(*) FILTER (WHERE snapshot_year - gamybos_metai > N) / NULLIF(COUNT(*), 0)` | `older_than` integer arg, default 15 |
| `pct_active` | `100.0 * COUNT(*) FILTER (WHERE dae_statusas.code='T') / NULLIF(COUNT(*), 0)` | **status filter implicitly relaxed to `"all"`** (otherwise denominator excludes deregistered ⇒ always 100%); enforced inside the tool body |
| `import_rate` | `count(rows in window) / NULLIF(count(rows in fleet), 0)` | numerator: predicates incl. `reg_date_*`; denominator: same predicates with `reg_date_*` stripped (REQ-2 / Q10). Returned as `float`, typically 0.0–1.0 |

### Filter axis → SQL mapping

| Filter axis | Column | Predicate shape |
|---|---|---|
| `marke` | `marke` (text) | `marke IN (...)` |
| `modelis` | `komercinis_pav` (text) | `komercinis_pav IN (...)` |
| `year_from` / `year_to` | `gamybos_metai` (BigInt) | `gamybos_metai BETWEEN x AND y` |
| `reg_date_from` / `reg_date_to` | `pirm_reg_data_lt` (Date) | `pirm_reg_data_lt BETWEEN d1 AND d2` |
| `region` | `apskritis_id` (FK) or `savivaldybe` (text) | `EXISTS` against `apskritis` lookup OR `savivaldybe IN (...)`; auto-detected per Q3 |
| `fuel` | `degalai_id` (FK) | `EXISTS` against `degalai` lookup |
| `body_type` | `keb_pavadinimas` (text) | `keb_pavadinimas IN (...)` (Lithuanian-only per Q11) |
| `owner_type` | `vald_tipas_id` (FK) | `EXISTS` against `vald_tipas` lookup |
| `status` | `dae_statusas_id` (FK) | `EXISTS` against `dae_statusas` (`code='T'` for active, `'N'` for deregistered, no filter for `"all"`) |
| `age_min` / `age_max` | `gamybos_metai` (BigInt) | derived `snapshot_year - gamybos_metai BETWEEN ...` |
| `mileage_min` / `mileage_max` | `rida` (BigInt) | `rida BETWEEN ...` |
| `origin_country` | `kilmes_salis` (text) | `kilmes_salis IN (...)` |
| `origin_bloc` | `kilmes_salis` (text) | `kilmes_salis IN (...)` via the existing `_origin_bloc_to_codes` mapping |
| `Nuasmeninta` exclusion (REQ-8) | `marke` | `marke != 'Nuasmeninta' OR marke IS NULL` (always-on, never user-suppressed in v1) |

### `KEB_PAVADINIMAS` enum (T01 data-pull)

Pinned in `tools.py` as a tuple constant
`_KEB_PAVADINIMAS_VALUES: tuple[str, ...]`. Implementer records the
exact distinct-value list (and the production query ran to obtain it)
in `notes.md` after T01. Expected ~15–25 entries based on the spec
sample (`Sedanas`, `Universalas`, `Daugiatikslis`, `Hečbekas`, …).

### Region granularity auto-detection (Q3)

Inside `_build_generic_filters` and the
`top_by_metric(group_by="region")` path:

1. If no `region` filter ⇒ county granularity (10 buckets via
   `apskritis.code`).
2. If every supplied `region` value normalises to a county code
   (10 valid 3-letter codes via existing `_REGION_ALIASES`) ⇒ county
   granularity.
3. If any value matches a `savivaldybe` (municipality) ⇒
   municipality granularity (the 60 `SAVIVALDYBE` values; auto-
   detect by absence-from-county-aliases).
4. Mixed county + municipality ⇒ county granularity (municipalities
   are treated as their parent counties — REQ-2 acceptance).

Helper `_classify_region_granularity(values: list[str] | None) -> Literal["county", "municipality"]`
documents the rule + carries a unit test per branch.

## Tool surface — argument schemas

Each tool's signature is also its LLM-visible JSON-arg schema (Pydantic
AI inspects the function signature). Arguments are **flat scalars +
`list[str]`** for LLM ergonomics; the bodies normalise via the
existing `_REGION_ALIASES` / `_FUEL_ALIASES` / `_OWNER_TYPE_ALIASES` +
new `_BODY_TYPE_NORMALIZER` (passthrough/canonical lookup for v1).

```python
async def get_count(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
    *,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    reg_date_from: date | None = None,
    reg_date_to: date | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    body_type: list[str] | None = None,
    owner_type: list[str] | None = None,
    status: Literal["active", "deregistered", "all"] = "active",
    age_min: int | None = None,
    age_max: int | None = None,
    mileage_min: int | None = None,
    mileage_max: int | None = None,
    include_zero_mileage: bool = False,
    origin_country: list[str] | None = None,
    origin_bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"] | None = None,
) -> int: ...

async def get_top_by_metric(
    ctx: RunContext[ChatToolDeps],
    group_by: Literal["marke", "modelis", "region", "fuel", "body_type", "year", "origin_country"],
    metric: Literal[
        "count", "avg_mileage", "avg_age", "avg_mileage_per_year",
        "pct_older_than_N", "pct_active", "import_rate",
    ] = "count",
    n: int = 10,
    older_than: int = 15,
    snapshot_date: date | None = None,
    *,
    # ... same filter axes as get_count ...
) -> ChartSpec: ...

async def get_time_series(
    ctx: RunContext[ChatToolDeps],
    metric: Literal["count", "avg_mileage", "avg_age"] = "count",
    granularity: Literal["month", "quarter", "year"] = "month",
    group_by: Literal["fuel", "body_type", "marke", "region", "owner_type"] | None = None,
    snapshot_date: date | None = None,
    *,
    # ... same filter axes as get_count, plus default reg_date window
    # = utcnow() - 36mo when both reg_date_from and reg_date_to are None ...
) -> ChartSpec: ...

async def get_distribution(
    ctx: RunContext[ChatToolDeps],
    buckets_of: Literal[
        "mileage_range", "age_range", "year_range", "registration_year_range",
        "fuel", "body_type", "marke", "region", "owner_type",
    ],
    group_by: Literal["fuel", "body_type", "marke", "region", "owner_type"] | None = None,
    snapshot_date: date | None = None,
    *,
    # ... same filter axes as get_count ...
) -> ChartSpec: ...
```

## ChartSpec mapping per tool

| Tool | `type` | `x_key` | `y_keys` | `stacked` | Notes |
|---|---|---|---|---|---|
| `get_top_by_metric` | `bar` | group key (`brand`, `model`, …) | `["value"]` | `false` | sorted desc by value; rows ≤ `n`; `value` is float for ratio metrics, int for counts |
| `get_time_series` (no group_by) | `line` | bucket label (`"2026-01"`, `"2026-Q1"`, `"2026"`) | `["value"]` | `false` | single series |
| `get_time_series` (group_by) | `line` | bucket label | one entry per series + `"Other"` if cardinality > 8 | `false` | top-8 by total + `Other` (REQ-3 / Q5) |
| `get_distribution` (no group_by) | `bar` | bucket label | `["count"]` | `false` | range buckets fixed; categorical buckets auto-derived |
| `get_distribution` (group_by) | `bar` | bucket label | one entry per series + `"Other"` | `true` | top-8 by total + `Other`; renders as stacked bar |

For the `pct_*` and `import_rate` metrics on `get_top_by_metric`,
the tool body emits a `meta` field inside the chart payload (via
`y_label="% (older than 15)"` or similar) so the chat-side wording
can describe units; the existing `<InlineChart>` already renders
`y_label` (REQ-13).

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| POST | `/api/v1/chat` | `ChatRequest` JSON (unchanged) | `application/x-ndjson` stream of `ChatFrame` lines | session cookie |

No new HTTP routes. The 4 new tools are reachable only via the LLM-
driven `agent.iter()` inside the existing route. OpenAPI delta is
empty; `make generate-client` is a no-op for this feature.

## Caching (REQ-10)

Each new tool is wrapped with the existing per-helper Redis cache
pattern:

- Cache key shape: `chat:tool:<tool_name>:<sorted-arg-json>:<snapshot_date_iso>`
- TTL: matches the existing `STATS_CACHE_TTL_SECONDS` from
  `app.core.cache` (mirrors the 10 narrow tools).
- Argument canonicalisation: lists are sorted before serialisation,
  `None` is dropped, dates are rendered as ISO strings; this makes
  the key deterministic for `(tool_name, sorted(args), snapshot_date)`
  per REQ-10 acceptance.
- Invalidation: the existing snapshot-import-time cache flush already
  drops every key under the `chat:tool:*` namespace; no new
  invalidation hook needed.
- Test: `test_generic_tools.py` includes one cache-hit test per tool
  (call twice; assert the underlying SQL helper is invoked exactly
  once via `monkeypatch.setattr`).

## Index planning (REQ-9)

Goal: keep all four new tools under <2s P95 on the production
~2.4M-row snapshot. Existing fact-table indexes from prior specs
already cover `(snapshot_date)`, `(snapshot_date, marke)`,
`(snapshot_date, gamybos_metai)`. The four new tools need three
additional composite indexes:

1. `ix_vehicle_snapshots_snap_status_marke` on
   `(snapshot_date, dae_statusas_id, marke)` — covers the
   highest-volume combo (status filter + brand filter), used by
   `get_count` / `get_top_by_metric(group_by="marke")` / `get_time_series`.
2. `ix_vehicle_snapshots_snap_pirm_reg_data_lt` on
   `(snapshot_date, pirm_reg_data_lt)` — covers all
   registration-date filtering and the time-series tool's
   `date_trunc(...)` GROUP BY.
3. `ix_vehicle_snapshots_snap_keb_pavadinimas` on
   `(snapshot_date, keb_pavadinimas)` — covers the body_type
   filter and the `body_type` group_by/distribution buckets.

`(snapshot_date, gamybos_metai)` is already indexed (per
`fleet-overview-dashboard` + `vehicle-age-fallback`) — no new
mileage-side index proposed in v1; if the EXPLAIN on `get_top_by_metric(metric="avg_mileage", age_min=5, age_max=10)`
shows a sequential scan in T10's smoke, T09's migration adds a fourth
`(snapshot_date, rida)` index (flagged as conditional in the task
description).

**HUMAN-GATED.** Per `CLAUDE.md`, alembic migrations are
human-gated. T09 produces the migration file (`backend/alembic/versions/<NNNN>_ai_generic_tools_indexes.py`)
but does NOT run `alembic upgrade`. The user runs the upgrade
manually after reviewing.

## Test strategy

- **Unit (T02 / T03 / T04 / T05 / T06)**: per-tool happy path + each
  filter axis + each metric + each `group_by` + each `buckets_of`
  enum value. Built against the existing
  `backend/tests/_fixtures/sample-brand-model.csv` augmented with
  enough body-type / registration-date / mileage variety to cover
  all 9 axes. Mocking pattern: tools called with a hand-built
  `RunContext[ChatToolDeps]` (same as `test_tools.py`); no Vertex
  AI; no `Agent`.
- **Unit — clock mocking (T05 / T08)**: relative-window tests
  freeze `datetime.utcnow()` (using `freezegun` if available, else
  monkeypatch the module-level `_now()` helper that the tools
  import for testability). Asserts that
  `get_time_series` with no `reg_date_*` filters defaults to
  `utcnow() - 36mo` and that "last 12 months" semantics are
  honoured.
- **Unit — `_build_generic_filters` (T02)**: each filter axis tested
  in isolation, asserts SQL clause shape via SQLAlchemy's
  `compile(...)` text representation. Pins that the same input
  produces the same SQL clause across all four tools (REQ-5
  acceptance — single shared helper).
- **Unit — Nuasmeninta exclusion (T02)**: assert every
  `_build_generic_filters` output includes the
  `marke != 'Nuasmeninta'` predicate; assert seeded `Nuasmeninta`
  rows do not appear in any tool's output across a
  representative test for each tool.
- **Unit — pct_active relaxation (T04)**: `get_top_by_metric(metric="pct_active", status="active")`
  asserts the tool internally re-routes to `status="all"` (otherwise
  every result would be 100% by definition) and emits a one-line
  warning in `Logfire`/log so the chat side can mention it.
- **Unit — import_rate denominator (T04)**: dedicated test asserts
  the denominator query is built **without** the `reg_date_*`
  predicates. Pin both the numerator and denominator SQL clauses
  via compile.
- **Unit — top-8 + Other cap (T05 / T06)**: seeded with 12
  distinct-fuel rows; assert resulting `y_keys` length is 9
  (top-8 + `Other`).
- **Integration — Question Coverage (T08)**: 20-row table from
  spec.md gets one test per row using `FunctionModel` stub agent
  (per ADR-0024 test pattern). Each test asserts the agent picks
  the correct tool and forwards the correct argument shape — not
  the answer's value (the value comes from real SQL on a
  small fixture and varies; the assertion is on `tool_name +
  args`).
- **Integration — region auto-detect (T08)**: Q19
  ("Cities with highest concentration of >12yr old") asserts
  `get_top_by_metric(group_by="region", region=[<municipality>], age_min=12)`
  picks the municipality granularity branch.
- **Manual smoke (T10)**: `make backend-dev` + live Vertex; ask 5
  representative questions (e.g. Q1, Q3, Q8, Q11, Q20 from the
  coverage table); record full transcript (NDJSON frames + chart
  payloads) in `notes.md`.
- **Gate**: `make check-backend` must be green at every task close.
  Frontend gate is N/A — REQ-13 is no-frontend-changes.

## Risks & rollback

- **Risk**: LLM continues picking the older narrow tools out of
  habit even when the new generic tools fit better.
  - **Mitigation**: T07 system-prompt rubric explicitly names the
    four new tools as the preferred entry points for filter-rich
    questions and includes 2–3 few-shot examples ("How many BMWs
    in Kaunas" → `get_count(marke=["BMW"], region=["KAU"])`).
    T08's Question Coverage tests use a `FunctionModel` stub that
    mirrors the production system prompt — if the rubric is too
    weak, the coverage tests fail on tool-pick. T10's live smoke
    is the final check.
- **Risk**: Wall-clock relative-window semantics introduce time-
  dependent test flakiness.
  - **Mitigation**: every relative-window test mocks the clock via
    a module-level `_now()` helper imported by the tools (T05 +
    T08). Production code calls `_now()` instead of
    `datetime.utcnow()` directly so tests can monkeypatch a single
    seam.
- **Risk**: `import_rate` denominator (no `reg_date_*` filter) is
  subtle — easy to leak the date filter and silently get 1.0
  everywhere.
  - **Mitigation**: T04 includes a dedicated `test_import_rate_denominator_strips_reg_date`
    test that asserts the denominator's SQL clauses do NOT include
    `pirm_reg_data_lt` predicates; pinned by compile-text.
- **Risk**: Region granularity auto-detection (Q3) gets the wrong
  branch when the user asks about cities by name.
  - **Mitigation**: T02 includes `_classify_region_granularity`
    unit tests for every branch; the tool docstring documents the
    rule for the LLM; the system-prompt rubric in T07 mentions
    "if you mention specific city / municipality names, expect
    municipality buckets in the chart".
- **Risk**: 2-D categorical cross-tab (`get_distribution` with two
  categorical axes) doubles the chart-shape surface area.
  - **Mitigation**: T06 includes a frontend rendering smoke test
    (jsdom + `<InlineChart>`) for the `buckets_of=fuel,
    group_by=marke` case to confirm the existing component
    renders a stacked bar with categorical x-axis correctly. If
    rendering fails, the design falls back to a numeric `meta`
    field describing the cross-tab in prose.
- **Risk**: `KEB_PAVADINIMAS` distinct values change between the
  data pull and production at deploy time.
  - **Mitigation**: T01 records the exact query + result in
    `notes.md`; the constant in `tools.py` is a Python tuple, easy
    to refresh in a follow-up commit when the next snapshot lands.
    Unknown body-type values pass through verbatim (existing
    convention) — the `IN (...)` will simply not match, which is
    the documented behaviour.
- **Risk**: Index migration (T09) is HUMAN-GATED — implementer
  must NOT run `alembic upgrade`.
  - **Mitigation**: T09 description spells the constraint
    explicitly. The migration file is produced and committed; the
    user runs the upgrade out of band. T10's smoke is the
    P95-target check post-upgrade.
- **Risk**: Adding indexes on a 2.4M-row table holds a brief lock.
  - **Mitigation**: migration uses `CREATE INDEX CONCURRENTLY`
    where possible (Postgres-specific, but ADR-0001 pins
    Postgres); the migration is `op.execute(...)` of the raw SQL
    so alembic doesn't wrap it in a transaction.
- **Rollback**: `git revert <merge-sha>` is safe — no DB schema
  change in the implementer-touched commits (only the index
  migration, which is HUMAN-GATED). The 10 narrow tools and their
  tests are unchanged, so reverting only loses the 4 new tools +
  the system-prompt extension.

## Dependencies

Upstream specs / decisions that must be done first:

- `docs/specs/ai-fleet-chat/spec.md` — accepted; the 10-tool surface
  this design extends.
- `docs/specs/ai-fleet-chat/design.md` — accepted; the existing
  ChartSpec, frame protocol, and tool registration pattern this
  design reuses verbatim.
- `docs/decisions/0024-ai-agent-stack.md` — accepted; Option A
  bounded-tools posture this design preserves.
- `docs/decisions/0009-redis-cache-and-celery-broker.md` — accepted;
  cache-key conventions reused.
- `docs/decisions/0011-observability.md` — accepted; Logfire span
  per turn (no changes — the new tools inherit).
- `docs/findings.md` — schema reference for `KEB_PAVADINIMAS`,
  `PIRM_REG_DATA_LT`, `DAE_STATUSAS`, `RIDA`, `GAMYBOS_METAI`,
  `Nuasmeninta`.

## Decisions recorded

- No new ADRs for this feature. The design stays inside the
  posture set by ADR-0024 (Option A bounded tools, no SQL hatch),
  ADR-0009 (Redis cache), and ADR-0011 (Logfire spans).
