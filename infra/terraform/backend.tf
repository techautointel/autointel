# Remote state backend: Google Cloud Storage.
#
# The bucket name is intentionally omitted here (partial configuration).
# Supply it at `terraform init` time via either:
#   terraform init -backend-config="bucket=autointel-tf-state"
# or by exporting TF_BACKEND_BUCKET and passing -backend-config="bucket=$TF_BACKEND_BUCKET".
#
# The canonical bucket name is `autointel-tf-state` (see README "Bootstrap"
# for the one-time `gsutil mb` + versioning commands). Workspace-keyed
# state paths keep `local`, `staging`, and `production` state isolated
# inside the single bucket.

terraform {
  backend "gcs" {
    prefix = "terraform/state"
    # bucket supplied at init time via -backend-config
  }
}
