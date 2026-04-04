# Tasks: Terraform Infrastructure-as-Code Scaffold

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, structural check that proves the task is done — **agents MUST NOT run `terraform init|plan|apply|destroy|workspace new`**; all HCL-correctness checks are deferred to a human run of `terraform fmt -check -recursive` + `terraform validate` (final spec acceptance, REQ-7)

> **Execution policy (binding for every task below)**: Do not install Terraform. Do not invoke the `terraform` CLI in any form. All `Accept` lines are shell / grep structural assertions executable without Terraform installed.

---

## T01 — Scaffold root composition (versions, providers, backend, variables, main, outputs, .gitignore, README)

- **Status**: ✅ done
- **Boundary**: `infra/terraform/versions.tf`, `infra/terraform/providers.tf`, `infra/terraform/backend.tf`, `infra/terraform/variables.tf`, `infra/terraform/main.tf`, `infra/terraform/outputs.tf`, `infra/terraform/.gitignore`, `infra/terraform/README.md`
- **Depends**: —
- **Accept**:
  ```bash
  test -f infra/terraform/versions.tf \
    && test -f infra/terraform/providers.tf \
    && test -f infra/terraform/backend.tf \
    && test -f infra/terraform/variables.tf \
    && test -f infra/terraform/main.tf \
    && test -f infra/terraform/outputs.tf \
    && test -f infra/terraform/.gitignore \
    && test -f infra/terraform/README.md \
    && grep -q 'required_version.*>= 1.9' infra/terraform/versions.tf \
    && grep -q '~> 5.0' infra/terraform/versions.tf \
    && grep -q 'google-beta' infra/terraform/versions.tf \
    && grep -q 'backend "gcs"' infra/terraform/backend.tf \
    && ! grep -q 'bucket *= *"autointel-tf-state"' infra/terraform/backend.tf \
    && grep -q 'default *= *"europe-west4"' infra/terraform/variables.tf \
    && grep -q 'local\|staging\|production' infra/terraform/variables.tf \
    && grep -q 'autointel-tf-state' infra/terraform/README.md \
    && grep -q 'gsutil mb' infra/terraform/README.md \
    && grep -q 'versioning set on' infra/terraform/README.md \
    && grep -q 'workspace select' infra/terraform/README.md \
    && grep -q '\.terraform/' infra/terraform/.gitignore \
    && grep -q '\*\.tfstate' infra/terraform/.gitignore \
    && ! grep -q '^\.terraform\.lock\.hcl' infra/terraform/.gitignore
  ```
- **Description**:
  - Covers **REQ-1, REQ-2, REQ-3, REQ-8, REQ-9** (root files, GCS partial backend, three root variables with validation, .gitignore, README bootstrap).
  - `versions.tf`: `terraform { required_version = ">= 1.9" ... required_providers { google = { source = "hashicorp/google", version = "~> 5.0" }, google-beta = { source = "hashicorp/google-beta", version = "~> 5.0" } } }`.
  - `providers.tf`: `provider "google" { project = var.project_id, region = var.region }` plus `google-beta` twin.
  - `backend.tf`: `terraform { backend "gcs" { prefix = "terraform/state" } }` — bucket omitted on purpose (partial config); comment above explains supply-at-init-time.
  - `variables.tf`: `project_id` (string, no default, description), `region` (string, default `"europe-west4"`, description), `environment` (string, `validation { condition = contains(["local","staging","production"], var.environment) ... }`).
  - `main.tf`: write as an **empty file with a `# TODO: module composition wired in T07` comment** — real `module` blocks land in T07. This unblocks `terraform validate` for T02–T06 in isolation.
  - `outputs.tf`: empty file with a header comment explaining outputs are re-exported from modules in T07.
  - `.gitignore`: ignore `.terraform/`, `*.tfstate`, `*.tfstate.backup`, `*.tfplan`, `crash.log`. Include a comment `# .terraform.lock.hcl is intentionally committed — do not ignore`.
  - `README.md` sections (in order): **Purpose** (links ADR-0015, ADR-0010); **Bootstrap** (`gsutil mb -p <project-id> -l europe-west4 gs://autointel-tf-state && gsutil versioning set on gs://autointel-tf-state`); **Required env / auth** (`GOOGLE_APPLICATION_CREDENTIALS` or `gcloud auth application-default login`; optional `TF_BACKEND_BUCKET`); **Init** (`terraform init -backend-config="bucket=autointel-tf-state"`); **Workspace select** (`terraform workspace select local|staging|production` with `new` fallback on first use — noted as human-only); **Plan / apply** (`-var` flags); **Acceptance** (the exact `fmt -check -recursive` + `validate` commands per REQ-7); **Execution policy** (bold: "No agent may run `terraform init|plan|apply|destroy|workspace new`; all lifecycle commands are human-gated per REQ-10"); **Future** (note `{project-id}-tf-state` naming if staging/prod projects split).
  - **Do NOT** run `terraform init`, `fmt`, or `validate` — structural checks only.

