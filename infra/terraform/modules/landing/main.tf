# Landing page Cloud Run service — static nginx container.
#
# No VPC connector, no Cloud SQL — pure static hosting. Public ingress.
# Scales to zero between visits; the cold start of a 5MB nginx image is
# negligible for a marketing surface.

locals {
  service_name = "autointel-${var.environment}-landing"
  sa_id        = "autointel-${var.environment}-landing"
}

resource "google_service_account" "landing" {
  project      = var.project_id
  account_id   = local.sa_id
  display_name = "AutoIntel landing page (${var.environment})"
}

resource "google_project_iam_member" "landing_logwriter" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.landing.email}"
}

resource "google_cloud_run_v2_service" "landing" {
  project  = var.project_id
  name     = local.service_name
  location = var.region

  ingress = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.landing.email
    timeout         = "60s"

    scaling {
      # Always-warm. nginx is featherweight so the cost is small,
      # but min=1 still removes the connection-init blip on first hit.
      min_instance_count = 1
      max_instance_count = 3
    }

    containers {
      image = var.image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi" # Cloud Run minimum when cpu_idle=false
        }
        # cpu_idle=false → no throttling between requests; nginx's CPU is
        # negligible anyway, so the cost delta is tiny.
        cpu_idle = false
      }

      startup_probe {
        initial_delay_seconds = 2
        timeout_seconds       = 3
        period_seconds        = 5
        failure_threshold     = 6
        tcp_socket {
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
  project  = google_cloud_run_v2_service.landing.project
  location = google_cloud_run_v2_service.landing.location
  name     = google_cloud_run_v2_service.landing.name
  role     = "roles/run.invoker"
  members  = ["allUsers"]
}

# Custom domain mappings — apex (autointel.lt) + www. The mapping returns
# A/AAAA records for the apex (Hostinger needs them) and a CNAME for www.
resource "google_cloud_run_domain_mapping" "apex" {
  name     = "autointel.lt"
  location = var.region

  metadata {
    namespace = var.project_id
  }

  spec {
    route_name = google_cloud_run_v2_service.landing.name
  }
}

resource "google_cloud_run_domain_mapping" "www" {
  name     = "www.autointel.lt"
  location = var.region

  metadata {
    namespace = var.project_id
  }

  spec {
    route_name = google_cloud_run_v2_service.landing.name
  }
}
