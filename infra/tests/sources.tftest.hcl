# Same arrangement as git_rules. Mocked providers, no Azure account.

mock_provider "azurerm" {
  mock_resource "azurerm_key_vault" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/Microsoft.KeyVault/vaults/kv"
    }
  }
}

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

run "no_source_connection_before_the_vault_is_connected" {
  command = plan

  assert {
    condition     = length(fabric_connection.source) == 0
    error_message = "a connection was planned with no Key Vault connection to read from"
  }

  assert {
    condition     = length(azurerm_key_vault.this.name) <= 24
    error_message = "Azure caps a vault name at 24 characters"
  }
}

run "both_sources_take_their_password_by_reference" {
  command = plan

  variables {
    key_vault_connection_id    = "11111111-1111-1111-1111-111111111111"
    key_vault_reader_object_id = "22222222-2222-2222-2222-222222222222"
  }

  assert {
    condition     = toset(keys(fabric_connection.source)) == toset(["sftp", "billing_api"])
    error_message = "expected one connection per source"
  }

  assert {
    condition = alltrue([
      for c in fabric_connection.source :
      c.credential_details.basic_credentials.password_reference.connection_id == var.key_vault_connection_id
      && c.credential_details.basic_credentials.password_wo == null
    ])
    error_message = "a password reached a connection by some route other than the vault"
  }

  assert {
    condition     = azurerm_role_assignment.secret_reader[0].role_definition_name == "Key Vault Secrets User"
    error_message = "the person behind the vault connection should be able to read secrets and nothing else"
  }
}

run "a_plain_http_api_is_refused" {
  command = plan

  variables {
    billing_api_url = "http://billing.example.invalid/"
  }

  expect_failures = [var.billing_api_url]
}

run "a_vault_connection_name_instead_of_an_id_is_refused" {
  command = plan

  variables {
    key_vault_connection_id = "my-vault"
  }

  expect_failures = [var.key_vault_connection_id]
}

run "an_sftp_url_instead_of_a_host_is_refused" {
  command = plan

  variables {
    sftp_host = "sftp://files.example.invalid"
  }

  expect_failures = [var.sftp_host]
}
