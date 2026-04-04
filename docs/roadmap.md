# Girena Duomenys — Product Roadmap

> Navigation map. Living doc. Updated when scope, data, or sequence shifts.
> Not the contract (`scope.md`/`project.md` — frozen). Not the spec backlog (`features.md`).
> This doc answers: **"From a business perspective, what are we building, in what order, and why?"**

---

## 1. What reviewers will measure us against (frozen)

Five contractual deliverables from `scope.md` §"Core Features" + `project.md` §6:

| # | Deliverable | What "done" looks like to reviewers |
|---|---|---|
| **F1** | **Data aggregation** — ≥60% from data.gov.lt + EU/municipal sources | A live ETL ingesting at least the four LT datasets (vehicles 1211, corporate 1212, traffic 1249, EV charging 1854); source provenance traced per record; Statistics LT + EU data-portal stretch |
| **F2** | **Advanced analytics & forecasting** | At least one ML model in production producing parts-demand forecasts per region × time horizon; trend detection on registrations |
| **F3** | **Visualization & reporting** | Interactive dashboards with map + chart + table views; exportable as CSV/PDF; pre-built report templates |
| **F4** | **Recommendation engine** | Auto-generated recommendation reports (parts to stock, suggested quantities, cited sources) |
| **F5** | **System integration** | REST API surface for third-party integration; user/org auth; rate-limited |

**Outcome metrics they'll cite back at us** (`scope.md` §"Expected Outcomes"):
- 25% logistics cost savings via better inventory mgmt
- €900k revenue from €643k baseline within 1 year post-project
- DESI digital intensity ≥7/12 by 2027-01-31 (separate operational track, not platform-features)

**Contractual milestones** (`project.md` §9): M3 Fleet Dashboard 2025-03-31, M4 Forecasting+Heatmap 2025-06-30, M5 Recommendations+Reports 2025-09-30, M8 Launch 2026-02-28.

---

## 2. The user's mental model — three concentric drill-down levels

A transport-SME user (workshop, parts distributor, fleet operator) approaches the platform with one of three questions, in this order:

### Level 1 — "How big is my market?" (descriptive, national-level)
- Total registered vehicles in Lithuania
- Split by category (M1/N1/O/L), fuel, owner type, county
- "Snapshot of the LT fleet today"

→ **Maps to**: F1+F3 (aggregation + visualization). Pure descriptive statistics. Cheap to compute, easy to demo.

### Level 2 — "Where do I focus?" (segment drill-down)
- Brand × model × year × region cuts: "How many VW Passats from 2015–2018 in Kaunas?"
- Age × mileage heatmaps per segment
- Origin-country patterns ("Of the 280k VWs in LT, 60% imported from DE")
- Corporate vs private split per region

→ **Maps to**: F2+F3 (analytics + visualization). Depends on Level 1 foundations + a query-builder UI.

### Level 3 — "What should I do next?" (forward-looking, decision-support)
- Parts demand forecasts: "Next 3 months, what parts will spike in which region?"
- Trend detection: "EV registrations in Klaipėda doubled in the last 2 quarters"
- Anomaly alerts: "Sudden deregistration spike for Renault Trafic in Marijampolė"
- Stocking recommendations: "If you operate in Kaunas, top 10 parts to stock"

→ **Maps to**: F2+F4 (forecasting + recommendations). Depends on multiple historical snapshots + ML or rule engine.

The platform's value compounds: Level 1 is interesting, Level 2 is useful, Level 3 is the unique selling point. **All three must exist by M5 (2025-09-30) to satisfy the contract.**

---

## 3. Data product map — what users will actually see

Each data product is a screen / route / report. Grouped by which Level it serves and which contract clause it satisfies.

### Level 1 surfaces — Foundation (M3, due 2025-03-31)

| Product | Backlog ID | Data sources | Contract |
|---|---|---|---|
| **Fleet Overview dashboard** — totals, splits by category/fuel/owner/region; YoY trend strip | DB-1 | TP CSV (1211) | F1, F3, contractual M3 |
| **Region map** — county/municipality choropleth + drill-down to bar charts | DB-3 | TP CSV (1211) + LT geo boundaries | F1, F3 |
| **Fuel & Emissions panel** — fuel mix, EV/hybrid share, Euro-standard distribution | DB-4 | TP CSV (1211) | F1, F3 |

