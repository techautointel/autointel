# GCE worker module — single VM hosting Redis + Celery worker + Celery beat.
#
# Resources:
#   - google_service_account "worker" — runtime SA for the VM.
#   - google_project_iam_member — Vertex AI user (Celery tasks call Gemini),
#     Cloud SQL client (Auth Proxy fallback), Artifact Registry reader,
#     log writer.
#   - google_compute_instance "worker" — Debian 12 VM in the regional subnet,
#     no public IP, NAT egress via networking module's Cloud NAT, runtime
#     service account, startup script that bootstraps Docker + the three
#     containers.

locals {
  instance_name = "autointel-${var.environment}-worker"
  sa_id         = "autointel-${var.environment}-worker"

  startup_script = templatefile("${path.module}/startup.sh.tftpl", {
    project_id               = var.project_id
    image                    = var.image
    environment              = var.environment
    redis_password_secret_id = var.redis_password_secret_id
    artifact_region          = var.artifact_region
  })
}

resource "google_service_account" "worker" {
  project      = var.project_id
  account_id   = local.sa_id
  display_name = "AutoIntel Celery/Redis worker (${var.environment})"
}

resource "google_project_iam_member" "worker_aiplatform" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_project_iam_member" "worker_cloudsql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_project_iam_member" "worker_artifacts" {
  project = var.project_id
  role    = "roles/artifactregistry.reader"
  member  = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_project_iam_member" "worker_logwriter" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_compute_instance" "worker" {
  project      = var.project_id
  zone         = var.zone
  name         = local.instance_name
  machine_type = var.machine_type

  tags = ["autointel-worker"]

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-12"
      size  = 30
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = var.subnet_id
    # No access_config{} — VM has no public IP. Egress via Cloud NAT.
  }

  service_account {
    email  = google_service_account.worker.email
    scopes = ["cloud-platform"]
  }

  metadata = {
    enable-oslogin         = "TRUE"
    google-logging-enabled = "true"
  }

  metadata_startup_script = local.startup_script

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  # Allow stop-start cycles for instance type / metadata changes without
  # forced replacement.
  allow_stopping_for_update = true
}
