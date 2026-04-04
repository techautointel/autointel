# `infra/terraform/` — GCP Infrastructure as Code

> Single source of truth for all GCP infrastructure used by Girena Duomenys.
> This directory delivers the **skeleton** per the `terraform-scaffold` spec;
> real resources are added in follow-up specs (`cloud-run-bootstrap`,
> `cloud-sql-bootstrap`, etc.).

## Purpose

Plain-Terraform composition of the four deployment surfaces defined in
[ADR-0010](../../docs/decisions/0010-deployment-split-cloud-run-gce.md)
(Cloud Run API, GCE worker VM, Cloud SQL Postgres, shared VPC), plus a
Secret Manager stub for [ADR-0016](../../docs/decisions/0016-adopt-gcp-secret-manager.md).
See [ADR-0015](../../docs/decisions/0015-adopt-terraform-for-gcp-infrastructure.md)
for the decision to adopt Terraform, module layout, and state-backend choice.

Layout (set by this scaffold; populated incrementally):

```
infra/terraform/
  versions.tf        # terraform >= 1.9; google + google-beta ~> 5.0
  providers.tf       # google / google-beta providers
  backend.tf         # GCS partial-config backend
  variables.tf       # project_id, region, environment (workspace-gated)
  main.tf            # module composition (wired in T07)
  outputs.tf         # re-exported module outputs
  modules/
    networking/      # VPC + subnet + Serverless VPC Connector
    cloud-sql/       # Cloud SQL Postgres, private IP only
    secrets/         # GCP Secret Manager stub
    cloud-run/       # Cloud Run API service
    gce-worker/      # GCE VM for Celery/Redis worker
```

## Bootstrap (one-time, per GCP project)

The GCS state bucket must exist **before** the first `terraform init`.
Run these commands once, manually, with an account that has bucket-create
permission on the target project:

```bash
gsutil mb -p <project-id> -l europe-west4 gs://autointel-tf-state
gsutil versioning set on gs://autointel-tf-state
```

- `autointel-tf-state` is the canonical bucket name for the single-project MVP.
- If a separate staging/production project is later introduced, switch to the
  `{project-id}-tf-state` naming convention (see "Future" below).

## Required env / auth

Pick one of:

- Service-account key file: `export GOOGLE_APPLICATION_CREDENTIALS=/path/to/sa.json`
- User credentials: `gcloud auth application-default login`

Optional:

- `export TF_BACKEND_BUCKET=autointel-tf-state` — lets you reference the bucket
  via env var instead of typing it on every `init`.

## Init

Terraform uses a **partial backend config**: the bucket name is supplied at
init time, not hard-coded in `backend.tf`.

```bash
cd infra/terraform
terraform init -backend-config="bucket=autointel-tf-state"
# or, using the optional env var:
terraform init -backend-config="bucket=${TF_BACKEND_BUCKET}"
```

## Workspace select

Environment separation is done via Terraform workspaces, not per-env
directories. The `environment` variable must match the selected workspace.

```bash
terraform workspace select local       # or: staging | production
# First time only (human-only — agents must NOT run `workspace new`):
# terraform workspace new local
```

## Plan / apply

```bash
terraform plan \
  -var project_id=<gcp-project-id> \
  -var environment=local

terraform apply \
  -var project_id=<gcp-project-id> \
  -var environment=local
```

## Acceptance (human-run only)

Final acceptance for the `terraform-scaffold` spec (REQ-7) is two commands
that **only a human runs**:

```bash
cd infra/terraform
terraform fmt -check -recursive .
terraform init -backend=false
terraform validate
```

Both must exit 0. Report results back into `docs/progress.md`.

## Execution policy

**No agent may run `terraform init|plan|apply|destroy|workspace new`; all
lifecycle commands are human-gated per REQ-10.** Agents write HCL and docs
only; all CLI invocations that touch GCP or mutate state are the operator's
responsibility.

## Future

- If staging/production move into their own GCP projects, adopt the
  `{project-id}-tf-state` bucket naming convention (one bucket per project)
  instead of the shared `autointel-tf-state`.
- Re-evaluate workspaces vs. `infra/terraform/envs/{staging,production}/`
  directory layout only if environment-specific resource topology diverges
  (e.g., production adds a second region).

---

## Acceptance (human-run only) — final handoff

This scaffold is complete. The two commands below are the **only** gate for
spec acceptance (REQ-7). Both must exit 0. Run them yourself; an agent will
not.

```bash
cd infra/terraform && terraform fmt -check -recursive .
cd infra/terraform && terraform init -backend=false && terraform validate
```

No agent may run `terraform init|plan|apply|destroy|workspace new` — see
REQ-10. All lifecycle commands are human-gated; report the exit codes into
`docs/progress.md` to close the `terraform-scaffold` spec.
