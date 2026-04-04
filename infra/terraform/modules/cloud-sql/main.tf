# modules/cloud-sql/main.tf
#
# Skeleton module — NO active resources yet. Real resource wiring lands in
# a follow-up `cloud-sql-bootstrap` spec; this file intentionally contains
# only commented placeholders so `terraform validate` passes while the
# infra graph (networking -> cloud-sql -> cloud-run / gce-worker) is
# scaffolded.
#
# Planned resources (to be un-commented in the bootstrap spec):
#
# resource "google_sql_database_instance" "main" {
#   project          = var.project_id
#   name             = "autointel-${var.environment}"
#   region           = var.region
#   database_version = "POSTGRES_16"  # ADR-0001
#
#   settings {
#     tier = "db-custom-2-7680"
#
#     ip_configuration {
#       # private_ip_only = true -> drop public IP entirely.
#       ipv4_enabled    = var.private_ip_only ? false : true
#       private_network = var.vpc_id
#       # NOTE: no `authorized_networks` block — public surface is rejected
#       # by spec (private-IP-only posture).
#     }
#
#     backup_configuration {
#       enabled                        = var.backup_config.enabled
#       start_time                     = var.backup_config.start_time
#       point_in_time_recovery_enabled = var.backup_config.point_in_time_recovery_enabled
#     }
#   }
#
#   deletion_protection = var.environment == "production"
# }

locals {
  # Placeholder to keep this file non-empty and self-documenting while the
  # module is a skeleton. References var.private_ip_only so readers can see
  # the intended wiring at a glance.
  instance_name_planned = "autointel-${var.environment}"
  private_ip_only_flag  = var.private_ip_only
}
