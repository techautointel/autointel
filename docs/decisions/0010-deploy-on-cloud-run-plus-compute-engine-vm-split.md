# 0010 — Deploy on GCP with Cloud Run + Compute Engine VM split

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

Open question #4 in `docs/features.md` — "Deployment — Cloud (which provider?) or on-premise?" — is closed here as **GCP, region `europe-west4`**, consistent with the "Vidurio ir vakarų Lietuvos regionas" locality constraint from `docs/scope.md` and the team's existing GCP footprint. The workload has two structurally different shapes: a stateless HTTP API (FastAPI) that benefits from auto-scaling and per-request billing, and a long-lived Celery worker + Redis (ADR-0008, ADR-0009) that need persistent processes and stable connections. Forcing both into a single runtime either pays for idle API capacity or fails to run the worker correctly.

## Decision

Split the deployment by workload shape:

- **FastAPI API → Cloud Run.** Stateless, auto-scales to zero, pay-per-request. Container built from `backend/`, deployed to `europe-west4`.
- **Celery worker + Celery Beat + Redis → single Compute Engine VM.** Long-lived processes, persistent connections, cost-stable. Redis is co-located on the same VM (ADR-0009) to minimize broker latency and consolidate ops surface. `europe-west4`.
- **Postgres 16 → Cloud SQL managed instance** (per ADR-0001 version pin). Managed backups, point-in-time recovery, automatic minor-version upgrades. `europe-west4`.

All components sit in the same GCP project + region; a VPC connector wires Cloud Run → Cloud SQL → GCE VM over internal IPs. Revisit the worker-VM + Redis co-location split when either workload needs independent scaling (e.g., many concurrent long-running AI tasks, or cache traffic saturating the VM).

## Consequences

### Positive

- API scales to zero outside demo hours, keeping Cloud Run bill near zero for MVP traffic.
- Cloud SQL removes the biggest self-hosted ops risk (backup / PITR / failover) — the thing we least want to own during an MVP.
- Celery + Redis on a single persistent VM matches their operational shape (long-lived processes with stable state) without the cost of giving them their own managed services each.
- Single-region `europe-west4` keeps latency between components low and avoids cross-region egress cost.

### Negative / tradeoffs

- The GCE VM is a single point of failure for async work: if it restarts, in-flight Celery tasks pause until recovery, and Redis sessions / cache go cold. Acceptable at MVP; revisit with a managed Memorystore + managed worker (Cloud Run Jobs? GKE?) if criticality rises.
- Three deployment surfaces to operate (Cloud Run, GCE, Cloud SQL) instead of one — more IAM, more monitoring dashboards, more failure modes.
- Cloud Run's per-request model requires stateless handlers: no in-process caches that matter, no websocket state, no background threads beyond the request. This is already the intended shape, but enforces it hard.

### Neutral

- `europe-west4` is a fixed choice; a future disaster-recovery ADR may add a secondary region but this ADR does not anticipate that.
- Cloud Run generation (1 vs. 2) and CPU allocation (always-on vs. per-request) are deployment-time tuning, not architecture.

## Alternatives considered

- **Everything on a single VM** (API + worker + Redis + Postgres, or all but Postgres): rejected. Simpler to reason about, but gives up API auto-scale (we over-pay for idle capacity), creates a single point of failure for the whole platform, and co-locates the transactional DB with the noisy analytical worker on the same disk. The operational savings evaporate the first time we need to restart the VM.
- **Everything on Cloud Run** (including the Celery worker as a Cloud Run Service): rejected. Cloud Run's request-scoped lifecycle is incompatible with Celery's long-lived worker loop: the container can be terminated at any time when request concurrency drops, and Cloud Run Jobs are batch-style (fixed duration) rather than persistent. Redis on Cloud Run is simply not a thing.
- **GKE (managed Kubernetes)**: rejected. Gives clean separation of concerns (deployment per workload, horizontal scaling, rolling updates) but the per-cluster fee, the operator learning curve, and the agent-implementability of Kubernetes manifests vs. gcloud scripts all argue against it for a 3-workload MVP. Revisit when we have ≥5 independently scaling services or a genuine multi-team ownership story.
- **Cloud Functions for the API**: rejected. Worse cold-start behavior than Cloud Run for a FastAPI app, missing feature parity (no arbitrary ports / containers / long-running connections), and a different packaging story that would fork the backend build. Cloud Run is the direct upgrade.

## References

- `docs/scope.md` — Constraints → Region (Vidurio ir vakarų Lietuvos regionas → `europe-west4`)
- `docs/features.md` — Open Questions #4 (deployment provider — closed here)
- ADR-0001 — Postgres 16 (Cloud SQL target)
- ADR-0008 — Celery (worker placement)
- ADR-0009 — Redis (co-location with worker)

## Open questions

- **IaC tool**: Terraform, Pulumi, gcloud bash scripts, or none yet? Deferrable follow-up ADR. For MVP a `infra/` directory with gcloud scripts is likely enough; Terraform earns its keep when the surface stabilizes.
- **Secrets management**: GCP Secret Manager with Cloud Run secret-ref mounts, or env vars baked into the deploy? Secret Manager is the obvious choice, but the onboarding cost for the first secret (SENTRY_DSN, DB creds, Redis password) needs its own ADR.
- **CI/CD pipeline**: Cloud Build vs. GitHub Actions. Probably GitHub Actions (already where the repo lives) deploying via `gcloud run deploy` + `gcloud compute ssh` for the worker VM. Deferrable follow-up ADR.
