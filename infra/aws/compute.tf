data "aws_ssm_parameter" "al2023" {
  count = var.create_demo_node ? 1 : 0
  name  = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_instance" "node" {
  count                                = var.create_demo_node ? 1 : 0
  ami                                  = data.aws_ssm_parameter.al2023[0].value
  instance_type                        = var.instance_type
  subnet_id                            = aws_subnet.demo[0].id
  vpc_security_group_ids               = [aws_security_group.node[0].id]
  associate_public_ip_address          = true
  iam_instance_profile                 = aws_iam_instance_profile.node[0].name
  user_data                            = templatefile("${path.module}/k3s.sh.tftpl", { version = var.k3s_version })
  user_data_replace_on_change          = true
  instance_initiated_shutdown_behavior = "terminate"
  credit_specification { cpu_credits = "standard" }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }
  root_block_device {
    encrypted             = true
    volume_type           = "gp3"
    volume_size           = 25
    delete_on_termination = true
  }
  depends_on = [aws_route_table_association.demo]
}