## T02 — Networking module skeleton

- **Status**: ✅ done
- **Boundary**: `infra/terraform/modules/networking/variables.tf`, `infra/terraform/modules/networking/main.tf`, `infra/terraform/modules/networking/outputs.tf`
- **Depends**: T01
- **Accept**:
  ```bash
  test -f infra/terraform/modules/networking/variables.tf \
    && test -f infra/terraform/modules/networking/main.tf \
    && test -f infra/terraform/modules/networking/outputs.tf \
    && grep -q 'variable "project_id"' infra/terraform/modules/networking/variables.tf \
    && grep -q 'variable "region"' infra/terraform/modules/networking/variables.tf \
    && grep -q 'variable "environment"' infra/terraform/modules/networking/variables.tf \
    && grep -q 'output "vpc_id"' infra/terraform/modules/networking/outputs.tf \
    && grep -q 'output "subnet_id"' infra/terraform/modules/networking/outputs.tf \
    && grep -q 'output "vpc_connector_id"' infra/terraform/modules/networking/outputs.tf \
    && grep -q 'output "vpc_connector_name"' infra/terraform/modules/networking/outputs.tf
  ```
- **Description**:
  - Covers part of **REQ-5** (networking module triple + VPC/connector outputs).
  - `variables.tf`: declare `project_id`, `region`, `environment`, optional `vpc_name` (string, default `null`).
  - `main.tf`: `locals {}` block plus commented TODO placeholders for `google_compute_network`, `google_compute_subnetwork`, `google_vpc_access_connector`. No active `resource` blocks.
  - `outputs.tf`: four string outputs — `vpc_id`, `subnet_id`, `vpc_connector_id`, `vpc_connector_name` — each with `value = null` and a description explaining the placeholder. These are consumed by cloud-run, cloud-sql, and gce-worker in T07.
  - Do NOT touch other modules or the root.

## T03 — Cloud SQL module skeleton (private-IP-only)

- **Status**: ✅ done
- **Boundary**: `infra/terraform/modules/cloud-sql/variables.tf`, `infra/terraform/modules/cloud-sql/main.tf`, `infra/terraform/modules/cloud-sql/outputs.tf`
- **Depends**: T01
- **Accept**:
  ```bash
  test -f infra/terraform/modules/cloud-sql/variables.tf \
    && test -f infra/terraform/modules/cloud-sql/main.tf \
    && test -f infra/terraform/modules/cloud-sql/outputs.tf \
    && grep -q 'variable "private_ip_only"' infra/terraform/modules/cloud-sql/variables.tf \
    && grep -q 'default *= *true' infra/terraform/modules/cloud-sql/variables.tf \
    && grep -q 'variable "backup_config"' infra/terraform/modules/cloud-sql/variables.tf \
    && grep -q 'variable "vpc_id"' infra/terraform/modules/cloud-sql/variables.tf \
    && ! grep -qi 'public_ip\|authorized_network' infra/terraform/modules/cloud-sql/variables.tf \
    && grep -q 'output "connection_name"' infra/terraform/modules/cloud-sql/outputs.tf \
    && grep -q 'sensitive *= *true' infra/terraform/modules/cloud-sql/outputs.tf \
    && ! grep -E 'password\s*=\s*"' infra/terraform/modules/cloud-sql/main.tf infra/terraform/modules/cloud-sql/variables.tf infra/terraform/modules/cloud-sql/outputs.tf
  ```
