# modules/cloud-sql/variables.tf
#
# Inputs for the Cloud SQL (Postgres 16) module skeleton.
#
# Private-IP-only posture is mandated by spec REQ-5 and the resolved open
# question on DB network topology — Cloud Run reaches Cloud SQL via a
# Serverless VPC Connector on the shared VPC. Any form of publicly-routed
# access (or IP allow-listing) is explicitly rejected by spec; this
# module intentionally declares no such inputs (see negative grep in the
# task Accept check).

variable "project_id" {
  description = "GCP project ID that owns the Cloud SQL instance."
  type        = string
}

variable "region" {
  description = "GCP region for the Cloud SQL instance (defaults to europe-west4 at the root per docs/scope.md)."
  type        = string
}

variable "environment" {
  description = "Deployment environment: one of local | staging | production. Enforced at the root (variables.tf validation block)."
  type        = string
}

variable "vpc_id" {
  description = "ID of the shared VPC (module.networking.vpc_id) that the instance's private service access peering attaches to."
  type        = string
}

variable "private_ip_only" {
  description = "When true, the Cloud SQL instance exposes only a private IP reachable via the VPC connector. Public IP is rejected by spec; this flag is kept as an explicit toggle to make the posture self-documenting. Default: true."
  type        = bool
  default     = true
}

variable "backup_config" {
  description = "Backup and point-in-time-recovery configuration for the Cloud SQL instance."
  type = object({
    enabled                        = bool
    start_time                     = string
    point_in_time_recovery_enabled = bool
  })
  default = {
    enabled                        = true
    start_time                     = "02:00"
    point_in_time_recovery_enabled = true
  }
}
