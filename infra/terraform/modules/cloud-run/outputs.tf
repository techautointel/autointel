# Cloud Run module — outputs.
#
# Each output is wired to null while the module is an empty skeleton.
# The root composition (T07) re-exports `service_url` so operators can
# reach the deployed backend, and `service_account_email` so IAM bindings
# in other modules (e.g. Secret Manager accessor role) can grant least-
# privilege access to Cloud Run at a known principal.
# When the real resources land in a follow-up spec, `value = null` will
# be replaced with references to the corresponding resource attributes
# (e.g. google_cloud_run_v2_service.backend.uri).

output "service_url" {
  description = "HTTPS URL of the deployed Cloud Run service. Null while the module is an empty scaffold; populated when google_cloud_run_v2_service.backend is defined."
  value       = null
}

output "service_account_email" {
  description = "Email of the runtime service account attached to the Cloud Run service. Consumers use this to grant Secret Manager accessor and Cloud SQL client roles at a known principal."
  value       = null
}
