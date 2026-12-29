output "artifact_bucket" {
  value = aws_s3_bucket.releases.id
}

output "ecr_repository" {
  value = aws_ecr_repository.api.repository_url
}

output "publisher_role_arn" {
  value = try(aws_iam_role.github_publish[0].arn, null)
}

output "demo_instance_id" {
  value = try(aws_instance.node[0].id, null)
}
