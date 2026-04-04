# Networking module — input variables.
#
# This module will eventually own the VPC, subnet, and Serverless VPC
# Connector that Cloud Run uses to reach Cloud SQL over private IP.
# For the scaffold phase (see docs/specs/terraform-scaffold) the module
# declares its contract only; no google_compute_* resources exist yet.

variable "project_id" {
  description = "GCP project ID that owns the VPC, subnet, and VPC connector."
  type        = string
}

variable "region" {
  description = "GCP region for regional subnet and Serverless VPC Connector (defaults to europe-west4 at the root)."
  type        = string
}

variable "environment" {
  description = "Deployment environment name; must match the Terraform workspace (local, staging, production)."
  type        = string
}

variable "vpc_name" {
  description = "Optional override for the VPC name. When null, the module will derive a name from environment in a later spec."
  type        = string
  default     = null
}
