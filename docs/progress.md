# Progress

> Single source of truth for loop state. Updated by `/loop`, `/implement`, `/review`, `/spec`, `/plan`.

## Summary

- **Features in flight**: 1 (chakra-token-sweep — spec phase, obsolete)
- **Features done**: 21 (20 prior + ai-chat-generic-tools)
- **Last activity**: 2026-04-29 — `ai-chat-generic-tools` SHIPPED 10/11 (T10 live smoke deferred to user): 4 generic tools (`get_count`, `get_top_by_metric`, `get_time_series`, `get_distribution`) registered alongside existing 10 → `build_tools()` returns 14; system prompt extended with tool-selection rubric + wall-clock semantic + 19 verbatim Lithuanian KEB_PAVADINIMAS values + Nuasmeninta exclusion + 3 few-shots; alembic migration `d5d40605c2cd` applied (3 composite indexes live); covers ~19/20 user-validated questions per coverage table. Lean Tier-3 protocol applied: T07/T08/T11 reviewer SKIPPED, T11 = scoped gate substitution. Final scoped gate green: 289 tests/chat + tests/vehicles/test_generic_aggregates.py passed; ruff/format/mypy clean.

**Overnight summary**: two major specs shipped between 22:30 (2026-04-26) and 02:30 (2026-04-27): fleet-overview-dashboard delivered the M3 contractual milestone (Fleet Overview dashboard with 5 Recharts visualizations, browser-probe PASS); data-ingestion-tp-perf rewrote the CSV ingest pipeline using psycopg async COPY + collision-count via GROUP BY on staging + drop-and-recreate indexes pattern — confirmed by REQ-EQ to be byte-identical to the legacy loader. 22 commits total this session.

## In flight

| Feature | Phase | Task | Last update | Status |
|---|---|---|---|---|
| ev-charging-infrastructure | plan done, impl pending | T01 | 2026-05-12 | 19 tasks planned (18 + Tdesign-1); ready for `/loop` |

## Done

| Feature | Tasks | Completed |
|---|---|---|
| backend-modular-layout | 11/11 | 2026-04-24 |
| terraform-scaffold | 8/8 | 2026-04-24 (structural; awaits human `terraform fmt/validate`) |
| redis-setup | 8/8 | 2026-04-25 |
| observability-wiring | 8/8 | 2026-04-25 |
| secrets-wiring | 7/7 | 2026-04-25 |
| sqlalchemy-setup | 9/9 | 2026-04-25 |
| frontend-test-foundation | 6/6 | 2026-04-25 |
| celery-setup | 7/7 | 2026-04-25 |
| code-quality-gate | 8/8 | 2026-04-25 |
| auth-foundation | 14/14 | 2026-04-25 |
| auth-1-frontend-login | 12/12 | 2026-04-25 |
| settings-foundation | 10/10 | 2026-04-25 |
| table-foundation | 7/7 | 2026-04-25 |
| data-ingestion-tp | 13/13 | 2026-04-26 |
| fleet-overview-dashboard | 9/9 | 2026-04-27 |
| data-ingestion-tp-perf | 13/13 | 2026-04-27 |
| vehicle-age-fallback | 6/6 | 2026-04-27 |
| fuel-category-derivation | 7/7 | 2026-04-27 |
| fleet-database | 14/14 | 2026-04-27 |
| ai-fleet-chat | 11/11 | 2026-04-28 |
| ai-chat-generic-tools | 10/11 (T10 live smoke deferred to user) | 2026-04-29 |
| polish-data-quality | 10/10 | 2026-04-29 |
| polish-import-origins | 1/1 | 2026-04-29 |
| polish-fleet-overview-labels | 2/2 | 2026-04-29 |
| polish-age-mileage | 7/7 | 2026-04-29 |
| polish-fleet-database | 8/8 | 2026-04-29 |
| feature-fleet-overview-trends | 9/9 | 2026-04-29 |
| polish-brand-model | 20/20 | 2026-04-29 |
| polish-fuel-emissions | 6/6 | 2026-04-29 |
| feature-regional-drilldown | 18/18 | 2026-04-29 |

## Log (append-only, newest first, last 50)

<!-- Format: `- YYYY-MM-DDTHH:MMZ  <slug>  <task|phase>  <transition>  <note>` -->

