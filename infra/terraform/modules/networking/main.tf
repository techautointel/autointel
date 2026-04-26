# Networking module — VPC, subnet, VPC connector, private services access, NAT.
#
# Provides four pieces of network infrastructure consumed by the rest of the
# stack:
#   1. A custom-mode VPC (google_compute_network) — single shared network for
#      Cloud Run egress, the GCE worker VM, and Cloud SQL private IP.
#   2. A regional subnet (google_compute_subnetwork) — hosts the GCE worker VM.
#   3. Service Networking peering (google_compute_global_address +
#      google_service_networking_connection) — lets Cloud SQL allocate a
#      private IP inside this VPC.
#   4. A Serverless VPC Access Connector (google_vpc_access_connector) —
#      lets Cloud Run reach the private subnet (Cloud SQL + worker VM Redis).
#   5. Cloud Router + Cloud NAT — so the GCE worker VM (no public IP) can
#      reach Artifact Registry / Docker Hub / Debian package mirrors during
#      startup-script bootstrap.

locals {
  vpc_name           = var.vpc_name != null ? var.vpc_name : "autointel-${var.environment}-vpc"
  subnet_name        = "autointel-${var.environment}-subnet"
  connector_name     = "autointel-${var.environment}-conn"
  private_range_name = "autointel-${var.environment}-psa"
}

resource "google_compute_network" "vpc" {
  project                 = var.project_id
  name                    = local.vpc_name
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
}

resource "google_compute_subnetwork" "subnet" {
  project                  = var.project_id
  name                     = local.subnet_name
  network                  = google_compute_network.vpc.id
  region                   = var.region
  ip_cidr_range            = "10.10.0.0/24"
  private_ip_google_access = true
}

# Allocate a /16 inside the VPC for Service Networking peering — Cloud SQL
# instances created with private IP draw from this range.
resource "google_compute_global_address" "private_ip_range" {
  project       = var.project_id
  name          = local.private_range_name
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.vpc.id
}

resource "google_service_networking_connection" "private_vpc_connection" {
  network                 = google_compute_network.vpc.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_ip_range.name]
}

# Serverless VPC Access Connector — Cloud Run will set vpc_access.connector
# to this resource's id and route private-range traffic through it.
# 10.8.0.0/28 sits outside the subnet (10.10.0.0/24) and the PSA range.
resource "google_vpc_access_connector" "connector" {
  project       = var.project_id
  name          = local.connector_name
  region        = var.region
  network       = google_compute_network.vpc.name
  ip_cidr_range = "10.8.0.0/28"
  min_instances = 2
  max_instances = 3
  machine_type  = "e2-micro"
}

# Cloud Router + NAT so the GCE worker VM (no external IP) can reach the
# public internet for Artifact Registry pulls, apt-get, etc.
resource "google_compute_router" "router" {
  project = var.project_id
  name    = "autointel-${var.environment}-router"
  region  = var.region
  network = google_compute_network.vpc.id
}

resource "google_compute_router_nat" "nat" {
  project                            = var.project_id
  name                               = "autointel-${var.environment}-nat"
  router                             = google_compute_router.router.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}

# Firewall rules.
# (a) Internal: allow anything inside the VPC + connector range to reach the
#     subnet on tcp:6379 (Redis) and tcp:5432 (Postgres). Cloud SQL handles
#     its own ingress; this rule covers Cloud Run → worker-VM Redis.
resource "google_compute_firewall" "allow_internal" {
  project = var.project_id
  name    = "autointel-${var.environment}-allow-internal"
  network = google_compute_network.vpc.name

  direction     = "INGRESS"
  source_ranges = ["10.10.0.0/24", "10.8.0.0/28"]

  allow {
    protocol = "tcp"
    ports    = ["6379", "5432", "22"]
  }
}

# (b) IAP SSH: allow Google's IAP TCP-forwarding range to reach tcp:22 on
#     the worker VM so operators can `gcloud compute ssh --tunnel-through-iap`
#     without a public IP. 35.235.240.0/20 is GCP's documented IAP range.
resource "google_compute_firewall" "allow_iap_ssh" {
  project = var.project_id
  name    = "autointel-${var.environment}-allow-iap-ssh"
  network = google_compute_network.vpc.name

  direction     = "INGRESS"
  source_ranges = ["35.235.240.0/20"]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
