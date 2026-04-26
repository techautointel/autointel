# Root outputs.
#
# Sensitive values (DB connection strings, secret URLs) carry sensitive=true
# so plan output never leaks them. Plain operational values (Cloud Run URL,
# worker VM name) are visible.

output "cloud_run_url" {
  description = "HTTPS URL of the deployed Cloud Run backend service."
  value       = module.cloud-run.service_url
}

output "cloud_run_service_account" {
  description = "Email of the Cloud Run runtime service account."
  value       = module.cloud-run.service_account_email
}

output "gce_worker_instance_name" {
  description = "Name of the Celery/Redis worker VM instance."
  value       = module.gce-worker.instance_name
}

output "gce_worker_instance_zone" {
  description = "Zone of the worker VM."
  value       = module.gce-worker.instance_zone
}

output "gce_worker_private_ip" {
  description = "Private IP of the worker VM (Redis endpoint)."
  value       = module.gce-worker.instance_private_ip
}

output "gce_worker_service_account" {
  description = "Email of the worker VM service account."
  value       = module.gce-worker.service_account_email
}

output "cloudsql_instance_name" {
  description = "Short name of the Cloud SQL instance."
  value       = module.cloud-sql.instance_name
}

output "cloudsql_instance_connection_name" {
  description = "Cloud SQL connection name <project>:<region>:<instance> — feed to cloud-sql-proxy."
  value       = module.cloud-sql.connection_name
  sensitive   = true
}

output "cloudsql_database_name" {
  description = "Application database name on Cloud SQL."
  value       = module.cloud-sql.database_name
}

output "vpc_name" {
  description = "Name of the shared VPC."
  value       = module.networking.vpc_self_link
}

# Landing page outputs
output "landing_url" {
  description = "Cloud Run *.run.app URL of the landing service."
  value       = module.landing.service_url
}

output "landing_apex_dns" {
  description = "DNS records to set at the registrar for autointel.lt."
  value       = module.landing.apex_dns_records
}

output "landing_www_dns" {
  description = "DNS records to set at the registrar for www.autointel.lt."
  value       = module.landing.www_dns_records
}
