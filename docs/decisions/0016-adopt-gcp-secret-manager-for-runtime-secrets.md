# 0016 — Adopt GCP Secret Manager for runtime secrets

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0010 places the runtime across Cloud Run, a Compute Engine VM, and Cloud SQL — each of which needs access to secrets (database password, Redis password, Sentry DSN, Logfire token, session cookie signing key, any `fastapi-users` token secrets, and the AUTH-2 initial-admin seed credentials from `docs/features.md`). Its open question on secrets-management is closed here. `CLAUDE.md` already deny-lists edits to `.env` and treats secret material as human-gated, but `.env` is local-dev only — production needs a managed store with IAM, audit logging, and rotation support.

## Decision

Adopt **GCP Secret Manager** as the single source of truth for all runtime secrets.

- **Accessors**: Cloud Run and the GCE worker VM access secrets via service-account IAM bindings (`roles/secretmanager.secretAccessor`) scoped per-secret, not per-project.
- **Mounting**: Cloud Run consumes secrets via native secret-ref env bindings (`--set-secrets` / `google_cloud_run_v2_service.template.containers.env.value_source`). The GCE worker reads via the Secret Manager API on boot (systemd unit sourcing an env file populated from `gcloud secrets versions access`).
- **Local dev unchanged**: `.env` files remain the local-dev workflow, git-ignored, agent-deny-listed per `CLAUDE.md` loop-safety. `.env.example` scaffolds the expected surface.
- **Rotation policy**: 90-day cadence for application secrets (DB password, Redis password, third-party tokens); 30-day cadence for the session cookie signing key.
- **Provisioning**: secret *resources* (names, IAM, rotation config) are managed by Terraform (ADR-0015) via data sources and `google_secret_manager_secret` — secret *values* are written out-of-band via `gcloud` and never appear in Terraform state.

## Consequences

### Positive

- IAM-integrated, audit-logged access (every secret read lands in Cloud Audit Logs).
- No plaintext secrets at rest in deploy artifacts, CI logs, or container images.
- Rotation is operationally cheap: new version + restart, no redeploy required for most secrets.
- Free-tier friendly at MVP volume (~$0.06/secret/month; negligible with <50 secrets).
- Native integration with Cloud Run's secret-ref mounting — no sidecar, no init container.

### Negative / tradeoffs

- GCP lock-in — moving clouds means re-wiring every consumer. Acceptable given ADR-0010 already commits to GCP.
- At very high secret-access rates there is a per-access cost beyond the free tier; not a concern for MVP, but worth knowing.
- GCE worker needs custom bootstrap to pull secrets on boot (no native mount like Cloud Run); one-time complexity.

### Neutral

- Terraform (ADR-0015) references secrets via data sources; secret *values* are deliberately out of Terraform state to avoid state-file leakage.
- AUTH-2's initial-admin seed credentials live in Secret Manager from day one — the seed script reads them via the same mechanism as production code.

## Alternatives considered

- **Env vars baked into deploy artifacts**: rejected. Leaks into image layers, CI logs, `gcloud run describe` output; no rotation without full redeploy; no audit trail.
- **HashiCorp Vault**: rejected. A second stateful service to run, secure, back up, and upgrade — duplicates what Secret Manager provides natively on GCP, for free at our scale.
- **Encrypted `.env` via `sops` / `age`**: rejected. Pushes the key-management problem onto us (who holds the age key? how is it rotated?). Secret Manager handles key material as a managed service.
- **Commit secrets to a private repo**: explicitly off-the-table per `CLAUDE.md` loop-safety and basic security hygiene.

## References

- ADR-0010 — Cloud Run + Compute Engine VM + Cloud SQL deployment (consumers of secrets)
- ADR-0015 — Terraform (manages secret *resources*, not values)
- `CLAUDE.md` — loop-safety (`.env` deny-listed, secret edits human-gated)
- `.env.example` — scaffolded env surface for local dev
- `docs/features.md` — AUTH-2 (initial admin seed credentials)
- See ADR-0024 — refines this ADR for the AI-agent stack: Vertex AI uses Application Default Credentials (ADC) locally, so no Vertex API key is added to `.env` or Secret Manager in that iteration; the deploy-time identity story (runtime SA + IAM, or Workload Identity) is deferred to a follow-up ADR.

## Open questions

- **Rotation automation**: Secret Manager supports automated rotation for a handful of integrated services (e.g., some Cloud SQL flows), but Redis and app-level Postgres passwords need custom rotation — typically a Cloud Function triggered by Secret Manager's rotation schedule that updates both the secret and the downstream system atomically. Deferrable until post-launch; 90-day manual rotation is acceptable at MVP.
