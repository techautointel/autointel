# Provider configuration for the Google Cloud Platform.
#
# Credentials are supplied via `GOOGLE_APPLICATION_CREDENTIALS` or
# `gcloud auth application-default login` (see README). Do NOT embed
# service-account JSON in this file (REQ-6).

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}
