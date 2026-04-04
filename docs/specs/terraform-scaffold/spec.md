# Spec: Terraform Infrastructure-as-Code Scaffold

> **Slug:** `terraform-scaffold`  **Priority:** P0  **Source:** ADR-0015, ADR-0010

## Summary

Bootstrap a Terraform repository at `infra/terraform/` that will become the single source of truth for all GCP infrastructure per ADR-0015. This spec delivers a runnable skeleton — top-level config (versions, providers, backend, variables, outputs) plus empty module stubs for the four deployment surfaces from ADR-0010 (Cloud Run API, GCE worker VM, Cloud SQL Postgres, networking) and a Secret Manager stub for ADR-0016. **No GCP resources are created by this spec** — `terraform init`/`plan`/`apply`/`destroy` are human-executed; agents only generate files that pass `terraform fmt -check` and `terraform validate`. This scaffold unblocks every future infra change by giving reviewers a version-controlled, plan-before-apply workflow in place of click-ops or ad-hoc `gcloud` scripts.

## Requirements (EARS-lite)

- **REQ-1**: WHEN a contributor clones the repo, THE SYSTEM SHALL expose an `infra/terraform/` directory containing `versions.tf`, `providers.tf`, `variables.tf`, `backend.tf`, `main.tf`, and `outputs.tf` at the root.
  - **Acceptance**:
    - All six files exist and are non-empty.
    - `versions.tf` pins `terraform >= 1.9` and pins both `hashicorp/google` and `hashicorp/google-beta` providers with a pessimistic constraint `~> 5.0` (per resolved open question #5).

- **REQ-2**: WHEN Terraform initializes, THE SYSTEM SHALL use a GCS remote backend whose bucket is supplied via the `TF_BACKEND_BUCKET` environment variable at `init` time (partial config), with the default bucket name `autointel-tf-state`.
  - **Acceptance**:
    - `backend.tf` declares `backend "gcs"` with no hard-coded bucket name (bucket supplied via `-backend-config=bucket=...`).
    - README documents `autointel-tf-state` as the canonical bucket name and the `-backend-config="bucket=autointel-tf-state"` flag (or `TF_BACKEND_BUCKET` env var) for `terraform init`.
    - README explicitly warns that the bucket must be created manually (bootstrap problem) before first `init`, with the exact `gsutil` commands inline (see REQ-9).
    - README notes the future convention `{project-id}-tf-state` takes over if a separate staging/production project is ever introduced.

- **REQ-3**: WHEN a plan is run in any environment, THE SYSTEM SHALL accept `project_id`, `region`, and `environment` as input variables with `region` defaulted to `europe-west4` (per `docs/scope.md` constraint).
  - **Acceptance**:
    - `variables.tf` declares all three variables with types and descriptions.
    - `region` default is the string `"europe-west4"`.
    - `environment` is constrained to `local`, `staging`, or `production` via a validation block and MUST correspond to a Terraform workspace of the same name (per resolved open question #2).

- **REQ-4**: WHEN `main.tf` is read, THE SYSTEM SHALL compose all five module skeletons (`cloud-run`, `gce-worker`, `cloud-sql`, `networking`, `secrets`) via `module` blocks with their required inputs wired from root variables.
  - **Acceptance**:
    - Each of the five modules is referenced by exactly one `module` block in `main.tf`.
    - Inter-module dependencies (e.g., `cloud-run` consuming `networking.vpc_connector_id`, `cloud-run` consuming `cloud-sql.connection_name`, `cloud-run` consuming `secrets.secret_ids`) are expressed as module output → input references, not duplicated literals.

- **REQ-5**: WHEN a module is inspected under `infra/terraform/modules/<name>/`, THE SYSTEM SHALL contain at minimum `variables.tf`, `main.tf`, and `outputs.tf` for each of: `cloud-run`, `gce-worker`, `cloud-sql`, `networking`, `secrets`.
  - **Acceptance**:
    - All 15 files (5 modules × 3 files) exist.
    - Each module's `variables.tf` declares its documented inputs; `outputs.tf` declares at least one output the composer can consume.
    - `cloud-run/variables.tf` includes `image`, `env_vars` (map), and `secret_refs` (map or list) inputs.
    - `gce-worker/main.tf` contains a placeholder `startup_script` (may be a commented TODO or an empty string variable).
    - `cloud-sql/variables.tf` exposes a private-IP toggle (default `true` — private IP only per resolved open question #3) and a backup configuration input; public-IP configuration inputs MUST NOT be present.
    - `networking/outputs.tf` exposes VPC id and VPC-connector id/name (connector is mandatory because Cloud Run must reach Cloud SQL via private IP).
    - `secrets/variables.tf` accepts a list of secret names (may default to `[]`); the module creates zero secrets when the list is empty.

- **REQ-6**: WHEN the root or any module declares sensitive outputs (DB connection strings, service-account identifiers, generated credentials), THE SYSTEM SHALL mark them with `sensitive = true` and SHALL NOT embed any secret value as a literal in `.tf` files.
  - **Acceptance**:
    - `grep -R "password\s*=\s*\"" infra/terraform/` returns no plaintext password assignments.
    - Outputs that would reveal connection strings or credentials carry `sensitive = true`.
    - No service-account private-key JSON, Cloud SQL password, or API token is present in any committed file.

- **REQ-7**: WHEN a human runs `terraform fmt -check -recursive infra/terraform/` and `terraform validate` (after `init`) locally, THE SYSTEM SHALL pass both commands with exit code 0.
  - **Acceptance**:
    - `terraform fmt -check -recursive infra/terraform/` exits 0.
    - `terraform validate` exits 0 in the root module (human runs this after `init -backend=false` with dummy values, since real init needs GCS creds).
    - README documents both commands as the acceptance check.

- **REQ-8**: WHEN the repository is committed, THE SYSTEM SHALL ignore Terraform-generated artifacts via `.gitignore`.
  - **Acceptance**:
    - Root `.gitignore` (or `infra/terraform/.gitignore`) contains entries for `.terraform/`, `*.tfstate`, `*.tfstate.backup`, `*.tfplan`, and `.terraform.lock.hcl` is NOT ignored (lock file is committed intentionally).

- **REQ-9**: WHEN a new contributor reads `infra/terraform/README.md`, THE SYSTEM SHALL provide bootstrap instructions end-to-end from zero state to first `plan`.
  - **Acceptance**:
    - README documents: (a) creating the GCS state bucket manually with versioning enabled via the exact commands `gsutil mb -p <project-id> -l europe-west4 gs://autointel-tf-state && gsutil versioning set on gs://autointel-tf-state` (per resolved open question #4), (b) required env vars (`TF_BACKEND_BUCKET`, `GOOGLE_APPLICATION_CREDENTIALS` or `gcloud auth application-default login`), (c) `terraform init -backend-config="bucket=autointel-tf-state"`, (d) `terraform workspace select local|staging|production` (workspace-based env separation per resolved open question #2), (e) `terraform plan` with required `-var` flags, (f) the explicit statement that **no agent may run init/plan/apply/destroy**.
    - README links ADR-0015 and ADR-0010.

- **REQ-10**: WHEN the scaffold is delivered, THE SYSTEM SHALL NOT execute any Terraform lifecycle command (`init`, `plan`, `apply`, `destroy`, `import`, `state`, `workspace new`) as part of task completion.
  - **Acceptance**:
    - `tasks.md` (written by planner) contains no task whose `Accept` check invokes `terraform init`/`plan`/`apply`/`destroy`/`workspace new`.
    - Acceptance for the whole spec is "human ran `fmt -check` + `validate`, both exit 0", reported back to the loop manually.

## Non-goals

- Terragrunt, Terramate, or any Terraform meta-tool (ADR-0015 mandates plain Terraform).
- Cloud Build / GitHub Actions CI for Terraform plan/apply — deferred to a future CI/CD ADR.
- Monitoring / alerting infrastructure (Sentry/Logfire are SaaS per ADR-0011).
- Populating Secret Manager with actual secret resources — `secrets-wiring` spec will do this; here the module is an empty skeleton.
- Migrating to OpenTofu — flagged as open question in ADR-0015; revisit only on licensing friction.
- Creating the GCS state bucket via Terraform (bootstrap problem; must be manual first time).
- Per-environment directory layout (`infra/terraform/envs/{dev,prod}/`) — MVP uses workspaces; revisit only if env-specific resource topology diverges (e.g., production adds a second region).
- Actually deploying any Cloud Run service, GCE VM, Cloud SQL instance, VPC, or VPC connector — the first real `apply` is a separate, human-initiated action tracked outside this spec.
- Writing backend application code, Docker images, or startup scripts for the worker VM beyond a placeholder comment.

## Constraints

- **Region**: all resources default to `europe-west4` per `docs/scope.md`.
- **Versions**: `terraform >= 1.9`; `hashicorp/google` and `hashicorp/google-beta` providers pinned to `~> 5.0` (pessimistic — allows minor/patch, blocks major bumps).
- **Stack**: plain Terraform HCL only; no Terragrunt, no Pulumi, no CDKTF (per ADR-0015).
- **Security**: zero secrets in `.tf` files or state expressions; sensitive outputs marked; `.env` deny-listed (already enforced in `settings.local.json`).
- **Execution boundary**: agents generate files only; all `terraform` CLI invocations that touch GCP are human-gated.
- **State**: GCS remote backend, bucket `autointel-tf-state` (single bucket across environments, separated via workspace-keyed state paths), object versioning enabled, bucket created manually out-of-band.
- **Env separation**: Terraform workspaces (`local`, `staging`, `production`) over a single Terraform tree.
- **DB network posture**: Cloud SQL private IP only, reached from Cloud Run via Serverless VPC Connector; public IP + authorized networks is explicitly rejected.

## Open questions

- [x] **RESOLVED 2026-04-24: `autointel-tf-state`** (original question: State bucket naming convention — `<project-id>-tf-state`? A customer-specific prefix? Planner proposes a default, user confirms in `design.md`.) — Single GCS bucket across environments, separated via state keys per workspace. If a separate staging/production project is ever introduced, a per-project bucket name convention `{project-id}-tf-state` takes over — noted for future.
- [x] **RESOLVED 2026-04-24: workspaces** (original question: Environment separation — single set of Terraform files with workspaces (`local`/`staging`/`production`) vs. per-env directory under `infra/terraform/envs/{dev,prod}/` as ADR-0015 sketches? Recommend workspaces for MVP (less duplication); flag for review after first production apply per ADR-0015's open question on module granularity.) — Single Terraform tree, `terraform workspace select local|staging|production`. Simpler at MVP, single source of truth. Re-evaluate if environment-specific resource topology diverges significantly (e.g., production adds a second region).
- [x] **RESOLVED 2026-04-24: private IP only** (original question: Cloud SQL access pattern — private IP only (via VPC connector from Cloud Run, more secure, adds VPC-connector cost) vs. public IP + authorized networks (simpler, cheaper, wider attack surface)? Planner recommends private IP; user confirms.) — Reached via Cloud Run Serverless VPC Connector. Aligns with zero-public-database-surface security posture. Adds cost (~$10/mo for connector + private IP). Public IP with authorized networks explicitly rejected — too error-prone.
- [x] **RESOLVED 2026-04-24: manual one-time `gsutil mb`** (original question: State-bucket bootstrap automation — should the README include a `gcloud` one-liner to create the bucket, or defer to a future bootstrap script? Decide in `design.md`.) — Documented in `infra/terraform/README.md`. Automation (e.g., a separate "bootstrap" terraform tree) is overkill for a one-time operation. README lists the exact commands: `gsutil mb -p <project-id> -l europe-west4 gs://autointel-tf-state && gsutil versioning set on gs://autointel-tf-state`.
- [x] **RESOLVED 2026-04-24: `~> 5.0`** (original question: Provider version pinning scheme — exact pin (`= 5.x.y`) vs. pessimistic constraint (`~> 5.x`)? Exact is safer for reproducibility but requires manual bumps; planner to choose.) — Pessimistic constraint at major version — allows minor and patch updates, blocks major. Applied to both `google` and `google-beta` providers. Matches Terraform community convention. Reproducibility is still guaranteed by the committed `.terraform.lock.hcl`.

## References

- `docs/scope.md` — contract scope (region `europe-west4`, timeline, budget)
- `docs/decisions/0015-adopt-terraform-for-gcp-infrastructure.md` — IaC tool decision, module layout, state backend
- `docs/decisions/0010-deployment-split-cloud-run-gce.md` — Cloud Run + GCE + Cloud SQL topology
- `docs/decisions/0016-*` — GCP Secret Manager (referenced by `secrets/` module, not populated here)
- `docs/decisions/0011-*` — Sentry + Logfire as SaaS (out of scope for Terraform)
- `docs/decisions/0001-*` — Postgres 16 baseline (Cloud SQL module provisions this)
- `CLAUDE.md` — human-gated commands list (Terraform lifecycle commands added implicitly via this spec)

## Change log

- 2026-04-24 — initial spec from ADR-0015 and ADR-0010; 10 REQs, 5 open questions.
- 2026-04-24 — all 5 open questions resolved; bucket=autointel-tf-state, workspaces for env separation, private IP Cloud SQL, manual bucket bootstrap, pessimistic `~> 5.0` provider pinning; spec ready for /plan.
