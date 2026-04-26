# Cloud SQL module — outputs consumed by cloud-run, secrets, and gce-worker.

output "connection_name" {
  description = "Cloud SQL connection name <project>:<region>:<instance>; passed to Cloud Run vpc_access + Cloud SQL Auth Proxy."
  value       = google_sql_database_instance.main.connection_name
  sensitive   = true
}

output "instance_name" {
  description = "Short name of the Cloud SQL instance."
  value       = google_sql_database_instance.main.name
}

output "private_ip_address" {
  description = "Private IP address of the Cloud SQL instance on the shared VPC."
  value       = google_sql_database_instance.main.private_ip_address
  sensitive   = true
}

output "database_name" {
  description = "Name of the application database."
  value       = google_sql_database.app.name
}

output "app_user" {
  description = "Application database user name."
  value       = google_sql_user.app.name
}

output "app_password" {
  description = "Auto-generated password for the application database user. Routed into Secret Manager by the secrets module — never written into a .tf file."
  value       = random_password.db_password.result
  sensitive   = true
}

output "database_url" {
  description = "Async DSN suitable for SQLAlchemy (asyncpg) — points at the private IP."
  value       = "postgresql+asyncpg://${google_sql_user.app.name}:${random_password.db_password.result}@${google_sql_database_instance.main.private_ip_address}:5432/${google_sql_database.app.name}"
  sensitive   = true
}
