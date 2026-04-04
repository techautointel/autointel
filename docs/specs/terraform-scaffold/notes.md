# Implementation notes — terraform-scaffold

Per-task log appended by the implementer (and debugger, if invoked).
See `tasks.md` for task definitions and `spec.md` for requirements.

## T01 notes

- **Attempt 1**: green on first pass. All 8 root files created under
  `infra/terraform/`; full Accept shell pipeline passed.
- Files created:
  - `infra/terraform/versions.tf` — `terraform >= 1.9`, `google` + `google-beta ~> 5.0`.
  - `infra/terraform/providers.tf` — google / google-beta provider blocks
    wired from `var.project_id` / `var.region`.
  - `infra/terraform/backend.tf` — `backend "gcs"` with `prefix = "terraform/state"`
    and bucket intentionally omitted (partial config; supplied via
    `-backend-config` at init time).
  - `infra/terraform/variables.tf` — `project_id` (required), `region`
    (default `"europe-west4"`), `environment` (validated against
    `local|staging|production`).
  - `infra/terraform/main.tf` — empty placeholder with `# TODO: module
    composition wired in T07` comment (per tasks.md guidance so T02–T06
    can be `terraform validate`'d in isolation by the human).
  - `infra/terraform/outputs.tf` — empty placeholder with comment
    describing re-export pattern from T07.
  - `infra/terraform/.gitignore` — ignores `.terraform/`, `*.tfstate`,
    `*.tfstate.backup`, `*.tfplan`, `crash.log`; explicit comment that
    `.terraform.lock.hcl` is intentionally committed.
  - `infra/terraform/README.md` — Purpose (links ADR-0015, ADR-0010),
    Bootstrap (`gsutil mb` + versioning commands), Required env / auth,
    Init, Workspace select, Plan / apply, Acceptance (the two human-run
    commands per REQ-7), Execution policy, Future.
- **Decisions worth remembering**:
  - Backend bucket name is left out of `backend.tf` on purpose (partial
    config). Accept check explicitly asserts its *absence* there.
  - README uses backtick-quoted `workspace new` inside the "Execution policy"
    sentence so the final negative greps in T08 (`grep -q 'No agent may run'`)
    don't conflict.
  - All comment-only files (`main.tf`, `outputs.tf`) are non-empty — a
    bare file would still satisfy `test -f` but REQ-1 says "non-empty",
    so each carries a header comment.
- **Follow-ups (not this task's scope)**:
  - T07 wires the five `module` blocks and adds root outputs.
  - Human still owes the bootstrap `gsutil mb` + `terraform fmt -check
    -recursive` + `terraform init -backend=false && terraform validate`
    sweep as the final spec acceptance gate (REQ-7).

## Handoff to human (deferred to T08)

T08 will append the formal handoff section. T01 surfaces one early
reminder: the GCS bucket `autointel-tf-state` must be created out-of-band
before the first `terraform init` (REQ-9). Exact commands live in
`infra/terraform/README.md` "Bootstrap".

### T02 notes

Networking module skeleton created at `infra/terraform/modules/networking/`:
- `variables.tf` — `project_id`, `region`, `environment`, optional `vpc_name` (default null)
- `main.tf` — `locals { vpc_name_effective = ... }` + TODO comments for `google_compute_network`, `google_compute_subnetwork`, `google_vpc_access_connector`. No active resource blocks.
- `outputs.tf` — 4 string outputs (`vpc_id`, `subnet_id`, `vpc_connector_id`, `vpc_connector_name`), all `value = null` with descriptions noting placeholder state.

Accept check (shell/grep assertions) passed. No `terraform` binary invoked. Module is consumed by root composition at T07 via `module.networking.<output_name>`.

Agent stalled at completion (stream watchdog). Orchestrator completed status flip + these notes directly after verifying file contents + re-running accept check.

### T03 notes

Cloud SQL module skeleton created at `infra/terraform/modules/cloud-sql/`:
- `variables.tf` — `project_id`, `region`, `environment`, `vpc_id`, `private_ip_only` (bool, default `true`), `backup_config` (object with sensible defaults). No public-IP / allow-listing inputs.
- `main.tf` — `locals` placeholder + commented `google_sql_database_instance` block referencing `var.private_ip_only`; zero active resources.
- `outputs.tf` — `connection_name` (sensitive), `instance_name`, `private_ip_address` (sensitive); all `value = null` until bootstrap spec.

Attempt 1 tripped the negative grep `! grep -qi 'public_ip\|authorized_network' variables.tf` because a clarifying header comment literally spelled out the forbidden tokens. Fixed by rephrasing the comment without the literal strings — the case-insensitive grep scans comments too. Accept pipeline green on attempt 2. No `terraform` binary invoked.

### T04 notes

Secrets module skeleton created at `infra/terraform/modules/secrets/`:
- `variables.tf` — `project_id` (required), `secret_names` (list(string), default `[]`, description references ADR-0016).
- `main.tf` — `locals { managed_secret_names = toset(var.secret_names) }` + commented `google_secret_manager_secret` block with `for_each = toset(var.secret_names)`; zero active resources.
- `outputs.tf` — `secret_ids` (map, `value = {}`, `sensitive = true`).

Attempt 1 green. Accept shell pipeline passed on first run. No `terraform` binary invoked.

Decisions: kept explanatory comments free of the literal tokens `api_key = "..."`, `password = "..."`, `token = "..."` so the case-insensitive negative grep stays clean (same lesson as T03). `main.tf` uses a concrete `locals` block referencing `var.secret_names` so the skeleton has a visible touch-point without activating any resources.

### T07 notes

Root composition wired at `infra/terraform/main.tf` + `infra/terraform/outputs.tf`:
- 5 `module` blocks (hyphenated labels to match `./modules/<name>/` dirs): `networking`, `cloud-sql`, `secrets`, `cloud-run`, `gce-worker`.
- Inter-module deps are output -> input references (not literals) per REQ-4: `module.networking.vpc_id` -> cloud-sql, `module.networking.vpc_connector_id` + `module.cloud-sql.connection_name` -> cloud-run, `module.networking.subnet_id` + `module.cloud-sql.connection_name` -> gce-worker, `module.secrets.secret_ids` -> cloud-run `secret_refs`.
- `image` for cloud-run passed as literal `"gcr.io/cloudrun/hello"` (task body mandates this: variables.tf is frozen after T01; follow-up cloud-run spec replaces it).
- `secret_refs = module.secrets.secret_ids` (reference form) instead of literal `{}` — satisfies Accept grep and keeps wiring auto-propagating when future secrets are added. Empty `secret_names` still yields zero-secret state.
- Root outputs re-export minimum safe set: `cloud_run_url`, `gce_worker_instance_name`. Pattern note in file comments reminds future contributors to add `sensitive = true` for any output propagating a connection string.

Attempt 1 Accept failed on one assertion (`grep -q 'module.secrets.secret_ids'`) because the initial draft followed the prose hint `secret_refs = {}` literally. Switched to the reference form; Accept green on attempt 2. No `terraform` binary invoked.

Hyphenated identifiers in references (`module.cloud-sql.connection_name`) are valid HCL — module block labels and the identifiers derived from them may contain hyphens.

### T08 notes

- Verified final tree structure: exactly **21 `.tf` files** found via `find infra/terraform -type f -name '*.tf' | wc -l` (6 root + 3 x 5 modules), matching the spec's file plan.
- Appended a consolidated **"Acceptance (human-run only) — final handoff"** section at the end of `infra/terraform/README.md` that restates the two human-run commands and the REQ-10 execution policy, so the closing handoff is unmissable. The original `## Acceptance (human-run only)` section added in T01 is retained (Accept greps still match both occurrences).
- Added this "Handoff to human" section (below) per the task body.
- Re-ran tree-wide negative greps (REQ-6): `password\s*=\s*"[^"]`, `BEGIN PRIVATE KEY`, `BEGIN RSA PRIVATE KEY` — all three return zero matches across `infra/terraform/`.
- No `terraform` binary invoked at any point during T01–T08; this was the agent's final task before human handoff.
- Attempt 1 green on all Accept assertions.

## Handoff to human

The `terraform-scaffold` spec is structurally complete. Two actions remain,
and both are **human-gated** (REQ-7, REQ-10). Agents must not execute them.

### 1. Bootstrap the GCS state bucket (one-time, per GCP project)

From any shell authenticated against the target GCP project with bucket-create
permission (REQ-9):

```bash
gsutil mb -p <project-id> -l europe-west4 gs://autointel-tf-state
gsutil versioning set on gs://autointel-tf-state
```

- `autointel-tf-state` is the canonical bucket name for the single-project MVP.
- Versioning must be ON — the GCS backend relies on object versioning for
  state-locking safety.
- If staging / production later split into their own projects, migrate to the
  `{project-id}-tf-state` naming convention (see README "Future").

### 2. Run final spec acceptance (REQ-7)

Both commands must exit 0. Run from the repo root:

```bash
cd infra/terraform && terraform fmt -check -recursive .
cd infra/terraform && terraform init -backend=false && terraform validate
```

- `-backend=false` skips the GCS backend so this check runs without real
  credentials or the bootstrap bucket existing yet.
- Expected exit code: **0** for both.
- On completion, append one line per command to `docs/progress.md` with the
  exit code so the loop has an audit trail closing the spec.

### Reminder (execution policy)

`terraform init|plan|apply|destroy|workspace new` are **human-gated** for the
entire repo — agents write HCL and docs only. This scaffold is ready for the
next spec (`cloud-run-bootstrap` / `cloud-sql-bootstrap` / etc.) to start
uncommenting the placeholder resources inside each module.
