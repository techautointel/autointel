output "service_url" {
  description = "Cloud Run-issued *.run.app URL of the landing service."
  value       = google_cloud_run_v2_service.landing.uri
}

output "service_name" {
  description = "Short name of the landing Cloud Run service."
  value       = google_cloud_run_v2_service.landing.name
}

output "service_account_email" {
  description = "Runtime SA email for the landing service."
  value       = google_service_account.landing.email
}

output "apex_dns_records" {
  description = "DNS records to set on the registrar so autointel.lt resolves to this service."
  value       = google_cloud_run_domain_mapping.apex.status[0].resource_records
}

output "www_dns_records" {
  description = "DNS records to set on the registrar so www.autointel.lt resolves to this service."
  value       = google_cloud_run_domain_mapping.www.status[0].resource_records
}
