mock_provider "fabric" {}

variables {
  deployer_object_id = "22222222-2222-2222-2222-222222222222"
  workspace_ids = {
    dev  = "00000000-0000-0000-0000-00000000000d"
    test = "00000000-0000-0000-0000-00000000000e"
    prod = "00000000-0000-0000-0000-00000000000f"
  }
}

run "the_stages_are_in_order_and_each_has_its_own_workspace" {
  command = plan

  assert {
    condition     = join(" ", fabric_deployment_pipeline.this.stages[*].display_name) == "dev test prod"
    error_message = "a stage is missing or out of order"
  }

  assert {
    condition     = alltrue([for s in fabric_deployment_pipeline.this.stages : s.workspace_id == var.workspace_ids[s.display_name]])
    error_message = "a stage is on another stage's workspace"
  }
}

run "two_stages_on_one_workspace_are_refused" {
  command = plan

  variables {
    workspace_ids = {
      dev  = "00000000-0000-0000-0000-00000000000d"
      test = "00000000-0000-0000-0000-00000000000d"
      prod = "00000000-0000-0000-0000-00000000000f"
    }
  }

  expect_failures = [var.workspace_ids]
}
