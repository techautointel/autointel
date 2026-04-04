# Root outputs.
#
# Re-export a minimum safe set from the composed modules. Outputs that
# would reveal connection strings or credentials MUST carry
# `sensitive = true` per REQ-6 — the current minimal set does not include
# any such fields, but the pattern is enforced here for future additions.
# When adding e.g. `cloudsql_connection_name = module.cloud-sql.connection_name`
# in a later spec, mark that output `sensitive = true`.

output "cloud_run_url" {
  description = "HTTPS URL of the deployed Cloud Run backend service. Null while modules are skeletons; populated once google_cloud_run_v2_service.backend is defined."
  value       = module.cloud-run.service_url
}

output "gce_worker_instance_name" {
  description = "Name of the Celery/Redis worker VM instance. Null while modules are skeletons; populated once google_compute_instance.worker is defined."
  value       = module.gce-worker.instance_name
}
