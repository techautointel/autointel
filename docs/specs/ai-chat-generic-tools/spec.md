# Spec: AI Chat Generic Tools

> **Slug:** `ai-chat-generic-tools`  **Priority:** P0  **Source:** `docs/features.md#ai-2-market-insights-p0` (extends `docs/specs/ai-fleet-chat/`)

## Summary

Extend the AI fleet-chat agent (per ADR-0024, Option A "bounded tools only")
with four generic, composable tools — `get_count`, `get_top_by_metric`,
`get_time_series`, `get_distribution` — that together unlock ~90% of the
question shapes real users ask. The current 10 narrow tools in
`backend/app/modules/chat/tools.py` honor only 6 filter axes on 3 of those
tools, expose no registration-date / body-type / status / age-range /
mileage-range filters, and offer no avg-mileage or avg-age aggregation. As a
result the agent answers ~2/19 user-validated questions (e.g. "Top BMW models"
works; "How many BMWs in Kaunas", "Q1 2026 new vehicles", "Top 5 makes 5–10yr
by avg mileage", "Diesel universals imported 2024", "Most deregistered makes"
all fail). This spec adds the missing tools and three currently-hidden axes
(`KEB_PAVADINIMAS` body type, `PIRM_REG_DATA_LT` registration date,
`DAE_STATUSAS` status) without violating ADR-0024's no-SQL-hatch posture.
Existing 10 tools coexist for backward compatibility; the agent system prompt
steers the LLM to prefer the new generic tools when applicable.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

### Tool surface

- **REQ-1**: WHEN the agent needs a single-number count of vehicles matching
  arbitrary filters, THE SYSTEM SHALL provide a `get_count(filters) -> int`
  tool that AND-combines all supplied filter axes and returns an integer
  count for the resolved snapshot.
  - **Acceptance**:
    - Tool is registered as a `pydantic_ai.Tool` via `build_tools()` in
      `backend/app/modules/chat/tools.py`.
    - Filter axes (all optional): `marke`, `modelis`, `year_from`, `year_to`
      (production year), `reg_date_from`, `reg_date_to` (`PIRM_REG_DATA_LT`),
      `region`, `fuel`, `body_type`, `owner_type`, `status`, `age_min`,
      `age_max`, `mileage_min`, `mileage_max`, `origin_country`,
      `origin_bloc`. See REQ-5 for canonical vocabulary.
    - When no filters are passed, returns the count of vehicles matching the
      `status` default (REQ-6) on the latest snapshot.
    - With `marke=["BMW"]` + `region=["KAU"]` on the production dataset,
      returns the same integer the equivalent SQL `SELECT COUNT(*)` query
      returns against the snapshot fact table.
    - Snapshot defaulting matches the existing tool convention: omit
      `snapshot_date` ⇒ resolve via `services.resolve_snapshot_date`.

- **REQ-2**: WHEN the agent needs a top-N grouping with a chosen aggregation,
  THE SYSTEM SHALL provide a
  `get_top_by_metric(group_by, metric, n=10, filters) -> ChartSpec` tool that
  returns a chart-ready bar-chart payload.
  - **Acceptance**:
    - `group_by ∈ {marke, modelis, region, fuel, body_type, year,
      origin_country}`.
    - `metric ∈ {count, avg_mileage, avg_age, avg_mileage_per_year,
      pct_older_than_N}`. (`pct_active` is flagged in Open questions; do
      not ship until resolved — Q4.)
    - For `metric="pct_older_than_N"`, an integer parameter `older_than`
      (default 15) selects the threshold.
    - Same filter axes as `get_count`.
    - Returns a `ChartSpec` (type=`bar`) with `data` length ≤ `n`; rows are
      sorted by the chosen metric desc.
    - "Top 5 makes between 5–10 years old by avg mileage"
      (`group_by=marke, metric=avg_mileage, n=5, age_min=5, age_max=10`)
      returns 5 rows with `value` in km, computed only over rows where
      `RIDA > 0` (REQ-7).

