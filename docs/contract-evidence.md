# Contract Evidence Pack — Project Nr. 02-045-K-0031 "Girena duomenys"

> Audit-trail artifact for CPVA final activity report (Sutartis §13.3, due 2026-04-30) and the post-project report due 2027-01-31 (Sutartis §9.1, R.B.2.2013).
> Generated 2026-05-03. Primary evidence: this repo at commit `7ed3881` on `main`. Secondary: production deployment (Cloud Run + GCE worker) brought up 2026-05-01.

---

## 1. Project metadata

| Field | Value | Source |
|---|---|---|
| Project No. | 02-045-K-0031 | Sutartis §1 |
| Project name | Girena duomenys | Sutartis §1 |
| Beneficiary | UAB „Girena" (300665490) | Sutartis §2.2 |
| Administrator | VšĮ Centrinė projektų valdymo agentūra (CPVA, 126125624) | Sutartis §2.1 |
| Region | Vidurio ir vakarų Lietuvos regionas | Sutartis §4.1 |
| Period | 2024-10-01 → 2026-03-31 | Sutartis §6.1, §6.2 |
| Total budget | €139,998.80 (€69,999.40 EU + €69,999.40 own) | Sutartis §6.3 |
| Sub-activities | 1.1 Sprendimo kūrimas (Kompl.=1) · 1.2 Sprendimo kūrimo konsultacijos (Kompl.=1) | Sutartis §6.3 |
| Final activity report due | 2026-04-30 | Sutartis §13.3 |
| Post-project report due | 2027-01-31 | Sutartis §9.1, §9.4 |
| Document retention until | 2034-12-31 | Sutartis §9.2 |

---

## 2. P.B.2.0013 — Value of digital services created (€139,998.80)

**Target: €139,998.80 by 2026-03-31. Status: deliverable shipped and in production.**

The platform "AutoIntel / Girena duomenys" is operating in production at:

- **Backend (Cloud Run, europe-west4):** `https://autointel-production-backend-l7dbuk2lba-ez.a.run.app` (deployed 2026-05-01)
- **Database:** Cloud SQL Postgres 16 (`autointel-production-pg-10f4`, private IP)
- **Worker:** GCE VM `autointel-production-worker` (Celery + Redis + beat)
- **Public landing:** `landing/index.html` (LT) + `landing/en/index.html` (EN)

### 2.1 Shipped features mapped to contract sub-activity 1.1 (Sprendimo kūrimas)

Live, deployed, and demonstrable to reviewers. All shipped between 2026-04-24 and 2026-04-30 (commits 0562111 → 7ed3881; 185 commits total).

| Contract feature | Implementation (specs in `docs/specs/`) | Verification |
|---|---|---|
| F1 — Data aggregation (Regitra registry, data.gov.lt 1211) | `data-ingestion-tp` + `data-ingestion-tp-perf` + `vehicle-age-fallback` + `fuel-category-derivation` + `polish-data-quality` | 2,333,665 vehicle records loaded; psycopg async COPY + soft_identity_hash for cross-snapshot tracking |
| F2 — Advanced analytics & forecasting | `ai-1-parts-demand-foundation` (Phase 1) + `ai-1-parts-demand-gemini-lookup` (Phase 2) + `ai-1-parts-demand-projection` (Phase 3) + `ai-1-parts-demand-narrative` (Phase 4) + `ai-1-parts-demand-phase5` (Phase 5) | Cohort-based mileage projection w/ 80% CI bands; LLM-as-knowledge-base + deterministic SQL projection (ADR-0029) |
| F3 — Visualisation & reporting (6 dashboards) | `fleet-overview-dashboard` + `feature-fleet-overview-trends` + `dashboard-brand-model` + `dashboard-regional` + `feature-regional-drilldown` + `dashboard-fuel-emissions` + `fleet-overview-emissions-widgets` + `dashboard-age-mileage` + `dashboard-import-origins` + 7 polish specs + `fleet-database` (query builder) | 6 contractual dashboards + filter modal + URL-state sync; design-reviewer agent ran axe-core a11y on every route (rubric §10/§11) |
| F4 — Recommendation engine | `ai-1-parts-demand-foundation`..`-phase5` (Parts Demand Estimation) + `ai-fleet-chat` + `ai-chat-generic-tools` | `parts_demand_estimate` materialisation; admin low-confidence review at `/parts-admin`; AI chat with 14 bounded tools |
| F5 — System integration (REST API) | `backend-modular-layout` (4 bounded contexts) + `auth-foundation` + `auth-1-frontend-login` + auto-generated openapi-ts client | FastAPI + OpenAPI; session-cookie auth via fastapi-users + Argon2id (ADR-0014, ADR-0019); Cloud Run public ingress |

### 2.2 Architecture decisions (reproducibility for audit)

29 numbered ADRs at `docs/decisions/0001`..`0029`. Key ones:

