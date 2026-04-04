# modules/cloud-sql/outputs.tf
#
# Outputs consumed by cloud-run and gce-worker modules at root composition
# (T07). Values are `null` while the module is a skeleton; the real Cloud
# SQL instance resource (`google_sql_database_instance.main`) will populate
# them in the follow-up bootstrap spec.
#
# `connection_name` and `private_ip_address` are marked sensitive per
# spec REQ-6 — they encode network reachability details that should not
# leak into plaintext plan output.

output "connection_name" {
  description = "Cloud SQL instance connection name in the form <project>:<region>:<instance>. Consumed by Cloud Run (sidecar/socket) and GCE worker. Null while the module is a skeleton."
  value       = null
  sensitive   = true
}

output "instance_name" {
  description = "Short name of the Cloud SQL instance (e.g. autointel-staging). Null while the module is a skeleton."
  value       = null
}

output "private_ip_address" {
  description = "Private IP address assigned to the Cloud SQL instance on the shared VPC. Null while the module is a skeleton."
  value       = null
  sensitive   = true
}