- **REQ-3**: WHEN the agent needs a registration-date time series, THE SYSTEM
  SHALL provide a
  `get_time_series(metric, granularity, filters, group_by=None) -> ChartSpec`
  tool that returns a line-chart payload (multi-series when `group_by` is
  set).
  - **Acceptance**:
    - `metric ∈ {count, avg_mileage, avg_age}`.
    - `granularity ∈ {month, quarter, year}`.
    - `group_by` (optional) `∈ {fuel, body_type, marke, region, owner_type}`
      — multi-series split when set.
    - `reg_date_from` / `reg_date_to` define the visible window; when both
      are absent, the default window is the last 36 months relative to the
      snapshot semantics resolved in Open question Q6.
    - Same filter axes as `get_count`.
    - Returns a `ChartSpec` whose `type="line"`, `x_key` is the bucket label
      (`"2026-01"` for month, `"2026-Q1"` for quarter, `"2026"` for year),
      and `y_keys` is one entry per series.
    - "How many new vehicles in Q1 2026" (`reg_date_from=2026-01-01,
      reg_date_to=2026-03-31, granularity=month, metric=count`) returns 3
      buckets summing to the total Q1 2026 first-LT-registrations.
    - Multi-series cardinality is capped per Open question Q5; an `Other`
      bucket rolls up the tail when applicable.

- **REQ-4**: WHEN the agent needs a distribution of a measure across buckets,
  THE SYSTEM SHALL provide a
  `get_distribution(buckets_of, group_by=None, filters) -> ChartSpec` tool
  that returns a stacked-or-grouped bar-chart payload.
  - **Acceptance**:
    - `buckets_of ∈ {mileage_range, age_range, year_range,
      registration_year_range}`.
    - Bucket boundaries (fixed in v1):
      - `mileage_range`: 0–50k, 50–100k, 100–150k, 150–200k, 200–300k, 300k+
      - `age_range`: 0–3, 4–6, 7–10, 11–15, 16–20, 21+
    - `group_by` (optional) `∈ {fuel, body_type, marke, region, owner_type}`.
    - Same filter axes as `get_count`.
    - Returns a `ChartSpec` whose `type="bar"`, `stacked=true` when
      `group_by` is set, and `x_key` is the bucket label.
    - "Distribution by mileage range across fuel types"
      (`buckets_of=mileage_range, group_by=fuel`) returns 6 x-buckets with
      one stacked bar segment per distinct fuel value (top-N capped per
      Open question Q5).
    - Rows excluded by REQ-7 (anonymization, `RIDA=0`) are documented in the
      payload meta or summarised in the chat answer; agent is told to
      mention the exclusion when material.

### Filter vocabulary + canonical axes

