# 0015 — Adopt Terraform for GCP infrastructure-as-code

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0010 pins the deployment to GCP `europe-west4` across three surfaces: Cloud Run (API), a Compute Engine VM (Celery + Redis), and Cloud SQL (Postgres 16). Its open questions explicitly deferred the IaC tool choice. With three independent resources plus supporting wiring (VPC connector, IAM bindings, service accounts, Secret Manager references per ADR-0016), click-ops in the GCP console is unreproducible, and ad-hoc `gcloud` scripts provide no drift detection or plan-before-apply safety. A declarative IaC layer is now load-bearing.

## Decision

Adopt **Terraform** as the single source of truth for all GCP infrastructure under ADR-0010.

- All infra changes go through version-controlled `.tf` files reviewed like application code.
- Module layout: one module per service — `cloud-run/`, `gce-worker/`, `cloud-sql/`, `networking/` (VPC + VPC connector) — under `infra/terraform/modules/`; environments composed under `infra/terraform/envs/{dev,prod}/`.
- **State**: remote backend in a dedicated GCS bucket with object versioning + state locking via the GCS backend's native locking (no DynamoDB-style external lock needed).
- **Provider**: `hashicorp/google` and `hashicorp/google-beta`, version-pinned in `versions.tf`.

## Consequences

### Positive

- Reproducible infra — `terraform plan` shows exactly what will change before any apply, eliminating the worst class of "who touched prod?" incidents.
- Version-controlled diffs make infra reviewable via the same PR workflow as code.
- State-file diff surfaces drift (manual console edits, out-of-band changes) on every plan.
- Mature GCP provider ecosystem — every resource under ADR-0010 has a first-class Terraform resource, no scripting gaps.
- `terraform import` means we can adopt any resource that gets created out-of-band, so the approach is reversible.

### Negative / tradeoffs

- HCL learning curve for contributors unfamiliar with Terraform.
- State corruption, while rare with the GCS backend, is painful to recover from — requires backup discipline (versioning on the state bucket is mandatory, not optional).
- Version-lock discipline required — Terraform core and provider versions must be pinned and upgraded deliberately.
- Adds a CI step (terraform fmt + validate + plan) that must stay green.

### Neutral

- Terraform does not replace `gcloud` for debugging / ad-hoc read queries — both tools coexist.
- Secrets live in Secret Manager (ADR-0016), referenced by Terraform via data sources, not stored in `.tf` files or state plaintext.

## Alternatives considered

- **gcloud CLI scripts**: rejected. No state drift detection, no plan-before-apply, no rollback story beyond re-running scripts in reverse. Fine for one-off operational tasks, inadequate as the primary control plane.
- **Pulumi (Python)**: viable — would let infra share the backend's Python language. Rejected because Terraform's GCP module ecosystem is more mature, and the team's ops volume doesn't justify betting on the newer tool. Language-match is a weak argument for a 3-workload deployment.
- **OpenTofu** (Terraform fork after HashiCorp's BUSL license change): drop-in compatible, license-clean alternative. Chose Terraform for now on ecosystem inertia (provider docs, module registry, community examples still default to Terraform branding). Flagged as an open question below — the switch cost is near-zero.
- **Click-ops in the GCP console**: explicitly rejected. Unreproducible, unreviewable, and incompatible with the ADR-0010 multi-environment intent.

## References

- ADR-0010 — Deploy on GCP with Cloud Run + Compute Engine VM split (resources Terraform manages)
- ADR-0016 — GCP Secret Manager (secrets referenced, not stored, by Terraform)
- `docs/scope.md` — Constraints (region `europe-west4`)

## Open questions

- **OpenTofu migration trigger**: if HashiCorp's BUSL licensing causes any friction (procurement review, redistribution concern, etc.), switching to OpenTofu is essentially free given drop-in compatibility. Worth monitoring; not actionable today.
- **Module granularity**: the per-service module split is a starting point; it may collapse into a single `gcp-stack` module if we find duplication between `dev` and `prod` is always trivial. Revisit after first production apply.
