terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "region" {
  default = "ap-southeast-2"
}

variable "vpc_id" {
  type = string
}

variable "public_subnets" {
  type = set(string)
  validation {
    condition     = length(var.public_subnets) >= 2
    error_message = "Select public subnets in at least two different AZs."
  }
}

variable "image_tag" {
  type    = string
  default = null
}

variable "allowed_cidr" {
  type        = string
  description = "IPv4 CIDR allowed to reach the demo ALB"
}

provider "aws" {
  region = var.region
}

locals {
  name = "url-shortener"
}

resource "aws_ecr_repository" "api" {
  name                 = local.name
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
}

module "service" {
  count          = var.image_tag == null ? 0 : 1
  source         = "./service"
  name           = local.name
  region         = var.region
  vpc_id         = var.vpc_id
  public_subnets = var.public_subnets
  allowed_cidr   = var.allowed_cidr
  image          = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
}

output "repository_url" {
  value = aws_ecr_repository.api.repository_url
}

output "base_url" {
  value = one(module.service[*].base_url)
}
