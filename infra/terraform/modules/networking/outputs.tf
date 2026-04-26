# Networking module — outputs consumed by cloud-sql, cloud-run, gce-worker.

output "vpc_id" {
  description = "Self-link of the custom-mode VPC."
  value       = google_compute_network.vpc.id
}

output "vpc_self_link" {
  description = "Self-link URL of the VPC (used by google_sql_database_instance.private_network)."
  value       = google_compute_network.vpc.self_link
}

output "subnet_id" {
  description = "Self-link of the regional subnet hosting the GCE worker VM."
  value       = google_compute_subnetwork.subnet.id
}

output "subnet_self_link" {
  description = "Self-link URL of the regional subnet."
  value       = google_compute_subnetwork.subnet.self_link
}

output "vpc_connector_id" {
  description = "ID of the Serverless VPC Access Connector (passed to Cloud Run vpc_access.connector)."
  value       = google_vpc_access_connector.connector.id
}

output "vpc_connector_name" {
  description = "Name of the Serverless VPC Access Connector."
  value       = google_vpc_access_connector.connector.name
}

output "private_services_connection" {
  description = "The service-networking connection — explicit dependency for any module that creates Cloud SQL private-IP instances."
  value       = google_service_networking_connection.private_vpc_connection.network
}
