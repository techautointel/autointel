# Root-level input variables.
#
# Environment selection is enforced in two places:
#  1. The `environment` validation block below rejects any value other than
#     `local`, `staging`, or `production`.
#  2. The human operator MUST also `terraform workspace select <environment>`
#     so state for the three environments never collides. See README.

variable "project_id" {
  type        = string
  description = "GCP project ID where all resources are provisioned. No default — must be supplied per-environment via `-var project_id=...`."
}

variable "region" {
  type        = string
  default     = "europe-west4"
  description = "GCP region for all regional resources. Defaulted per docs/scope.md."
}

variable "environment" {
  type        = string
  description = "Deployment environment. Must match the selected Terraform workspace. One of: local, staging, production."

  validation {
    condition     = contains(["local", "staging", "production"], var.environment)
    error_message = "environment must be one of: local, staging, production."
  }
}
