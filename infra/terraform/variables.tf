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

variable "backend_image" {
  type        = string
  description = "Fully-qualified Artifact Registry URL for the backend container image (e.g. europe-west4-docker.pkg.dev/<project>/autointel/backend:<sha>)."
}

variable "frontend_url" {
  type        = string
  description = "Public URL where the frontend is hosted (used for CORS allow-list + FRONTEND_HOST env on the API)."
  default     = "http://localhost:5173"
}

variable "sentry_dsn" {
  type        = string
  description = "Sentry DSN to write into Secret Manager (empty string disables Sentry — leaves the secret with empty payload)."
  default     = ""
  sensitive   = true
}

variable "logfire_token" {
  type        = string
  description = "Logfire token to write into Secret Manager (empty string disables Logfire)."
  default     = ""
  sensitive   = true
}

variable "landing_image" {
  type        = string
  description = "Fully-qualified Artifact Registry URL for the landing-page nginx container."
}