- **Description**:
  - Covers part of **REQ-5** (cloud-sql module triple, private-IP toggle default true, backup config input, no public-IP inputs) and **REQ-6** (no plaintext passwords, sensitive outputs).
  - `variables.tf`: `project_id`, `region`, `environment`, `vpc_id` (string), `private_ip_only` (bool, default `true`, description notes that public-IP is rejected per spec), `backup_config` (object `{ enabled = bool, start_time = string, point_in_time_recovery_enabled = bool }`, sensible defaults).
  - **Forbidden**: any variable whose name matches `public_ip`, `authorized_network*`, `authorized_networks` — negative grep in Accept enforces this.
  - `main.tf`: commented `google_sql_database_instance` placeholder referencing `var.private_ip_only` to illustrate future wiring; zero active resources.
  - `outputs.tf`: `connection_name` (sensitive), `instance_name`, `private_ip_address` (sensitive). Each `value = null` with descriptive comment.
  - No password literals anywhere.

## T04 — Secrets module skeleton (Secret Manager stub)

- **Status**: ✅ done
- **Boundary**: `infra/terraform/modules/secrets/variables.tf`, `infra/terraform/modules/secrets/main.tf`, `infra/terraform/modules/secrets/outputs.tf`
- **Depends**: T01
- **Accept**:
  ```bash
  test -f infra/terraform/modules/secrets/variables.tf \
    && test -f infra/terraform/modules/secrets/main.tf \
    && test -f infra/terraform/modules/secrets/outputs.tf \
    && grep -q 'variable "secret_names"' infra/terraform/modules/secrets/variables.tf \
    && grep -q 'default *= *\[\]' infra/terraform/modules/secrets/variables.tf \
    && grep -q 'list(string)' infra/terraform/modules/secrets/variables.tf \
    && grep -q 'output "secret_ids"' infra/terraform/modules/secrets/outputs.tf \
    && grep -q 'sensitive *= *true' infra/terraform/modules/secrets/outputs.tf \
    && ! grep -iE '(api_key|password|token)\s*=\s*"[^"]' infra/terraform/modules/secrets/main.tf infra/terraform/modules/secrets/variables.tf infra/terraform/modules/secrets/outputs.tf
  ```
- **Description**:
  - Covers part of **REQ-5** (secrets module triple, list-of-names default `[]`, zero resources when empty) and **REQ-6** (no embedded secret literals).
  - `variables.tf`: `project_id` (string), `secret_names` (list(string), default `[]`, description references ADR-0016).
  - `main.tf`: commented `google_secret_manager_secret` with `for_each = toset(var.secret_names)`; empty list → zero resources. Keep commented for now so the skeleton has no active resources.
  - `outputs.tf`: `secret_ids` (map(string), `value = {}`, sensitive=true, description notes map keyed by secret name).
  - Negative grep enforces no `api_key = "…"`, `password = "…"`, `token = "…"` literals.

## T05 — Cloud Run module skeleton

