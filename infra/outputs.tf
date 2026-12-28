output "workspace_id" {
  value = fabric_workspace.this.id
}

output "capacity_id" {
  value = data.fabric_capacity.this.id
}

output "git_connection_state" {
  value = one(fabric_workspace_git.this[*].git_connection_state)
}