### Level 2 surfaces — Drill-down (M4, due 2025-06-30)

| Product | Backlog ID | Data sources | Contract |
|---|---|---|---|
| **Brand & Model explorer** — top brands, top models within a brand, filterable | DB-2 | TP CSV (1211) | F2, F3 |
| **Age & Mileage analysis** — histogram, age × mileage heatmap, "wear rate" curves | DB-5 | TP CSV (1211) | F2, F3 |
| **Import Origins** — country distribution + brand × origin matrix | DB-6 | TP CSV (1211) | F2, F3 |
| **Corporate Fleet view** — same cuts but VALD_TIPAS=Juridinis | (extends DB-1/2/3) | Corporate CSV (1212) | F1 (≥60% LT data) |
| **Query Builder** — power-user: arbitrary multi-filter across all 69 columns | QB-1 | TP CSV (1211) | F2, F3 |
| **Traffic Intensity heatmap** — sensor-based road usage overlay | (Feature 3 in project.md) | Traffic CSV (1249) | F1 (≥60%), F3, contract Feature 3 |

### Level 3 surfaces — Forward-looking (M5, due 2025-09-30)

| Product | Backlog ID | Data sources | Contract |
|---|---|---|---|
| **Quarterly delta tracker** — what added/removed/changed between snapshots; trend lines | DL-2 | TP CSV (multi-snapshot) | F2 |
| **Parts demand forecast** — "next quarter, top parts × region" | AI-1 | TP CSV + maintenance schedule data (TBD) | F2, F4, contract Feature 2 |
| **Stocking Recommendation report** — downloadable PDF, source-cited | AI-3 | Outputs of AI-1 + Level 2 surfaces | F4, contract Feature 5 |
| **Market Insights** — natural-language trend summaries (LLM-driven) | AI-2 | All of the above | F2, F4 |
| **EV Trend Monitor** — EV growth × charging-infra gap analysis | (Feature 4 in project.md) | TP CSV + EV charging CSV (1854) | F1 (≥60%), F2, contract Feature 4 |

### Cross-cutting (any milestone)

| Product | Backlog ID | Notes |
|---|---|---|
| **Auth + multi-org** | AUTH-1, AUTH-2 | ✅ AUTH-1 done; AUTH-2 admin-bootstrap pending; Features 7 from `project.md` (subscription tiers) is a P1+ commercial decision |
| **Settings** | (settings-foundation done) | ✅ Placeholder page shipped; will host per-user prefs as features land |
| **Sector Financial Snapshot** | (Feature 6 in project.md) | Lithuanian Finance Portal data; out of current data scope |
| **EU visibility page** | (Feature 8 in project.md) | Public marketing page on www.girena.lt — lives outside the platform; calendar item, not a /spec |

---

## 4. Data foundation status

What we have, what we don't, and what blocks each Level.

### ✅ Have

- **TP CSV (vehicles 1211)**: 2.4M rows, 69 columns, two snapshots (Jan + Mar 2026). Metadata file is byte-identical between snapshots — schema stable. Full analysis at `docs/data-analysis/tp-parko-report.md`.
- **JTP CSV (211 MB)**: not yet analyzed. Likely junctions/trailers/historical. Same metadata file probably applies.
- **Vairuotojų CSV (456 MB, drivers data)**: not yet analyzed. Different metadata file expected.

### ❌ Don't have yet

- **Corporate vehicle registry (1212)**: not downloaded. Needed for Level 2 corporate cuts and to satisfy F1's ≥60% rule (more LT sources = better).
- **Traffic intensity (1249)**: not downloaded. Required for contract Feature 3 (M4).
- **EV charging stations (1854)**: not downloaded. Required for contract Feature 4 (M4).
- **Lithuanian Finance Portal data**: not scoped. Required for contract Feature 6 (M5).
- **EU data portal datasets**: not scoped. Optional but strengthens F1's diversity story.
- **Maintenance schedule data**: blocks AI-1 (parts demand). Open question #1 in `features.md`. Three possible sources:
  1. LLM-generated rules per make/model (cheap but lossy)
  2. Manually curated matrix (small, accurate, ages poorly)
  3. External dataset/API (best signal, may cost money)

