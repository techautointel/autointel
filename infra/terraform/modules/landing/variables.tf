variable "project_id" {
  type        = string
  description = "GCP project ID."
}

variable "region" {
  type        = string
  description = "Deployment region."
}

variable "environment" {
  type        = string
  description = "Deployment environment slug."
}

variable "image" {
  type        = string
  description = "Fully-qualified Artifact Registry URL for the landing-page nginx container."
}
