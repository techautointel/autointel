# Girena Duomenys — Development Specification
**Project:** Girena Duomenys · No. 02-045-K-0031  
**Client:** UAB Girena (info@girena.lt)  
**Funded by:** EU Funds (50%) + UAB Girena own contribution (50%)  
**Total Budget:** €139,998.80  
**Timeline:** October 2024 – March 2026  
**Status:** Active

---

## 1. Project Overview

UAB Girena operates in the automotive spare parts and transport services sector. The company is building an **open-data-driven analytics platform** that helps SMEs in the Lithuanian transport sector:

- Understand demand for vehicle types and spare parts
- Forecast supply needs based on fleet trends
- Optimize logistics and inventory decisions
- Access market intelligence unavailable without data aggregation

The platform must use **publicly available open data** as its primary data source (Lithuanian Open Data Portal must represent ≥60% of data inputs — this is a contractual grant requirement).

---

## 2. Problem Statement

Three core pain points the system must address:

1. **Demand visibility gap** — Transport companies lack real-time insight into which vehicle models dominate the fleet and which spare parts are most likely needed regionally.
2. **Reactive supply chains** — ~30% of transport companies experience unplanned downtime due to parts unavailability; companies that manage inventory proactively cut logistics costs by up to 25%.
3. **No analytics tooling** — SMEs cannot afford enterprise analytics; there are no market-ready tools that combine Lithuanian open data with predictive models for this sector.

---

## 3. Target Users

**Primary:** SMEs (small/medium enterprises) in the Lithuanian transport sector — workshops, fleet operators, spare parts distributors, logistics companies.

**Secondary:** UAB Girena's own operations (internal use).

**Non-goals:** B2C consumers, large enterprises with existing ERP/analytics infrastructure.

---

## 4. Data Sources

All integrations must pull from public APIs or downloadable open datasets. The following are mandatory data sources:

### 4.1 Lithuanian Open Data Portal (data.gov.lt) — ≥60% of data

| Dataset | URL | Usage |
|---|---|---|
| Vehicle registrations (all) | https://data.gov.lt/datasets/1211/ | Fleet composition analysis |
| Vehicle registrations (legal entities) | https://data.gov.lt/datasets/1212/ | B2B fleet analysis |
| Traffic intensity counters | https://data.gov.lt/datasets/1249/ | Road usage heatmaps |
| EV charging station data | https://data.gov.lt/datasets/1854/ | EV fleet trend monitoring |

### 4.2 Lithuanian Finance Portal

| Dataset | URL | Usage |
|---|---|---|
| Company financial data | https://ataskaitos.lietuvosfinansai.lt | Sector revenue trends, company health signals |
| Statistics Dept. open data | https://open-data-ls-osp-sdg.hub.arcgis.com | Regional economic indicators |

### 4.3 EU Open Data Portal

| Dataset | URL | Usage |
|---|---|---|
| EU transport datasets | https://data.europa.eu/data/datasets | European fleet trends, benchmarking |

### 4.4 Data Ingestion Requirements

- All source data must be versioned and timestamped on ingestion.
- Scheduled ETL jobs (daily or per dataset update cadence).
- Raw data stored in a data lake; processed data in a queryable warehouse.
- Source provenance tracked per record for grant auditability.

---

## 5. System Architecture

### 5.1 High-Level Components

```
[Open Data Sources] → [ETL Pipeline] → [Data Lake / Warehouse]
                                              ↓
                                    [Analytics Engine]
                                    (ML models + rules)
                                              ↓
                              [API Layer (REST/GraphQL)]
                                              ↓
                              [Web Application / Dashboard]
                                              ↓
                                     [End Users / SMEs]
```

### 5.2 Component Breakdown

**ETL Pipeline**
- Ingests data from all sources on a schedule
- Validates, deduplicates, and normalizes incoming records
- Outputs clean datasets to the data warehouse
- Logging and alerting on source failures

**Data Warehouse**
- Queryable structured storage (Postgres or BigQuery-class)
- Schema designed around: vehicles, registrations, regions, time periods, part categories
- Separate raw (landing) and curated (serving) layers

**Analytics Engine**
- Demand forecasting model: predicts future parts demand by vehicle type + region
- Fleet composition analysis: breakdown of registered vehicles by make/model/age/fuel type
- Traffic pattern analysis: regional road intensity linked to maintenance demand
- Anomaly detection: detect unusual spikes in registrations or deregistrations

**API Layer**
- RESTful API serving frontend and potential third-party integrations
- Authentication (JWT-based, user/org scoped)
- Rate limiting per subscription tier
- Endpoints for: fleet stats, demand forecasts, recommendations, reports