- **Status**: ✅ done
- **Boundary**: `infra/terraform/modules/cloud-run/variables.tf`, `infra/terraform/modules/cloud-run/main.tf`, `infra/terraform/modules/cloud-run/outputs.tf`
- **Depends**: T01
- **Accept**:
  ```bash
  test -f infra/terraform/modules/cloud-run/variables.tf \
    && test -f infra/terraform/modules/cloud-run/main.tf \
    && test -f infra/terraform/modules/cloud-run/outputs.tf \
    && grep -q 'variable "image"' infra/terraform/modules/cloud-run/variables.tf \
    && grep -q 'variable "env_vars"' infra/terraform/modules/cloud-run/variables.tf \
    && grep -q 'variable "secret_refs"' infra/terraform/modules/cloud-run/variables.tf \
    && grep -q 'variable "vpc_connector_id"' infra/terraform/modules/cloud-run/variables.tf \
    && grep -q 'variable "cloudsql_connection_name"' infra/terraform/modules/cloud-run/variables.tf \
    && grep -q 'map(string)' infra/terraform/modules/cloud-run/variables.tf \
    && grep -q 'output "service_url"' infra/terraform/modules/cloud-run/outputs.tf \
    && grep -q 'output "service_account_email"' infra/terraform/modules/cloud-run/outputs.tf
  ```
- **Description**:
  - Covers part of **REQ-5** (cloud-run module triple with `image`, `env_vars` (map), `secret_refs` (map) inputs).
  - `variables.tf`: `project_id`, `region`, `environment`, `image` (string, required), `env_vars` (map(string), default `{}`), `secret_refs` (map(string), default `{}`, description: map of env-var-name → secret-id), `vpc_connector_id` (string), `cloudsql_connection_name` (string).
  - `main.tf`: commented `google_cloud_run_v2_service` placeholder referencing all inputs for documentation; zero active resources.
  - `outputs.tf`: `service_url` (string, description), `service_account_email` (string).
  - Do not touch other modules or the root.

## T06 — GCE worker module skeleton (startup-script placeholder)

- **Status**: ✅ done
- **Boundary**: `infra/terraform/modules/gce-worker/variables.tf`, `infra/terraform/modules/gce-worker/main.tf`, `infra/terraform/modules/gce-worker/outputs.tf`
- **Depends**: T01
- **Accept**:
  ```bash
  test -f infra/terraform/modules/gce-worker/variables.tf \
    && test -f infra/terraform/modules/gce-worker/main.tf \
    && test -f infra/terraform/modules/gce-worker/outputs.tf \
    && grep -q 'variable "machine_type"' infra/terraform/modules/gce-worker/variables.tf \
    && grep -q 'variable "startup_script"' infra/terraform/modules/gce-worker/variables.tf \
    && grep -q 'variable "subnet_id"' infra/terraform/modules/gce-worker/variables.tf \
    && grep -q 'variable "cloudsql_connection_name"' infra/terraform/modules/gce-worker/variables.tf \
    && grep -qE 'startup_script|TODO' infra/terraform/modules/gce-worker/main.tf \
    && grep -q 'output "instance_name"' infra/terraform/modules/gce-worker/outputs.tf \
    && grep -q 'output "service_account_email"' infra/terraform/modules/gce-worker/outputs.tf
  ```
- **Description**:
  - Covers part of **REQ-5** (gce-worker triple + startup_script placeholder).
  - `variables.tf`: `project_id`, `region`, `zone` (string, default `"europe-west4-a"`), `environment`, `machine_type` (string, default `"e2-small"`), `subnet_id` (string), `startup_script` (string, default `""`), `cloudsql_connection_name` (string).
  - `main.tf`: commented `google_compute_instance` placeholder with a visible `# TODO: startup_script will run Celery+Redis bootstrap` comment; zero active resources; reference `var.startup_script` inside the comment.
  - `outputs.tf`: `instance_name`, `instance_zone`, `service_account_email` — `value = null` with description.
  - Do not touch other modules or the root.

## T07 — Wire modules in root main.tf + outputs.tf; enforce zero-plaintext-secrets sweep