- **REQ-5**: WHEN any of the four new tools receives filter values, THE
  SYSTEM SHALL accept the same canonical vocabulary across all four tools
  and normalise common synonyms before SQL execution.
  - **Acceptance**:
    - Canonical axes (passed identically to all 4 tools):
      - `marke`: `list[str]`, UPPERCASE registry strings (e.g. `["BMW"]`).
      - `modelis`: `list[str]`, UPPERCASE.
      - `year_from`, `year_to`: `int` (production year, inclusive).
      - `reg_date_from`, `reg_date_to`: ISO date string
        (`PIRM_REG_DATA_LT` filter, inclusive).
      - `region`: `list[str]`, accepting the 10 county codes (`VIL/KAU/KLA/
        ŠIA/PAN/ALY/MAR/TAU/TEL/UTE`), full county names, or municipality
        names; normalised via the same alias table as the existing
        narrow tools (`_REGION_ALIASES`). Granularity (county vs
        municipality) is decided per Open question Q3.
      - `fuel`: `list[str]`, Lithuanian (`Benzinas/Dyzelinas/Elektra/
        Dujos`) or English (`petrol/diesel/electric/gas`) — normalised
        via the existing `_FUEL_ALIASES` table.
      - `body_type`: `list[str]`, Lithuanian `KEB_PAVADINIMAS` values
        (`Sedanas`, `Universalas`, `Daugiatikslis`, `Hečbekas`, …) or
        English aliases (`sedan`, `wagon`, `mpv`, `hatchback`); a new
        `_BODY_TYPE_ALIASES` table is added in `tools.py`.
      - `owner_type`: `list[str]`, `Fizinis/Juridinis` or
        `private/corporate` — existing `_OWNER_TYPE_ALIASES` reused.
      - `status`: `"active" | "deregistered" | "all"` — maps to
        `DAE_STATUSAS` (`T` for active, `N` for deregistered).
      - `age_min`, `age_max`: `int` years; derived as
        `snapshot_year - GAMYBOS_METAI`.
      - `mileage_min`, `mileage_max`: `int` km, applied against `RIDA`.
      - `origin_country`: `list[str]`, 3-letter `KILMES_SALIS` codes or
        full country names.
      - `origin_bloc`: `"Domestic" | "EU" | "Non-EU" | "Unknown"`.
    - Unknown values pass through verbatim (existing convention) — the
      `EXISTS` subquery will simply not match.
    - All four tools share a single `_build_generic_filters(...)` helper
      that constructs the SQL filter clauses; tests pin that the same
      input produces the same SQL clause across tools.

### Defaults + data-quality semantics

- **REQ-6**: WHEN a tool is called without an explicit `status`, THE SYSTEM
  SHALL default to `status="active"` (i.e. `DAE_STATUSAS = "T"`) on all four
  new tools, matching the existing narrow-tool default behavior, and SHALL
  expose `status="all"` and `status="deregistered"` as opt-in alternatives.
  - **Acceptance**:
    - Tool docstrings explicitly document the default.
    - Calling `get_count(marke=["VOLVO"])` returns the same integer as
      `get_count(marke=["VOLVO"], status="active")`.
    - Question Q15 ("most commonly deregistered makes") is answerable via
      `get_top_by_metric(group_by=marke, metric=count, status="deregistered")`.
    - Whether some tools should default differently is flagged as Open
      question Q2 — REQ remains as written until that resolves.

- **REQ-7**: WHEN a tool computes a mileage aggregation (`avg_mileage`,
  `avg_mileage_per_year`, mileage-range bucketing), THE SYSTEM SHALL exclude
  rows where `RIDA = 0` by default and SHALL document this in the tool
  docstring.
  - **Acceptance**:
    - `avg_mileage` over the full active fleet on the production dataset
      matches the same computation when `WHERE RIDA > 0` is applied
      directly via SQL.
    - `mileage_range` bucketing places `RIDA > 0` rows; rows with
      `RIDA = 0` or `NULL` are not silently dumped into the `0–50k`
      bucket. Whether they get their own `Unknown` bucket vs full
      exclusion is flagged as Open question Q8.
    - Docstring text on each affected tool reads (or equivalent):
      "Rows where mileage is unrecorded (`RIDA = 0`) are excluded by
      default."

- **REQ-8**: WHEN any of the four new tools encounters anonymized rows
  (`Nuasmeninta` per `docs/findings.md` privacy note: `MARKE`,
  `KOMERCINIS_PAV`, etc. replaced when `VALD_TIPAS = "Fizinis"` and the
  `MARKE+KOMERCINIS_PAV+SAVIVALDYBE` combination is unique), THE SYSTEM
  SHALL handle them per the policy resolved in Open question Q1.
  - **Acceptance**:
    - Behaviour is deterministic across all four tools (same policy
      everywhere — no mixed semantics).
    - Tool docstrings document the chosen policy so the LLM can mention
      it in answers when material.
    - Until Q1 is resolved, the spec does not pin the exact behaviour;
      `/plan` is blocked on this question.

