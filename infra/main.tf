locals {
  name = "matterprof-${var.environment}"
  tags = {
    project     = "matter-profitability-fabric"
    environment = var.environment
  }
  create_capacity = var.existing_capacity_name == ""
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_fabric_capacity" "this" {
  count = local.create_capacity ? 1 : 0

  # Capacity names are global, lowercase and alphanumeric. No hyphen allowed.
  name                   = replace(local.name, "-", "")
  resource_group_name    = azurerm_resource_group.this.name
  location               = var.location
  administration_members = var.capacity_admins

  sku {
    name = var.capacity_sku
    tier = "Fabric"
  }

  tags = local.tags
}

# The workspace wants the Fabric capacity id, which is a GUID. azurerm returns the
# ARM resource id, which is a path. They are different identifiers for the same thing
# and only the Fabric API knows the GUID, so it is looked up by display name.
data "fabric_capacity" "this" {
  display_name = local.create_capacity ? azurerm_fabric_capacity.this[0].name : var.existing_capacity_name
}

resource "fabric_workspace" "this" {
  display_name = "Matter Profitability ${upper(var.environment)}"
  description  = "Realization and collections reporting with ethical walls. Synthetic data."
  capacity_id  = data.fabric_capacity.this.id

  # Notebooks reach Key Vault and the lakehouse as the workspace rather than as
  # whoever last ran them.
  identity = {
    type = "SystemAssigned"
  }
}

# Only dev. The deployment pipeline fills test and prod, and a stage that Git also writes to
# would lose what was promoted the next time somebody pressed update.
resource "fabric_workspace_git" "this" {
  count = var.environment == "dev" ? 1 : 0

  workspace_id = fabric_workspace.this.id

  # PreferRemote because the repo is the source of truth. PreferWorkspace on a fresh
  # workspace would commit an empty workspace over whatever is in the folder.
  initialization_strategy = "PreferRemote"

  git_provider_details = {
    git_provider_type = var.git.provider_type
    organization_name = var.git.organization_name
    project_name      = var.git.project_name
    owner_name        = var.git.owner_name
    repository_name   = var.git.repository_name
    branch_name       = var.git.branch_name
    directory_name    = var.git.directory_name
  }

  git_credentials = {
    source        = var.git.credentials
    connection_id = var.git.connection_id
  }
}
