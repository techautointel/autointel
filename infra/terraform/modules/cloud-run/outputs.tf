output "service_url" {
  description = "HTTPS URL of the deployed Cloud Run service."
  value       = google_cloud_run_v2_service.backend.uri
}

output "service_account_email" {
  description = "Email of the runtime service account attached to Cloud Run."
  value       = google_service_account.backend.email
}

output "service_name" {
  description = "Short name of the Cloud Run service."
  value       = google_cloud_run_v2_service.backend.name
}