### Performance + caching + safety

- **REQ-9**: WHEN any of the four new tools is invoked, THE SYSTEM SHALL
  return within <2s P95 on the production dataset (~2.4M rows).
  - **Acceptance**:
    - A representative invocation per tool, measured against the
      production-shape DB (post-import), completes in <2s P95 over a
      30-call sample.
    - Index requirements are surfaced in `design.md`. Adding new indexes
      is human-gated per `CLAUDE.md` (alembic migrations); the
      implementer raises rather than runs.

- **REQ-10**: WHEN any of the four new tools is invoked with the same
  argument set within the cache TTL window, THE SYSTEM SHALL serve the
  result from the Redis cache per ADR-0009.
  - **Acceptance**:
    - Cache key derivation is deterministic for a given `(tool_name,
      sorted(filter args), snapshot_date)` tuple — same args ⇒ same key.
    - A repeat call within the TTL skips the SQL execution path
      (verifiable via test asserting the underlying SQL helper is not
      called twice).
    - Cache invalidation on snapshot import follows the existing
      pattern used by the 10 narrow tools.

- **REQ-11**: WHEN the four new tools are added, THE SYSTEM SHALL keep the
  existing 10 narrow tools registered and operational for backward
  compatibility, AND the agent system prompt SHALL be updated to steer the
  LLM toward the new generic tools when applicable.
  - **Acceptance**:
    - `build_tools()` returns the 10 existing tools plus the 4 new tools
      (14 total).
    - Existing tool unit tests in `backend/tests/chat/` continue to pass
      unchanged.
    - The system prompt in `backend/app/modules/chat/agent.py` is
      extended with a "tool-selection rubric" clause naming the four new
      tools as the preferred entry points for filter-rich questions
      while leaving the existing tools as fallbacks.
    - Whether the existing tools are deprecated in a follow-up spec is
      flagged as Open question Q7.

- **REQ-12**: WHEN any of the four new tools is invoked, THE SYSTEM SHALL
  remain inside ADR-0024's "Option A — bounded tools only" posture (no SQL
  escape hatch).
  - **Acceptance**:
    - No tool accepts a free-form SQL string, table name, or column
      name.
    - All filter axes are enumerated in code; unknown axis names are
      rejected at the Pydantic schema layer.
    - Tools return either an `int` (for `get_count`) or a validated
      `ChartSpec` — no row-level identity columns are surfaced (mirrors
      the aggregate-only contract from `ai-fleet-chat` REQ-2).

### Frontend compatibility

- **REQ-13**: WHEN the four new tools emit `ChartSpec` payloads, THE SYSTEM
  SHALL produce shapes compatible with the existing `InlineChart` Recharts
  component used by `ai-fleet-chat` REQ-10 — no frontend changes required.
  - **Acceptance**:
    - `get_top_by_metric` payload renders as a single-series bar chart.
    - `get_time_series` (no `group_by`) renders as a single-series line
      chart; with `group_by` set, renders as a multi-series line chart
      via `y_keys: list[str]`.
    - `get_distribution` (no `group_by`) renders as a single-series bar
      chart; with `group_by`, renders stacked via `stacked=true`.
    - No new `ChartSpec.type` values are introduced.

## Acceptance — Question Coverage

All ~20 user-validated questions must be answerable via the 4 new tools (with
existing-tool fallbacks acceptable but not required). The mapping below is
authoritative for the integration-test suite.