**Web Application (Dashboard)**
- Role-based access: Admin, Analyst, Viewer
- Interactive data visualizations (charts, maps, tables)
- Pre-built report templates
- Export to CSV/PDF

**Recommendation Engine**
- Based on fleet data + traffic data, generates:
  - Top N spare parts likely needed per region
  - Optimal stock levels per part category
  - Trend alerts (e.g., rapidly aging fleet segment)

---

## 6. Feature Specifications

### Feature 1: Fleet Dashboard

**Description:** Visual overview of registered vehicle fleet across Lithuania.

**Acceptance Criteria:**
- Display total vehicle count by region (map view + table view)
- Filter by: vehicle type, fuel type, registration year, region
- Show YoY change indicators
- Drill-down from national → county (apskritis) → municipality (savivaldybė)
- Data refreshed at least weekly

**Data sources:** datasets 1211, 1212

---

### Feature 2: Parts Demand Forecast

**Description:** Predict which spare parts categories will be in highest demand, by region and time period.

**Acceptance Criteria:**
- Forecast horizon: 1 month, 3 months, 6 months
- Output: demand score per part category per region
- Display as ranked list + map overlay
- Confidence interval shown for each forecast
- Model retrained at least monthly on fresh data

**Data sources:** datasets 1211, 1212, 1249; historical Girena sales data (optional enrichment)

**ML approach:** Time-series forecasting (e.g., Prophet or LSTM) per part category × region combination

---

### Feature 3: Traffic Intensity Heatmap

**Description:** Show road usage intensity across Lithuania to correlate with maintenance demand hotspots.

**Acceptance Criteria:**
- Interactive map displaying traffic counter data
- Filter by road type, region, time period
- Overlay option: show vehicle density + traffic density together
- Exportable as PNG/PDF

**Data sources:** dataset 1249

---

### Feature 4: EV Trend Monitor

**Description:** Track the growth of electric vehicles in the fleet and related infrastructure.

**Acceptance Criteria:**
- Trend chart: EV registrations over time vs. ICE vehicles
- EV charging station locations displayed on map
- Identify regions with high EV adoption but low charging infrastructure (gap analysis)
- Alert system: notify user when EV share crosses configurable threshold in a region

**Data sources:** datasets 1211, 1854

---

### Feature 5: Recommendation Report

**Description:** Auto-generate a report of recommended actions (inventory, sourcing) for a given SME profile.

**Acceptance Criteria:**
- User inputs: region(s) of operation, vehicle types served, current stock categories
- System outputs: ranked list of spare parts to stock, suggested quantities, flagged trends
- Report downloadable as PDF
- Report includes source citations (which datasets informed the recommendations)

---

### Feature 6: Company/Sector Financial Snapshot

**Description:** Show financial health indicators for the transport sector.

**Acceptance Criteria:**
- Revenue trends for transport sector companies in Lithuania (aggregated, not individual unless public)
- Filter by region and company size (micro/small/medium)
- Displayed as time-series chart + summary cards

**Data sources:** lietuvosfinansai.lt, Statistics Dept.

---

### Feature 7: User & Subscription Management

**Description:** Multi-tenant access control with subscription tiers.

**Acceptance Criteria:**
- User registration and login (email + password; optional SSO)
- Organizations (tenants) can have multiple users
- Roles: Admin (full access), Analyst (read + export), Viewer (read only)
- Subscription tiers (to be defined commercially):
  - Free tier: limited data access, no forecasting
  - Standard tier: full dashboard + monthly report
  - Premium tier: full access + custom reports + API access
- Audit log of user actions

---

### Feature 8: EU Communication & Visibility Page

**Description:** Public-facing project information page (contractual grant requirement).

**Acceptance Criteria:**
- Published on www.girena.lt within 20 working days of contract signing
- Must include: project name, problem description, goal, planned activities, results, EU funding acknowledgment
- EU emblem displayed with text "Bendrai finansuoja Europos Sąjunga"
- Must remain published for at least 1 year post-project

---

## 7. Non-Functional Requirements

### Performance
- Dashboard pages load in < 3 seconds on standard broadband
- Forecast API response < 5 seconds
- ETL pipeline processes daily updates within a 2-hour window

### Availability
- Uptime target: 99% during business hours (Mon–Fri, 08:00–18:00 LT)
- Scheduled maintenance windows communicated 24h in advance

### Security
- All data in transit: TLS 1.2+
- All data at rest: encrypted storage
- No PII collected from end users beyond registration data (name, email, org)
- GDPR compliance (data processing agreement if third-party SaaS used)
- Authentication tokens expire after 8 hours; refresh token valid 30 days

### Accessibility (WCAG 2.1 AA)
- Keyboard navigable
- Screen reader compatible (ARIA labels)
- Colour contrast ratios met
- This is required by UN Convention on Rights of Persons with Disabilities, referenced in the grant contract

