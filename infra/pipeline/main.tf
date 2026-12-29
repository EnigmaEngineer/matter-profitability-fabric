# The deployment pipeline over the three workspaces. It is apart from the rest of infra/ because
# that is applied once per environment and this spans all of them.

terraform {
  required_version = ">= 1.9.0"

  backend "azurerm" {
    container_name   = "tfstate"
    key              = "pipeline.tfstate"
    use_azuread_auth = true
  }

  required_providers {
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.15.1"
    }
  }
}

provider "fabric" {}

variable "workspace_ids" {
  type        = object({ dev = string, test = string, prod = string })
  description = "The workspace_id output of each environment."

  validation {
    condition     = length(distinct(values(var.workspace_ids))) == 3
    error_message = "Each stage needs its own workspace. Two stages on one workspace would promote it onto itself."
  }
}

variable "deployer_object_id" {
  type        = string
  description = "Object id of the service principal behind the promote workflow. It also has to be a contributor in all three workspaces."
}

resource "fabric_deployment_pipeline" "this" {
  display_name = "Matter Profitability"
  description  = "dev to test to prod. scripts/promote.py runs it."

  # The provider replaces the pipeline when this list changes, and the parameter rules made in
  # the portal go with it.
  stages = [
    for name in ["dev", "test", "prod"] : {
      display_name = name
      description  = name == "dev" ? "Filled from Git." : "Filled by a deployment."
      is_public    = false
      workspace_id = var.workspace_ids[name]
    }
  ]

  lifecycle {
    prevent_destroy = true
  }
}

resource "fabric_deployment_pipeline_role_assignment" "deployer" {
  deployment_pipeline_id = fabric_deployment_pipeline.this.id
  role                   = "Admin"
  principal              = { id = var.deployer_object_id, type = "ServicePrincipal" }
}

output "deployment_pipeline_id" {
  value = fabric_deployment_pipeline.this.id
}
