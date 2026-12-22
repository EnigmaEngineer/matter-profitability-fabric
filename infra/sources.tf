# Key Vault holds the SFTP and API passwords. Fabric reads them at run time through a
# reference on each connection, so no secret is in Terraform state or in a pipeline.
resource "azurerm_key_vault" "this" {
  # Vault names are global and capped at 24 characters.
  name                = "kv-mprof-${var.environment}-${substr(sha1(var.subscription_id), 0, 6)}"
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  tenant_id           = var.tenant_id
  sku_name            = "standard"

  rbac_authorization_enabled = true
  soft_delete_retention_days = 7

  # Fabric reaches a vault over its public endpoint unless there is a data gateway with a
  # line of sight to it. There is no gateway here.
  public_network_access_enabled = true

  tags = local.tags
}

# The Key Vault connection in Fabric signs in as a person over OAuth, not as this
# service principal and not as the workspace identity. That person needs to read secrets.
resource "azurerm_role_assignment" "secret_reader" {
  count = var.key_vault_reader_object_id == "" ? 0 : 1

  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = var.key_vault_reader_object_id
}

locals {
  # Someone has to click through that OAuth sign in once and paste the id back here. Until
  # then there is nothing for a reference to refer to and neither connection is planned.
  vault_connected = var.key_vault_connection_id != ""

  sources = {
    sftp = {
      type      = var.source_connection_types.sftp.type
      method    = var.source_connection_types.sftp.creation_method
      parameter = var.source_connection_types.sftp.parameter
      address   = var.sftp_host
      username  = var.sftp_username
      secret    = "pms-sftp-password"
    }
    billing_api = {
      type      = var.source_connection_types.billing_api.type
      method    = var.source_connection_types.billing_api.creation_method
      parameter = var.source_connection_types.billing_api.parameter
      address   = var.billing_api_url
      username  = var.billing_api_username
      secret    = "billing-api-password"
    }
  }
}

resource "fabric_connection" "source" {
  for_each = local.vault_connected ? local.sources : {}

  display_name      = "${local.name}-${each.key}"
  connectivity_type = "ShareableCloud"
  privacy_level     = "Organizational"

  connection_details = {
    type            = each.value.type
    creation_method = each.value.method
    parameters      = [{ name = each.value.parameter, value = each.value.address }]
  }

  credential_details = {
    credential_type       = "Basic"
    connection_encryption = "Encrypted"
    basic_credentials = {
      username = each.value.username
      password_reference = {
        connection_id = var.key_vault_connection_id
        secret_name   = each.value.secret
      }
    }
  }

  depends_on = [azurerm_role_assignment.secret_reader]
}

output "key_vault_name" {
  value = azurerm_key_vault.this.name
}

# These go into the two externalReferences in pipeline-content.json, which carry
# placeholders until a real connection exists.
output "source_connection_ids" {
  value = { for k, c in fabric_connection.source : k => c.id }
}
