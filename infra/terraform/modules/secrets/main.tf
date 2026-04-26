# Secrets module — Secret Manager containers, initial versions, IAM.
#
# Creates one google_secret_manager_secret per (env_var_name, value) in
# `secret_versions`, plus an initial google_secret_manager_secret_version
# whose payload is the value. IAM is granted at the per-secret level so
# rotating one secret does not require re-applying the IAM for all of them.
#
# The naming function is the single source of truth for the convention
# encoded in backend/app/core/secrets.py:secret_name_for — change them
# together.

locals {
  # Keys are env-var names (e.g. DATABASE_URL) — non-sensitive. Strip the
  # sensitive marker so for_each can iterate. Values stay sensitive when
  # they flow into google_secret_manager_secret_version.secret_data.
  managed_keys = nonsensitive(toset(keys(var.secret_versions)))

  managed_ids = {
    for name in local.managed_keys :
    name => "autointel-${var.environment}-${replace(lower(name), "_", "-")}"
  }
  empty_ids = {
    for name in var.secret_names :
    name => "autointel-${var.environment}-${replace(lower(name), "_", "-")}"
  }
  all_ids = merge(local.managed_ids, local.empty_ids)

  # IAM bindings: cartesian product of secrets × accessor positions.
  # The KEY uses the array INDEX (statically known at plan time), not the
  # accessor email (known after apply), so for_each is plan-stable even
  # when accessor SA emails come from other modules.
  iam_bindings = {
    for pair in flatten([
      for name in keys(local.all_ids) : [
        for idx, member in var.accessor_members : {
          key    = "${name}__${idx}"
          name   = name
          member = member
        }
      ]
    ]) : pair.key => pair
  }
}

# Containers — one per declared secret (managed + empty).
resource "google_secret_manager_secret" "managed" {
  for_each = local.all_ids

  project   = var.project_id
  secret_id = each.value

  replication {
    auto {}
  }

  labels = {
    environment = var.environment
    managed_by  = "terraform"
  }
}

# Initial version for secrets whose value is computed at apply time.
resource "google_secret_manager_secret_version" "managed" {
  for_each = local.managed_keys

  secret      = google_secret_manager_secret.managed[each.value].id
  secret_data = var.secret_versions[each.value]
}

# Per-secret IAM binding — accessor SAs get secretAccessor on each secret.
resource "google_secret_manager_secret_iam_member" "accessor" {
  for_each = local.iam_bindings

  project   = var.project_id
  secret_id = google_secret_manager_secret.managed[each.value.name].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value.member
}
