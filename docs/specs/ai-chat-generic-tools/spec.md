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
      `origin_bloc`, `include_zero_mileage`. See REQ-5 for canonical
      vocabulary.
    - When no filters are passed, returns the count of vehicles matching the
      `status` default (REQ-6) on the latest snapshot, with `Nuasmeninta`
      rows excluded (REQ-8).
    - With `marke=["BMW"]` + `region=["KAU"]` on the production dataset,
      returns the same integer the equivalent SQL `SELECT COUNT(*)` query
      returns against the snapshot fact table (modulo the `Nuasmeninta`
      exclusion).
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
      pct_older_than_N, pct_active, import_rate}`.
    - For `metric="pct_older_than_N"`, an integer parameter `older_than`
      (default 15) selects the threshold.
    - For `metric="import_rate"`, the value per group is
      `count(rows in window) / count(rows in fleet)`, where:
      - "window" = the rows matching `reg_date_from` / `reg_date_to` (and
        all other supplied filters);
      - "fleet" = the rows matching the same `group_by` and the same
        non-date filters but with `reg_date_from` / `reg_date_to` stripped
        (the denominator is the existing fleet for that group).
      - Returned `value` is a float; chart-side rendering convention (e.g.
        format as percentage when ≤ 1.0, raw float otherwise) is pinned in
        `design.md`.
    - When `group_by=region`, granularity is auto-detected from the
      `region` filter values per REQ-5: any municipality-level value in the
      filter ⇒ municipality buckets; county codes/names only (or no
      `region` filter) ⇒ county buckets (default 10 buckets); a mix of
      county and municipality values ⇒ county buckets (municipalities are
      treated as their parent counties).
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
    - `reg_date_from` / `reg_date_to` define the visible window. Relative
      windows ("last N months", "last N years") resolve against
      **wall-clock `datetime.utcnow()` at tool-call time** — not snapshot
      date, not max-registration-date. When both `reg_date_from` and
      `reg_date_to` are absent, the default window is the last 36 months
      relative to `datetime.utcnow()`. Integration tests mock the clock.
    - Same filter axes as `get_count`.
    - Returns a `ChartSpec` whose `type="line"`, `x_key` is the bucket label
      (`"2026-01"` for month, `"2026-Q1"` for quarter, `"2026"` for year),
      and `y_keys` is one entry per series.
    - "How many new vehicles in Q1 2026" (`reg_date_from=2026-01-01,
      reg_date_to=2026-03-31, granularity=month, metric=count`) returns 3
      buckets summing to the total Q1 2026 first-LT-registrations.
    - When `group_by` is set and produces more than 8 distinct series,
      cardinality is capped at top-8 by total count over the window with the
      tail rolled into a single `Other` series (REQ-5 / Q5 resolution).

- **REQ-4**: WHEN the agent needs a distribution of a measure across buckets,
  THE SYSTEM SHALL provide a
  `get_distribution(buckets_of, group_by=None, filters) -> ChartSpec` tool
  that returns a stacked-or-grouped bar-chart payload.
  - **Acceptance**:
    - `buckets_of ∈ {mileage_range, age_range, year_range,
      registration_year_range, fuel, body_type, marke, region, owner_type}`.
      Range/bucket axes (`mileage_range`, `age_range`, `year_range`,
      `registration_year_range`) apply fixed boundaries; categorical axes
      (`fuel`, `body_type`, `marke`, `region`, `owner_type`) yield one
      x-bucket per distinct value with no bucketing applied.
    - Bucket boundaries (fixed in v1) for range axes:
      - `mileage_range`: 0–50k, 50–100k, 100–150k, 150–200k, 200–300k, 300k+
        — and, when `include_zero_mileage=True`, an additional `0 km (new)`
        bucket prepended at the front of the sequence (REQ-7).
      - `age_range`: 0–3, 4–6, 7–10, 11–15, 16–20, 21+
    - `group_by` (optional) `∈ {fuel, body_type, marke, region, owner_type}`.
      Combined with a categorical `buckets_of` this yields a 2-D
      cross-tabulation (e.g. `buckets_of=fuel, group_by=marke` answers
      "engine types by make").
    - Same filter axes as `get_count`.
    - Returns a `ChartSpec` whose `type="bar"`, `stacked=true` when
      `group_by` is set, and `x_key` is the bucket label.
    - "Distribution by mileage range across fuel types"
      (`buckets_of=mileage_range, group_by=fuel`) returns 6 x-buckets (or
      7 with `include_zero_mileage=True`) with one stacked bar segment per
      distinct fuel value, capped at top-8 fuels by total count plus an
      `Other` bucket for the tail.
    - Rows excluded by REQ-7 (`RIDA=0` unless `include_zero_mileage=True`)
      and REQ-8 (`Nuasmeninta`) are documented in the payload meta or
      summarised in the chat answer; agent is told to mention the exclusion
      when material.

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
        (`PIRM_REG_DATA_LT` filter, inclusive). When the tool computes a
        relative window (e.g. for default `get_time_series` window),
        "today" resolves to `datetime.utcnow()` (REQ-3 / Q6 resolution).
      - `region`: `list[str]`, accepting the 10 county codes (`VIL/KAU/KLA/
        ŠIA/PAN/ALY/MAR/TAU/TEL/UTE`), full county names, or municipality
        names; normalised via the same alias table as the existing
        narrow tools (`_REGION_ALIASES`). Granularity for `group_by=region`
        is auto-detected from the supplied filter values (see REQ-2).
      - `fuel`: `list[str]`, Lithuanian (`Benzinas/Dyzelinas/Elektra/
        Dujos`) or English (`petrol/diesel/electric/gas`) — normalised
        via the existing `_FUEL_ALIASES` table.
      - `body_type`: `list[str]`, Lithuanian `KEB_PAVADINIMAS` values only
        (e.g. `Sedanas`, `Universalas`, `Daugiatikslis`, `Hečbekas`, …).
        No English aliases ship in v1; the planner enumerates the distinct
        `KEB_PAVADINIMAS` values from the production dataset and the
        implementer pins them in the tool docstring so the LLM knows the
        exact strings to use.
      - `owner_type`: `list[str]`, `Fizinis/Juridinis` or
        `private/corporate` — existing `_OWNER_TYPE_ALIASES` reused.
      - `status`: `"active" | "deregistered" | "all"` — maps to
        `DAE_STATUSAS` (`T` for active, `N` for deregistered).
      - `age_min`, `age_max`: `int` years; derived as
        `snapshot_year - GAMYBOS_METAI`.
      - `mileage_min`, `mileage_max`: `int` km, applied against `RIDA`.
      - `include_zero_mileage`: `bool`, default `False`. Opt-in flag that
        includes `RIDA = 0` rows in mileage aggregations and adds a
        `0 km (new)` bucket to `get_distribution(buckets_of=mileage_range)`.
        See REQ-7.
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

- **REQ-7**: WHEN a tool computes a mileage aggregation (`avg_mileage`,
  `avg_mileage_per_year`, mileage-range bucketing), THE SYSTEM SHALL exclude
  rows where `RIDA = 0` by default and SHALL document this in the tool
  docstring; an opt-in `include_zero_mileage=True` flag re-includes them.
  - **Acceptance**:
    - `avg_mileage` over the full active fleet on the production dataset
      with `include_zero_mileage=False` (default) matches the same
      computation when `WHERE RIDA > 0` is applied directly via SQL.
    - `mileage_range` bucketing with the default places only `RIDA > 0`
      rows; `RIDA = 0` (and `NULL`) rows are fully excluded — they do not
      silently land in the `0–50k` bucket.
    - With `include_zero_mileage=True`, `mileage_range` bucketing prepends
      a dedicated `0 km (new)` bucket at the front of the sequence and
      mileage averages include the zero rows in their denominator.
    - Docstring text on each affected tool reads (or equivalent):
      "Rows where mileage is unrecorded (`RIDA = 0`) are excluded by
      default. Pass `include_zero_mileage=True` to include them; in
      `get_distribution(buckets_of=mileage_range)` they receive a
      dedicated `0 km (new)` bucket. `RIDA = 0` is common for newly
      registered vehicles, so callers asking about new-car volume may want
      to opt in."

- **REQ-8**: WHEN any of the four new tools encounters anonymized rows
  (`Nuasmeninta` per `docs/findings.md` privacy note: `MARKE`,
  `KOMERCINIS_PAV`, etc. replaced when `VALD_TIPAS = "Fizinis"` and the
  `MARKE+KOMERCINIS_PAV+SAVIVALDYBE` combination is unique), THE SYSTEM
  SHALL exclude those rows from all four tools in v1.
  - **Acceptance**:
    - `Nuasmeninta` rows are filtered out at the SQL layer for all four
      tools — they are not counted in `get_count`, do not appear in any
      `group_by` bucket, do not contribute to mileage / age aggregations,
      and do not show up as a separate `Anonymized` series.
    - Tool docstrings explicitly document the exclusion (e.g. "Anonymized
      rows (`Nuasmeninta`) are excluded from results in v1.") so the LLM
      can mention it in chat answers when material.
    - Behaviour is deterministic across all four tools (single policy, no
      mixed semantics).
    - Future revisits to this policy (e.g. surfacing an `Anonymized`
      bucket) are out of scope for this spec.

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
      (14 total). The 10 narrow tools remain registered indefinitely; no
      deprecation timeline is captured in this spec.
    - Existing tool unit tests in `backend/tests/chat/` continue to pass
      unchanged.
    - The system prompt in `backend/app/modules/chat/agent.py` is
      extended with a "tool-selection rubric" clause naming the four new
      tools as the preferred entry points for filter-rich questions
      while leaving the existing tools as fallbacks. The rubric also
      documents the wall-clock semantics for relative date windows
      (REQ-3) so the LLM passes correct `reg_date_from` / `reg_date_to`
      values when users say "last 12 months" / "last 3 years".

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
| 8 | Most common engine types by make | `get_distribution` | `buckets_of=fuel, group_by=marke` (categorical 2-D cross-tab; top-8 makes + `Other` per REQ-4) |
| 9 | Models with highest avg mileage among >10yr old | `get_top_by_metric` | `group_by=modelis, metric=avg_mileage, age_min=11` |
| 10 | Most common makes/models imported in last 12 months | `get_top_by_metric` | `group_by=modelis, metric=count, reg_date_from=<utcnow() - 12mo>` (wall-clock per REQ-3) |
| 11 | Body types growing fastest in last 3 years | `get_time_series` | `metric=count, granularity=year, group_by=body_type, reg_date_from=<utcnow() - 36mo>` (wall-clock) |
| 12 | Avg age in Kaunas vs national | `get_top_by_metric` × 2 | `group_by=region, metric=avg_age` (national = no region filter; Kaunas = `region=["KAU"]`); chat composes the comparison |
| 13 | Fuel dominant in last 2 years | `get_time_series` | `metric=count, granularity=year, group_by=fuel, reg_date_from=<utcnow() - 24mo>` (wall-clock) |
| 14 | Top 10 models by registrations + their avg age | `get_top_by_metric` × 2 | One call `metric=count, n=10`; second call `metric=avg_age` filtered to those models; chat joins. (Or: design.md may add a multi-metric return as a v1.1 extension — out of scope here.) |
| 15 | Most commonly deregistered makes/models | `get_top_by_metric` | `group_by=modelis, metric=count, status="deregistered"` |
| 16 | Distribution of vehicles by mileage range across fuel types | `get_distribution` | `buckets_of=mileage_range, group_by=fuel` |
| 17 | Makes with highest % older than 15 years | `get_top_by_metric` | `group_by=marke, metric=pct_older_than_N, older_than=15` |
| 18 | Make/model with highest avg mileage per year | `get_top_by_metric` | `group_by=modelis, metric=avg_mileage_per_year` |
| 19 | Cities with highest concentration of >12yr old | `get_top_by_metric` | `group_by=region, metric=count, age_min=12, region=[<municipality names>]` (municipality granularity auto-selected per REQ-2) |
| 20 | Imports at highest rate vs existing fleet (last 12mo) | `get_top_by_metric` | `group_by=modelis, metric=import_rate, reg_date_from=<utcnow() - 12mo>` (wall-clock; numerator = window, denominator = same `group_by` with the `reg_date_*` filter stripped per REQ-2) |

## Non-goals

The following are explicitly out of scope for this spec:

- **SQL escape hatch.** Would supersede ADR-0024; pursue via separate ADR if
  needed.
- **LLM model swap.** Stays on `gemini-2.5-pro` per ADR-0024.
- **Frontend changes.** Existing NDJSON chart-frame protocol + `InlineChart`
  are sufficient. New tools produce payloads compatible with existing chart
  shapes (REQ-13).
- **Removing or renaming the existing 10 tools.** Backward compat; the 10
  narrow tools stay registered indefinitely (REQ-11).
- **Surfacing `Nuasmeninta` rows as a separate bucket or counting them
  unattributed.** v1 excludes them entirely (REQ-8). Future revisits welcome
  in a follow-up spec.
- **English aliases for `body_type`.** v1 accepts only Lithuanian
  `KEB_PAVADINIMAS` values (REQ-5). No `_BODY_TYPE_ALIASES` table is added.
- **Question-answering quality eval suite.** Separate spec.
- **Persisted query templates / saved questions.** Not in scope.
- **Multi-snapshot / time-travel comparisons within a single tool call.**
  Each tool resolves to a single snapshot.

## Constraints

- **Stack — backend**: extends `backend/app/modules/chat/tools.py` and
  `backend/app/modules/chat/agent.py`; uses the existing
  `app.modules.vehicles.*` services where helpers exist, adds new helpers
  inside `app.modules.vehicles` where coverage is missing (body type,
  registration-date filter, status filter, age/mileage range filters,
  avg-mileage / avg-age aggregations, import-rate ratio).
- **ADR-0024 posture**: Option A (bounded tools only); no SQL hatch. The 4
  new tools must accept only enumerated filter axes.
- **ADR-0009 cache**: every new tool must be Redis-cacheable with a
  deterministic key per REQ-10.
- **Performance**: <2s P95 per tool call on ~2.4M rows (REQ-9). Index
  additions are surfaced in `design.md`; alembic migrations are human-gated.
- **Data**: schema per `docs/findings.md`. The `Nuasmeninta` anonymization
  rule (privacy note: `VALD_TIPAS = "Fizinis"` + unique
  `MARKE+KOMERCINIS_PAV+SAVIVALDYBE`) is preserved end-to-end; v1 excludes
  these rows from all four tools (REQ-8).
- **Time semantics**: relative windows ("last N months", "last N years")
  resolve to `datetime.utcnow()` at tool-call time (REQ-3 / REQ-5).
  Integration tests mock the clock.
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
    coverage table above,
  - clock-mocked tests for relative-window semantics (REQ-3).

## Open questions

None. All prior open questions resolved on 2026-04-29 (see Resolved questions
below).

### Resolved questions

All 11 prior open questions resolved on 2026-04-29; carried here for
traceability.

- **Q1 — Anonymization handling.** Should `Nuasmeninta` rows be
  excluded from `group_by` (treated as if absent), surfaced as their own
  bucket (e.g. `group_by=marke` produces an `Anonymized` row), or counted
  but unattributed (included in `get_count` totals but dropped from
  group-by aggregates)? Affects all 4 tools — needs one policy. See
  `docs/findings.md` §"Privacy Note".
  - **A:** Exclude `Nuasmeninta` rows entirely from all four tools in v1.
    Not a separate bucket; not counted in `get_count`. Documented in tool
    docstrings; the agent should mention exclusion in chat answers when
    material. Future revisit allowed but out of scope. Encoded in REQ-8.
- **Q2 — Status default per tool.** Confirm `status="active"` is the
  default for all 4 tools (REQ-6 currently asserts this), or should some
  tools default differently?
  - **A:** Confirmed — `status="active"` default for all four tools.
    REQ-6 stands as written; the prior parenthetical reference to Q2 has
    been removed.
- **Q3 — Region granularity in `get_top_by_metric`.** When
  `group_by=region`, does the agent return counties or municipalities?
  Auto-detect from the filter values, or always default to county?
  - **A:** Auto-detect from the supplied `region` filter values. Any
    municipality-level value (e.g. `"VILNIAUS M. SAV."`) ⇒ municipality
    buckets. County codes/names only (e.g. `"KAU"`, `"Kauno apskritis"`)
    ⇒ county buckets. No `region` filter ⇒ county-level (10 buckets).
    Mixed county+municipality filter ⇒ county-level (municipalities are
    treated as their parent counties). Encoded in REQ-2 / REQ-5.
- **Q4 — `pct_active` metric.** Is `pct_active` (active count / total
  count per group) useful enough to ship in v1, or drop it?
  - **A:** Keep `pct_active` in v1. It is part of the canonical metric
    enum in REQ-2 alongside `count, avg_mileage, avg_age,
    avg_mileage_per_year, pct_older_than_N, import_rate`.
- **Q5 — Multi-series cardinality cap.** On `get_time_series` and
  `get_distribution` with `group_by` set, what hard-cap N applies before
  rolling the tail into an `Other` bucket?
  - **A:** Top-8 by total count + a single `Other` bucket. Applied
    uniformly to `get_time_series` (REQ-3) and `get_distribution` (REQ-4).
- **Q6 — "Last N months" semantics.** Does the agent compute "last 12
  months" / "last 3 years" relative to (a) the latest registration date in
  the dataset, (b) the snapshot import date, or (c) today's wall-clock?
  - **A:** Wall-clock — `datetime.utcnow()` at tool-call time. Documented
    in tool docstrings and in the agent system-prompt extension required
    by REQ-11. Integration tests mock the clock. Encoded in REQ-3 and
    REQ-5; coverage-table rows for Q10 / Q11 / Q13 / Q20 made explicit.
- **Q7 — Coexistence vs replacement.** Do the 10 existing narrow tools
  stay registered indefinitely, or do we deprecate them after a soak
  period?
  - **A:** Keep both. The 10 existing narrow tools stay registered
    indefinitely; no deprecation timeline in this spec. REQ-11 reflects
    this; the prior "Q7" parenthetical is removed.
- **Q8 — `RIDA = 0` semantics.** Confirm exclusion is the right default
  for mileage aggregations. Should there be an opt-in flag? In
  `get_distribution(buckets_of=mileage_range)`, do `RIDA = 0` rows get
  their own bucket or are they fully excluded?
  - **A:** Opt-in flag. Default (`include_zero_mileage=False`): exclude
    entirely. Opt-in (`include_zero_mileage=True`): include in mileage
    averages and add a dedicated `0 km (new)` bucket at the front of the
    `mileage_range` sequence. Rationale: `RIDA = 0` often represents
    brand-new cars at registration time; callers asking about new-car
    volume may want them included. Encoded in REQ-5 (filter axis added)
    and REQ-7 (semantics) and REQ-4 (bucket behaviour).
- **Q9 — Cross-tab metric for question 8 ("engine types by make").**
  Need a 5th tool / extend `get_distribution` to support a 2-axis
  cross-tab?
  - **A:** Extend `get_distribution`'s `buckets_of` enum (the simpler
    shape — chosen over adding a separate `cross_axis` parameter). New
    enum: `{mileage_range, age_range, year_range, registration_year_range,
    fuel, body_type, marke, region, owner_type}`. When `buckets_of` is
    categorical, distinct values become x-axis labels with no bucketing;
    combined with `group_by`, this yields a 2-D categorical cross-tab.
    Question 8 becomes `get_distribution(buckets_of=fuel, group_by=marke)`.
    Encoded in REQ-4 and the coverage-table row for Q8.
- **Q10 — "Import rate vs existing fleet" (question 20).** Drop the
  question from v1, or add a `metric=import_rate` extension?
  - **A:** Add `metric=import_rate` to REQ-2. Definition:
    `import_rate = count(rows in window) / count(rows in fleet)` per
    group, where "window" = rows matching `reg_date_from` / `reg_date_to`
    (and other filters) and "fleet" = the same `group_by` with the same
    non-date filters but with `reg_date_*` stripped. Returned `value` is
    a float (commonly 0.0–1.0; values > 1.0 are anomalies worth
    surfacing). Chart-side rendering convention (e.g. percent-format
    when ≤ 1.0, raw float otherwise) is pinned in `design.md`. Q20 moves
    from "gap" to "covered" in the coverage table.
- **Q11 — Body-type alias coverage.** Which Lithuanian-to-English aliases
  must ship in v1?
  - **A:** Lithuanian-only for v1. The `body_type` filter accepts only
    Lithuanian `KEB_PAVADINIMAS` values; no `_BODY_TYPE_ALIASES` table is
    added. Planner data-pull: enumerate distinct `KEB_PAVADINIMAS` values
    from the production dataset; implementer pins the full list in the
    tool docstring so the LLM knows the exact strings to use. Encoded in
    REQ-5.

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
- 2026-04-29 — refinement: all 11 open questions resolved and folded into
  REQs. Highlights: `Nuasmeninta` rows excluded from all four tools (REQ-8);
  `status="active"` confirmed as default (REQ-6); `group_by=region`
  granularity auto-detected from filter values (REQ-2); `pct_active` and
  `import_rate` added to REQ-2 metric enum (Q20 now covered);
  multi-series cap pinned at top-8 + `Other` (REQ-3, REQ-4); relative
  windows resolve to wall-clock `datetime.utcnow()` (REQ-3, REQ-5,
  coverage table rows Q10/Q11/Q13/Q20); the 10 narrow tools stay
  registered indefinitely (REQ-11); `include_zero_mileage` opt-in flag
  added with a `0 km (new)` bucket in `mileage_range` (REQ-4, REQ-5,
  REQ-7); `get_distribution.buckets_of` extended with categorical axes
  (`fuel/body_type/marke/region/owner_type`) for 2-D cross-tabs, Q8 now
  `get_distribution(buckets_of=fuel, group_by=marke)`; `body_type`
  Lithuanian-only in v1, planner enumerates `KEB_PAVADINIMAS` distinct
  values for the docstring. Spec is `/plan`-ready with zero blocking
  open questions.