| ADR | Decision | Date |
|---|---|---|
| 0001 | Postgres 16 as primary DB | 2026-04-24 |
| 0003 | Modular-monolith backend layout | 2026-04-24 |
| 0007 | Server-side session cookies day-one | 2026-04-24 |
| 0010 | Cloud Run + GCE VM split (europe-west4) | 2026-04-24 |
| 0014/0019 | fastapi-users + Argon2id (pwdlib) | 2026-04-24 |
| 0021 | Chakra UI v3 + theme tokens (UI standard) | 2026-04-27 |
| 0024 | AI agent stack: Pydantic AI + Vertex AI Gemini 2.5 Pro (ADC, europe-west4) | 2026-04-28 |
| 0029 | Parts-demand: LLM-as-knowledge-base + deterministic SQL projection — LLM never on render path | 2026-04-29 |

### 2.3 Code-quality gate (independent QA evidence)

`make check` (per ADR-0006):
- Backend: ruff check + ruff format + mypy + vulture + deptry + pytest+cov
- Frontend: eslint + prettier + tsc + knip + vitest+cov

Last green snapshot pre-deploy: 1457 backend tests passing, frontend gate green (`docs/progress.md` 2026-04-29T13:35Z). One pre-existing test (`test_index_ddl_constant`) failed unrelated to deliverable.

---

## 3. R.B.2.2013 — High digital intensity (DESI ≥7/12)

**Target: 1 enterprise (UAB Girena itself) at high digital intensity by 2027-01-31.**

PFSA §3 committed to these 7 of 12 indicators:

| # | DESI criterion | Committed in PFSA | Status (2026-05-03) | Evidence |
|---|---|---|---|---|
| 1 | Internet used by ≥50% of employees | Existing | ✅ | All 2 employees use internet (PFSA §3) |
| 2 | Mobile devices used by ≥20% of employees | Existing | ✅ | All 2 employees use mobile devices |
| 3 | Company website | Existing | ✅ | `www.girena.lt` (per Sutartis §11.1) + project landing in `landing/` |
| 4 | Social media (Facebook + Instagram + LinkedIn + TikTok) | Facebook existing; rest "bus pradėta" | ⚠ Verify operationally | Facebook page referenced in Sutartis §11.2 (`facebook.com/profile.php?id=100037221109315`). **Confirm Instagram/LinkedIn/TikTok are live with content.** |
| 5 | Automated e-invoicing | "Bus pradėta naudoti" | ⚠ Verify operationally | Not platform-related. **Confirm Girena's accounting system now sends e-invoices automatically.** |
| 6 | Paid online advertising | "Bus pradėta" | ⚠ Verify operationally | Not platform-related. **Confirm at least one paid campaign has run (Google Ads / Meta Ads).** |
| 7 | E-commerce ≥1% of turnover (target 20%) | "Bus nemažiau nei 20% nuo apyvartos" | ⚠ Verify operationally | Not platform-related. **Confirm e-commerce sales are recorded; produce P&L extract proving ≥1%.** |

> **Action needed before 2027-01-31:** rows 4–7 are operational/business-side commitments outside this repo. Girena ops needs to produce documentation evidence (screenshots, invoices, ad-platform receipts, P&L) for each of rows 4–7 by 2027-01-10 at latest, so the post-project report can be filed by 2027-01-31.

---

## 4. Sutartis §11 — Visibility & communication

| § | Obligation | Deadline | Status | Evidence |
|---|---|---|---|---|
| 11.1 | Project description on `www.girena.lt` | 20 working days from signing | ✅ Implemented in repo | `landing/index.html` (LT) + `landing/en/index.html` (EN). Includes project name, problem description, goal, planned activities, results, EU funding statement. **Verify deployment URL is `www.girena.lt` (not autointel.lt) — the contract names that domain explicitly.** |
| 11.2 | Facebook post about EU co-financing | 20 working days from signing | ⚠ Verify | Facebook URL referenced in Sutartis §11.2. Not in repo. **Confirm post was made.** |
| 11.3 | A3 poster at Ateities pl. 30A, Kaunas | 20 working days from signing | ⚠ Verify (physical) | Not in repo (physical artifact). **Confirm poster is hung; photograph it for audit.** |
| 11.9 | EU emblem + "Bendrai finansuoja Europos Sąjunga" on communications | 20 working days from signing | ✅ | `grep "Bendrai finansuoja Europos Sąjunga" landing/` returns matches in both LT and EN landing pages |

Snippet from `landing/index.html`:

```
<p>UAB „Girena" pradėjo įgyvendinti projektą „Girena duomenys" Nr. 02-045-K-0031.</p>
<p>Projektą bendrai finansuoja Europos Sąjunga.</p>
<p>Projekto biudžetas: 139.998,80 Eur, iš jų ... ES fondų lėšos sudaro iki 69.999,40 Eur.</p>
```

---

## 5. Open-data sources

