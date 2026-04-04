# modules/secrets/main.tf
#
# Skeleton module - NO active resources yet. Real resource wiring lands
# in a follow-up spec; this file intentionally contains only commented
# placeholders so `terraform validate` passes while the infra graph is
# scaffolded.
#
# The commented `for_each = toset(var.secret_names)` pattern below means
# that an empty `secret_names` list provisions zero resources once the
# block is un-commented - the skeleton stays valid either way.
#
# Planned resources (to be un-commented in the follow-up spec):
#
# resource "google_secret_manager_secret" "managed" {
#   for_each  = toset(var.secret_names)
#   project   = var.project_id
#   secret_id = each.value
#
#   replication {
#     auto {}
#   }
#
#   # NOTE: secret versions (the actual values) are NEVER written here.
#   # Humans / CI populate them via `gcloud secrets versions add` per
#   # ADR-0016.
# }

locals {
  # Placeholder to keep this file non-empty and self-documenting while
  # the module is a skeleton. References var.secret_names so readers can
  # see the intended wiring at a glance.
  managed_secret_names = toset(var.secret_names)
}
