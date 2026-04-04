# Cloud Run module — input variables.
#
# This module will eventually own the Cloud Run v2 service that runs the
# FastAPI backend. For the scaffold phase (docs/specs/terraform-scaffold)
# the module declares its contract only; no google_cloud_run_v2_* resources
# exist yet. Inputs cover the full dependency graph so the root composition
# in T07 can wire this module against `networking`, `cloud-sql`, and
# `secrets` without revisiting variable shapes.

variable "project_id" {
  description = "GCP project ID that owns the Cloud Run service."
  type        = string
}

variable "region" {
  description = "GCP region for the Cloud Run service (defaults to europe-west4 at the root)."
  type        = string
}

variable "environment" {
  description = "Deployment environment name; must match the Terraform workspace (local, staging, production)."
  type        = string
}

variable "image" {
  description = "Fully-qualified container image for the Cloud Run service (e.g. gcr.io/<project>/backend:<tag>). Required."
  type        = string
}

variable "env_vars" {
  description = "Plain (non-secret) environment variables injected into the Cloud Run container. Never put secret values here — use `secret_refs` instead."
  type        = map(string)
  default     = {}
}

variable "secret_refs" {
  description = "Map of container env-var name -> Secret Manager secret id (short name). The module resolves each id through module.secrets.secret_ids at the root and projects the latest version into the container. No secret material crosses Terraform state in plaintext."
  type        = map(string)
  default     = {}
}

variable "vpc_connector_id" {
  description = "ID of the Serverless VPC Access Connector produced by module.networking. Required so Cloud Run can reach Cloud SQL over private IP."
  type        = string
}

variable "cloudsql_connection_name" {
  description = "Connection name emitted by module.cloud-sql (project:region:instance). Used by the Cloud SQL Auth Proxy sidecar / volume mount."
  type        = string
}