- **Status**: ✅ done
- **Boundary**: `infra/terraform/main.tf`, `infra/terraform/outputs.tf`
- **Depends**: T01, T02, T03, T04, T05, T06
- **Accept**:
  ```bash
  # Exactly five module blocks, all five module names present:
  [ "$(grep -cE '^\s*module\s+"(networking|cloud-sql|secrets|cloud-run|gce-worker)"' infra/terraform/main.tf)" = "5" ] \
    && grep -q 'module "networking"' infra/terraform/main.tf \
    && grep -q 'module "cloud-sql"' infra/terraform/main.tf \
    && grep -q 'module "secrets"' infra/terraform/main.tf \
    && grep -q 'module "cloud-run"' infra/terraform/main.tf \
    && grep -q 'module "gce-worker"' infra/terraform/main.tf \
    && grep -q 'module.networking.vpc_connector_id' infra/terraform/main.tf \
    && grep -qE 'module\.cloud-sql\.connection_name|module\.cloud_sql\.connection_name' infra/terraform/main.tf \
    && grep -q 'module.secrets.secret_ids' infra/terraform/main.tf \
    && grep -q 'source *= *"./modules/networking"' infra/terraform/main.tf \
    && grep -q 'source *= *"./modules/cloud-sql"' infra/terraform/main.tf \
    && grep -q 'source *= *"./modules/secrets"' infra/terraform/main.tf \
    && grep -q 'source *= *"./modules/cloud-run"' infra/terraform/main.tf \
    && grep -q 'source *= *"./modules/gce-worker"' infra/terraform/main.tf \
    && ! grep -RE 'password\s*=\s*"[^"]' infra/terraform/ \
    && ! grep -R 'BEGIN PRIVATE KEY' infra/terraform/
  ```
