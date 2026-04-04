# Design: Terraform Infrastructure-as-Code Scaffold

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Bootstrap a brand-new `infra/terraform/` tree as **plain HCL only** — no Terragrunt, no scripts, no CI wiring. The layout mirrors ADR-0015 exactly: a flat root composition (`versions.tf`, `providers.tf`, `backend.tf`, `variables.tf`, `main.tf`, `outputs.tf`) plus five module skeletons under `infra/terraform/modules/{cloud-run,gce-worker,cloud-sql,networking,secrets}/`, each with the canonical `variables.tf` / `main.tf` / `outputs.tf` triple. Environment separation is handled by **Terraform workspaces** (`local` / `staging` / `production`), not per-env directories. State lives in a single GCS bucket `autointel-tf-state` supplied as a partial backend config at `init` time; the bucket itself is bootstrapped manually via `gsutil` per README. Modules are deliberately **empty skeletons** — they declare inputs, wire zero or minimal placeholder `null_resource`-free HCL (typed variable blocks + documented outputs), and leave real resource creation to follow-up specs. Agents never execute `terraform init | plan | apply | destroy`; all acceptance checks are either structural (file exists, grep matches) or deferred to a human running `terraform fmt -check -recursive` + `terraform validate` and reporting the exit code back.

## Architecture

```mermaid
flowchart LR
    Dev[Contributor / Human operator] -->|"terraform init -backend-config=bucket=autointel-tf-state"| Root
    Root["infra/terraform/ (root composition)"] -->|GCS backend| State[(gs://autointel-tf-state)]
    Root -->|workspace select| WS{local|staging|production}
    Root --> Net[modules/networking]
    Root --> SQL[modules/cloud-sql]
    Root --> Sec[modules/secrets]
    Root --> CR[modules/cloud-run]
    Root --> GCE[modules/gce-worker]
    Net -->|vpc_connector_id| CR
    SQL -->|connection_name| CR
    SQL -->|connection_name| GCE
    Sec -->|secret_ids| CR
    Sec -->|secret_ids| GCE
    Net -->|vpc_id, subnet_id| GCE
    Net -->|vpc_id| SQL
```

## File plan

All paths absolute from repo root. No existing infra files; every path below is new.

### Create — root composition

- `infra/terraform/versions.tf` — `terraform >= 1.9`; `hashicorp/google ~> 5.0`; `hashicorp/google-beta ~> 5.0`.
- `infra/terraform/providers.tf` — `google` + `google-beta` provider blocks wired from `var.project_id` / `var.region`.
- `infra/terraform/backend.tf` — `terraform { backend "gcs" { prefix = "terraform/state" } }` — bucket intentionally omitted (partial config).
- `infra/terraform/variables.tf` — `project_id` (string, required), `region` (string, default `"europe-west4"`), `environment` (string, validation: one of `local`, `staging`, `production`).
- `infra/terraform/main.tf` — five `module` blocks; inter-module references wired (see Module graph below).
- `infra/terraform/outputs.tf` — re-exports selected module outputs; sensitive ones marked.
- `infra/terraform/.gitignore` — `.terraform/`, `*.tfstate`, `*.tfstate.backup`, `*.tfplan`, `crash.log`. `.terraform.lock.hcl` explicitly NOT ignored (a comment on the line above explains why).
- `infra/terraform/README.md` — bootstrap instructions per REQ-9; links ADR-0015, ADR-0010; explicit agent-execution ban.

### Create — module skeletons (15 files)

- `infra/terraform/modules/networking/variables.tf` — `project_id`, `region`, `environment`, `vpc_name` (optional override).
- `infra/terraform/modules/networking/main.tf` — commented TODO placeholders for `google_compute_network`, `google_compute_subnetwork`, `google_vpc_access_connector`. No resource blocks yet (empty-but-valid module — a `locals {}` or a commented plan is sufficient).
- `infra/terraform/modules/networking/outputs.tf` — `vpc_id`, `subnet_id`, `vpc_connector_id`, `vpc_connector_name` (all typed string, value `null` while module is empty — documented).

- `infra/terraform/modules/cloud-sql/variables.tf` — `project_id`, `region`, `environment`, `vpc_id` (from networking), `private_ip_only` (bool, default `true`), `backup_config` (object with `enabled`, `start_time`, `point_in_time_recovery_enabled`). **No public-IP inputs.**
- `infra/terraform/modules/cloud-sql/main.tf` — TODO placeholder (commented `google_sql_database_instance` block).
- `infra/terraform/modules/cloud-sql/outputs.tf` — `connection_name` (sensitive), `instance_name`, `private_ip_address` (sensitive).

- `infra/terraform/modules/secrets/variables.tf` — `project_id`, `secret_names` (list(string), default `[]`).
- `infra/terraform/modules/secrets/main.tf` — `for_each` over `var.secret_names` placeholder (can be commented); empty list → zero resources.
- `infra/terraform/modules/secrets/outputs.tf` — `secret_ids` (map(string)); sensitive marked.

- `infra/terraform/modules/cloud-run/variables.tf` — `project_id`, `region`, `environment`, `image` (string), `env_vars` (map(string), default `{}`), `secret_refs` (map(string), default `{}`), `vpc_connector_id` (string), `cloudsql_connection_name` (string).
- `infra/terraform/modules/cloud-run/main.tf` — TODO placeholder for `google_cloud_run_v2_service`.
- `infra/terraform/modules/cloud-run/outputs.tf` — `service_url`, `service_account_email`.

