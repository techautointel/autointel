# modules/gce-worker/main.tf
#
# Skeleton module - NO active resources yet. Real resource wiring lands
# in a follow-up `gce-worker-bootstrap` spec; this file intentionally
# contains only commented placeholders so `terraform validate` passes
# while the infra graph (networking -> cloud-sql -> gce-worker) is
# scaffolded.
#
# Planned resources (to be un-commented in the bootstrap spec):
#
# resource "google_service_account" "worker_sa" {
#   project      = var.project_id
#   account_id   = "autointel-worker-${var.environment}"
#   display_name = "Autointel Celery/Redis worker (${var.environment})"
# }
#
# resource "google_compute_instance" "worker" {
#   project      = var.project_id
#   zone         = var.zone
#   name         = "autointel-worker-${var.environment}"
#   machine_type = var.machine_type
#
#   boot_disk {
#     initialize_params {
#       image = "debian-cloud/debian-12"
#     }
#   }
#
#   network_interface {
#     subnetwork = var.subnet_id
#     # No access_config{} block — worker has no public IP; egress via
#     # Cloud NAT configured in module.networking.
#   }
#
#   service_account {
#     email  = google_service_account.worker_sa.email
#     scopes = ["cloud-platform"]
#   }
#
#   metadata = {
#     # TODO: startup_script will run Celery+Redis bootstrap (installs
#     # Docker, pulls worker image, launches Cloud SQL Auth Proxy against
#     # var.cloudsql_connection_name, then starts the compose stack).
#     startup-script = var.startup_script
#   }
# }

locals {
  # Placeholder to keep this file non-empty and self-documenting while
  # the module is a skeleton. References the key inputs so readers can
  # see the intended wiring at a glance.
  instance_name_planned    = "autointel-worker-${var.environment}"
  zone_planned             = var.zone
  machine_type_planned     = var.machine_type
  subnet_planned           = var.subnet_id
  startup_script_planned   = var.startup_script
  cloudsql_connection_plan = var.cloudsql_connection_name
}
