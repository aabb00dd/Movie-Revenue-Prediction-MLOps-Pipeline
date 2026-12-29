# Temporary AWS deployment

Terraform defines a private versioned S3 bucket, immutable ECR registry and optional one-node K3s environment on EC2. The node has no ingress rules. Use Systems Manager for administration and port forwarding. A public IPv4 address provides outbound HTTPS through an internet gateway for the short demo. There is no NAT gateway or managed load balancer. Containers use the scoped node role for S3 release reads and ECR pulls. Use this topology as a single-tenant demonstration. A shared environment needs per-workload credentials, authenticated ingress and a durable control plane.

## Deployment record

The project owner reports a successful live AWS deployment. No screenshots, logs or deployment receipts were retained. The region, services used, inference responses, teardown and final charges remain unverified. The configuration and cost below describe the reproducible Terraform plan and its planning assumptions. [Verification record](verification.md)

## Cost and design choice

For a four-hour `us-east-1` demonstration, assuming a Linux `t3.medium` at US$0.0416/hour, public IPv4 at US$0.005/hour and a 25 GiB gp3 disk at US$0.08/GiB-month, compute, IP and disk total about **US$0.20**. Modest ECR and S3 storage, requests, transfers and taxes add to that. Use **US$1 as a planning allowance** and check actual rates, credits and transfer before deployment. An EKS standard-support control plane at US$0.10/hour would add about US$0.40 to the same four-hour window, before the worker and any networking charges. K3s was selected to minimize temporary infrastructure and setup complexity. [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/) · [VPC pricing](https://aws.amazon.com/vpc/pricing/) · [EKS pricing](https://aws.amazon.com/eks/pricing/) · [EBS pricing](https://aws.amazon.com/ebs/pricing/)

The optional budgets notification is account-wide and advisory. The instance targets an OS shutdown after four hours. Terraform teardown is still needed for registries, storage, networking and IAM.

## Validate without a deployment

```sh
terraform -chdir=infra/aws fmt -check -recursive
terraform -chdir=infra/aws init -backend=false
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

The default plan omits compute. Mock-provider plans verify the default, the opt-in EC2 topology, and the OIDC subject for the GitHub publishing environment. The S3-backed Helm profile is linted in CI. The automated verification used mock AWS providers because an AWS identity was unavailable. Keep state, plans and AWS authentication outside Git.

With a short-lived AWS Identity Center or CLI profile available, verify the AWS account and plan from the repository root. Replace the bucket placeholder with a globally unique name. The plan reads provider state and creates no resources.

```sh
export AWS_PROFILE=movie-demo
export AWS_REGION=us-east-1
aws sts get-caller-identity --query Account --output text
terraform -chdir=infra/aws init
terraform -chdir=infra/aws plan \
  -var='artifact_bucket=<unique-name>' -var='create_demo_node=true' \
  -out=demo.tfplan
terraform -chdir=infra/aws show -no-color demo.tfplan
```

## Demonstration after cost approval

1. Review the real plan, confirm region rates and remove unrelated changes before applying the approved plan. Record the instance ID and resource tags.
2. Push a source-SHA-tagged API image to the Terraform ECR repository. The GitHub ECR workflow runs only on explicit dispatch from `main` with approval selected. Configure the `aws-demo` environment to restrict the branch and require review, and set `AWS_REGION`, `AWS_ECR_REPOSITORY` and `AWS_ECR_PUBLISHER_ROLE` in that environment. Terraform can bind the publisher role to an existing AWS GitHub OIDC provider. The publishing role has no deploy permissions.
3. Copy an exported, gated model to `s3://<artifact-bucket>/releases/<version>/` using temporary operator credentials. Record the manifest SHA. Use `aws ssm start-session --target <instance-id>` and confirm `sudo k3s kubectl get nodes` before proceeding. Load the ECR image through an image pull secret created with temporary permissions in the `movie` namespace.
4. Install the [chart](../deploy/helm/movie-api) using the node's Kubeconfig. Set `image.repository`, `image.tag`, `imagePullSecrets`, `model.source=s3`, `model.s3Uri`, `model.region`, `model.version` and `model.manifestSha256`. Use the default ClusterIP Service and Systems Manager forwarding for verification. Capture the API response, pod status, image digest and artifact version.
5. Run `terraform destroy` with the same variables and state. The demo bucket and repository are configured for deletion even when they contain artifacts. Verify the tagged EC2 instances and volumes are gone, and check that S3, ECR, networking and the optional budget and OIDC role have no remaining project resources. Save sanitized plan/apply/destroy evidence outside the Terraform state.

Use the approved plan for the apply. During the demonstration, retain the bucket name, ECR repository name and instance ID in a local note before teardown. With an SSM session on the node, forward its Kubernetes service to the node's loopback interface using `sudo k3s kubectl -n movie port-forward svc/demo-movie-api 18080:8000`. Keep that session open and launch a second session from the operator machine with the Session Manager plugin installed.

```sh
aws ssm start-session --target "$MOVIE_INSTANCE_ID" \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["18080"],"localPortNumber":["18080"]}'
```

Confirm `/readyz` returns the intended release version and `/predict` uses that same version before collecting evidence. End both sessions before teardown. Inspect `terraform state list` after destruction, then independently check the recorded AWS resource names and project tags. A terminated instance may remain in the console temporarily, so verify its state and confirm its EBS volume is gone.
