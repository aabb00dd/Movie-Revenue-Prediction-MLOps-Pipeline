variable "region" {
  type    = string
  default = "us-east-1"
}

variable "project" {
  type    = string
  default = "movie-revenue"
}

variable "artifact_bucket" {
  description = "Globally unique private S3 bucket name chosen for this demonstration."
  type        = string
}

variable "create_demo_node" {
  description = "Explicitly opt in to a chargeable EC2 instance and its networking."
  type        = bool
  default     = false
}

variable "instance_type" {
  type    = string
  default = "t3.medium"
}

variable "github_oidc_provider_arn" {
  description = "Existing account GitHub Actions OIDC provider ARN. Empty disables ECR publishing role."
  type        = string
  default     = ""
}

variable "github_repository" {
  type    = string
  default = "aabb00dd/Movie-Revenue-Prediction-MLOps-Pipeline"
}

variable "budget_email" {
  description = "Optional notification address for the account-wide USD budget."
  type        = string
  default     = ""
  sensitive   = true
}

variable "budget_usd" {
  type    = number
  default = 5
}

variable "k3s_version" {
  description = "Pinned K3s version for the temporary node."
  type        = string
  default     = "v1.34.3+k3s1"
  validation {
    condition     = can(regex("^v[0-9]+\\.[0-9]+\\.[0-9]+\\+k3s[0-9]+$", var.k3s_version))
    error_message = "Use a pinned K3s release tag."
  }
}
