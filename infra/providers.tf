terraform {
  required_version = ">= 1.9.0"

  # One state per environment, picked at init with -backend-config="key=dev.tfstate". This root is
  # applied three times. In a single state, planning test would mean turning dev into test.
  backend "azurerm" {
    container_name   = "tfstate"
    use_azuread_auth = true
  }

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.14"
    }
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.15.1"
    }
  }
}

provider "azurerm" {
  features {}

  subscription_id = var.subscription_id
  tenant_id       = var.tenant_id
}

# No credentials here. In CI the workflow sets FABRIC_USE_OIDC, FABRIC_CLIENT_ID and
# FABRIC_TENANT_ID, and the provider reads the GitHub token request variables itself.
# Those names were read out of the 1.15.1 provider binary, not out of documentation.
provider "fabric" {}