- **Description**:
  - Covers **REQ-4** (compose all five modules, inter-module deps as output→input refs not literals) and **REQ-6** sweep (no plaintext passwords, no PEM keys anywhere in tree).
  - `main.tf`: five `module` blocks with `source = "./modules/<name>"`.
    - `networking` — `project_id`, `region`, `environment` wired from root vars.
    - `cloud-sql` — same root vars + `vpc_id = module.networking.vpc_id`.
    - `secrets` — `project_id` + `secret_names = []` (populated by a later spec).
    - `cloud-run` — `project_id`, `region`, `environment`, `image = var.cloud_run_image` (add this variable back into `variables.tf` in this task's scope? **No — variables.tf is frozen after T01.** Instead, pass a literal placeholder `"gcr.io/cloudrun/hello"` with a `# TODO: replace in cloud-run spec` comment), `env_vars = {}`, `secret_refs = {}`, `vpc_connector_id = module.networking.vpc_connector_id`, `cloudsql_connection_name = module.cloud-sql.connection_name`.
    - `gce-worker` — `project_id`, `region`, `zone = "europe-west4-a"`, `environment`, `subnet_id = module.networking.subnet_id`, `startup_script = ""`, `cloudsql_connection_name = module.cloud-sql.connection_name`.
  - `outputs.tf`: re-export a minimum safe set — e.g., `cloud_run_url = module.cloud-run.service_url` and `gce_worker_instance_name = module.gce-worker.instance_name`. Add `sensitive = true` to any output that propagates a connection string (none in the minimal set, but enforce the pattern for future additions).
  - Reminder: module names in HCL use underscores for reference (`module.cloud_sql`), but the block label can be `"cloud-sql"`. Prefer consistency — either rename to `cloud_sql` / `gce_worker` / `cloud_run` (underscores for HCL identifier cleanliness) or use quoted string references. The Accept grep tolerates either spelling via the alternation.
  - Do NOT modify any files under `infra/terraform/modules/**` — that's scope creep. If a module output name needs to change, defer to a follow-up task.
  - Do NOT run terraform commands.

## T08 — Final structural sweep + human handoff note

- **Status**: ✅ done
- **Boundary**: `infra/terraform/README.md`, `docs/specs/terraform-scaffold/notes.md`
- **Depends**: T01, T02, T03, T04, T05, T06, T07
- **Accept**:
  ```bash
  # All 6 root files + 15 module files (5 modules × 3) = 21 .tf files, plus .gitignore + README:
  [ "$(find infra/terraform -type f -name '*.tf' | wc -l | tr -d ' ')" = "21" ] \
    && test -f infra/terraform/.gitignore \
    && test -f infra/terraform/README.md \
    && test -f docs/specs/terraform-scaffold/notes.md \
    && grep -q 'terraform fmt -check -recursive' infra/terraform/README.md \
    && grep -q 'terraform validate' infra/terraform/README.md \
    && grep -q 'No agent may run' infra/terraform/README.md \
    && grep -q 'human-gated' docs/specs/terraform-scaffold/notes.md \
    && ! grep -RE 'password\s*=\s*"[^"]' infra/terraform/ \
    && ! grep -R 'BEGIN PRIVATE KEY' infra/terraform/ \
    && ! grep -R 'BEGIN RSA PRIVATE KEY' infra/terraform/
  ```
- **Description**:
  - Covers **REQ-7** (README documents the acceptance commands), **REQ-10** (no agent-run terraform commands; recorded in notes), and the end-to-end integration check across all 10 REQs.
  - Verify via the `find` count that exactly 21 `.tf` files exist (6 root + 3 × 5 modules); if the count differs, the implementer must identify the mismatch (extra or missing file) and open a fix task rather than patch silently.
  - Append to `infra/terraform/README.md`:
    - Explicit section **"Acceptance (human-run only)"** listing the two commands:
      - `cd infra/terraform && terraform fmt -check -recursive .`
      - `cd infra/terraform && terraform init -backend=false && terraform validate`
    - One-liner: "No agent may run `terraform init|plan|apply|destroy|workspace new` — see REQ-10."
  - Create `docs/specs/terraform-scaffold/notes.md` with a "Handoff to human" section listing:
    1. Exact `gsutil` commands to bootstrap the bucket (copy-paste from REQ-9).
    2. Exact `terraform fmt -check -recursive` + `terraform validate` commands for spec acceptance.
    3. Reminder that both are human-gated; expected exit code 0; report results back into `docs/progress.md`.
  - Perform one final tree-wide negative grep for `password = "..."`, `BEGIN PRIVATE KEY`, `BEGIN RSA PRIVATE KEY` to close **REQ-6**.
  - **Do NOT run `terraform fmt`, `terraform validate`, `terraform init`** — this is the task where the agent explicitly hands off to the human.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- Created `modules/cloud-run/{variables,main,outputs}.tf` with zero active resources, matching the style of T02–T04 (commented `google_cloud_run_v2_service.backend` block + `locals` placeholder referencing every input).
- Variable contract matches spec: `image` (required), `env_vars` / `secret_refs` as `map(string)` with `default = {}`, plus `vpc_connector_id` and `cloudsql_connection_name` for inter-module wiring in T07.
- Commented resource block documents the `dynamic "env"` pattern for both plain and `secret_key_ref` sources, so the bootstrap spec can un-comment without redesign; `value_source.secret_key_ref` is the only path to Secret Manager (REQ-6 — no plaintext).
- Accept grep all-pass on first attempt; no terraform binary invoked.

### T06 notes

- Created `modules/gce-worker/{variables,main,outputs}.tf` matching the skeleton style of T02–T05 (commented `google_compute_instance` + SA blocks, `locals` placeholder referencing every input, zero active resources).
- Variable contract matches spec: `machine_type` (default `"e2-small"`), `zone` (default `"europe-west4-a"`), `startup_script` (default `""`), plus `subnet_id` / `cloudsql_connection_name` for inter-module wiring in T07.
- Commented resource includes the required `# TODO: startup_script will run Celery+Redis bootstrap` marker and references `var.startup_script` in metadata; no public IP (no `access_config`) documented to steer future wiring toward Cloud NAT.
- Accept grep all-pass on first attempt; no terraform binary invoked.

### T07 notes

- (empty)

### T08 notes

- (empty)