### 🔍 Surfacing

- **No stable per-vehicle PK across snapshots** — anonymization rule (`Nuasmeninta`) means vehicle identity is compositive and lossy by design. Schema must accept this; delta-tracking compares aggregates, not row-level joins.
- **3 metadata typos** (`INVIDUAL_PATVIRTINIMO_NR` vs `INDIVIDUAL_…`, `DARB_TURIS` vs `DARBINIS_TURIS`, `GALIOJIMO_LAIKAS` vs `GALIOJIMO_LAIK`). Persist into March metadata. Canonicalize on data-file names; document in our schema.
- **`MAKS_MASE` extreme outlier** (18 million kg) — single bad row in publisher data. Don't enforce strict CHECK constraints; flag downstream.

---

## 5. Recommended /spec sequence

What to spec next, in order, with what blocks each step. Each row is a `/spec` candidate.

| Order | Spec slug | Blocks until | Rationale |
|---|---|---|---|
| 1 | `data-ingestion-tp` | none — start now | Pipeline: TP CSV → DB. Lookup-table extraction (13 enum columns). Snapshot + delta tables. Foundation for everything Level 1+. |
| 2 | `fleet-overview-dashboard` (DB-1) | #1 done | First user-facing surface. Pure descriptive stats. Demonstrates F1+F3 cheaply. Hits contract M3. |
| 3 | `region-drill-down` (DB-3) | #1 done | Tests geo dimension; map + drill-down UX. |
| 4 | `fuel-emissions-panel` (DB-4) | #1 done | Third Level-1 surface; exercises Y/N flags + categorical lookups. |
| 5 | `query-builder` (QB-1) | #1 done; table-foundation ✅ | Power-user surface; reuses the `<DataTable>` primitive shipped today. Bridges Level 1 → Level 2. |
| 6 | `brand-model-explorer` (DB-2) | #1, #5 done | First proper Level-2 drill-down. |
| 7 | `age-mileage` (DB-5) | #1, #5 done | Foundational for AI-1 — proves the age × mileage data is usable for parts inference. |
| 8 | `import-origins` (DB-6) | #1, #5 done | Wraps Level 2. |
| 9 | `data-ingestion-corporate` | none (parallelizable with #2-#8) | Corporate CSV (1212) ingestion + Level-1/2 corporate views layered onto DB-1/2/3. |
| 10 | `data-ingestion-traffic` | none (parallelizable) | Traffic CSV (1249); blocks contract Feature 3 (M4). |
| 11 | `data-ingestion-ev-charging` | none (parallelizable) | EV charging CSV (1854); blocks contract Feature 4 (M4). |
| 12 | `traffic-heatmap` (Feature 3) | #10 done | Contract M4 deliverable. |
| 13 | `ev-trend-monitor` (Feature 4) | #11 done | Contract M4 deliverable. EV registrations × charging-infra gap. |
| 14 | `delta-tracker` (DL-2) | ≥2 snapshots ingested | Now we have Jan + Mar — can ship as soon as #1 is done. |
| 15 | `parts-demand-rules` (AI-1 v1) | #1, #14, maintenance data sourced | Rule-based first cut: "M1 vehicles >7yr + >150k km → wear-out parts list". No ML yet. |
| 16 | `stocking-report` (AI-3) | #15 done | PDF report with citations; satisfies F4 + contract Feature 5. |
| 17 | `parts-demand-ml` (AI-1 v2) | #15 done; ≥4 snapshots | Time-series forecasting. Replace rules where data supports. |
| 18 | `market-insights-llm` (AI-2) | #2-#8 + #14 done | LLM-driven natural-language trend summaries. |
| 19 | `subscription-tiers` (Feature 7 ext) | platform stable | Commercial decision; gates which routes are paid. |

**M3 (2025-03-31) target**: spec #1 + #2 = Fleet Overview dashboard live with real data.
**M4 (2025-06-30) target**: through #13 — Level 1+2 surfaces + traffic heatmap + EV trend.
**M5 (2025-09-30) target**: through #16 — Recommendations report.

---

## 6. Open business decisions blocking specs

These are NOT technical — they're product/business choices the orchestrator can't make alone.

| # | Decision | Blocks spec(s) | Default if unanswered |
|---|---|---|---|
| 1 | **Maintenance schedule data source** (LLM / manual / external) | #15 onward | Start with manual matrix for top 5 brands × 3 mileage tiers; iterate to LLM later |
| 2 | **Subscription/tier model** (free/paid?) | #19 + auth gating decisions | Single tier (all features available to authenticated users) until commercial validation |
| 3 | **Internal Girena sales data** — usable to enrich forecasts? | #15-#17 quality | Skip enrichment; stay open-data-only (cleaner audit story) |
| 4 | **Forecast horizons** (1mo/3mo/6mo all required, or pick one?) | #15-#17 | Start with 3-month single horizon; add others post-M5 |
| 5 | **Recommendation report format** (PDF only, or also Excel / API?) | #16 | PDF only at M5; API surface in #16-extension |
| 6 | **UI primary language** (LT, EN, both?) | every UI spec | Default LT; English as opt-in. The contract user base is LT SMEs; English is for international visibility |
| 7 | **Multi-org tenancy** — needed at MVP or post-launch? | #19 + auth scope | Single-org per user at MVP; multi-tenant deferred |
| 8 | **Charging-infra gap thresholds** for EV alerts | #13 | "Region with ≥1k EVs but <10 charging stations" as v1 heuristic |
| 9 | **Historical-snapshot backfill** — pull older quarterly snapshots from data.gov.lt? | #1, #14 quality | Start with what we have (Jan + Mar 2026); backfill if/when we want deeper trend lines |
| 10 | **"Vehicle age" definition** — `GAMYBOS_METAI` (production year) or `PIRM_REG_DATA` (first registration)? They diverge for imported used cars | every dashboard with an "age" column | Default to `GAMYBOS_METAI` for "vehicle age"; expose `PIRM_REG_DATA_LT` as "years on LT roads" separately |
| 11 | **`Nuasmeninta` (anonymized) record handling in UI** — hide them, group them, or show as "Anonymized"? | every drill-down to row level | Aggregate counts always include them; row-level views show literal `Nuasmeninta` (matches publisher's own contract); drill-downs that would expose the underlying vehicle suppress those rows |
| 12 | **Default geo granularity** — County (`APSKRITIS`, 10 buckets) or Municipality (`SAVIVALDYBE`, 60 buckets)? | DB-3, DB-1 region splits | Show counties by default; let user drill into municipalities |

---

## 7. Sequencing logic

Why this order, in plain words:

1. **Ingestion before dashboards.** Without #1, every Level-1 dashboard mocks data — useless for review.
2. **Level 1 before Level 2 before Level 3.** Each level reuses the prior level's primitives. Trying to ship parts-demand forecasts before fleet overview wastes work.
3. **TP CSV ingestion before corporate/traffic/EV.** TP is 60% of the analytical surface; nail it first, parallelize the others.
4. **Query builder rides on `table-foundation` which is already done** — minimal new infrastructure, pure UX work.
5. **Delta tracker needs only 2 snapshots — we already have those.** Can land in parallel with later Level-1 work.
6. **Recommendations come last because they require everything beneath them** — and the maintenance-data question is unresolved.

---

## 8. Where this doc fits in the workflow

- **`scope.md` / `project.md`** = contract (frozen).
- **`findings.md`** = what's in the data (frozen).
- **`features.md`** = all P0/P1/P2 features. Source for `/spec`.
- **`docs/data-analysis/*.md`** = empirical data analysis output.
- **`roadmap.md` (this doc)** = the bridge between the four. Updated when sequence or business decisions shift.
- **`docs/specs/<slug>/`** = once a row in §5 starts, it lives here.

When you decide the next spec, the workflow is:
1. Pick a slug from §5.
2. Confirm its blockers in §4 are clear.
3. Resolve any §6 question that gates it.
4. Run `/spec <prose>` referencing the slug.
5. The orchestrator picks up from there.
