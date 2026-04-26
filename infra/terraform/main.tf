# Root composition.
#
# Wires networking → cloud-sql → secrets → cloud-run → gce-worker into a
# single deploy. Inter-module dependencies are expressed as output→input
# references so Terraform's graph resolver infers the correct apply order.
#
# REDIS_URL is NOT created inside the secrets module because its value
# depends on the worker VM's private IP (created in the gce-worker module,
# which itself depends on the REDIS_PASSWORD secret existing). The split
# is: secrets module owns the "static" secrets (everything except
# REDIS_URL); a root-level google_secret_manager_secret_version creates
# REDIS_URL once the VM exists.

module "networking" {
  source = "./modules/networking"

  project_id  = var.project_id
  region      = var.region
  environment = var.environment
}

module "cloud-sql" {
  source = "./modules/cloud-sql"

  project_id  = var.project_id
  region      = var.region
  environment = var.environment
  vpc_id      = module.networking.vpc_self_link

  depends_on = [module.networking]
}

# ---------------------------------------------------------------------------
# Generated secret material.
# ---------------------------------------------------------------------------

resource "random_password" "auth_session_secret" {
  length  = 64
  special = false
}

resource "random_password" "auth_admin_seed_password" {
  length  = 24
  special = true
  # Avoid characters that need shell-quoting when admins paste the value.
  override_special = "!@#-_"
}

resource "random_password" "redis_password" {
  length  = 32
  special = false
}

# ---------------------------------------------------------------------------
# Secrets module — every secret EXCEPT REDIS_URL.
# ---------------------------------------------------------------------------

module "secrets" {
  source = "./modules/secrets"

  project_id  = var.project_id
  environment = var.environment

  secret_versions = {
    DATABASE_URL             = module.cloud-sql.database_url
    AUTH_SESSION_SECRET      = random_password.auth_session_secret.result
    AUTH_ADMIN_SEED_PASSWORD = random_password.auth_admin_seed_password.result
    REDIS_PASSWORD           = random_password.redis_password.result
    SENTRY_DSN               = var.sentry_dsn
    LOGFIRE_TOKEN            = var.logfire_token
  }

  accessor_members = [
    "serviceAccount:${module.cloud-run.service_account_email}",
    "serviceAccount:${module.gce-worker.service_account_email}",
  ]
}

# ---------------------------------------------------------------------------
# REDIS_URL — created at root because it needs the worker VM's private IP.
# ---------------------------------------------------------------------------

resource "google_secret_manager_secret" "redis_url" {
  project   = var.project_id
  secret_id = "autointel-${var.environment}-redis-url"

  replication {
    auto {}
  }

  labels = {
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "google_secret_manager_secret_version" "redis_url" {
  secret      = google_secret_manager_secret.redis_url.id
  secret_data = "redis://:${random_password.redis_password.result}@${module.gce-worker.instance_private_ip}:6379/0"
}

resource "google_secret_manager_secret_iam_member" "redis_url_run" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.redis_url.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.cloud-run.service_account_email}"
}

resource "google_secret_manager_secret_iam_member" "redis_url_worker" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.redis_url.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.gce-worker.service_account_email}"
}

# ---------------------------------------------------------------------------
# Cloud Run backend.
# ---------------------------------------------------------------------------

locals {
  # Plain (non-secret) env injected into Cloud Run.
  cloud_run_env_vars = {
    ENVIRONMENT                = var.environment
    GCP_PROJECT_ID             = var.project_id
    VERTEX_AI_PROJECT_ID       = var.project_id
    VERTEX_AI_LOCATION         = var.region
    REDIS_HOST                 = module.gce-worker.instance_private_ip
    REDIS_PORT                 = "6379"
    REDIS_DB_CACHE             = "0"
    REDIS_DB_CELERY_BROKER     = "2"
    REDIS_DB_CELERY_RESULT     = "3"
    BACKEND_CORS_ORIGINS       = var.frontend_url
    FRONTEND_HOST              = var.frontend_url
    GIT_SHA                    = var.environment
    LOGFIRE_TRACES_SAMPLE_RATE = "0.1"
  }

  # Cloud Run secret_key_ref map: env-var-name → secret_id (short name).
  cloud_run_secret_refs = merge(
    module.secrets.secret_ids,
    { REDIS_URL = google_secret_manager_secret.redis_url.secret_id },
  )
}

module "cloud-run" {
  source = "./modules/cloud-run"

  project_id  = var.project_id
  region      = var.region
  environment = var.environment

  image                    = var.backend_image
  env_vars                 = local.cloud_run_env_vars
  secret_refs              = local.cloud_run_secret_refs
  vpc_connector_id         = module.networking.vpc_connector_id
  cloudsql_connection_name = module.cloud-sql.connection_name
}

# ---------------------------------------------------------------------------
# GCE worker VM.
# ---------------------------------------------------------------------------

module "gce-worker" {
  source = "./modules/gce-worker"

  project_id  = var.project_id
  region      = var.region
  zone        = "europe-west4-a"
  environment = var.environment

  subnet_id                = module.networking.subnet_id
  cloudsql_connection_name = module.cloud-sql.connection_name

  image                    = var.backend_image
  redis_password_secret_id = module.secrets.secret_ids["REDIS_PASSWORD"]
  artifact_region          = var.region
}

# ---------------------------------------------------------------------------
# Landing page (autointel.lt + www) — static nginx Cloud Run service.
# ---------------------------------------------------------------------------

module "landing" {
  source = "./modules/landing"

  project_id  = var.project_id
  region      = var.region
  environment = var.environment
  image       = var.landing_image
}
