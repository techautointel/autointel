# Features

> Tech stack: Python (backend) + React (frontend)
> Auth: Multi-user with login from day 0 — server-side session cookies (ADR-0007), `fastapi-users` + bcrypt (ADR-0014), Redis-backed sessions (ADR-0009).

## Priority Legend

- **P0 — Must have**: Required by project contract, must be demonstrable for project review
- **P1 — Should have**: High value but not strictly required for contract compliance
- **P2 — Could have**: Nice to have, future roadmap

---

## Auth (P0)

> Required day 0 per ADR-0007. Library `fastapi-users` with bcrypt password hashing per ADR-0014. Sessions stored in Redis (ADR-0009); cookie signed + HttpOnly + Secure + SameSite=Lax.

### AUTH-1. Login / logout (P0)

- Email + password login endpoint.
- Server-side session cookie on success.
- Logout endpoint that invalidates the session in Redis.
- Basic rate-limiting on login to prevent brute force.

### AUTH-2. Admin-bootstrapped user provisioning (P0)

- No self-registration at MVP. Admin creates users via CLI or seed script.
- User model: email (unique), password_hash, created_at, is_active.
- First user seeded from env / GCP Secret Manager on initial deploy (ADR-0016).

### AUTH-3. Password reset (P1)

- Email-based reset flow with time-limited token.
- Requires a transactional email provider decision (deferred).

### AUTH-4. Self-registration + email verification (P2)

- Post-MVP. Email verification via signed link.

---

## Data Layer

### DL-1. CSV Data Ingestion (P0)

Import and process the vehicle registry CSV (~2.4M records, ~1GB).

- Parse and validate `Atviri_TP_parko_duomenys.csv`
- Store in a database (PostgreSQL or SQLite for MVP)
- Handle "Nuasmeninta" (anonymized) records gracefully
- Handle encoding (UTF-8 with BOM)

### DL-2. Incremental Data Updates (P1)

Support monthly CSV re-imports.

- Detect new/changed/removed records between imports
- Keep import history (which snapshot, when imported)
- Anticipate historic data imports

### DL-3. Additional Data Sources (P2)

Integrate other open data sources listed in project contract:
- Traffic intensity (data.gov.lt/datasets/1249)
- EV charging stations (data.gov.lt/datasets/1854)
- Corporate vehicle registry (data.gov.lt/datasets/1212)
- Financial data, EU data portal

---

## Pre-built Dashboards (P0)

> These directly map to contract deliverables: data aggregation, visualization, analytics.

### DB-1. Fleet Overview

High-level view of the Lithuanian vehicle fleet.

- Total registered vehicles (active vs inactive)
- Breakdown by owner type (private vs corporate)
- Breakdown by vehicle category (M1, N1, O2, etc.)
- Trend by registration year (if historic data available)

### DB-2. Brand & Model Analysis

Drill into specific makes and models.

- Top brands by registration count
- Top models within a brand
- Filter by: brand, model, year range, region, fuel type
- Example query: *"How many BMW 3 series, year 2015–2020, are registered?"*

### DB-3. Regional Distribution

Geographic analysis of the fleet.

- Vehicle count by county (APSKRITIS) and municipality (SAVIVALDYBE)
- Regional brand/model popularity
- Urban vs rural fleet composition
- Corporate fleet concentration by region

### DB-4. Fuel & Emissions

Fleet composition by powertrain and environmental impact.

- Fuel type distribution (diesel, petrol, electric, hybrid)
- EV/hybrid adoption trends by year
- Emission standard distribution (Euro 3/4/5/6)
- CO₂ emissions analysis

### DB-5. Vehicle Age & Mileage

Fleet age and wear analysis — foundation for parts demand.

- Age distribution histogram (by GAMYBOS_METAI)
- Mileage distribution (by RIDA)
- Age × mileage scatter/heatmap per brand/model
- Average mileage by vehicle age (wear rate)
- Identification of high-mileage segments

### DB-6. Import Origins

Where Lithuania's vehicles come from.

- Top origin countries (KILMES_SALIS)
- Origin trends over time
- Brand × origin correlation

---

## Dynamic Query Builder (P1)

### QB-1. Filter & Explore

Let users build custom queries across all fields.

- Multi-filter interface: brand, model, year, region, fuel type, owner type, mileage range, status
- Results as table + chart
- Count / aggregate views

---

## AI & Recommendations (P0)

> Required by contract: "advanced analytics, AI, machine learning" and "recommendation system"

### AI-1. Parts Demand Estimation (P0)

Estimate which vehicles in the fleet are likely to need specific parts replacement.

- Based on vehicle age (GAMYBOS_METAI) and mileage (RIDA)
- Group by brand/model to identify high-demand segments
- **Open question:** Source of maintenance schedule data — options:
  - AI-generated maintenance schedules per make/model/year (e.g., LLM lookup: "BMW 3 series 2015, at 100k km, typical replacements are X, Y, Z")
  - Manual maintenance matrix (brand × mileage thresholds → parts list)
  - External API or dataset with service interval data
- Output: "Top 10 parts likely in demand in [region] in next 12 months"

### AI-2. Market Insights (P0)

AI-driven summaries and trend detection.

- Fleet growth/decline trends
- Emerging segments (e.g., EV growth rate)
- Regional demand anomalies
- Natural language summaries of dashboard data

### AI-3. Stocking Recommendations (P1)

Actionable recommendations for parts businesses.

- Based on regional fleet composition + age/mileage data
- "In Kaunas region, there are X thousand VW Passats older than 8 years — consider stocking timing belts, brake discs"
- Confidence levels on recommendations

---

## Technical Requirements

### API

- REST API (Python/FastAPI or Flask)
- Endpoints for all dashboard queries
- Pagination for large result sets
- Query parameter validation

### Frontend

- React SPA
- Chart library (e.g., Recharts, Chart.js, or similar)
- Responsive layout
- Dashboard navigation

### Database

- PostgreSQL (production) or SQLite (MVP/dev)
- Indexed on: MARKE, KOMERCINIS_PAV, GAMYBOS_METAI, SAVIVALDYBE, APSKRITIS, DAE_STATUSAS, VALD_TIPAS

---

## Open Questions

1. **Parts maintenance data source** — Where do we get "BMW 3 series needs X parts at Y km"? LLM-based lookup? External dataset? Manual curation?
2. **Historic data** — Will we receive past monthly snapshots, or only going forward?
3. **Data refresh UX** — Should users see "data as of [date]" or always latest?
4. **Deployment** — Cloud (which provider?) or on-premise?
5. **Language** — UI in English, Lithuanian, or both?
