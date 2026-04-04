# modules/secrets/outputs.tf
#
# Outputs consumed by the cloud-run module at root composition (T07) to
# wire `secret_refs` (map of env-var-name -> Secret Manager secret id).
# Value is `{}` while the module is a skeleton; the real
# `google_secret_manager_secret.managed` for_each will populate the map
# keyed by secret name in the follow-up spec.
#
# Marked sensitive per spec REQ-6 - secret IDs should not leak into
# plaintext plan output even though they are not the secret values
# themselves.

output "secret_ids" {
  description = "Map of secret name -> Secret Manager secret resource id, keyed by the values supplied in var.secret_names. Empty map while the module is a skeleton."
  value       = {}
  sensitive   = true
}
