output "instance_name" {
  description = "Name of the worker VM instance."
  value       = google_compute_instance.worker.name
}

output "instance_zone" {
  description = "Zone of the worker VM instance."
  value       = google_compute_instance.worker.zone
}

output "instance_private_ip" {
  description = "Private IP address of the worker VM (Redis endpoint for Cloud Run + worker)."
  value       = google_compute_instance.worker.network_interface[0].network_ip
}

output "service_account_email" {
  description = "Email of the runtime service account on the worker VM."
  value       = google_service_account.worker.email
}
