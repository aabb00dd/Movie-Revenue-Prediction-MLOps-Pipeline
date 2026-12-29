resource "aws_vpc" "demo" {
  count                = var.create_demo_node ? 1 : 0
  cidr_block           = "10.78.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
}

resource "aws_subnet" "demo" {
  count      = var.create_demo_node ? 1 : 0
  vpc_id     = aws_vpc.demo[0].id
  cidr_block = "10.78.1.0/24"
}

resource "aws_internet_gateway" "demo" {
  count  = var.create_demo_node ? 1 : 0
  vpc_id = aws_vpc.demo[0].id
}

resource "aws_route_table" "demo" {
  count  = var.create_demo_node ? 1 : 0
  vpc_id = aws_vpc.demo[0].id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.demo[0].id
  }
}

resource "aws_route_table_association" "demo" {
  count          = var.create_demo_node ? 1 : 0
  subnet_id      = aws_subnet.demo[0].id
  route_table_id = aws_route_table.demo[0].id
}

resource "aws_security_group" "node" {
  count       = var.create_demo_node ? 1 : 0
  name        = "${var.project}-ssm-only"
  description = "No ingress. Use Systems Manager for all access."
  vpc_id      = aws_vpc.demo[0].id
}

resource "aws_vpc_security_group_egress_rule" "https" {
  count             = var.create_demo_node ? 1 : 0
  security_group_id = aws_security_group.node[0].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
