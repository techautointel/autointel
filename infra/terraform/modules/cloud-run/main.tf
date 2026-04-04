# modules/cloud-run/main.tf
#
# Skeleton module - NO active resources yet. Real resource wiring lands
# in a follow-up `cloud-run-bootstrap` spec; this file intentionally
# contains only commented placeholders so `terraform validate` passes
# while the infra graph (networking -> cloud-sql -> cloud-run) is
# scaffolded.
#
# Planned resources (to be un-commented in the bootstrap spec):
#
# resource "google_cloud_run_v2_service" "backend" {
#   project  = var.project_id
#   location = var.region
#   name     = "autointel-backend-${var.environment}"
#
#   template {
#     service_account = google_service_account.run_sa.email
#
#     vpc_access {
#       connector = var.vpc_connector_id
#       egress    = "PRIVATE_RANGES_ONLY"
#     }
#
#     volumes {
#       name = "cloudsql"
#       cloud_sql_instance {
#         instances = [var.cloudsql_connection_name]
#       }
#     }
#
#     containers {
#       image = var.image
#
#       # Plain env vars (non-secret) — map(string) input.
#       dynamic "env" {
#         for_each = var.env_vars
#         content {
#           name  = env.key
#           value = env.value
#         }
#       }
#
#       # Secret env vars — map(string) of env-name -> secret id. Values
#       # are projected from Secret Manager at runtime; NEVER stored in
#       # Terraform state as plaintext (see ADR-0016).
#       dynamic "env" {
#         for_each = var.secret_refs
#         content {
#           name = env.key
#           value_source {
#             secret_key_ref {
#               secret  = env.value
#               version = "latest"
#             }
#           }
#         }
#       }
#
#       volume_mounts {
#         name       = "cloudsql"
#         mount_path = "/cloudsql"
#       }
#     }
#   }
# }

locals {
  # Placeholder to keep this file non-empty and self-documenting while
  # the module is a skeleton. References the key inputs so readers can
  # see the intended wiring at a glance.
  service_name_planned       = "autointel-backend-${var.environment}"
  image_planned              = var.image
  env_vars_planned           = var.env_vars
  secret_refs_planned        = var.secret_refs
  vpc_connector_planned      = var.vpc_connector_id
  cloudsql_connection_plan   = var.cloudsql_connection_name
}
