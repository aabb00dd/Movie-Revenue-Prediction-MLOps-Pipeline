locals {
  ecr_pull = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
}

resource "aws_iam_role" "node" {
  count = var.create_demo_node ? 1 : 0
  name  = "${var.project}-node"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm" {
  count      = var.create_demo_node ? 1 : 0
  role       = aws_iam_role.node[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "node_artifacts" {
  count = var.create_demo_node ? 1 : 0
  role  = aws_iam_role.node[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = local.ecr_pull, Resource = aws_ecr_repository.api.arn },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = "${aws_s3_bucket.releases.arn}/releases/*" }
    ]
  })
}

resource "aws_iam_instance_profile" "node" {
  count = var.create_demo_node ? 1 : 0
  name  = "${var.project}-node"
  role  = aws_iam_role.node[0].name
}

resource "aws_iam_role" "github_publish" {
  count = var.github_oidc_provider_arn == "" ? 0 : 1
  name  = "${var.project}-github-publish"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = var.github_oidc_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = { StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:environment:aws-demo"
      } }
    }]
  })
}

resource "aws_iam_role_policy" "github_publish" {
  count = var.github_oidc_provider_arn == "" ? 0 : 1
  role  = aws_iam_role.github_publish[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = concat(local.ecr_pull, ["ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage"]), Resource = aws_ecr_repository.api.arn }
    ]
  })
}