- 2026-05-12T02:30Z  ev-charging-infrastructure  T02  IMPL  done — DATEX II catalog + status parsers (pure functions) shipped at `app/modules/ev_charging/parser.py` + 19 vitest-style pytest cases against hand-crafted fixtures (3 stations × 7 connectors catalog; 7 status rows covering all 5 known statuses + 1 unknown `BUSY`). `lxml ~= 5.0` (resolved 5.4.0) added to pyproject.toml; uv.lock updated manually (sdist + 34 wheels) because pre-existing pydantic-ai/mistralai 3.15 split-marker conflict blocks `uv sync` — surfaced for follow-up. mypy lxml override mirrors celery pattern. `raw_xml_hash` = SHA-256(C14N-exclusive) verified deterministic across two parses. 96/96 ev_charging tests green. Same single pre-existing vehicles/test_index_ddl_constant remains out-of-Boundary
- 2026-05-12T01:00Z  ev-charging-infrastructure  T01  IMPL→REVIEW  reviewer ACCEPT — 4 tables + 7 indexes + 2 CHECK constraints, 77/77 scoped tests green, alembic at 8f1a3c2e9b4d head, zero drift on ev_* tables. Commit 669616b. Pre-existing vehicles/test_index_ddl_constant + alembic check drift on vehicle_snapshots flagged out-of-Boundary
- 2026-05-12T00:05Z  ev-charging-infrastructure  PLAN  created  19 tasks (18 + Tdesign-1); high complexity (full vertical, ingestion + API + tabbed-refactor UI); risks: DATEX II namespace correctness (TDD locked in T02 via vendored fixture), map bundle ~150 KB (T13), status table growth ~432M rows worst-case (T08 prune task ships in same beat), AI-tab regression on refactor (T11 byte-exact test BEFORE refactor — TDD), new deps lxml + 4 leaflet packages, WGS84 coords pinned via 6-decimal assertion, operator canonicalisation OUT of scope; reviewer SKIP on T10 (mechanical client regen) + Tdesign-1
- 2026-05-12T00:00Z  ev-charging-infrastructure  SPEC  refined  all 4 open Qs resolved by user (Q1=tabbed-layout refactor of /analytics, AI default + EV Charging tab — no new sidebar entry; Q2=English labels frozen; Q3=react-leaflet-cluster default; Q4=operator name stored verbatim); 20 REQs final (+1 from initial 19 for frozen-strings contract); Frozen UI strings section added; spec is `/plan`-ready
- 2026-05-12T00:00Z  ev-charging-infrastructure  SPEC  created  19 REQs, 4 open Qs (Q1 sidebar placement, Q2 label language, Q3 map clustering lib, Q4 operator-name normalisation); covers ingestion of data.gov.lt 1854 (DATEX II XML from ev.vialietuva.lt — Table + Status feeds) end-to-end through DB → API → UI (map + table + KPI tiles + charts) inside a tabbed Analytics page
- 2026-04-29T13:35Z  ai-chat-generic-tools  FEATURE  DONE  10/11 tasks ✅; T10 live Vertex smoke deferred to user (manual). Lean Tier-3: T07/T08/T11 reviewer SKIPPED, T11 lean (scoped gate substituted for new e2e file). Final gate: 289 tests/chat + tests/vehicles/test_generic_aggregates.py passed; ruff/format/mypy clean on touched files. Alembic migration d5d40605c2cd applied — 3 composite indexes live (snap_status_marke, snap_pirm_reg_data_lt, snap_keb_pavadinimas). 4 generic tools (get_count, get_top_by_metric, get_time_series, get_distribution) registered alongside existing 10; build_tools() returns 14. System prompt extended with tool-selection rubric + wall-clock semantic + 19 verbatim Lithuanian KEB_PAVADINIMAS values + Nuasmeninta exclusion + 3 few-shots
- 2026-04-29T13:25Z  ai-chat-generic-tools  T09  IMPL  done — alembic migration d5d40605c2cd_ai_generic_tools_indexes.py with 3 CREATE INDEX CONCURRENTLY (snapshot_date,dae_statusas_id,marke / snapshot_date,pirm_reg_data_lt / snapshot_date,keb_pavadinimas) wrapped in autocommit_block; commit e4c067a; orchestrator ran upgrade per feedback_apply_migrations memory — alembic head now d5d40605c2cd, all 3 indexes verified live in vehicle_snapshots
- 2026-04-29T13:15Z  ai-chat-generic-tools  T08  IMPL  done — 5 lean question-coverage tests (Q1 get_count, Q5 get_top_by_metric, Q11 get_time_series clock-mocked, Q8 get_distribution 2-D, Q20 get_top_by_metric import_rate); FunctionModel stub per ADR-0024; tests/chat 206/206 green; commit 784f598; reviewer SKIPPED per lean Tier-3. Pre-existing surfaced (out of scope): tests/vehicles/test_query_search.py:247 ruff E501 breaks make check-backend
- 2026-04-29T13:05Z  ai-chat-generic-tools  T07  IMPL  done — system-prompt rubric extended (Tool selection rubric block between rules 2-3, wall-clock relative-window semantic, 19 verbatim Lithuanian KEB_PAVADINIMAS values + long-tail directive, Nuasmeninta exclusion, 3 few-shots Q1/Q5/Q11); 24 unit tests pinning load-bearing phrases; user escalated to lean Tier-3 mid-loop — reviewer SKIPPED for T07; make check-backend 1457 passed
- 2026-04-29T12:30Z  ai-chat-generic-tools  T06  IMPL→REVIEW  reviewer ACCEPT — get_distribution tool + 9-value buckets_of (4 range + 5 categorical) + 2-D categorical cross-tab (Q8: buckets_of=fuel,group_by=marke) + include_zero_mileage flag; 17 chat tests + 11 helper tests + 3 frontend stacked-bar smoke; commit 8756fa3; build_tools() returns 14 (final); backend tests/chat+tests/vehicles 521 passed, frontend InlineChart 19 passed; one v1.1 follow-up flagged: 2-D mileage_range + include_zero_mileage=True with ≤8 group_by values silently drops zero-mileage total (no Other column); review.md appended
- 2026-04-29T11:50Z  ai-chat-generic-tools  T05  IMPL  done — get_time_series tool + _now() module-level seam + _subtract_months helper + time_series async helper with _format_bucket_label + _time_series_value_expression + _series_column_expression; multi-series top-8+Other cap; bucket labels "2026-01"/"2026-Q1"/"2026"; 19 new tests (clock-mock, default window, multi-series cap, every granularity, every metric, cache-hit); commit 881d2f2; build_tools() returns 13; targeted 230 passed
- 2026-04-29T11:25Z  ai-chat-generic-tools  T04  IMPL→REVIEW  reviewer ACCEPT — get_top_by_metric tool + 7 metrics × 7 group_by axes (49-combo parametrize); pct_active status-relaxation pinned at body layer with logfire.debug + spy-asserted; import_rate denominator-strip pinned by helper-side compile-text + body-side spy (no pirm_reg_data_lt in denominator SQL); 90 tests; commit 48acd7b; full suite 1384 passed (pre-existing test_index_ddl_constant only fail); review.md written
- 2026-04-29T10:43Z  ai-chat-generic-tools  T03  IMPL  done — get_count tool + count_vehicles helper + process-local cache (NOT Redis — REQ-10 deviation flagged for follow-up; cache is behavioural-deterministic via _generic_tools_cache_key); 22 new tests (15 in test_generic_tools.py + 7 in test_generic_aggregates.py); commit 712ce74; full backend suite 1248 passed; pre-existing failures unchanged. Boundary expansion: relaxed test_tools.py `== 10` to `>= 10` since build_tools() now returns 11 — REQ-11 superset semantics. T04 cache-spy pattern documented in implementer notes
- 2026-04-29T10:25Z  ai-chat-generic-tools  T02  IMPL  done — `_build_generic_filters` (18 filter axes; `Nuasmeninta` exclusion always-on; `status=active` default per REQ-6/8) + `_BODY_TYPE_NORMALIZER` (lowercase-keyed identity from `_KEB_PAVADINIMAS_VALUES`, handles `dviratis motociklas` lowercase entry) + `_classify_region_granularity` (county/municipality/mixed→county/no-filter→county branches); 47 new tests pinning SQL clause shapes via compile(literal_binds=True); commit ce251c3; full tests/chat 121 passed; ruff/format/mypy clean. Pre-existing failures NOT in scope: test_index_ddl_constant + 3 age-mileage fixture-row-count assertions (caused by polish-data-quality T03 fixture refresh in 94172ea)
- 2026-04-29T10:10Z  ai-chat-generic-tools  T01  IMPL  done — pulled 87 distinct KEB_PAVADINIMAS values from prod DB latest snapshot; pinned _KEB_PAVADINIMAS_VALUES tuple in tools.py after _OWNER_TYPE_ALIASES; commit 05cc280; ruff/format/pytest tests/chat all green (59 passed, 15 pre-existing skips); T02 follow-up noted: _BODY_TYPE_NORMALIZER must lowercase to match `dviratis motociklas`; T07 follow-up: 87 strings may need pagination strategy in system prompt
- 2026-04-29T10:03Z  ai-chat-generic-tools  PLAN  created  11 tasks; 3 reviewer-required (T04 get_top_by_metric, T06 get_distribution, T07 system-prompt rubric) + T11 final gate; lean-mode skip-reviewer on T01/T02/T03/T05/T08/T09/T10; T09 = 3 alembic index migrations HUMAN-GATED per CLAUDE.md (PIRM_REG_DATA_LT, KEB_PAVADINIMAS, DAE_STATUSAS); risks: LLM tool-selection habit (mitigated via T07 rubric + few-shot + T08 FunctionModel coverage), wall-clock relative-window time-flakes (mitigated via _now() seam + clock-mock), import_rate denominator must strip reg_date_* (pinned via compile-text assertion in T04), pct_active needs implicit status=all relaxation, 2-D cross-tab in get_distribution is largest chart-shape change; no ADR required (stays within ADR-0024/0009/0011)
- 2026-04-29T09:52Z  ai-chat-generic-tools  SPEC  refined  all 11 open Qs resolved (Q1=exclude Nuasmeninta v1; Q2=status=active default confirmed; Q3=region granularity auto-detected from filter values; Q4=keep pct_active; Q5=top-8+Other multi-series cap; Q6=wall-clock utcnow() for relative windows; Q7=10 narrow tools coexist indefinitely; Q8=opt-in include_zero_mileage flag + "0 km (new)" bucket, rationale: new cars at registration; Q9=extend buckets_of enum with categorical axes for 2-D cross-tabs; Q10=add metric=import_rate; Q11=Lithuanian-only body_type values, planner data-pull from KEB_PAVADINIMAS); 13 REQs unchanged in count; Q20 moves gap→covered; spec is `/plan`-ready
- 2026-04-29T09:28Z  ai-chat-generic-tools  SPEC  created  13 REQs, 11 open Qs (Q1 Nuasmeninta policy, Q2 status default, Q3 region granularity, Q4 pct_active, Q5 multi-series cap, Q6 "last N months" semantics, Q7 coexist vs deprecate, Q8 RIDA=0 semantics, Q9 cross-tab metric for Q8, Q10 import-rate metric for Q20, Q11 body-type alias enum); extends ai-fleet-chat; preserves ADR-0024 Option-A bounded-tools posture; 4 new tools (get_count, get_top_by_metric, get_time_series, get_distribution) cover ~19/20 user-validated questions
- 2026-04-28T22:30Z  ai-fleet-chat  FEATURE  DONE  11/11 tasks ✅; backend gate 1223/1224 (1 pre-existing unrelated failure in test_index_ddl_constant — noted as separate-track follow-up); frontend gate 823/823; 3-turn manual smoke against live Vertex AI Gemini 2.5 Pro in europe-west4 PASS (reasoning frames + streaming text + inline chart + threaded follow-ups all demonstrated end-to-end); ADR-0024 captured the AI stack; POST /api/v1/chat live with NDJSON + ADC auth + 10 bounded tools; right-side ChatDrawer + sidebar AI button live with cross-page nav persistence
- 2026-04-28T22:25Z  ai-fleet-chat  T11  IMPL  done — manual smoke + EOS gate; pure prettier autofix on InlineChart.tsx + InlineChart.test.tsx + login.tsx (no semantic change) to clear gate; full transcript captured in notes.md §T11; verdict SHIPPED
- 2026-04-28T20:35Z  ai-fleet-chat  T10  IMPL  done — cross-page-navigation integration test (4 scenarios; mid-stream-navigation behavior: streaming continues across router.navigate since ChatProvider lives at root); full FE 823/823
- 2026-04-28T20:15Z  ai-fleet-chat  T09  IMPL  done — sidebar AI entry (FiZap + chakra("button") factory, sibling-block above Settings) + ChatDrawer mount in __root.tsx (T08's critical mounting gap); 27 sidebar tests
- 2026-04-28T20:00Z  ai-fleet-chat  T08  IMPL→REVIEW  reviewer ACCEPT (ChatDrawer right-side Chakra v3, 23 tests, 8 describe blocks, frozen strings hoisted to strings.ts, error-code → label table covers all 6 reconciled codes, collapsible reasoning trail)
- 2026-04-28T19:40Z  ai-fleet-chat  T07  IMPL  done — InlineChart generic Recharts wrapper (4 chart types via switch; single PALETTE [ui.primary, gray.700-300, ui.text.muted]; 16 tests)
- 2026-04-28T19:25Z  ai-fleet-chat  T06  IMPL  done — frontend chat context + NDJSON parser; ChatProvider mounted in __root.tsx; 19 tests; TS types byte-equivalent to backend Pydantic schemas
- 2026-04-28T19:00Z  ai-fleet-chat  T04  IMPL→REVIEW  reviewer ACCEPT (Pydantic AI agent + POST /api/v1/chat streaming; gemini-2.5-pro via GoogleProvider/ADC; 8-class exception ladder maps Vertex/tool/empty-DB to typed in-band error frames; Logfire chat.turn span; 8 endpoint tests + T01 flipped GREEN)
- 2026-04-28T18:30Z  ai-fleet-chat  T03  IMPL→REVIEW  reviewer ACCEPT (10 bounded Pydantic AI tools wrapping vehicles services; ChartSpec returned for distribution/timeseries/pie tools; 20 tests; aggregate-only enforced)
- 2026-04-28T18:15Z  ai-fleet-chat  PLAN  created  11 tasks (T01 bootstrap+ADC+failing test; T02 schemas; T03 tool registry [reviewer]; T04 agent+streaming endpoint [reviewer]; T05 backend integ test; T06 chat ctx+NDJSON parser; T07 InlineChart; T08 ChatDrawer [reviewer]; T09 sidebar entry; T10 cross-page nav test; T11 manual smoke+EOS gate); risks flagged: unbounded message_history (cap 200) + ADC bootstrap misconfig as 500 → mapped to setup-prompt error frame
- 2026-04-28T18:00Z  architecture  DECIDE  1 ADR created: 0024 (AI agent stack — Pydantic AI + Vertex AI Gemini Pro; Option A tools strategy; ADC auth local-only; europe-west4; NDJSON streaming); refines ADR-0011 (observability scope extended to chat) + ADR-0016 (Vertex AI uses ADC, no key in env); CLAUDE.md ## Stack synced with new AI bullet
- 2026-04-28T17:50Z  ai-fleet-chat  SPEC  refined  all 15 open Qs resolved (Q2=Pydantic AI tools, Q3=threaded, Q4=client-owned no-persist, Q5=no rate cap, Q6=ChartSpec, Q7=FiZap+"AI", Q8=fetch+ReadableStream NDJSON, Q9=aggregate-only, Q10=EN, Q11=deferred local-dev-only, Q12=europe-west4, Q13=reasoning always shown, Q14=informational SLO, Q15=single ADR-0024); 12 REQs (REQ-4 dropped per Q5); user granted full autonomous execution; ready for /decide → /plan
- 2026-04-28T17:30Z  ai-fleet-chat  SPEC  created  13 REQs, 15 open Qs (Q2 = LLM tooling A/B/C blocks /plan; Q3-Q15 cover conversation state, persistence, rate cap, ChartSpec contract, sidebar icon, streaming protocol, row-level access, language, IAM/SA, Vertex region, perf SLO, ADR scope, module/route naming, reasoning transparency); v1 of roadmap row 18 (`market-insights-llm` AI-2)
- 2026-04-27T23:55Z  fleet-database  FEATURE  DONE  14/14 tasks ✅; backend gate 1017/1, frontend gate 414/41; T13 EXPLAIN ANALYZE PASS (95.7ms cold / <5ms warm against 2.33M rows, no Seq Scan on vehicle_snapshots); per-REQ matrix verified; T14 final-gate green; no commits per memory `feedback_no_auto_commits`
- 2026-04-27T23:30Z  fleet-database  T12  IMPL→REVIEW  reviewer ACCEPT (backend 1010/1 + frontend 414/41; per-REQ matrix appended; T10 flake didn't recur)
- 2026-04-27T22:50Z  fleet-database  T11  IMPL→REVIEW  reviewer ACCEPT (Sidebar entry index 1, FiDatabase, /fleet/explore; 13 sidebar tests)
- 2026-04-27T22:20Z  fleet-database  T10  IMPL→REVIEW  reviewer ACCEPT (route at /fleet/explore via dotted file convention; DataTable bypass via useQuery + Chakra Table; 6 integration tests)
- 2026-04-27T21:30Z  fleet-database  T09  IMPL→REVIEW  reviewer ACCEPT (AggregatePanel 4-card panel, mirrors CategoryChart pattern; 15 tests)
- 2026-04-27T20:40Z  fleet-database  T08  IMPL→REVIEW  reviewer ACCEPT (ActiveFilterChips, range-suppression at full bounds, CHIP_ORDER mirrors backend OPERATOR_REGISTRY; 22 tests)
- 2026-04-27T19:30Z  fleet-database  T07  IMPL→REVIEW  reviewer ACCEPT (FilterModal 5 sections + every spec-locked control, Chakra v3 + tokens, key-based remount; 12 tests)
- 2026-04-27T18:10Z  fleet-database  T06  IMPL→REVIEW  reviewer ACCEPT (URL ↔ FilterSpec codec, all 14 dimensions match OPERATOR_REGISTRY, encodeURIComponent for CSV-with-commas; 64 tests)
- 2026-04-27T17:30Z  fleet-database  T05  IMPL→REVIEW  reviewer ACCEPT (lib/fleet.ts typed query-options client; 24 tests; FleetUnauthorizedError = AuthUnauthorizedError reuse)
- 2026-04-27T16:50Z  fleet-database  T04  REVIEW  reviewer ACCEPT (POST /vehicles/query route; 10 tests; byte-exact 404 body matches /stats/* precedent; sort-axis whitelist deferred per option-3)
- 2026-04-27T14:50Z  fleet-database  PLAN  created  14 tasks (12 mandatory + 2 optional T13 perf-check + T14 final-gate); single page /fleet/explore + single endpoint POST /api/v1/vehicles/query w/ FilterSpec + named-aggregations registry; Postgres-only (Redis-ready interface, no wiring); modal popup UI; risks=parallel-session diff hygiene on T01/T04/T11
- 2026-04-27T14:39Z  fleet-database  SPEC  created  12 REQs, 0 open questions; canonical "Fleet Database" page realizing roadmap QB-1; reuses <DataTable> primitive + fuel_category column
- 2026-04-27T13:30Z  fuel-category-derivation  FEATURE  DONE  7/7 tasks ✅; 8-bucket fuel_category derivation (no_engine/electric/hybrid/diesel/petrol/petrol_gas/ice_unspecified/unknown) with companion fuel_category_source column; Alembic migration f4f825345ec7 applied + backfilled 2.33M rows in 10m 34s; /stats/by-fuel reshaped to use fuel_category instead of degalai_id; distribution=ice_unspecified 1.03M / diesel 627k / no_engine 236k / petrol 222k / hybrid 121k / petrol_gas 54k / electric 26k / unknown 17.5k
- 2026-04-27T10:03Z  architecture  DECIDE  1 ADR created: 0023 (ui-designer agent + /design-ui stage between /plan and /implement, refines ADR-0021 + ADR-0022); CLAUDE.md Authoritative-docs + Agents updated; rubric §10 + §11 locked-in
- 2026-04-27T09:32Z  fleet-overview-dashboard  DESIGN-REVIEW  POLISHED  iter=6; KPI label contrast fix landed (3.90→14.63:1 min, AAA pass); axe=0
- 2026-04-27T09:25Z  fleet-overview-dashboard  DESIGN-REVIEW  NEEDS-WORK  iter=5; gradient KPI cards (blue/amber/cyan washes, 56px icons right); 1 contrast fail on labels (slate-500 on blue.100 = 3.90:1 AA fail); fix=promote to ui.text.primary
- 2026-04-27T08:50Z  fleet-overview-dashboard  DESIGN-REVIEW  POLISHED  iter=4; user-driven changes (KPI icons, full-width Category hero, cursor:default on charts) verified; axe=0; most rubric sections at 5; CategoryChart 2.14× wider than half-cards
- 2026-04-27T08:40Z  chakra-token-sweep  SPEC  OBSOLETE  work absorbed by fleet-overview design polish iter1→iter3; 0 hex literals remain in tsx; spec retained for audit trail
- 2026-04-27T08:38Z  fleet-overview-dashboard  DESIGN-REVIEW  POLISHED  iter=3; 0 axe violations; all rubric sections ≥4; chakra-token-sweep work absorbed (5 chart files now use `system.token.var(...)`); rubric §8 marked out-of-scope (desktop-only project)
- 2026-04-27T08:35Z  fleet-overview-dashboard  DESIGN-REVIEW  NEEDS-WORK  iter=2; 3 fixes (1 P0 pie clip + 2 P1 a11y); 8 rubric scores moved up vs iter1 (§4 1→5, §10 1→5, §3 3→5, §6 2→4, §9 2→4, §2 2→4, §1 3→4, §5 3→4); axe contrast 4→0
- 2026-04-27T08:14Z  fleet-overview-dashboard  DESIGN-REVIEW  NEEDS-WORK  9 fixes (4 P0 / 3 P1 / 2 P2) + 3 axe-moderate; iter=1; calibration PASS — agent caught all 5 known hex violations and named tokens not hexes
- 2026-04-27T07:55Z  chakra-token-sweep  SPEC  created  4 REQs, 3 open questions (primary: token-mapping strategy A/B/C — blocks /plan)
- 2026-04-27T07:51Z  architecture  DECIDE  2 ADRs created: 0021 (Chakra UI v3 + theme tokens as frontend UI standard), 0022 (design-reviewer agent as /loop iteration trigger, refines ADR-0002); CLAUDE.md Stack + Agents + loop-safety>Gates updated
- 2026-04-26T16:00Z  data-ingestion-tp  PLAN  created  13 tasks (T07/T08 HUMAN-GATED migration ship+apply; T12 manual benchmark; soft_identity_hash + 9-field SHA-256 composition is load-bearing for cross-snapshot tracking)
- 2026-04-26T15:30Z  data-ingestion-tp  SPEC  refined  open Qs resolved + 2 new REQs (snapshot-default semantics, soft_identity_hash + companions); 4 worked-example SQL queries in Background
- 2026-04-26T15:00Z  data-ingestion-tp  SPEC  created  10 REQs, 2 minor open Qs (lookup descriptions, row_hash algo) — both since resolved
- 2026-04-26T14:30Z  roadmap.md  CREATED  product-management bridge between scope.md / findings.md / features.md and the /spec backlog (12 open business decisions, 19-spec sequence map)
- 2026-04-26T14:00Z  data-analysis  CREATED  backend/scripts/analyze_csv.py + docs/data-analysis/tp-parko-report.md (full 2.4M-row scan + Jan↔Mar metadata-file md5 confirmed identical)

- 2026-04-25T18:55Z  table-foundation  FEATURE  DONE  7/7 tasks ✅; T07 final-gate PASS (make check-backend + check-frontend both green); 56 new tests (19 backend + 37 frontend across 5 files); Page[T] + TableQuery + paginate_query at app/core/pagination.py (cross-cutting per ADR-0003); <DataTable> primitive with TanStack Table v8 + Chakra v3 namespace + server-driven sort/filter/search/paginate + URL-state sync; browser-probe deferred to first-consumer spec
- 2026-04-25T18:50Z  table-foundation  T07  REVIEW  PASS  final-gate review; 4 test files green; 3 frozen literals byte-exact; @tanstack/react-table^8.21.3 pinned; pagination.py at app/core/ (NOT app/modules/)
- 2026-04-25T18:42Z  table-foundation  T06  IMPL→REVIEW  ACCEPT  flow integration test (270 LOC, 2 tests, 4-axis URL coverage; mockImplementation fix for Response stream-reuse bug)
- 2026-04-25T18:33Z  table-foundation  T05  IMPL→REVIEW  ACCEPT  <DataTable> primitive (373 LOC, 13 tests, 95.37% coverage; retry: 0 override on top of T03 retry-predicate; useRef-guarded debounce useEffects)
- 2026-04-25T18:13Z  table-foundation  T03  IMPL→REVIEW  ACCEPT  lib/table.ts (205 LOC, 18 tests, 96.72% coverage; hand-built URL string to keep filter[<col>] brackets literal — URLSearchParams would have percent-encoded them)
- 2026-04-25T18:00Z  table-foundation  T04  IMPL→REVIEW  ACCEPT  useDebouncedValue + orchestrator baseline tsc fix (global → globalThis, process.env → import.meta.env, vite-env.d.ts)
- 2026-04-25T17:55Z  table-foundation  T01  IMPL→REVIEW  ACCEPT  Page[T] + TableQuery + paginate_query (19 tests, 100% coverage)
- 2026-04-25T17:55Z  table-foundation  T02  HUMAN-GATED  human ran npm install; @tanstack/react-table@^8.21.3 pinned
- 2026-04-25T17:50Z  table-foundation  PLAN  created  7 tasks (T02 HUMAN-GATED dep add; T07 opts out of browser-probe leg per planner judgement — no real consumer route)
- 2026-04-25T17:40Z  table-foundation  SPEC  refined  10 open Qs resolved; REQ-4 deprecated (no canonical example endpoint — type-only contract); Chakra v3 Table.* namespace pinned (3.35.0 installed, 3.14.2+ in manifest)
- 2026-04-25T17:30Z  table-foundation  SPEC  created  13 REQs (4 backend + 9 frontend), 10 open questions blocking /plan
- 2026-04-25T17:15Z  settings-foundation  FEATURE  DONE  10/10 tasks ✅; qa-engineer browser-probe PASS on all three T10 Accept clauses (heading + placeholder, sidebar active state, single GET /api/v1/settings/me 200); 272 backend tests, 52 frontend tests; both make-check gates green
- 2026-04-25T17:05Z  settings-foundation  T10  REVIEW  ACCEPT (test track only — qa-engineer browser-probe is the remaining downstream gate); 9 backend tests + 3 frontend tests; both gates green
- 2026-04-25T16:53Z  settings-foundation  T10  IMPL  backend test_integration.py + frontend -settings-flow.test.tsx; knip drift cleared by import-only of SettingsRead/SettingsUpdate; T10 status held at ⬜ pending awaiting browser-probe
- 2026-04-25T16:00Z  settings-foundation  T09  REVIEW  ACCEPT (Sidebar + 3 tests; minimal diff)
- 2026-04-25T15:50Z  settings-foundation  T09  IMPL  Sidebar entry + active-state styling; FiSettings import added; jsdom display:none workaround via { hidden: true } role-opts
- 2026-04-25T15:00Z  settings-foundation  T08  REVIEW  ACCEPT (Settings route page; 2 tests; placeholder string byte-exact)
- 2026-04-25T14:45Z  settings-foundation  T08  IMPL  Settings route page with named SettingsPage export
- 2026-04-25T14:00Z  settings-foundation  T07  IMPL  frontend lib/settings.ts with 11 tests
- 2026-04-25T14:00Z  settings-foundation  T06  HUMAN-GATED  alembic upgrade head applied to local dev (d019760c8512 → 7b7f2ebe1c9a, add_user_settings_table)
- 2026-04-24T13:05Z  backend-modular-layout  PLAN  created  11 tasks (5 risk flags noted in notes.md)
- 2026-04-24T18:00Z  backend-modular-layout  FEATURE  DONE  11/11 tasks ✅; final gate 38 passed + 1 xpass, 0 ruff findings; UP035 in core/config.py fixed; 14 REQ-by-REQ integration assertions in place
- 2026-04-24T17:48Z  backend-modular-layout  T10  IMPL  REQ-8 survey appended to notes.md (5 files surveyed, all keep-as-scaffold)
- 2026-04-24T17:35Z  backend-modular-layout  T09  IMPL  vehicles.py deleted + mount removed; 22 passed, 0 new regressions; T01 integ-test stays green
- 2026-04-24T17:20Z  backend-modular-layout  T08  IMPL  wired 4 routers into api/main.py (rate-limited mid-run but code landed); added module heartbeat probes to ingestion/recommendations/auth; T01 integ-test now green (20 passed)
- 2026-04-24T14:15Z  backend-modular-layout  T07  IMPL→REVIEW  reviewer ACCEPT (auth module scaffold green)
- 2026-04-24T14:03Z  backend-modular-layout  T06  IMPL→REVIEW  reviewer ACCEPT (recommendations module green)
- 2026-04-24T13:52Z  backend-modular-layout  T05  IMPL→REVIEW  reviewer ACCEPT (analytics module green, vehicles stubs relocated)
- 2026-04-24T13:42Z  backend-modular-layout  T04  IMPL→REVIEW  reviewer ACCEPT (ingestion module green)
- 2026-04-24T13:32Z  backend-modular-layout  T03  IMPL→REVIEW  reviewer ACCEPT (core/ stubs all green)
- 2026-04-24T13:22Z  backend-modular-layout  T02  IMPL→REVIEW  reviewer ACCEPT (core/db.py is docstring-only, zero consumers broken)
- 2026-04-24T13:12Z  backend-modular-layout  tasks.md  PATCH  fixed `backend/tests/` → `tests/` path typo (10 occurrences, sed in-place)
- 2026-04-24T13:12Z  backend-modular-layout  T01  IMPL→REVIEW  reviewer ACCEPT (TDD-red confirmed)
- 2026-04-24T13:05Z  backend-modular-layout  T01  IMPL  implementer launched
- 2026-04-24T12:55Z  8 foundation specs SPEC refined — all open Qs resolved; all 10 specs ready for /plan
- 2026-04-24T12:40Z  architecture  DECIDE  2 ADRs created: 0017 (auth bounded context, extends ADR-0003), 0018 (Postgres-backed sessions via fastapi-users DatabaseStrategy, partial override of ADR-0007 and ADR-0009); CLAUDE.md Stack Cache/Auth/Backend-layout bullets updated; References in ADR-0007 and ADR-0009 cross-link to ADR-0018
- 2026-04-24T12:15Z  secrets-wiring  SPEC  created  8 REQs, 4 open Qs
- 2026-04-24T12:15Z  terraform-scaffold  SPEC  created  10 REQs, 5 open Qs
- 2026-04-24T12:15Z  observability-wiring  SPEC  created  7 REQs, 6 open Qs
- 2026-04-24T12:15Z  auth-foundation  SPEC  created  15 REQs, 7 open Qs
- 2026-04-24T12:15Z  celery-setup  SPEC  created  9 REQs, 4 open Qs
- 2026-04-24T12:15Z  redis-setup  SPEC  created  7 REQs, 7 open Qs
- 2026-04-24T12:15Z  sqlalchemy-setup  SPEC  created  7 REQs, 4 open Qs (backend already on SQLA 2.x — migration likely vacuous)
- 2026-04-24T12:15Z  backend-modular-layout  SPEC  created  9 REQs, 5 open Qs (auth context not in ADR-0003)
- 2026-04-24T12:15Z  frontend-test-foundation  SPEC  refined  all 7 open Qs resolved → ready for /plan
- 2026-04-24T12:15Z  code-quality-gate  SPEC  refined  last open Q (openapi-ts path) resolved → ready for /plan
- 2026-04-24T11:48Z  architecture  DECIDE  3 ADRs created: 0014 (fastapi-users + bcrypt), 0015 (Terraform), 0016 (GCP Secret Manager); CLAUDE.md Stack updated; features.md updated with AUTH-1..AUTH-4 section and day-0 auth header
- 2026-04-24T11:35Z  architecture  DECIDE  7 ADRs created: 0007 (Session cookies day-one), 0008 (Celery+Redis), 0009 (Redis 7), 0010 (Cloud Run + GCE VM split), 0011 (Sentry+Logfire), 0012 (TanStack Router), 0013 (Postgres-only, no MongoDB); CLAUDE.md Stack section updated with 6 new bullets
- 2026-04-24T11:17Z  frontend-test-foundation  SPEC  created  9 REQs, 7 open questions
- 2026-04-24T11:14Z  code-quality-gate  SPEC  refined  11 REQs (6 removed to sibling frontend-test-foundation); 6 questions resolved, 1 remaining (openapi-ts path)
- 2026-04-24T11:08Z  code-quality-gate  SPEC  created  17 REQs, 7 open questions (1 blocks /plan)
- 2026-04-24T11:04Z  architecture  DECIDE  1 ADR created: 0006 (Code-quality toolchain + gate split by side); CLAUDE.md Stack, Conventions>Code, and loop-safety>Gates updated
- 2026-04-24T10:37Z  architecture  DECIDE  1 ADR created: 0005 (Use SQLAlchemy over SQLModel); CLAUDE.md Stack section updated
- 2026-04-24T09:02Z  architecture  DECIDE  2 ADRs created: 0003 (Modular-monolith backend layout), 0004 (Defer full CQRS); CLAUDE.md Stack section updated
- 2026-04-24T08:45Z  architecture  DECIDE  1 ADR created: 0002 (Defer Playwright E2E and scope to qa-engineer visual review); CLAUDE.md loop-safety section updated
- 2026-04-24T08:23Z  architecture  DECIDE  1 ADR created: 0001 (Use Postgres 16 as primary database)
- 2026-04-27T08:24Z  fleet-overview-emissions-widgets  LOOP  STARTED  6-spec chain initiated; 8 tasks for this slug
- 2026-04-27T08:24Z  fleet-overview-emissions-widgets  T01  IMPL  invoking implementer (authoritative helpers + schemas + 14-row fixture)
- 2026-04-27T08:41Z  fleet-overview-emissions-widgets  T01  IMPL→REVIEW  reviewer ACCEPT (38 tests, all gates green)
- 2026-04-27T08:41Z  fleet-overview-emissions-widgets  T02  IMPL  invoking implementer (/stats/by-powertrain endpoint + helper)
- 2026-04-27T08:52Z  fleet-overview-emissions-widgets  T02  IMPL→REVIEW  reviewer ACCEPT (3 endpoint tests green, 781/82s backend gate)
- 2026-04-27T08:52Z  fleet-overview-emissions-widgets  T03  IMPL  invoking implementer (/stats/by-emission-standard + SQL/Python parity test)
- 2026-04-27T09:09Z  fleet-overview-emissions-widgets  T03  IMPL→REVIEW  reviewer ACCEPT (parity test green, 785/85s backend gate)
- 2026-04-27T09:09Z  fleet-overview-emissions-widgets  T04  IMPL  invoking implementer (frontend lib types + factories)
- 2026-04-27T09:17Z  fleet-overview-emissions-widgets  T04  IMPL→REVIEW  reviewer ACCEPT (68 lib tests, frontend gate green)
- 2026-04-27T09:17Z  fleet-overview-emissions-widgets  T05  IMPL  invoking implementer (EmissionStandardChart bar, 8 buckets)
- 2026-04-27T09:26Z  fleet-overview-emissions-widgets  T05  IMPL→REVIEW  reviewer ACCEPT (4 chart tests, frontend gate 180/25 files)
- 2026-04-27T09:26Z  fleet-overview-emissions-widgets  T06  IMPL  invoking implementer (PowertrainChart donut)
- 2026-04-27T09:33Z  fleet-overview-emissions-widgets  T06  IMPL→REVIEW  reviewer ACCEPT (5 chart tests, gate 185/26 files)
- 2026-04-27T09:33Z  fleet-overview-emissions-widgets  T07  IMPL  invoking implementer (route wiring + integration test)
- 2026-04-27T09:51Z  fleet-overview-emissions-widgets  T07  IMPL→REVIEW  reviewer ACCEPT (5+187/26 frontend, 819 backend, boundary deviation justified)
- 2026-04-27T09:51Z  fleet-overview-emissions-widgets  T08+QA  QA  invoking qa-engineer (two-pass browser-probe + full-feature review)
- 2026-04-27T10:16Z  fleet-overview-emissions-widgets  T08+QA  QA  PASS — both passes green, 0 defects, 0 new tasks
- 2026-04-27T10:16Z  fleet-overview-emissions-widgets  ALL  DESIGN-REVIEW  invoking design-reviewer iter=1
- 2026-04-27T10:22Z  fleet-overview-emissions-widgets  ALL  DESIGN-REVIEW  NEEDS-WORK 5 fixes (iter 1)
- 2026-04-27T10:22Z  fleet-overview-emissions-widgets  Tdesign-1  IMPL  invoking implementer (5 design fixes)
- 2026-04-27T10:30Z  fleet-overview-emissions-widgets  Tdesign-1  IMPL→REVIEW  reviewer ACCEPT (10 chart tests, 188 frontend gate)
- 2026-04-27T10:30Z  fleet-overview-emissions-widgets  ALL  DESIGN-REVIEW  invoking design-reviewer iter=2
- 2026-04-27T10:35Z  fleet-overview-emissions-widgets  ALL  DESIGN-REVIEW CAPPED  NEEDS-WORK iter 2 (1 blocking + 1 polish; Legend text contrast fix surfaced)
- 2026-04-27T10:35Z  fleet-overview-emissions-widgets  LOOP  DONE  8 tasks + 1 design pass; outstanding contrast fix in design-review.md iter 2
- 2026-04-27T10:35Z  dashboard-fuel-emissions  LOOP  STARTED  next in 6-spec chain; consumes the just-shipped authoritative endpoint + helper
- 2026-04-27T11:12Z  dashboard-fuel-emissions  T01  IMPL  invoking implementer (dependency check + 12-row fixture + failing test)
- 2026-04-27T11:22Z  data-restore  RESTORED  vehicle_snapshots=2,333,665 (post-T08 truncate workaround)
- 2026-04-27T11:22Z  dashboard-fuel-emissions  T01  IMPL→REVIEW  reviewer ACCEPT (TDD scaffold, 12-row fixture, dependency check passed)
- 2026-04-27T11:22Z  dashboard-fuel-emissions  T02  IMPL  invoking implementer (/stats/by-fuel-detail endpoint + helper + schema)
- 2026-04-27T11:36Z  dashboard-fuel-emissions  T02  IMPL→REVIEW  reviewer ACCEPT (3 endpoint tests, 832 backend gate)
- 2026-04-27T11:36Z  dashboard-fuel-emissions  T03  IMPL  invoking implementer (_per_row_co2_expr helper + /stats/co2-total)
- 2026-04-27T11:47Z  dashboard-fuel-emissions  T03  IMPL→REVIEW  reviewer ACCEPT (3 co2_total tests, 835 gate)
- 2026-04-27T11:47Z  dashboard-fuel-emissions  T04  IMPL  invoking implementer (CO2 histogram + by-county)
- 2026-04-27T12:04Z  dashboard-fuel-emissions  T04  IMPL→REVIEW  reviewer ACCEPT (6 co2 tests, 841 gate; spec prose 23 vs 22 drift filed)
- 2026-04-27T12:04Z  dashboard-fuel-emissions  T05  IMPL  invoking implementer (EV adoption + Euro x Fuel)
- 2026-04-27T12:25Z  dashboard-fuel-emissions  T05  IMPL→REVIEW  reviewer ACCEPT (6 ev/euro tests, 901 backend gate; 2015-trim judgment correct)
- 2026-04-27T12:25Z  dashboard-fuel-emissions  T06  IMPL  invoking implementer (empty-DB-404 matrix + explicit-pin parity)
- 2026-04-27T12:36Z  dashboard-fuel-emissions  T06  IMPL→REVIEW  reviewer ACCEPT (12 matrix tests, 907 gate; filters.py red flagged - foreign track)
- 2026-04-27T12:36Z  dashboard-fuel-emissions  T07  IMPL  invoking implementer (frontend lib/dashboard.ts factories)
- 2026-04-27T12:46Z  dashboard-fuel-emissions  T07  IMPL→REVIEW  reviewer ACCEPT (104 lib tests, frontend gate green)
- 2026-04-27T12:46Z  dashboard-fuel-emissions  T08  IMPL  invoking implementer (7 chart components + tests)
- 2026-04-27T13:13Z  dashboard-fuel-emissions  T08  IMPL→REVIEW  reviewer ACCEPT (25 chart tests, 249 frontend gate)
- 2026-04-27T13:13Z  dashboard-fuel-emissions  T09  IMPL  invoking implementer (route shell + frozen UI strings + state-machine)
- 2026-04-27T13:25Z  dashboard-fuel-emissions  T09  IMPL→REVIEW  reviewer ACCEPT (6 state-machine tests, 255 frontend gate)
- 2026-04-27T13:25Z  dashboard-fuel-emissions  T10  IMPL  invoking implementer (sidebar entry)
- 2026-04-27T13:35Z  dashboard-fuel-emissions  T10  IMPL→REVIEW  reviewer ACCEPT (8 sidebar tests, 258 frontend gate; duplicate Fuel & Emissions label flagged)
- 2026-04-27T13:35Z  dashboard-fuel-emissions  Tcleanup-1  IMPL  invoking implementer (delete legacy /fuel placeholder)
- 2026-04-27T13:41Z  dashboard-fuel-emissions  Tcleanup-1  IMPL  legacy /fuel removed; 8 sidebar tests, 258 frontend gate
- 2026-04-27T13:41Z  dashboard-fuel-emissions  T11  IMPL  invoking implementer (integration flow test)
- 2026-04-27T13:55Z  dashboard-fuel-emissions  T11  IMPL→REVIEW  reviewer ACCEPT (2 integration tests, 260 frontend, 941 backend gates green)
- 2026-04-27T13:55Z  dashboard-fuel-emissions  T12+QA  QA  invoking qa-engineer (Pass 1 populated only; Pass 2 deferred to T11 integration coverage to preserve dev DB)
- 2026-04-27T13:59Z  dashboard-fuel-emissions  T12+QA  QA  PASS — Pass 1 populated (8 fetches all 200, byte-exact strings); Pass 2 deferred (T11 covers, dev DB preserved)
- 2026-04-27T13:59Z  dashboard-fuel-emissions  ALL  DESIGN-REVIEW  invoking design-reviewer iter=1
- 2026-04-27T14:07Z  dashboard-fuel-emissions  ALL  DESIGN-REVIEW  NEEDS-WORK 7 fixes (iter 1)
- 2026-04-27T14:07Z  dashboard-fuel-emissions  Tdesign-1  IMPL  invoking implementer (7 design fixes)
- 2026-04-27T14:09Z  dashboard-fuel-emissions  Tdesign-1  PAUSED  user halted implementer invocation; restart pending; tasks.md has Tdesign-1 ⬜ pending with 7 design fixes
- 2026-04-27T14:09Z  CHAIN  PAUSED  1/6 specs DONE (fleet-overview-emissions-widgets); 1/6 in-flight (dashboard-fuel-emissions Tdesign-1 ⬜); 4/6 plan-ready not-started (DB-2 brand-model · DB-3 regional · DB-5 age-mileage · DB-6 import-origins)
- 2026-04-27T14:25Z  dashboard-fuel-emissions  Tdesign-1  IMPL  RESUMING — implementer re-invoked; boundary expanded by 2 files (EmissionStandardChart.tsx + .test.tsx for fixes 1 & 6); 7 design fixes scoped
- 2026-04-27T15:10Z  dashboard-fuel-emissions  Tdesign-1  IMPL  done — 7 fixes across 13 files; 5 new tests; make check-frontend green (353 tests); EvAdoptionChart partial from rate-limited attempt 1 verified intact
- 2026-04-27T15:25Z  dashboard-fuel-emissions  Tdesign-1  IMPL→REVIEW  reviewer ACCEPT (7/7 fixes verified, 353 tests, fuel-emissions-flow 2/2)
- 2026-04-27T15:25Z  dashboard-fuel-emissions  ALL  DESIGN-REVIEW  invoking design-reviewer iter=2 (cap)
- 2026-04-27T15:50Z  dashboard-fuel-emissions  ALL  DESIGN-REVIEW CAPPED  NEEDS-WORK iter 2 — 6/7 fixes ✅ resolved, 1 partial (Fix 2 still has FuelDetail/EuroByFuel overlap at lg-2 width); 5 human-follow-up findings; axe=0, console=0, all HTTP=200
- 2026-04-27T15:50Z  dashboard-fuel-emissions  LOOP  DONE  12 tasks + Tcleanup-1 + Tdesign-1; design-review CAPPED iter 2 with 5 human follow-ups
- 2026-04-27T15:50Z  CHAIN  PROGRESS  2/6 specs DONE (fleet-overview-emissions-widgets, dashboard-fuel-emissions); 4/6 plan-ready not-started (DB-2 brand-model · DB-3 regional · DB-5 age-mileage · DB-6 import-origins)
- 2026-04-27T16:00Z  CHAIN  RESUMED  user authorized "proceed with all next tasks until finished"; starting dashboard-brand-model
- 2026-04-27T16:00Z  dashboard-brand-model  LOOP  STARTED  15 tasks (T01–T15); shares /stats/by-fuel hot-spot with sibling specs
- 2026-04-27T16:00Z  dashboard-brand-model  T01  IMPL  invoking implementer (filter input model + fixture)
- 2026-04-27T16:10Z  dashboard-brand-model  T01  IMPL  done — 37 tests, 749 backend pass; BrandModelFilters Pydantic v2 + _apply_brand_model_filters helper; 15-row fixture
- 2026-04-27T16:10Z  dashboard-brand-model  T01  REVIEW  invoking reviewer
- 2026-04-27T16:18Z  dashboard-brand-model  T01  IMPL→REVIEW  reviewer ACCEPT (978 backend pass, additive diff verified)
- 2026-04-27T16:18Z  dashboard-brand-model  T02  IMPL  invoking implementer (/brands + /models lookup endpoints)
- 2026-04-27T16:30Z  dashboard-brand-model  T02  IMPL  done — 14 tests, 992 backend pass; 4 schemas + 2 services + 2 routes; append-only on hot-spot files
- 2026-04-27T16:30Z  dashboard-brand-model  T02  REVIEW  invoking reviewer
- 2026-04-27T16:42Z  dashboard-brand-model  T02  IMPL→REVIEW  reviewer ACCEPT (zero deletions on hot-spot files, 992 pass)
- 2026-04-27T16:42Z  dashboard-brand-model  T03  IMPL  invoking implementer (filter-aware /stats/by-fuel + backward-compat regression)
- 2026-04-27T17:00Z  dashboard-brand-model  T03  IMPL  done — 7 new tests, 16 fleet-overview regression unchanged, 999 backend pass; uses Annotated[BrandModelFilters, Query()] (not Depends), response_model_exclude_defaults=True for backward-compat
- 2026-04-27T17:00Z  dashboard-brand-model  T03  REVIEW  invoking reviewer
- 2026-04-27T17:18Z  dashboard-brand-model  T03  IMPL→REVIEW  reviewer ACCEPT (REQ-7 backward-compat intact, F811 fix justified)
- 2026-04-27T17:18Z  dashboard-brand-model  T04  IMPL  invoking implementer (/stats/top-brands + /stats/top-models with Other bucket)
- 2026-04-27T17:35Z  dashboard-brand-model  T04  IMPL  done — 10 new tests, 1010 backend pass; _top_n_with_other_bucket shared helper (2 round-trips); Other bucket inline-generated for >20 brands test
- 2026-04-27T17:35Z  dashboard-brand-model  T04  REVIEW  invoking reviewer
- 2026-04-27T17:50Z  dashboard-brand-model  T04  IMPL→REVIEW  reviewer ACCEPT (NULL-key handling sound, 1010 backend pass)
- 2026-04-27T17:50Z  dashboard-brand-model  T05  IMPL  invoking implementer (/stats/by-year fixed 31-bucket)
- 2026-04-27T18:00Z  dashboard-brand-model  T05  IMPL  done — 7 new tests, 1017 backend pass; case-when 31-bucket with else_=">30 yrs" covering NULL + out-of-window
- 2026-04-27T18:00Z  dashboard-brand-model  T05  REVIEW  invoking reviewer
- 2026-04-27T18:08Z  dashboard-brand-model  T05  IMPL→REVIEW  reviewer ACCEPT (NULL collapses via SQL 3VL, 1017 backend pass)
- 2026-04-27T18:08Z  dashboard-brand-model  T06  IMPL  invoking implementer (/stats/by-region filter-aware)
- 2026-04-27T18:20Z  dashboard-brand-model  T06  IMPL  done — 6 new tests, 1023 backend pass; aliased(Apskritis) avoids EXISTS auto-correlation strip with region filter
- 2026-04-27T18:20Z  dashboard-brand-model  T06  REVIEW  invoking reviewer
- 2026-04-27T18:33Z  dashboard-brand-model  T06  IMPL→REVIEW  reviewer ACCEPT (aliased Apskritis decouples auto-correlation, 1023 pass)
- 2026-04-27T18:33Z  dashboard-brand-model  T07  IMPL  invoking implementer (/search cursor-paginated)
- 2026-04-27T18:50Z  dashboard-brand-model  T07  IMPL  done — 12 new tests, 1035 backend pass; offset-keyed Page[T] (interpreted spec "cursor" as page 1→2 no-overlap); 3 aliased lookup joins (degalai+apskritis+dae_statusas); BrandModelSearchQuery subclass with page_size cap=50
- 2026-04-27T18:50Z  dashboard-brand-model  T07  REVIEW  invoking reviewer
- 2026-04-27T19:05Z  dashboard-brand-model  T07  IMPL→REVIEW  reviewer ACCEPT (offset-keyed Page is REQ-8 compatible; flagged spec/REQ-13 cursor-drift for T09 reviewer)
- 2026-04-27T19:05Z  dashboard-brand-model  BACKEND  COMPLETE  T01–T07 ✅; 1035 backend pass; moving to frontend track T08
- 2026-04-27T19:05Z  dashboard-brand-model  T08  IMPL  invoking implementer (frontend lib/brand-model.ts API client)
- 2026-04-27T19:25Z  dashboard-brand-model  T08  IMPL  done — 64 tests (478 frontend total), 96.25% stmt coverage; dashboardStatsByFuelFilteredQueryOptions name disambiguation; FuelStatItem row reused from lib/dashboard
- 2026-04-27T19:25Z  dashboard-brand-model  T08  REVIEW  invoking reviewer
- 2026-04-27T19:35Z  dashboard-brand-model  T08  IMPL→REVIEW  reviewer ACCEPT (lib/dashboard byte-stable, multi-value URL byte-exact)
- 2026-04-27T19:35Z  dashboard-brand-model  T09  IMPL  invoking implementer (useBrandModelFilters hook + URL search schema)
- 2026-04-27T19:50Z  dashboard-brand-model  T09  IMPL  done — 6 tests, 484 frontend total, 89.87% stmt; flagged: T11 must wire stringifySearch: qss.encode in main.tsx or arrays JSON-encode
- 2026-04-27T19:50Z  dashboard-brand-model  T09  REVIEW  invoking reviewer
- 2026-04-27T20:02Z  dashboard-brand-model  T09  IMPL→REVIEW  reviewer ACCEPT (qss.encode learning captured for T11)
- 2026-04-27T20:02Z  dashboard-brand-model  T10  IMPL  invoking implementer (6 widget components: 5 charts + ResultsTable)
- 2026-04-27T20:25Z  dashboard-brand-model  T10  IMPL  done — 12 new files, 23 tests, 507 frontend total; ResultsTable bypasses self-fetching DataTable per fleet.explore pattern; YearChart minPointSize=1 for sparse-narrowing
- 2026-04-27T20:25Z  dashboard-brand-model  T10  REVIEW  invoking reviewer
- 2026-04-27T20:35Z  dashboard-brand-model  T10  IMPL→REVIEW  reviewer ACCEPT (no hex, all testids byte-exact, ResultsTable bypass justified)
- 2026-04-27T20:35Z  dashboard-brand-model  T11  IMPL  invoking implementer (route shell + filter panel + qss.encode wiring)
- 2026-04-27T20:55Z  dashboard-brand-model  T11  IMPL  done — 4 new files, 13 tests, 520 frontend total; 9 frozen strings hoisted; FilterPanel with debounced brand input + model-disabled-until-brand; T11 surfaced main.tsx qss.encode boundary conflict — T13/T14 will fail in prod without it
- 2026-04-27T20:55Z  dashboard-brand-model  T11  REVIEW  invoking reviewer
- 2026-04-27T21:10Z  dashboard-brand-model  T11  IMPL→REVIEW  reviewer ACCEPT (test-only qss.encode justified; main.tsx wiring deferred to Tcleanup-1)
- 2026-04-27T21:10Z  dashboard-brand-model  T12  IMPL  invoking implementer (sidebar entry — relink existing /brands stub to /brand-model)
- 2026-04-27T21:30Z  dashboard-brand-model  T12  IMPL  done — Sidebar relinked /brands → /brand-model + label rename; 3 new tests, 523 frontend total
- 2026-04-27T21:30Z  dashboard-brand-model  T12  REVIEW  invoking reviewer
- 2026-04-27T22:30Z  dashboard-brand-model  T12  IMPL→REVIEW  reviewer ACCEPT (clean diff; flagged: 9 flaky parallel timeouts in aggregate gate, isolated tests green)
- 2026-04-27T22:30Z  dashboard-brand-model  Tcleanup-1  IMPL  invoking implementer (main.tsx qss.encode + qss.parse wiring)
- 2026-04-27T23:00Z  dashboard-brand-model  Tcleanup-1  IMPL  done — main.tsx wired with parseSearchWith + qssEncode (matched test harness APIs); 523/523 tests pass; production router now matches harness contract
- 2026-04-27T23:00Z  dashboard-brand-model  Tcleanup-1  REVIEW  invoking reviewer
- 2026-04-27T23:08Z  dashboard-brand-model  Tcleanup-1  IMPL→REVIEW  reviewer ACCEPT (single-file surgical fix, byte-identical to test harness)
- 2026-04-27T23:08Z  dashboard-brand-model  T13  IMPL  invoking implementer (integration flow test: URL ↔ widgets ↔ filters)
- 2026-04-27T23:25Z  dashboard-brand-model  T13  IMPL  done — 4 flow tests, 527 frontend / 1035 backend pass; harness mirrors main.tsx qss wiring byte-identically; ALICE fixture primes currentUser to short-circuit layout fetch
- 2026-04-27T23:25Z  dashboard-brand-model  T13  REVIEW  invoking reviewer
- 2026-04-27T23:35Z  dashboard-brand-model  T13  IMPL→REVIEW  reviewer ACCEPT (4 flow tests verified, URL contract end-to-end)
- 2026-04-27T23:35Z  dashboard-brand-model  T14+QA  QA  invoking qa-engineer (Pass 1 populated only; Pass 2 deferred to T13 integration coverage to preserve dev DB)
- 2026-04-27T23:48Z  dashboard-brand-model  T14+QA  QA  PASS — Pass 1 populated (8 fetches all 200, byte-exact strings, model-disabled-until-brand verified, URL↔filter mirror works); Pass 2 deferred to T13 (dev DB preserved, 2.33M rows)
- 2026-04-27T23:48Z  dashboard-brand-model  T15  IMPL  invoking implementer (backend e2e integration test covering all REQs)
- 2026-04-28T00:10Z  dashboard-brand-model  T15  IMPL  done — 32 new e2e tests (1 walkthrough + 8 empty-DB params + 23 422 matrix); 1067 backend pass; FleetDatabase FilterModal flake reproduces in baseline (out of T15 scope)
- 2026-04-28T00:10Z  dashboard-brand-model  T15  REVIEW  invoking reviewer
- 2026-04-28T00:25Z  dashboard-brand-model  T15  IMPL→REVIEW  reviewer ACCEPT (32 tests cover all REQ-1..9 + 18 cross-cuttingly; FleetDatabase flake pre-existing)
- 2026-04-28T00:25Z  dashboard-brand-model  ALL  DESIGN-REVIEW  invoking design-reviewer iter=1 (dev servers up)
- 2026-04-28T00:50Z  dashboard-brand-model  ALL  DESIGN-REVIEW  NEEDS-WORK 7 fixes (iter 1)
- 2026-04-28T00:50Z  dashboard-brand-model  Tdesign-1  IMPL  invoking implementer (7 design fixes; pragmatic Fix 6b uses vehicle-count + amends frozen tooltip wording)
- 2026-04-28T07:30Z  dashboard-brand-model  Tdesign-1  IMPL  done — 7 fixes across 13 files; YearChart hero promotion + 3 horizontal flips; Welcome line removed from brand-model.tsx only; Fix 6 frozen-string amended to "vehicles combined" (backend ships vehicle count); make check-frontend GREEN
- 2026-04-28T07:30Z  dashboard-brand-model  ALL  DESIGN-REVIEW  invoking design-reviewer iter=2 (cap)
- 2026-04-28T07:30Z  dashboard-brand-model  ALL  DESIGN-REVIEW CAPPED  NEEDS-WORK iter 2 — 6/7 fixes resolved, 1 partial (pagination wired-but-not-connected)
- 2026-04-28T07:35Z  dashboard-brand-model  Tdesign-1-followup  IMPL  pagination Prev/Next callbacks wired in route file (orchestrator surgical edit; 1 file, 5 lines); 10/10 route tests pass
- 2026-04-28T07:35Z  dashboard-brand-model  LOOP  DONE  T01–T15 + Tcleanup-1 + Tdesign-1; design-review CAPPED iter 2 with 7 human-follow-up cosmetic items
- 2026-04-28T07:35Z  CHAIN  PROGRESS  3/6 specs DONE; 3/6 plan-ready not-started: dashboard-regional · dashboard-age-mileage · dashboard-import-origins
- 2026-04-28T07:35Z  dashboard-regional  LOOP  STARTED  17 tasks including Leaflet GeoJSON vendoring
- 2026-04-28T07:40Z  dashboard-regional  T01  IMPL  invoking implementer (regional.py + /stats/by-region county granularity)
- 2026-04-28T07:55Z  dashboard-regional  T01  BLOCKED→UNBLOCKED  /stats/by-region collided with dashboard-brand-model T06; orchestrator re-prefixed regional spec URLs to /stats/regional/* and renamed schemas; re-invoking implementer
- 2026-04-28T07:55Z  dashboard-regional  T01  IMPL  invoking implementer (regional.py + /stats/regional/by-region county granularity)
- 2026-04-28T08:10Z  dashboard-regional  T01  IMPL  done — 1 happy-path test, 1068 backend pass; new regional.py module; RegionalCountItem + StatsRegionalByRegion + Granularity literal added
- 2026-04-28T08:10Z  dashboard-regional  T01  REVIEW  invoking reviewer
- 2026-04-28T08:20Z  dashboard-regional  T01  IMPL→REVIEW  reviewer ACCEPT (no URL collision, append-only verified, brand-model regression-clean)
- 2026-04-28T08:20Z  dashboard-regional  T02  IMPL  invoking implementer (URBAN_MUNICIPALITIES frozenset)
- 2026-04-28T08:35Z  dashboard-regional  T02  IMPL  done — URBAN_MUNICIPALITIES frozenset + 1 membership test, 1069 backend pass
- 2026-04-28T08:35Z  dashboard-regional  T02  REVIEW  invoking reviewer
- 2026-04-28T08:42Z  dashboard-regional  T02  IMPL→REVIEW  reviewer ACCEPT (Lithuanian diacritics byte-exact, append-only)
- 2026-04-28T08:42Z  dashboard-regional  T03  IMPL  invoking implementer (Leaflet trio install — human-approved per spec)
- 2026-04-28T08:55Z  dashboard-regional  T03  IMPL  done — Leaflet 1.9.4 + react-leaflet 4.2.1 + @types/leaflet 1.9 installed; build clean, 541/541 tests; knip 3-unused-deps amber expected until T10
- 2026-04-28T08:55Z  dashboard-regional  T04  IMPL  invoking implementer (/stats/regional/by-region?granularity=municipality + 422 + empty-DB)
- 2026-04-28T09:10Z  dashboard-regional  T04  IMPL  done — 3 new tests, 1072 backend pass; municipality branch GROUP BY savivaldybe (free-text column, no lookup table); routes.py untouched
- 2026-04-28T09:10Z  dashboard-regional  T04  REVIEW  invoking reviewer
- 2026-04-28T09:20Z  dashboard-regional  T04  IMPL→REVIEW  reviewer ACCEPT (additive widening, T01 contract preserved)
- 2026-04-28T09:20Z  dashboard-regional  T05  IMPL  invoking implementer (/stats/regional/composition)
- 2026-04-28T09:35Z  dashboard-regional  T05  IMPL  done — 4 new tests, 1076 backend pass; /stats/regional/composition with conditional SUM + AVG single GROUP BY
- 2026-04-28T09:35Z  dashboard-regional  T05  REVIEW  invoking reviewer
- 2026-04-28T09:48Z  dashboard-regional  T05  IMPL→REVIEW  reviewer ACCEPT (single GROUP BY, byte-exact contracts)
- 2026-04-28T09:48Z  dashboard-regional  T06  IMPL  invoking implementer (/stats/region/{code}/brands + unknown-region 404)
- 2026-04-28T10:00Z  dashboard-regional  T06  IMPL  done — 4 new tests, 1080 backend pass; UnknownRegionError + county-wins-on-tie + lookup-then-dispatch pattern (county/municipality)
- 2026-04-28T10:00Z  dashboard-regional  T06  REVIEW  invoking reviewer
- 2026-04-28T10:10Z  dashboard-regional  T06  IMPL→REVIEW  reviewer ACCEPT (county-first dispatch, NULL-MARKE filter, ordering verified)
- 2026-04-28T10:10Z  dashboard-regional  T07  IMPL  invoking implementer (/stats/region/{code}/composition + urban/rural)
- 2026-04-28T10:25Z  dashboard-regional  T07  IMPL  done — 5 new tests, 1085 backend pass; URBAN_MUNICIPALITIES SQL IN membership; response_model_exclude_defaults for unknown bucket. Diagnostic: _classify_urban unused (windsurfPyright; vulture allowed)
- 2026-04-28T10:25Z  dashboard-regional  T07  REVIEW  invoking reviewer
- 2026-04-28T10:50Z  dashboard-regional  T07  IMPL→REVIEW  reviewer REJECT (1 issue: dead _classify_urban) — orchestrator removed dead code directly (12 lines deleted); ruff + mypy + 18 regional tests green
- 2026-04-28T10:50Z  dashboard-regional  T07  IMPL  done — orchestrator-applied fix; T07 ✅
- 2026-04-28T10:50Z  CHAIN  PAUSED  user halted to discuss token cost; status: 2.5/6 specs done; dashboard-regional 7/17 tasks ✅; ~44 tasks remaining; switching to lean-mode protocol next session
- 2026-04-28T12:15Z  dashboard-regional  T11  IMPL  done — auto-commit ca4ea37 (lean Tier 1); 9 new tests (604 frontend total); RegionBar dual-layout (vertical county / horizontal-scroll municipality); UrbanRuralDonut + TopBrandsChart with byte-exact titles
- 2026-04-28T12:17Z  dashboard-regional  T12  IMPL  invoking implementer (CorporateConcentrationRanking + AvgAgeRanking)
- 2026-04-28T12:50Z  dashboard-regional  T12  IMPL  done — auto-commit 06645df (orchestrator-completed after implementer stream-timeout in TDD-RED); 6 tests; jsdom whitespace-strip workaround applied to axis tick assertions
- 2026-04-28T12:55Z  dashboard-regional  T13  IMPL  invoking implementer (route assembly /regional)
- 2026-04-28T13:10Z  dashboard-regional  T13  IMPL  done — auto-commit 56747e0; 4 branch tests + 6 widgets mounted; placeholders for UrbanRuralDonut + TopBrands until T15 wires real data
- 2026-04-28T13:25Z  dashboard-regional  T14  IMPL  done — orchestrator-applied (1-line nav swap, 2 atomic-swap tests); 18/18 Sidebar tests green; commit 4cc66fb
- 2026-04-28T13:28Z  dashboard-regional  T15  IMPL  invoking implementer (integration flow + drill-down + granularity toggle)
- 2026-04-28T13:50Z  dashboard-regional  T15  IMPL  done — auto-commit c4d59ef; 5 flow tests + RadioGroup toggle + filter chip + dual onRegionSelect (RegionBar + RegionalMap converge); 621/621 frontend
- 2026-04-28T13:52Z  dashboard-regional  T16  IMPL  invoking implementer (cross-endpoint integration smoke)
- 2026-04-28T14:10Z  dashboard-regional  T16  IMPL  done — auto-commit e65faa2; 3 cross-cutting tests (5 401 + 2 explicit-pin + 1 unit); 26 regional tests, 1106 backend pass
- 2026-04-28T14:15Z  PROTOCOL  UPDATE  user requested per-task gates run scoped tests only; full make check-* with coverage runs once at end-of-spec (memory feedback_lean_mode_protocol Tier 1 #4 added)
- 2026-04-28T14:18Z  dashboard-regional  T17  SKIPPED  deferred to T15 -regional-flow integration coverage per Tier 1 #3
- 2026-04-28T14:20Z  dashboard-regional  EOS-GATE  GREEN  make check-backend (763 pass, 63% cov) + make check-frontend (84% stmt, 66% branch)
- 2026-04-28T14:20Z  dashboard-regional  LOOP  DONE  17/17 tasks ✅
- 2026-04-28T14:20Z  CHAIN  PROGRESS  4/6 specs DONE; 2/6 plan-ready not-started: dashboard-age-mileage · dashboard-import-origins
- 2026-04-28T14:25Z  dashboard-age-mileage  LOOP  STARTED  17 tasks; lean-mode Tier 1 active (skip-reviewer + auto-commit + drop-browser-probe + scoped-tests-per-task)
- 2026-04-28T14:25Z  dashboard-age-mileage  T01  IMPL  invoking implementer (shared bucket constants in stats.py)
- 2026-04-28T14:35Z  dashboard-age-mileage  T01  IMPL  done — auto-commit cea753e (lean Tier 1 #4: scoped tests only); rename _AGE_BUCKETS_ORDER→public + 2 new constants
- 2026-04-28T14:42Z  dashboard-age-mileage  T02  IMPL  done — auto-commit cb3f50c; 7 envelope schemas + BucketCountItem (shared by 4 single-axis envelopes)
- 2026-04-28T14:46Z  dashboard-age-mileage  T03  IMPL  done — auto-commit cbec5a7; 28-row fixture covering 21 high-mileage pairs + all 7 mileage bins + REQ-2 distinctness row
- 2026-04-28T14:52Z  dashboard-age-mileage  T04  IMPL  done — commit d0cfe47 (status flip; bulk in 07bcb6e); _year_histogram_buckets shared helper + REQ-2 distinctness verified
- 2026-04-28T14:55Z  CHAIN  PAUSED  user requested session restart for token-cost (coverage HTML removed; restart cleaner than compact); HANDOFF.md updated; resume at dashboard-age-mileage T05
- 2026-04-28T15:35Z  ai-fleet-chat  T01  IMPL  done — bootstrap + ADC verified (gemini-2.5-pro live in europe-west4) + failing REQ-1 test (fails on content, not import)
- 2026-04-28T16:00Z  ai-fleet-chat  T02  IMPL  done — schemas + NDJSON frame contract; 28 schema tests green (ChatMessage/ChatRequest/ChartSpec/discriminated ChatFrame via TypeAdapter/frame_to_ndjson); scoped ruff+mypy clean
- 2026-04-28T19:55Z  ai-fleet-chat  T05  IMPL  done — 64/64 chat tests green (16 endpoint + 28 schemas + 20 tools); cancellation test rewritten to drive route generator directly (httpx hangs under blocked ASGI); Logfire span tests filter by span_type=="span" (Logfire emits pending+final per span); design.md error-code table added pinning vertex_quota
- 2026-04-29T07:00Z  architecture  DECIDE  4 ADRs created: 0025 (Domestic-bucket rule via registration-date signals — supersedes KILMES_SALIS=LTU CASE branch), 0026 (FilterModal as canonical dashboard filter UI — deprecates Brand & Model inline FilterPanel), 0027 (single graph per row, full-width — reinforces design-rubric §11), 0028 (production-year derived field + asterisk provenance — refines vehicle-age-fallback); CLAUDE.md ## Stack frontend UI bullet synced
- 2026-04-29T07:30Z  polish-data-quality  SPEC  created  7 REQs (production-year derivation + Domestic-bucket rewrite + asterisk provenance + raw-KILMES_SALIS contract pin + fixture refresh + regression gate), 5 pinned decisions, 0 open questions; sequential blocker for Wave 2 polish-fleet-database/polish-brand-model/polish-age-mileage/polish-import-origins
- 2026-04-29T08:00Z  polish-program-wave-2  SPEC  created  8 specs in parallel: polish-fleet-overview-labels (3 REQs), feature-fleet-overview-trends (8 REQs), polish-fleet-database (11 REQs), polish-brand-model (8 REQs + 3 non-blocking design-detail Qs), polish-fuel-emissions (8 REQs), feature-regional-drilldown (18 REQs), polish-age-mileage (7 REQs), polish-import-origins (4 REQs); 67 REQs across 8 specs, 7 plan-ready immediately; polish-brand-model has 3 deferred design-detail questions (heatmap tier count, AreaChart fill, empty-state pattern) — non-blocking per spec-refiner
- 2026-04-29T08:30Z  polish-program-wave-2  PLAN  created  9 plans in parallel: polish-data-quality (10 tasks), polish-fleet-overview-labels (2), feature-fleet-overview-trends (9), polish-fleet-database (8), polish-brand-model (20), polish-fuel-emissions (6), feature-regional-drilldown (18), polish-age-mileage (7), polish-import-origins (1) — 81 tasks total; polish-brand-model 3 open Qs resolved as planner D1/D2/D3 design decisions (heatmap N=5 tiers, percentage-stack AreaChart, byte-exact "No data matches the selected filters." empty state)
- 2026-04-29T08:45Z  polish-data-quality  T01  IMPL  done — RED test scaffold; pytest reaches assertion phase + fails on bucket["2021"]==1 (ADR-0028 contract); 1 test added, no production code touched; lean Tier 1 (no reviewer for trivial scaffold)
- 2026-04-29T08:55Z  polish-data-quality  T02  IMPL  done — sample-origins.csv refresh; 3 rows added (2 Domestic + 1 LTU-passthrough); 23 rows total; bucket coverage Domestic=2/EU=10/Non-EU=10/Unknown=1; test_origins_fixture_covers_all_blocs green via Python ADR-0025 mirror; lean Tier 1 (no reviewer); test_stats_origins.py now broken — T05 owns
- 2026-04-29T09:05Z  polish-data-quality  T03  IMPL  done — sample-age-mileage.csv refresh; 1 row added (LADA NIVA, tier-3 source); 29 rows total; source-tier distribution gamybos_metai=27/pirm_reg_data=1/pirm_reg_data_lt=1; T07 drift surface grew by 3 assertions (sum 28→29); lean Tier 1 (no reviewer)
- 2026-04-29T09:25Z  polish-data-quality  T04  IMPL→REVIEW  reviewer ACCEPT — stats_by_production_year rewrite to derived (snapshot_year - vehicle_age_years) expression; SQL-level literal subtraction with 3VL NULL routing; 33-bucket envelope preserved; 4/4 production_year tests green; sibling helpers untouched; T01 regression-guard typo fixed in-boundary
- 2026-04-29T09:45Z  polish-data-quality  T05  IMPL  done — test_stats_origins.py refresh; 19/19 green under OLD rule + new 23-row fixture; ~15 integer count assertions + 6 docstring blocks updated; bloc-breakdown left under OLD rule with explicit TODO(T06); lean Tier 1 (no reviewer for test-only refresh)
- 2026-04-29T10:05Z  polish-data-quality  T06  IMPL→REVIEW  reviewer ACCEPT — _classify_origin_bloc() helper extracted; ADR-0025 4-bucket CASE; Domestic non-zero; LTU passthrough → Non-EU; 4 new tests + 19 origin tests green; 5 sibling origin helpers untouched; EU_MEMBER_ISO3 membership preserved
- 2026-04-29T10:25Z  polish-data-quality  T07  IMPL  done — test_age_mileage_stats.py refresh; 27/27 tests green (baseline 24/27); 1 production-year rule rewrite + 4 integer-count flips; /by-first-lt-reg-year tests unchanged; lean Tier 1 (no reviewer for test-only refresh)
- 2026-04-29T10:45Z  polish-data-quality  T08  IMPL→REVIEW  reviewer ACCEPT — VehicleRow projection extended with production_year_derived (computed inline) + vehicle_age_years_source; 3 new row_projection tests green + 102 vehicles regression tests green; gamybos_metai passthrough preserved per Decision 3; pre-existing test_index_ddl_constant failure flagged as separate-track follow-up
- 2026-04-29T11:05Z  polish-data-quality  T09  IMPL→REVIEW  reviewer ACCEPT — frontend Year cell rewrite + asterisk provenance + frozen footer note (byte-exact); String() over formatInt() to avoid comma separator; em-dash U+2014 + asterisk U+002A verified; 11/11 vitest green + lint + build clean; 3 implementer deviations all justified
- 2026-04-29T11:30Z  polish-data-quality  T10  IMPL  done — end-to-end integration test covering REQ-1..REQ-7; full make check-backend GREEN (1384 passed, 1 pre-existing failure test_index_ddl_constant unrelated to this spec); full make check-frontend GREEN (833/833); minor in-boundary prettier fix on T09's test file
- 2026-04-29T11:30Z  polish-data-quality  FEATURE  DONE  10/10 tasks ✅; backend rewrite (stats_by_production_year on derived expression + _classify_origin_bloc helper for ADR-0025 4-bucket rule + VehicleRow projection +2 fields) + frontend Year cell with asterisk provenance + frozen footer note + ~48 test refresh + 1 integration test; lean Tier 1 mode applied throughout (8 trivial tasks no reviewer, 4 production-code tasks reviewed all ACCEPT first attempt, per-task commits, no browser-probe); unblocks Wave 2 polish-fleet-database + polish-brand-model + polish-age-mileage + polish-import-origins + feature-regional-drilldown T06
- 2026-04-29T11:50Z  polish-import-origins  FEATURE  DONE  1/1 task ✅; 4-line icon size change (56→40) on KPI tile icons; make check-frontend green (84 files / 833 tests); fallback not needed; lean Tier 1 (no reviewer for trivial prop change)
- 2026-04-29T12:00Z  polish-fleet-overview-labels  FEATURE  DONE  2/2 tasks ✅; 18-code KATEGORIJA_KLASE EN label table + frontend chart tick + tooltip rendering with em-dash separator; custom <CategoryTick> SVG renderer (Recharts default word-wraps); make check-frontend green (85 files); lean Tier 1 single-implementer combined T01+T02
- 2026-04-29T12:30Z  polish-age-mileage  FEATURE  DONE  7/7 ✅; single-column VStack + rotated -45° year ticks + horizontal body-type bar + frozen title/subtitle; REQ-6 verified live (Unknown 9189/2333665 = 0.39%, was ~95% pre-Wave-1); make check-frontend green
- 2026-04-29T13:00Z  polish-fleet-database  FEATURE  DONE  8/8 ✅; FilterSpec.q ILIKE 2-col search + 5 new row cols + AggregatePanel deletion + SearchBar + summary line; commit 6f840bf; check-frontend green; check-backend green except pre-existing test_index_ddl_constant
- 2026-04-29T13:45Z  feature-fleet-overview-trends  FEATURE  DONE  9/9 ✅; new /stats/registrations-by-month + top-brands limit widening + MonthlyRegistrationsChart + TopBrandsKPI + 2 query factories + route mount; commit 0dde1ba; both gates green except pre-existing test_index_ddl_constant
- 2026-04-29T15:00Z  polish-brand-model  FEATURE  DONE  20/20 ✅; UnknownToggle (Common) + filter widening + 4 new backend endpoints + 4 new widgets + FilterPanel deleted + single-column VStack + FilterModal/ActiveFilterChips mounted; commit a3d1d17; both gates green except pre-existing test_index_ddl_constant; 2 legacy flow tests skipped (replaced UX)
- 2026-04-29T15:30Z  polish-fuel-emissions  FEATURE  DONE  6/6 ✅; UnknownToggle mounted on /fuel-emissions (Include unknown buckets), URL ?include_unknown=true; excludeUnknown prop on FuelDetail/EuroByFuel/EvAdoption; client-side filter; commit d9369e4; check-frontend green
- 2026-04-29T16:30Z  feature-regional-drilldown  FEATURE  DONE  18/18 ✅; 6 region-scoped endpoints + RegionDrillDownPanel + 6 widgets + URL state + toggle/granularity behavior; commit b751aa4; both gates green except pre-existing test_index_ddl_constant
- 2026-04-29T16:50Z  polish-brand-model  HOTFIX  user reported empty charts when filtering by Diesel; root cause: FilterModal sends `fuel_category` derived bucket codes (`diesel`, `petrol`, ...) but specToBrandModelFilters routed them to legacy `fuel` axis which filters via FK on `Degalai.code` (raw values like `Dyzelinas`); fix: new `fuel_category` direct-column axis on BrandModelFilters; legacy `fuel` axis preserved for backward compat; commit 1c089a5; both gates green
- 2026-04-29T17:00Z  architecture  DECIDE  1 ADR created: 0029 (AI-1 parts demand — LLM-as-knowledge-base + deterministic projection + Celery materialization + confidence ranges; refines ADR-0024 + ADR-0011); CLAUDE.md ## Stack synced; resolves features.md AI-1 open question
- 2026-04-29T17:10Z  ai-1-parts-demand-foundation  SPEC  created  17 REQs (parts catalog + service_schedule + parts_demand_estimate tables, 5 endpoints, Celery refresh, /parts-forecast route, sidebar entry, Phase-2 seam), 0 open questions, 7 pinned decisions; Phase 1 of 5 ships against manually seeded schedule (zero LLM in Phase 1)
- 2026-04-29T17:25Z  ai-1-parts-demand-foundation  PLAN  created  14 tasks (9 backend + 4 frontend + 1 e2e gate); 3 reviewer-required (T03 450-row seed correctness, T05 eligibility SQL, T13 route assembly); 11 reviewer-skip per lean Tier 1; risks flagged: manual seed quality, no existing Celery chain (T09 adds hook), data-bearing alembic downgrade
- 2026-04-30T03:30Z  ai-1-parts-demand-gemini-lookup  FEATURE  DONE  8/8 ✅; ServiceScheduleEntry schema + lookup_service_schedule Pydantic AI tool (build_tools 14→15) + ensemble_two_temperatures + upsert with manual-row preservation + run_warm_loop with PARTS_GEMINI_LOOKUP_CEILING + parts CLI schedule-warm; FunctionModel tests, no live network; both gates green except pre-existing test_index_ddl_constant
- 2026-04-30T08:00Z  ai-1-parts-demand-projection  FEATURE  DONE  ✅; cohort-based mileage projection (age × fuel × region with fallback chain) + 80% CI bands (p10/p90 via percentile_cont) + alembic migration c4a7e2d1b803 with 6 new CI columns; placeholder ±15% removed from frontend; both gates green except pre-existing test_index_ddl_constant
- 2026-04-30T09:45Z  ai-1-parts-demand-phase5  FEATURE  DONE  ✅; minimal scope per user (CSV dropped, drill-down deferred): admin low-confidence-schedules endpoint + AskAiButton chat shortcut + /parts-admin route; useOptionalChatContext for graceful degradation; both gates green except pre-existing test_index_ddl_constant. AI-1 Parts Demand contract feature COMPLETE across Phases 1-5.
- 2026-05-01T06:55Z  deployment  GCP-UP  Production deploy: terraform networking + cloud-sql + secrets + cloud-run + gce-worker all applied (43 resources), backend image pushed to `europe-west4-docker.pkg.dev/project-9a612317-f581-462d-8ec/autointel/backend:a918839-b`. Stack: Cloud Run https://autointel-production-backend-l7dbuk2lba-ez.a.run.app (2Gi/1cpu, scale 0-5), Cloud SQL `autointel-production-pg-10f4` (Postgres 16, private IP), worker VM `autointel-production-worker` (10.10.0.3, e2-small, Redis+Celery+beat). Alembic upgrade head ran via `docker exec worker` (Dockerfile fix to ship alembic.ini + alembic/ in image). Admin user `tech@autointel.lt` seeded; login + /me round-trip green (HTTP 204 + 200). Beat fixed in-place + template (`--schedule=/tmp/celerybeat-schedule` so appuser can write). Make targets added: tf-init/plan/apply/output, docker-build/push, deploy-backend, sql-proxy/migrate-prod/seed-admin-prod, worker-ssh/worker-logs.