| # | Question | Tool | Key arguments |
|---|---|---|---|
| 1 | How many BMW vehicles in Kaunas | `get_count` | `marke=["BMW"], region=["KAU"]` |
| 2 | How many Volvo registered in LT in 2025 | `get_count` | `marke=["VOLVO"], reg_date_from="2025-01-01", reg_date_to="2025-12-31"` |
| 3 | How many new vehicles in Q1 2026 | `get_time_series` | `metric=count, granularity=month, reg_date_from="2026-01-01", reg_date_to="2026-03-31"` |
| 4 | How many diesel universals imported in 2024 | `get_count` | `fuel=["Dyzelinas"], body_type=["Universalas"], reg_date_from="2024-01-01", reg_date_to="2024-12-31"` |
| 5 | Top 5 makes 5–10yr old by avg mileage | `get_top_by_metric` | `group_by=marke, metric=avg_mileage, n=5, age_min=5, age_max=10` |
| 6 | Top popular models of Mercedes | `get_top_by_metric` | `group_by=modelis, metric=count, marke=["MERCEDES-BENZ"]` |
| 7 | Top 5 unregistered (deregistered) makes | `get_top_by_metric` | `group_by=marke, metric=count, n=5, status="deregistered"` |
| 8 | Most common engine types by make | `get_distribution` or `get_top_by_metric` | `buckets_of` not applicable — preferred form: `get_top_by_metric(group_by=marke, metric=count, fuel=[…])` per fuel; or `get_distribution(buckets_of=…)` if a "fuel × make" cross-tab is added (see Open Q9) |
| 9 | Models with highest avg mileage among >10yr old | `get_top_by_metric` | `group_by=modelis, metric=avg_mileage, age_min=11` |
| 10 | Most common makes/models imported in last 12 months | `get_top_by_metric` | `group_by=modelis, metric=count, reg_date_from=<snapshot - 12mo>` (Q6 governs "last 12 months" semantics) |
| 11 | Body types growing fastest in last 3 years | `get_time_series` | `metric=count, granularity=year, group_by=body_type, reg_date_from=<snapshot - 36mo>` |
| 12 | Avg age in Kaunas vs national | `get_top_by_metric` × 2 | `group_by=region, metric=avg_age` (national = no region filter; Kaunas = `region=["KAU"]`); chat composes the comparison |
| 13 | Fuel dominant in last 2 years | `get_time_series` | `metric=count, granularity=year, group_by=fuel, reg_date_from=<snapshot - 24mo>` |
| 14 | Top 10 models by registrations + their avg age | `get_top_by_metric` × 2 | One call `metric=count, n=10`; second call `metric=avg_age` filtered to those models; chat joins. (Or: design.md may add a multi-metric return as a v1.1 extension — out of scope here.) |
| 15 | Most commonly deregistered makes/models | `get_top_by_metric` | `group_by=modelis, metric=count, status="deregistered"` |
| 16 | Distribution of vehicles by mileage range across fuel types | `get_distribution` | `buckets_of=mileage_range, group_by=fuel` |
| 17 | Makes with highest % older than 15 years | `get_top_by_metric` | `group_by=marke, metric=pct_older_than_N, older_than=15` |
| 18 | Make/model with highest avg mileage per year | `get_top_by_metric` | `group_by=modelis, metric=avg_mileage_per_year` |
| 19 | Cities with highest concentration of >12yr old | `get_top_by_metric` | `group_by=region, metric=count, age_min=12` (granularity per Q3) |
| 20 | Imports at highest rate vs existing fleet (last 12mo) | not directly answerable in v1 — requires a ratio metric (`new_in_window / total`) which is not in REQ-2's metric set. Flagged as gap; deferred or added in a follow-up. See Open Q10. |

## Non-goals

The following are explicitly out of scope for this spec:

- **SQL escape hatch.** Would supersede ADR-0024; pursue via separate ADR if
  needed.
- **LLM model swap.** Stays on `gemini-2.5-pro` per ADR-0024.
- **Frontend changes.** Existing NDJSON chart-frame protocol + `InlineChart`
  are sufficient. New tools produce payloads compatible with existing chart
  shapes (REQ-13).
- **Removing or renaming the existing 10 tools.** Backward compat;
  deprecation is a follow-up (Open Q7).
- **Question-answering quality eval suite.** Separate spec.
- **Cross-tab metrics like "imports / fleet ratio" (Q20).** Out of v1; flagged
  as gap.
