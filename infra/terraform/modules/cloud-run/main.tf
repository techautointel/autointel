# Cloud Run module — backend FastAPI service.
#
# Resources:
#   - google_service_account "backend" — runtime SA. Granted Secret Manager
#     read by the secrets module, Vertex AI user for Gemini calls
#     (ADR-0024 / ADR-0029), and Cloud SQL client.
#   - google_cloud_run_v2_service "backend" — the FastAPI container.
#     Listens on 8080 (matches backend/Dockerfile EXPOSE), reaches Cloud SQL
#     and the worker-VM Redis through the Serverless VPC Access connector.
#   - google_cloud_run_v2_service_iam_binding "public" — allUsers → invoker
#     (the app handles auth at the application layer).

locals {
  service_name = "autointel-${var.environment}-backend"
  sa_id        = "autointel-${var.environment}-backend"
}

resource "google_service_account" "backend" {
  project      = var.project_id
  account_id   = local.sa_id
  display_name = "AutoIntel Cloud Run backend (${var.environment})"
}

resource "google_project_iam_member" "backend_aiplatform" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_project_iam_member" "backend_cloudsql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_project_iam_member" "backend_logwriter" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_cloud_run_v2_service" "backend" {
  project  = var.project_id
  name     = local.service_name
  location = var.region

  ingress = "INGRESS_TRAFFIC_ALL"

  template {
    service_account                  = google_service_account.backend.email
    timeout                          = "300s"
    max_instance_request_concurrency = 80

    scaling {
      # min=1 + cpu_idle=false below = always-warm instance with CPU
      # fully allocated; eliminates cold starts at the cost of one
      # vCPU billed 24/7. Bump max if you expect bursty traffic.
      min_instance_count = 1
      max_instance_count = 5
    }

    vpc_access {
      connector = var.vpc_connector_id
      egress    = "PRIVATE_RANGES_ONLY"
    }

    containers {
      image = var.image

      # Override CMD to use --workers 1 — Cloud Run scales horizontally,
      # so multi-worker per container just multiplies memory cost.
      args = ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "2Gi"
        }
        # cpu_idle=false keeps CPU fully allocated even between requests so
        # the FastAPI worker stays hot (no Python re-import / DB-pool
        # warm-up on the next request). Pair with scaling.min=1 above.
        cpu_idle = false
      }

      dynamic "env" {
        for_each = var.env_vars
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = var.secret_refs
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }

      startup_probe {
        initial_delay_seconds = 10
        timeout_seconds       = 5
        period_seconds        = 10
        failure_threshold     = 6
        tcp_socket {
          port = 8080
        }
      }

      liveness_probe {
        initial_delay_seconds = 30
        timeout_seconds       = 5
        period_seconds        = 30
        failure_threshold     = 3
        http_get {
          path = "/api/v1/utils/health-check/"
          port = 8080
        }
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }
}

resource "google_cloud_run_v2_service_iam_binding" "public" {
  project  = google_cloud_run_v2_service.backend.project
  location = google_cloud_run_v2_service.backend.location
  name     = google_cloud_run_v2_service.backend.name
  role     = "roles/run.invoker"
  members  = ["allUsers"]
}