- `infra/terraform/modules/gce-worker/variables.tf` — `project_id`, `region`, `zone`, `environment`, `machine_type` (default `"e2-small"`), `subnet_id`, `startup_script` (string, default `""`), `cloudsql_connection_name`.
- `infra/terraform/modules/gce-worker/main.tf` — commented `google_compute_instance` placeholder; references `var.startup_script`.
- `infra/terraform/modules/gce-worker/outputs.tf` — `instance_name`, `instance_zone`, `service_account_email`.

### Modify

- None. Root `.gitignore` already ignores `.env` and OS junk; Terraform ignores are scoped to `infra/terraform/.gitignore` to keep concerns local to the subtree.

## Data model

No application data model. Terraform HCL variable/output types only — documented inline in each `variables.tf` / `outputs.tf`.

## API contract

N/A — no HTTP surface. The "contract" is the module input/output graph:

| Module | Key inputs | Key outputs (consumed by) |
|---|---|---|
| `networking` | `project_id`, `region` | `vpc_id` (→ cloud-sql, gce-worker), `subnet_id` (→ gce-worker), `vpc_connector_id` (→ cloud-run) |
| `cloud-sql` | `vpc_id`, `private_ip_only=true`, `backup_config` | `connection_name` (→ cloud-run, gce-worker, sensitive), `private_ip_address` (sensitive) |
| `secrets` | `secret_names=[]` | `secret_ids` (map, → cloud-run, gce-worker, sensitive) |
| `cloud-run` | `image`, `env_vars`, `secret_refs`, `vpc_connector_id`, `cloudsql_connection_name` | `service_url`, `service_account_email` |
| `gce-worker` | `subnet_id`, `startup_script`, `cloudsql_connection_name` | `instance_name`, `service_account_email` |

OpenAPI regeneration is N/A for this spec.

## Test strategy

There are **no pytest / vitest suites** for this spec — the deliverable is HCL. Validation is a two-layer structural check:

- **Agent-verifiable (per task Accept)**:
  - File existence (`test -f <path>` or equivalent shell check).
  - Content shape via `grep` — e.g., `grep -q "terraform >= 1.9" infra/terraform/versions.tf`, `grep -q '~> 5.0' infra/terraform/versions.tf`, `grep -q "backend \"gcs\"" infra/terraform/backend.tf`, `grep -q "sensitive = true" infra/terraform/modules/cloud-sql/outputs.tf`.
  - Negative greps for REQ-6 — `! grep -R 'password\s*=\s*"' infra/terraform/` (no plaintext passwords).
- **Human-gated (final spec acceptance, REQ-7)**:
  - `terraform fmt -check -recursive infra/terraform/` → exit 0.
  - `cd infra/terraform && terraform init -backend=false && terraform validate` → exit 0.
  - Human reports result back into the loop; no agent attempts the commands.

> **Important**: none of the task `Accept` lines below invoke `terraform init | plan | apply | destroy | workspace new`. All agent checks are structural (file/grep assertions). The HCL correctness check is deferred to a human run of `fmt -check` + `validate` as the spec-level acceptance gate.

## Risks & rollback

- **Risk**: HCL syntax error in a module that passes structural greps but fails `terraform validate` during human run.
  - **Mitigation**: each task requires the implementer to mentally walk through the HCL (all blocks balanced, all `variable` / `output` blocks closed, all references resolve). Planner recommends the implementer paste the file into the task notes after writing. If the human run fails, orchestrator re-opens the offending task with the error message appended to `notes.md`.
- **Risk**: Module skeletons accidentally declare resources that would be created on a future `apply`.
  - **Mitigation**: module `main.tf` files contain only `locals`, comments, and/or `# TODO:` placeholders. No `resource` blocks until a follow-up spec (`cloud-run-bootstrap`, `cloud-sql-bootstrap`, etc.) implements each module.
- **Risk**: `.terraform.lock.hcl` accidentally added to `.gitignore` — breaks reproducibility on first `init`.
  - **Mitigation**: REQ-8 acceptance explicitly checks the lock file is NOT in `.gitignore`; add a comment in the gitignore above the ignored Terraform patterns noting this.
- **Risk**: State bucket `autointel-tf-state` does not exist when a human first runs `init`.
  - **Mitigation**: README's "Bootstrap" section is the first thing under the title; the exact `gsutil mb` + `gsutil versioning set on` commands appear before any `terraform init` instruction.
- **Risk**: Provider pin `~> 5.0` drifts into a major-breaking minor release.
  - **Mitigation**: committed `.terraform.lock.hcl` (generated on first human `init`) pins exact checksums; upgrades are deliberate via `terraform init -upgrade` reviewed in a PR.
- **Rollback**: `git revert` of each task commit is safe — no GCP resources are created by this spec, so there is nothing to destroy. The GCS state bucket, if created by a human following README before discovering a problem, can be left in place (harmless until first real `apply`) or deleted with `gsutil rm -r gs://autointel-tf-state` as a separate human action.

## Dependencies

Upstream specs that must be done first:
- None. This is the first infrastructure spec.

ADRs consumed:
- `docs/decisions/0015-adopt-terraform-for-gcp-infrastructure.md` — authoritative on tool, layout, state backend.
- `docs/decisions/0010-deployment-split-cloud-run-gce.md` — authoritative on the four-surface topology being modeled (Cloud Run, GCE, Cloud SQL, networking).
- `docs/decisions/0016-*` — Secret Manager (referenced by `secrets/` module stub; not populated here).

## Decisions recorded

- No new ADRs required. All five open questions were resolved in-spec on 2026-04-24; those resolutions are embedded in this design (bucket name, workspaces, private IP only, manual `gsutil` bootstrap, `~> 5.0` pessimistic pin).
