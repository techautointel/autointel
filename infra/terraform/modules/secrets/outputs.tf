# Secrets module — outputs.

output "secret_ids" {
  description = "Map of env-var-name -> short Secret Manager id (e.g. DATABASE_URL -> autointel-production-database-url). Consumed by Cloud Run's value_source.secret_key_ref.secret."
  value = {
    for name, secret in google_secret_manager_secret.managed :
    name => secret.secret_id
  }
  sensitive = true
}

output "secret_resource_names" {
  description = "Map of env-var-name -> full resource name (projects/<project>/secrets/<id>). Useful for gcloud / scripts."
  value = {
    for name, secret in google_secret_manager_secret.managed :
    name => secret.id
  }
  sensitive = true
}
