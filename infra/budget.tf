# Azure has no spending cap, only alerts. The budget is a tripwire. Pausing the
# capacity is what stops the meter, and the teardown at the end of the project is what ends it.
resource "azurerm_monitor_action_group" "budget" {
  count = length(var.budget_alert_emails) > 0 ? 1 : 0

  name                = "ag-${local.name}-budget"
  resource_group_name = azurerm_resource_group.this.name
  short_name          = "mpbudget"

  dynamic "email_receiver" {
    for_each = var.budget_alert_emails
    content {
      name          = "mail${email_receiver.key}"
      email_address = email_receiver.value
    }
  }

  tags = local.tags
}

resource "azurerm_consumption_budget_resource_group" "this" {
  name              = "budget-${local.name}"
  resource_group_id = azurerm_resource_group.this.id

  amount     = var.monthly_budget_usd
  time_grain = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", timestamp())
  }

  # Half is the useful threshold. An alert at full spend arrives after the money is gone.
  notification {
    enabled        = true
    threshold      = 50
    operator       = "GreaterThan"
    threshold_type = "Actual"
    contact_emails = var.budget_alert_emails
    contact_groups = azurerm_monitor_action_group.budget[*].id
  }

  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Forecasted"
    contact_emails = var.budget_alert_emails
    contact_groups = azurerm_monitor_action_group.budget[*].id
  }

  lifecycle {
    # timestamp() moves on every plan and a budget start date cannot move once set.
    ignore_changes = [time_period]
  }
}
