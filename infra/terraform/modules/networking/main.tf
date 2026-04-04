# Networking module — resource plan (skeleton only).
#
# This file is intentionally empty of active `resource` blocks during
# the terraform-scaffold phase. A follow-up spec will populate:
#
#   - google_compute_network        (the custom-mode VPC)
#   - google_compute_subnetwork     (regional subnet for GCE workers)
#   - google_vpc_access_connector   (Serverless VPC Connector used by
#                                    Cloud Run to reach Cloud SQL over
#                                    private IP per spec REQ-5 / ADR-0010)
#
# Keeping this module empty-but-valid lets `terraform validate` succeed
# on the scaffold while leaving real resource creation to a human-gated
# follow-up apply.

locals {
  # Placeholder — real name derivation lands with the resources above.
  # Uses vpc_name when provided, otherwise a convention based on environment.
  vpc_name_effective = var.vpc_name != null ? var.vpc_name : "autointel-${var.environment}-vpc"
}

# TODO(networking spec): define google_compute_network "vpc" here.
# TODO(networking spec): define google_compute_subnetwork "subnet" here.
# TODO(networking spec): define google_vpc_access_connector "connector" here.
