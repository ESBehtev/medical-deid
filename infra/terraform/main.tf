terraform {
  required_version = ">= 1.10, < 2"
  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.38"
    }
  }
  backend "local" {
    path = "../../artifacts/terraform/terraform.tfstate"
  }
}

provider "kubernetes" {
  config_path = abspath("${path.module}/../../artifacts/tooling/kubeconfig")
}

variable "api_image" {
  type    = string
  default = "medical-deid-api:k8s"
}
variable "frontend_image" {
  type    = string
  default = "medical-deid-frontend:k8s"
}

locals {
  documents = [
    for document in split("\n---\n", replace(replace(
      file("${path.module}/../k8s/app.yaml"),
      "medical-deid-api:k8s", var.api_image),
      "medical-deid-frontend:k8s", var.frontend_image
    )) : yamldecode(document)
  ]
  resources = {
    for document in local.documents :
    "${document.kind}-${document.metadata.name}" => document
    if document.kind != "Namespace"
  }
}

resource "kubernetes_manifest" "namespace" {
  manifest = local.documents[0]
}

resource "kubernetes_manifest" "app" {
  for_each   = local.resources
  manifest   = each.value
  depends_on = [kubernetes_manifest.namespace]
  field_manager {
    force_conflicts = true
  }
}

locals {
  monitoring = {
    for document in split("\n---\n", trimspace(replace(file("${path.module}/../monitoring/app.yaml"), "medical-deid-api:k8s", var.api_image))) :
    "${yamldecode(document).kind}-${yamldecode(document).metadata.name}" => yamldecode(document)
  }
}
resource "kubernetes_manifest" "monitoring" {
  for_each   = local.monitoring
  manifest   = each.value
  depends_on = [kubernetes_manifest.namespace]
}
