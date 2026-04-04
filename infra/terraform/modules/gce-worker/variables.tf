# GCE worker module — input variables.
#
# This module will eventually own a single Compute Engine VM that hosts
# the background worker stack (Celery + Redis) alongside the Cloud Run
# backend. For the scaffold phase (docs/specs/terraform-scaffold) the
# module declares its contract only; no google_compute_* resources exist
# yet. Inputs cover the full dependency graph so the root composition in
# T07 can wire this module against `networking` and `cloud-sql` without
# revisiting variable shapes.

variable "project_id" {
  description = "GCP project ID that owns the worker VM."
  type        = string
}

variable "region" {
  description = "GCP region for the worker VM (defaults to europe-west4 at the root)."
  type        = string
}

variable "zone" {
  description = "GCP zone for the worker VM. Must belong to var.region; defaults to europe-west4-a."
  type        = string
  default     = "europe-west4-a"
}

variable "environment" {
  description = "Deployment environment name; must match the Terraform workspace (local, staging, production)."
  type        = string
}

variable "machine_type" {
  description = "Compute Engine machine type for the worker VM. Defaults to e2-small; bump in staging/production via root var overrides."
  type        = string
  default     = "e2-small"
}

variable "subnet_id" {
  description = "ID of the VPC subnetwork produced by module.networking. The worker VM attaches to this subnetwork and reaches Cloud SQL over private IP."
  type        = string
}

variable "startup_script" {
  description = "Bash startup script rendered into metadata.startup-script. In a follow-up spec this will install Docker + docker-compose and bring up the Celery/Redis stack. Empty string while the module is a scaffold."
  type        = string
  default     = ""
}

variable "cloudsql_connection_name" {
  description = "Connection name emitted by module.cloud-sql (project:region:instance). Consumed by the Cloud SQL Auth Proxy running on the VM so Celery tasks can reach Postgres over a local socket."
  type        = string
}
