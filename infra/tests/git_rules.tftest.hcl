# Plans against mocked providers, so this runs with no Azure account. What it grades
# is the variable validation in variables.tf, which is where the provider's prose only
# rules about the Git connection were written down. terraform validate never evaluates
# a variable's value, so without this nothing checks those rules at all.

mock_provider "azurerm" {}

mock_provider "fabric" {
  mock_data "fabric_capacity" {
    defaults = {
      id = "00000000-0000-0000-0000-000000000001"
    }
  }
}

variables {
  tenant_id       = "00000000-0000-0000-0000-000000000000"
  subscription_id = "00000000-0000-0000-0000-000000000000"
  git = {
    provider_type     = "AzureDevOps"
    organization_name = "org"
    project_name      = "matter-profitability"
    repository_name   = "matter-profitability-fabric"
    branch_name       = "main"
    directory_name    = "/fabric"
    credentials       = "Automatic"
  }
}

run "azure_devops_with_automatic_credentials_plans" {
  command = plan

  assert {
    condition     = fabric_workspace_git.this[0].git_provider_details.git_provider_type == "AzureDevOps"
    error_message = "the plan did not carry the provider type through"
  }

  assert {
    condition     = length(azurerm_fabric_capacity.this) == 1
    error_message = "no existing capacity was named, so one should be created"
  }
}

run "only_dev_is_connected_to_git" {
  command = plan

  variables {
    environment = "prod"
  }

  assert {
    condition     = length(fabric_workspace_git.this) == 0
    error_message = "prod is filled by the deployment pipeline and Git would write over it"
  }
}

run "an_existing_capacity_is_not_created_again" {
  command = plan

  variables {
    existing_capacity_name = "trialcapacity"
  }

  assert {
    condition     = length(azurerm_fabric_capacity.this) == 0
    error_message = "a capacity was planned even though an existing one was named"
  }
}

run "github_with_automatic_credentials_is_refused" {
  command = plan

  variables {
    git = {
      provider_type   = "GitHub"
      owner_name      = "EnigmaEngineer"
      repository_name = "matter-profitability-fabric"
      branch_name     = "main"
      directory_name  = "/fabric"
      credentials     = "Automatic"
    }
  }

  expect_failures = [var.git]
}

run "azure_devops_without_a_project_is_refused" {
  command = plan

  variables {
    git = {
      provider_type     = "AzureDevOps"
      organization_name = "org"
      repository_name   = "matter-profitability-fabric"
      branch_name       = "main"
      directory_name    = "/fabric"
      credentials       = "Automatic"
    }
  }

  expect_failures = [var.git]
}

run "a_configured_connection_without_an_id_is_refused" {
  command = plan

  variables {
    git = {
      provider_type     = "AzureDevOps"
      organization_name = "org"
      project_name      = "matter-profitability"
      repository_name   = "matter-profitability-fabric"
      branch_name       = "main"
      directory_name    = "/fabric"
      credentials       = "ConfiguredConnection"
    }
  }

  expect_failures = [var.git]
}

run "a_relative_directory_is_refused" {
  command = plan

  variables {
    git = {
      provider_type     = "AzureDevOps"
      organization_name = "org"
      project_name      = "matter-profitability"
      repository_name   = "matter-profitability-fabric"
      branch_name       = "main"
      directory_name    = "fabric"
      credentials       = "Automatic"
    }
  }

  expect_failures = [var.git]
}

run "a_p_sku_is_refused" {
  command = plan

  variables {
    capacity_sku = "P1"
  }

  expect_failures = [var.capacity_sku]
}
