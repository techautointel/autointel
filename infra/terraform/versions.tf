# Terraform + provider version constraints.
#
# Pessimistic provider pinning (`~> 5.0`) allows minor/patch updates while
# blocking major-version bumps. Exact provider checksums are additionally
# pinned via the committed `.terraform.lock.hcl` (created on first human
# `terraform init`). See ADR-0015 for rationale.

terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}