- **Persisted query templates / saved questions.** Not in scope.
- **Multi-snapshot / time-travel comparisons within a single tool call.**
  Each tool resolves to a single snapshot.

## Constraints

- **Stack — backend**: extends `backend/app/modules/chat/tools.py` and
  `backend/app/modules/chat/agent.py`; uses the existing
  `app.modules.vehicles.*` services where helpers exist, adds new helpers
  inside `app.modules.vehicles` where coverage is missing (body type,
  registration-date filter, status filter, age/mileage range filters,
  avg-mileage / avg-age aggregations).
- **ADR-0024 posture**: Option A (bounded tools only); no SQL hatch. The 4
  new tools must accept only enumerated filter axes.
- **ADR-0009 cache**: every new tool must be Redis-cacheable with a
  deterministic key per REQ-10.
- **Performance**: <2s P95 per tool call on ~2.4M rows (REQ-9). Index
  additions are surfaced in `design.md`; alembic migrations are human-gated.
- **Data**: schema per `docs/findings.md`. The `Nuasmeninta` anonymization
  rule (privacy note: `VALD_TIPAS = "Fizinis"` + unique
  `MARKE+KOMERCINIS_PAV+SAVIVALDYBE`) is preserved end-to-end; behaviour
  pinned by Open Q1.
- **Backward compat**: existing 10 narrow tools and their unit tests
  continue to pass unchanged; they remain registered (REQ-11).
- **Auth + observability**: inherits `ai-fleet-chat` constraints (auth-gated,
  Logfire span per turn, Sentry on error).
- **Testing gate**: `make check-backend` must be green; new tests cover
  - per-tool unit tests (no real Vertex AI) covering happy path + each
    filter axis,
  - tool-error tests (invalid filter combinations),
  - the 19 user-validated questions as integration smoke tests using a
    `FunctionModel` stub agent (ADR-0024 test pattern), each asserting the
    correct tool is called with the correct argument shape from the
    coverage table above.

## Open questions

These must be resolved before `/plan` so the planner can commit to schemas,
SQL clauses, and index choices.

- [ ] **Q1 — Anonymization handling.** Should `Nuasmeninta` rows be
  excluded from `group_by` (treated as if absent), surfaced as their own
  bucket (e.g. `group_by=marke` produces an `Anonymized` row), or counted
  but unattributed (included in `get_count` totals but dropped from
  group-by aggregates)? Affects all 4 tools — needs one policy. See
  `docs/findings.md` §"Privacy Note".
- [ ] **Q2 — Status default per tool.** Confirm `status="active"` is the
  default for all 4 tools (REQ-6 currently asserts this), or should some
  tools default differently (e.g. `get_top_by_metric` with
  `metric=count` and no explicit status — does the user usually mean
  active-only, or all-time)?
- [ ] **Q3 — Region granularity in `get_top_by_metric`.** When
  `group_by=region`, does the agent return counties (10 buckets,
  `APSKRITIS`) or municipalities (60 buckets, `SAVIVALDYBE`)? Auto-detect
  from the filter values supplied (a county code ⇒ county granularity, a
  municipality name ⇒ municipality), or always default to county? The
  existing `get_by_region` tool exposes a `granularity` arg — should the
  new tool too?
- [ ] **Q4 — `pct_active` metric.** Is `pct_active` (active count / total
  count per group) useful enough to ship in v1, or drop it? REQ-2
  currently lists it as deferred pending this answer.
- [ ] **Q5 — Multi-series cardinality cap.** On `get_time_series` and
  `get_distribution` with `group_by` set, what hard-cap N applies before
  rolling the tail into an `Other` bucket? Proposal: top-8 by total
  count + `Other`. Confirm or revise.
