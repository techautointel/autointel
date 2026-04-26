# Cloud SQL module — Postgres 16 instance, private IP only.
#
# Topology (per ADR-0001 + ADR-0010):
#   - google_sql_database_instance "main" (POSTGRES_16, private IP via PSA
#     peering on the shared VPC), no public IP.
#   - google_sql_database "app"          (one logical database).
#   - google_sql_user      "app"         (the app user; password generated
#     by random_password and surfaced through outputs marked sensitive —
#     consumed by the secrets module which writes it to Secret Manager).
#
# The PSA peering is created in the networking module
# (google_service_networking_connection.private_vpc_connection); this module
# does NOT recreate it. The instance depends_on the connection implicitly
# through `private_network = var.vpc_id` plus the explicit dependency on
# the networking module wired in the root composition.
#
# `private_ip_only = true` is the default and the only supported value for
# now — the spec rejects public IP. The variable is kept so the posture is
# self-documenting in module call sites.

locals {
  instance_name = "autointel-${var.environment}-pg"
  database_name = "autointel"
  app_user      = "autointel"
}

resource "random_password" "db_password" {
  length  = 32
  special = false # avoid shell-quoting headaches in Cloud Run env
}

resource "random_id" "instance_suffix" {
  # Cloud SQL instance names cannot be reused for ~7 days after deletion;
  # adding a short random suffix means a recreate-on-replace is always
  # possible. Stored in state so re-applies stay stable.
  byte_length = 2
}

resource "google_sql_database_instance" "main" {
  project          = var.project_id
  name             = "${local.instance_name}-${random_id.instance_suffix.hex}"
  region           = var.region
  database_version = "POSTGRES_16"

  deletion_protection = true

  settings {
    tier              = "db-custom-1-3840" # 1 vCPU, 3.75 GB — MVP-sized
    availability_type = "ZONAL"            # REGIONAL for HA — opt-in later
    disk_type         = "PD_SSD"
    disk_size         = 20
    disk_autoresize   = true

    ip_configuration {
      ipv4_enabled    = false # private IP only
      private_network = var.vpc_id
    }

    backup_configuration {
      enabled                        = var.backup_config.enabled
      start_time                     = var.backup_config.start_time
      point_in_time_recovery_enabled = var.backup_config.point_in_time_recovery_enabled
      transaction_log_retention_days = 7
      location                       = var.region
    }

    insights_config {
      query_insights_enabled  = true
      query_string_length     = 1024
      record_application_tags = false
      record_client_address   = false
    }

    maintenance_window {
      day          = 7 # Sunday
      hour         = 3 # 03:00 UTC
      update_track = "stable"
    }
  }
}

resource "google_sql_database" "app" {
  project  = var.project_id
  name     = local.database_name
  instance = google_sql_database_instance.main.name
}

resource "google_sql_user" "app" {
  project  = var.project_id
  name     = local.app_user
  instance = google_sql_database_instance.main.name
  password = random_password.db_password.result
}
