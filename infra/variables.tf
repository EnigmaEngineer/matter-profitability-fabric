variable "tenant_id" {
  type        = string
  description = "Entra ID tenant. Empty until the Azure trust exists, see cloud-ids.md."
}

variable "subscription_id" {
  type        = string
  description = "Subscription that pays for the Fabric capacity."
}

variable "environment" {
  type    = string
  default = "dev"

  validation {
    condition     = can(regex("^(dev|test|prod)$", var.environment))
    error_message = "environment is one of dev, test or prod. Those are the three deployment pipeline stages."
  }
}

variable "location" {
  type    = string
  default = "eastus"
}

variable "capacity_sku" {
  type        = string
  default     = "F2"
  description = "Smallest paid Fabric SKU. It bills per second while active and nothing while paused."

  validation {
    condition     = can(regex("^F(2|4|8|16|32|64|128|256|512|1024|2048)$", var.capacity_sku))
    error_message = "capacity_sku is an F SKU such as F2. P SKUs are bought through Microsoft 365 and Terraform cannot make one."
  }
}

variable "existing_capacity_name" {
  type        = string
  default     = ""
  description = "Use a capacity that already exists, a trial one for example, instead of creating one."
}

variable "capacity_admins" {
  type        = list(string)
  default     = []
  description = "User principal names that administer the capacity. Azure refuses a capacity with none."
}

variable "monthly_budget_usd" {
  type    = number
  default = 50
}

variable "budget_alert_emails" {
  type    = list(string)
  default = []
}

# One object rather than seven variables, because the rules that matter are between
# its fields. The provider schema marks organization_name and owner_name both optional
# and leaves the pairing with git_provider_type to prose in the description. Nothing
# reads prose at plan time, so the pairing is written down here where plan enforces it.
variable "git" {
  type = object({
    provider_type     = string
    organization_name = optional(string)
    project_name      = optional(string)
    owner_name        = optional(string)
    repository_name   = string
    branch_name       = string
    directory_name    = string
    credentials       = string
    connection_id     = optional(string)
  })

  validation {
    condition     = contains(["AzureDevOps", "GitHub"], var.git.provider_type)
    error_message = "git.provider_type is AzureDevOps or GitHub."
  }

  validation {
    condition = (
      var.git.provider_type != "AzureDevOps"
      || (var.git.organization_name != null && var.git.project_name != null && var.git.owner_name == null)
    )
    error_message = "An Azure DevOps connection needs organization_name and project_name and takes no owner_name."
  }

  validation {
    condition = (
      var.git.provider_type != "GitHub"
      || (var.git.owner_name != null && var.git.organization_name == null && var.git.project_name == null)
    )
    error_message = "A GitHub connection needs owner_name and takes no organization_name or project_name."
  }

  validation {
    condition     = var.git.provider_type != "GitHub" || var.git.credentials == "ConfiguredConnection"
    error_message = "GitHub only accepts ConfiguredConnection credentials. Automatic is an Azure DevOps option."
  }

  validation {
    condition     = (var.git.credentials == "ConfiguredConnection") == (var.git.connection_id != null)
    error_message = "connection_id is required with ConfiguredConnection and must be empty with Automatic."
  }

  validation {
    condition     = startswith(var.git.directory_name, "/")
    error_message = "directory_name starts with a forward slash. Fabric rejects a relative folder at connect time, which is after the workspace already exists."
  }
}

variable "key_vault_connection_id" {
  type        = string
  default     = ""
  description = "Id of the Azure Key Vault connection made by hand in Fabric. It needs an interactive OAuth sign in, so Terraform cannot make it."

  validation {
    condition     = var.key_vault_connection_id == "" || can(regex("^[0-9a-f-]{36}$", var.key_vault_connection_id))
    error_message = "key_vault_connection_id is a GUID, copied from the connection's settings page in Fabric."
  }
}

variable "key_vault_reader_object_id" {
  type        = string
  default     = ""
  description = "Entra object id of the person who signed in to that connection."
}

variable "sftp_host" {
  type    = string
  default = "sftp.example.invalid"

  validation {
    condition     = !can(regex("://", var.sftp_host))
    error_message = "sftp_host is a host name with no scheme."
  }
}

variable "sftp_username" {
  type    = string
  default = "matterfab"
}

variable "billing_api_url" {
  type    = string
  default = "https://billing.example.invalid/v1/"

  validation {
    condition     = startswith(var.billing_api_url, "https://")
    error_message = "billing_api_url is https. Basic credentials go out on every request."
  }
}

variable "billing_api_username" {
  type    = string
  default = "matterfab"
}

# Unverified. The names come from GET /v1/connections/supportedConnectionTypes, which
# needs a tenant to ask. The public docs show an example for SQL and for neither of these.
variable "source_connection_types" {
  type = map(object({
    type            = string
    creation_method = string
    parameter       = string
  }))
  default = {
    sftp = {
      type            = "SFTP"
      creation_method = "SFTP.Contents"
      parameter       = "server"
    }
    billing_api = {
      type            = "RestService"
      creation_method = "RestService.Contents"
      parameter       = "baseUrl"
    }
  }
}