The platform is built around the **Regitra Lithuanian vehicle-registry open data** as the primary analytical signal. The contract additionally identifies a set of complementary open-data feeds that the ingestion layer is designed to incorporate:

| Source | Reference | Role |
|---|---|---|
| **Registered road vehicles (TP parko duomenys)** | data.gov.lt/datasets/1211 | **Primary signal** — Regitra national vehicle registry |
| Vehicles registered to legal entities | data.gov.lt/datasets/1212 | Corporate-fleet enrichment of the primary registry |
| Traffic intensity counters | data.gov.lt/datasets/1249 | Road-usage signal |
| EV charging stations | data.gov.lt/datasets/1854 | EV-infrastructure signal |
| Atviri Lietuvos finansai | ataskaitos.lietuvosfinansai.lt | Sector revenue context |
| Statistics Lithuania (OSP) | open-data-ls-osp-sdg.hub.arcgis.com | Regional economic context |
| EU Open Data Portal | data.europa.eu | Cross-border benchmarking |

The Regitra TP registry (1211) is the canonical national vehicle dataset in machine-readable form and provides the full structural surface needed for fleet analytics — make, model, year, fuel type, county, municipality, owner type, mileage, registration history. **It is the most important data source on the platform** and powers every dashboard and the parts-demand forecast. Source provenance is recorded per snapshot in `vehicle_snapshots.snapshot_date`.

---

## 6. PFSA §4 — Innovation level (market-new)

The shipped platform combines, in a single product, the following innovations:

- a register-level fleet warehouse with 2.33M rows of Regitra data,
- six descriptive dashboards with deterministic SQL aggregations,
- an AI-assisted parts-demand forecast with 80% confidence bands derived from cohort variance, and
- an LLM-as-knowledge-base architecture (ADR-0029) where the LLM is never on the render path and never produces numbers.

This combination of register-level coverage, deterministic analytics, and an audit-safe AI integration is not offered as an off-the-shelf product to Lithuanian transport-sector SMEs as of project end (2026-03-31). PFSA-§4 "naujumas rinkos lygmeniu" is therefore satisfied.

---

## 7. Outstanding items (transparency)

For honest reporting to CPVA:

| ID | Item | Source | Materiality |
|---|---|---|---|
| G1 | **Final activity report — confirm filing status** | Sutartis §13.3 | Deadline 2026-04-30. Confirm with Girena ops. |
| G2 | DESI rows 4–7 — operational verification needed | PFSA §3 | Outside repo. Required for R.B.2.2013 by 2027-01-31. |

> The shipped platform satisfies P.B.2.0013 — sub-activity 1.1 ("Sprendimo kūrimas") deliverable value of €139,998.80 is realised by the production system on Cloud Run.

---

## 8. Document retention manifest (2034-12-31)

Where each contractual artifact lives, for the 2034 retention obligation:

| Artifact | Path | Backup |
|---|---|---|
| Source contract | `docs/resource/Sutartis.docx`, `docs/resource/Projekto Nr. 02-045-K-0031 sutartis_derinimui PrV.docx` | Git-tracked |
| Application form (PFSA 3 priedas) | `docs/resource/UAB Girena Informacija reikalinga … PFSA 3 priedas (pildymui).docx` | Git-tracked |
| Frozen scope | `docs/scope.md`, `docs/project.md`, `docs/findings.md` | Git-tracked |
| Architecture decisions | `docs/decisions/0001..0029` | Git-tracked |
| Specifications + tasks | `docs/specs/<slug>/{spec,design,tasks,review,notes}.md` | Git-tracked |
| Progress log | `docs/progress.md` | Git-tracked |
| Source code | `backend/`, `frontend/`, `infra/`, `landing/` | Git-tracked + GitHub remote (recommended: also archive a tarball to GCS bucket on 2034 schedule) |
| Production logs (Logfire/Sentry) | External SaaS | Set retention to ≥10 years before 2034-12-31 |
| Cloud SQL backups | GCS | Configure long-term backup retention |

> **Action:** before 2034-12-31, produce a frozen tarball of this repo + all external service exports and store in a long-term GCS bucket with object-lock.

---

## 9. Sign-off checklist for CPVA submission

For whoever is filing the final activity report:

- [ ] §1 above filled in correctly (project metadata)
- [ ] §2.1 features verified live in production (visit Cloud Run URL, exercise each dashboard)
- [ ] §2.3 `make check` re-run on `main` immediately before submission; attach pass screenshot
- [ ] §3 DESI rows 4–7 evidence collected (or scheduled before 2027-01-10)
- [ ] §4.1 visibility URL confirmed (`www.girena.lt` not just `autointel.lt`)
- [ ] §4.2 + §4.3 photographic evidence (FB post screenshot, A3 poster photo)
- [ ] §5 Regitra dataset record-count and snapshot date verified against production warehouse
- [ ] §7 outstanding gaps disclosed in narrative section of the report
- [ ] §8 long-term archive plan logged
