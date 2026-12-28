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

variable "app_config" {
  description = "Snapshot of the non-secret application ConfigMap for a delivery."
  type        = map(string)
  default     = null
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
  # Avoid coercing the nested Deployment metadata into a map.
  app_config = merge(local.resources["ConfigMap-medical-deid"], {
    data = var.app_config != null ? var.app_config : tomap(local.resources["ConfigMap-medical-deid"].data)
  })
  config_hash = sha256(jsonencode(local.app_config.data))
  deployments = {
    for key, d in local.resources : key => merge(d, {
      spec = merge(d.spec, {
        template = merge(d.spec.template, {
          metadata = merge(d.spec.template.metadata, {
            annotations = merge(try(d.spec.template.metadata.annotations, {}), {
              "medical-deid/config-hash" = local.config_hash
            })
          })
        })
      })
    }) if d.kind == "Deployment"
  }
}

# Preserve the existing volume when upgrading a cluster created before the
# first-start manifest included the API's trace store.
moved {
  from = kubernetes_manifest.monitoring["PersistentVolumeClaim-llm-traces"]
  to   = kubernetes_manifest.app["PersistentVolumeClaim-llm-traces"]
}

resource "kubernetes_manifest" "namespace" {
  manifest = local.documents[0]
}

resource "kubernetes_manifest" "app" {
  for_each   = merge(local.resources, local.deployments, { "ConfigMap-medical-deid" = local.app_config })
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
