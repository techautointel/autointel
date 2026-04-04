# Root composition.
#
# Wires the five module skeletons (networking, cloud-sql, secrets, cloud-run,
# gce-worker) together. Inter-module dependencies are expressed as
# output -> input references (not literals) per REQ-4 so Terraform's graph
# resolver infers the correct apply order.
#
# Block labels use hyphens to match the directory names under ./modules/;
# references therefore also use hyphenated identifiers (e.g.
# module.cloud-sql.connection_name). HCL permits hyphens in identifiers.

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
  vpc_id      = module.networking.vpc_id
}

module "secrets" {
  source = "./modules/secrets"

  project_id   = var.project_id
  secret_names = []
}

module "cloud-run" {
  source = "./modules/cloud-run"

  project_id  = var.project_id
  region      = var.region
  environment = var.environment

  # TODO: replace in cloud-run spec with the actual backend image
  # (e.g. "europe-west4-docker.pkg.dev/<project>/autointel/backend:<sha>").
  # variables.tf is frozen after T01, so the image is a literal placeholder
  # here rather than a new root variable.
  image = "gcr.io/cloudrun/hello"

  env_vars = {}

  # While `secrets` receives `secret_names = []`, this resolves to `{}` and
  # yields zero-secret wiring. The reference form (not a literal `{}`) is
  # kept on purpose so that adding a name to the root-level secret list in
  # a follow-up spec automatically propagates here without re-plumbing.
  secret_refs = module.secrets.secret_ids

  vpc_connector_id         = module.networking.vpc_connector_id
  cloudsql_connection_name = module.cloud-sql.connection_name
}

module "gce-worker" {
  source = "./modules/gce-worker"

  project_id  = var.project_id
  region      = var.region
  zone        = "europe-west4-a"
  environment = var.environment

  subnet_id                = module.networking.subnet_id
  startup_script           = ""
  cloudsql_connection_name = module.cloud-sql.connection_name
}