- [ ] **Q6 — "Last N months" semantics.** Does the agent compute "last 12
  months" / "last 3 years" relative to (a) the latest registration date
  in the dataset (`max(PIRM_REG_DATA_LT)` on the active snapshot), (b)
  the snapshot import date, or (c) today's wall-clock? These differ in
  practice (the dataset can lag wall-clock by weeks) and the answer
  affects test fixtures.
- [ ] **Q7 — Coexistence vs replacement.** Prose says coexist (REQ-11
  reflects this). Confirm: do the 10 existing narrow tools stay
  registered indefinitely, or do we deprecate them after a soak period
  (e.g. one release)? If deprecation, which spec captures the removal?
- [ ] **Q8 — `RIDA = 0` semantics.** Confirm exclusion is the right
  default for mileage aggregations (REQ-7 asserts this). Should there be
  a flag (e.g. `include_zero_mileage=False` default) to opt-in to
  including them, or is the exclusion non-overridable in v1? Also: in
  `get_distribution(buckets_of=mileage_range)`, do `RIDA = 0` rows get
  their own `Unknown` bucket or are they fully excluded?
- [ ] **Q9 — Cross-tab metric for question 8 ("engine types by make").**
  The current 4 tools answer "engine types per make" via repeated
  `get_top_by_metric` calls (one per fuel) or via a fuel-on-x distribution
  per make. Is the user-facing answer quality sufficient, or do we need a
  5th tool / extend `get_distribution` to support a 2-axis cross-tab
  (e.g. `buckets_of=fuel, group_by=marke`)?
- [ ] **Q10 — "Import rate vs existing fleet" (question 20).** Requires
  a ratio metric (`new_in_window / total_fleet_per_group`) not in REQ-2's
  metric list. Drop the question from the v1 coverage commitment, or
  add a `metric=import_rate` extension?
- [ ] **Q11 — Body-type alias coverage.** `_BODY_TYPE_ALIASES` is added
  in REQ-5. Which Lithuanian-to-English aliases must ship in v1?
  Findings.md lists `Sedanas, Universalas, Daugiatikslis` as examples;
  the full enum from `KEB_PAVADINIMAS` distinct values needs to be
  enumerated by the planner. Surface as a planner data-pull.

## References

- `docs/scope.md` §F2 (advanced analytics), §F3 (visualization)
- `docs/features.md#AI-2` — Market Insights (P0)
- `docs/findings.md` — schema (`KEB_PAVADINIMAS`, `PIRM_REG_DATA_LT`,
  `DAE_STATUSAS`, `RIDA`, `GAMYBOS_METAI`, `VALD_TIPAS`) + `Nuasmeninta`
  privacy note
- `docs/specs/ai-fleet-chat/spec.md` — parent feature; this spec extends its
  REQ-2 (bounded tool surface) and inherits its frame protocol (REQ-1) and
  chart contract (REQ-5)
- `docs/specs/ai-fleet-chat/design.md` — existing tool catalog + ChartSpec
- `docs/decisions/0024-*` — Pydantic AI + Vertex AI Gemini Pro, Option A
  bounded tools (no SQL hatch)
- `docs/decisions/0009-*` — Redis cache + Celery broker (cache-key
  expectations)
- `docs/decisions/0011-*` — observability (Sentry + Logfire)
- `backend/app/modules/chat/tools.py` — existing 10 tools, normaliser
  tables, `_build_brand_model_filters` helper to mirror
- `backend/app/modules/chat/agent.py` lines 66–126 — system prompt to
  extend with the tool-selection rubric (REQ-11)
- `backend/app/modules/vehicles/` — services + stats helpers to wrap or
  extend

## Change log

- 2026-04-29 — initial spec; 13 REQs; 11 open questions covering
  anonymization policy, per-tool status defaults, region granularity,
  `pct_active` viability, multi-series cap, "last N months" semantics,
  coexistence vs replacement, `RIDA=0` semantics, cross-tab metric for
  Q8, "import rate" metric for Q20, and body-type alias coverage.
  All 11 open questions block `/plan`.
