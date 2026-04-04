# GCE worker module — outputs.
#
# Each output is wired to null while the module is an empty skeleton.
# The root composition (T07) re-exports `instance_name` so operators can
# target the VM via gcloud, and `service_account_email` so IAM bindings
# in other modules (e.g. Secret Manager accessor / Cloud SQL client
# roles) can grant least-privilege access to the worker at a known
# principal. When the real resources land in a follow-up spec,
# `value = null` will be replaced with references to the corresponding
# resource attributes (e.g. google_compute_instance.worker.name).

output "instance_name" {
  description = "Name of the worker VM instance. Null while the module is an empty scaffold; populated when google_compute_instance.worker is defined."
  value       = null
}

output "instance_zone" {
  description = "Zone in which the worker VM is provisioned. Null while the module is an empty scaffold."
  value       = null
}

output "service_account_email" {
  description = "Email of the runtime service account attached to the worker VM. Consumers use this to grant Secret Manager accessor and Cloud SQL client roles at a known principal."
  value       = null
}
