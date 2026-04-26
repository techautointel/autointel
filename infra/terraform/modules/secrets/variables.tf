# Secrets module — inputs.
#
# This module provisions a Secret Manager entry (and its initial version)
# for each (env_var_name, value) pair in `secret_versions`, plus granular
# IAM bindings so the Cloud Run + GCE worker service accounts can read
# them at runtime. The naming convention `autointel-{env}-{kebab-name}`
# is implemented here exclusively (matches the runtime resolver in
# `backend/app/core/secrets.py`).

variable "project_id" {
  description = "GCP project ID that owns the Secret Manager secrets."
  type        = string
}

variable "environment" {
  description = "Deployment environment slug; folded into the secret name."
  type        = string
}

variable "secret_versions" {
  description = "Map of env-var-style secret name (e.g. DATABASE_URL) -> secret value. Each entry creates one google_secret_manager_secret + one initial google_secret_manager_secret_version. Marked sensitive end-to-end."
  type        = map(string)
  default     = {}
  sensitive   = true
}

variable "accessor_members" {
  description = "List of IAM members (e.g. serviceAccount:foo@project.iam.gserviceaccount.com) that should be granted roles/secretmanager.secretAccessor on every secret in this module."
  type        = list(string)
  default     = []
}

# The original skeleton input — kept for backward compatibility with the
# root composition's `module.secrets.secret_ids` reference even when only
# `secret_versions` is supplied. Empty default = no extra empty secrets.
variable "secret_names" {
  description = "Optional list of additional secret names to create as empty containers (no version). Use when a secret value will be written out-of-band by an operator. Default empty."
  type        = list(string)
  default     = []
}
