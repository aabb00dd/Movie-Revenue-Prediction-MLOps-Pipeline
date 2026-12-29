mock_provider "aws" {}

variables {
  artifact_bucket = "movie-revenue-fixture-private"
}

run "static_plan_default_has_no_compute" {
  command = plan
  assert {
    condition     = length(aws_instance.node) == 0 && length(aws_vpc.demo) == 0
    error_message = "The default plan must omit compute and VPC resources."
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.releases.block_public_policy && aws_ecr_repository.api.image_tag_mutability == "IMMUTABLE"
    error_message = "Private storage and immutable image tags are required."
  }
}

run "static_plan_k3s_is_private_and_ephemeral" {
  command = plan
  variables {
    create_demo_node = true
  }
  assert {
    condition     = length(aws_instance.node) == 1 && aws_instance.node[0].metadata_options[0].http_tokens == "required"
    error_message = "The opt-in topology must make one node with enforced IMDSv2."
  }
  assert {
    condition     = aws_instance.node[0].root_block_device[0].delete_on_termination && aws_instance.node[0].instance_initiated_shutdown_behavior == "terminate"
    error_message = "The demo node must terminate on OS shutdown and delete the attached disk."
  }
}
