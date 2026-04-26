# GCE worker module — input variables.
#
# Hosts Redis 7 + Celery worker + Celery beat for the AutoIntel stack.
# Pulls the backend container image from Artifact Registry on boot,
# resolves secrets via Secret Manager using the VM's runtime service
# account, then starts three docker containers (redis, worker, beat).

variable "project_id" {
  description = "GCP project ID that owns the worker VM."
  type        = string
}

variable "region" {
  description = "GCP region for the worker VM."
  type        = string
}

variable "zone" {
  description = "GCP zone for the worker VM. Must belong to var.region."
  type        = string
  default     = "europe-west4-a"
}

variable "environment" {
  description = "Deployment environment slug."
  type        = string
}

variable "machine_type" {
  description = "Compute Engine machine type."
  type        = string
  default     = "e2-small"
}

variable "subnet_id" {
  description = "ID of the VPC subnetwork from module.networking."
  type        = string
}

variable "startup_script" {
  description = "(Deprecated input — kept for backward compatibility with the root module wiring. The module now generates its own startup script via templatefile() and ignores this value.)"
  type        = string
  default     = ""
}

variable "cloudsql_connection_name" {
  description = "Connection name from module.cloud-sql. Currently unused (the worker reaches Postgres over private IP), but kept for IAM ergonomics so a Cloud SQL Auth Proxy fallback works without re-plumbing."
  type        = string
}

variable "image" {
  description = "Fully-qualified backend container image (Artifact Registry URL)."
  type        = string
}

variable "redis_password_secret_id" {
  description = "Short Secret Manager id for the Redis password (e.g. autointel-production-redis-password). Fetched by the startup script."
  type        = string
}

variable "artifact_region" {
  description = "Artifact Registry region (e.g. europe-west4) — used to configure docker auth on the VM."
  type        = string
  default     = "europe-west4"
}