### Audit & Compliance
- All open data source versions stored and traceable (grant requirement)
- System must be able to produce a data provenance report showing which source datasets contributed to each output
- Financial audit trail for costs (internal, not end-user facing)

### Localization
- Primary language: Lithuanian
- Secondary language: English (for international users)
- Date format: YYYY-MM-DD; Currency: EUR

---

## 8. Monitoring & KPIs (Grant Deliverables)

The following are contractually required monitoring indicators:

| Indicator Code | Description | Target | Deadline |
|---|---|---|---|
| P.B.2.0013 | Value of digital services/products/processes created | €139,998.80 | 2026-03-31 |
| R.B.2.2013 | Companies reaching high digital intensity level | 1 (UAB Girena itself) | 2027-01-31 |

**Digital intensity criteria** (DESI index — 7 of 12 required):
1. Internet used by ≥50% of employees ✓
2. Mobile devices used by ≥20% of employees ✓
3. Company website ✓
4. Social media presence (Facebook + Instagram + LinkedIn + TikTok) ✓
5. Automated e-invoicing ← **must be implemented**
6. Paid online advertising ← **must be activated**
7. E-commerce ≥1% of turnover ← **must reach ≥20% target**

These must be measurable and documentable for the post-project report due by 2027-01-31.

---

## 9. Milestones & Timeline

| Milestone | Description | Target Date |
|---|---|---|
| M1 | Architecture approved, data source integrations scoped | 2024-11-30 |
| M2 | ETL pipeline operational; data warehouse populated | 2025-01-31 |
| M3 | Fleet Dashboard (Feature 1) live | 2025-03-31 |
| M4 | Forecasting engine (Feature 2) + Heatmap (Feature 3) | 2025-06-30 |
| M5 | Recommendations + Reports (Features 4–6) | 2025-09-30 |
| M6 | User management + subscription tiers | 2025-11-30 |
| M7 | Full platform QA, performance testing, accessibility audit | 2026-01-31 |
| M8 | Platform launch + EU visibility page published | 2026-02-28 |
| M9 | Final activity report submitted | 2026-04-30 |

---

## 10. Reporting Obligations (Developer Responsibility)

- Activity reports submitted to CPVA every **70 working days**
- Final activity report by **2026-04-30**
- Annual post-project report by **2027-01-31** (first year after project end)
- Document retention: all project documents must be archived until **2034-12-31**

The development team must produce or support:
- Feature completion evidence (screenshots, test reports)
- Time tracking records (salary cost justification)
- Data source usage logs (for grant audit)

---

## 11. Tech Stack Recommendations

These are recommendations — the final stack should be agreed with UAB Girena.

| Layer | Recommended | Rationale |
|---|---|---|
| Frontend | React + TypeScript | Component reuse, strong ecosystem |
| Charting | Recharts or Apache ECharts | Open source, Lithuania-compatible |
| Maps | Leaflet.js + OpenStreetMap | Free, no Google Maps licensing cost |
| Backend API | Node.js (Express/Fastify) or Python (FastAPI) | Rapid development; Python preferred if ML is in-house |
| ML/Forecasting | Python (Prophet, scikit-learn, or LSTM via PyTorch) | Standard for time-series forecasting |
| Database | PostgreSQL (structured) + object storage (raw data lake) | Proven, cost-effective |
| ETL | Apache Airflow or Prefect | Scheduled pipelines, retries, observability |
| Auth | JWT + refresh tokens; Keycloak or Auth0 for SSO | Standards-compliant |
| Hosting | AWS / GCP / Azure (EU region) or Hetzner (EU, cost-effective) | GDPR-friendly EU data residency |
| CI/CD | GitHub Actions | Standard |

---

## 12. Open Questions / Decisions Needed from Client

1. **Existing data at Girena:** Is there any internal sales or CRM data to optionally enrich forecasting models? (Not required but would improve accuracy.)
2. **Subscription pricing:** What are the planned commercial tiers and pricing? This affects Feature 7 design.
3. **E-invoicing system:** Which accounting system does Girena use? Automated e-invoicing (DESI criterion) needs to integrate with it.
4. **Preferred hosting:** Any preference for cloud provider or on-premise? Budget implications differ significantly.
5. **Design system:** Does Girena have a brand guide / UI kit for the frontend?
6. **User research:** Have any SME customers been interviewed to validate the feature priorities above?
7. **Third-party SaaS:** Any existing subscriptions (e.g., analytics tools) that should be reused or replaced?

---

*This specification is derived from: Project Contract No. 02-045-K-0031 (Sutartis), its annexes, and the project selection criteria application (PFSA 3 priedas). All contractual obligations referenced herein remain binding regardless of technical implementation choices.*