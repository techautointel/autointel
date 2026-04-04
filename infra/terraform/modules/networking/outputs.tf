# Networking module — outputs.
#
# Each output is a string wired to null while the module is an empty
# skeleton. Downstream modules (cloud-run, cloud-sql, gce-worker) consume
# these via module.networking.<name> in the root composition (T07).
# When the real resources land in a follow-up spec, `value = null` will
# be replaced with references to the corresponding resource attributes
# (e.g. google_compute_network.vpc.id).

output "vpc_id" {
  description = "Self-link / ID of the VPC network. Null while the module is an empty scaffold; populated when google_compute_network.vpc is defined."
  value       = null
}

output "subnet_id" {
  description = "Self-link / ID of the regional subnet used by GCE workers. Null while the module is an empty scaffold."
  value       = null
}

output "vpc_connector_id" {
  description = "ID of the Serverless VPC Access Connector (consumed by Cloud Run for private-IP Cloud SQL access). Null while the module is an empty scaffold."
  value       = null
}

output "vpc_connector_name" {
  description = "Name of the Serverless VPC Access Connector. Null while the module is an empty scaffold."
  value       = null
}
