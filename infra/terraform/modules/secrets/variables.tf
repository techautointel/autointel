# modules/secrets/variables.tf
#
# Inputs for the Secret Manager skeleton module. Per spec REQ-5 / REQ-6
# and ADR-0016, secret material is never embedded in Terraform — this
# module only provisions named Secret Manager entries; their versions
# (the actual secret values) are written out-of-band by humans or CI.
#
# When `secret_names = []` (the default) the module is a no-op and
# provisions zero resources, which keeps the skeleton validate-clean.

variable "project_id" {
  description = "GCP project ID that owns the Secret Manager secrets."
  type        = string
}

variable "secret_names" {
  description = "List of secret names to provision as Secret Manager entries. See ADR-0016 for naming conventions. Default is an empty list so the skeleton provisions nothing."
  type        = list(string)
  default     = []
}
