"""Take everything down, then ask Azure and Fabric what is still there.

    python scripts/teardown.py             plan it and change nothing
    python scripts/teardown.py --destroy

It needs what the apply needed. That is the TF_VAR_ values, TF_CLI_ARGS_init with the storage account
that holds the state, an az login, and FABRIC_TOKEN for the last look. Never run against Azure.

Terraform forgets anything that fell out of its state, so an empty state proves nothing. The end
of this asks for the project's tag and names instead.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab.fabric_api import Fabric  # noqa: E402

INFRA = REPO / "infra"
TAG = "project=matter-profitability-fabric"

# The deployment pipeline goes first, because Fabric will not delete a workspace that is a
# stage of one. Dev goes last, because test and prod may be running on its capacity.
ENVIRONMENTS = ("prod", "test", "dev")

BY_HAND = """Made by hand, so remove by hand:
  the Key Vault connection and each stage's model connection, in Fabric under Manage connections
  the app registration behind the workflows, in Entra
  the storage account that holds the Terraform state
A deleted workspace can be restored for 7 days by default and its identity lasts as long as it does."""


def run(*command: str, cwd: Path = REPO) -> str:
    print("+", *command, flush=True)
    return subprocess.run(command, cwd=cwd, check=True, stdout=subprocess.PIPE, text=True).stdout


@contextmanager
def pipeline_can_go():
    """prevent_destroy only takes a literal, so no variable can switch it off. An override file can."""
    override = INFRA / "pipeline" / "teardown_override.tf"
    override.write_text('resource "fabric_deployment_pipeline" "this" {\n  lifecycle {\n    prevent_destroy = false\n  }\n}\n', encoding="utf-8")
    try:
        yield
    finally:
        override.unlink()


def destroy(root: Path, state: str, really: bool, *extra: str, run=run) -> None:
    run("terraform", "init", "-input=false", "-reconfigure", f"-backend-config=key={state}.tfstate", cwd=root)
    what = ["destroy", "-auto-approve"] if really else ["plan", "-destroy"]
    print(run("terraform", *what, "-input=false", *extra, cwd=root))


def left_over(fabric: Fabric, run=run) -> list[str]:
    asked = {
        "resource group": ("az", "group", "list", "--tag", TAG, "--query", "[].id", "-o", "tsv"),
        "resource": ("az", "resource", "list", "--tag", TAG, "--query", "[].id", "-o", "tsv"),
        "vault waiting to be purged": ("az", "keyvault", "list-deleted", "--resource-type", "vault", "--query", "[?starts_with(name, 'kv-mprof-')].id", "-o", "tsv"),
    }
    out = [f"{kind} {line}" for kind, command in asked.items() for line in run(*command).splitlines() if line]
    for kind, path, start in (("workspace", "workspaces", "Matter Profitability"),
                              ("deployment pipeline", "deploymentPipelines", "Matter Profitability"),
                              ("connection", "connections", "matterprof-")):
        out += [f"{kind} {x['displayName']}" for x in fabric.every(path) if (x.get("displayName") or "").startswith(start)]
    return out


def main(argv=None, run=run, fabric=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--destroy", action="store_true")
    really = a.parse_args(argv).destroy
    # Asked for before anything goes. Finding out at the end would leave nobody to do the last look.
    fabric = fabric or Fabric(os.environ["FABRIC_TOKEN"])
    with pipeline_can_go():
        destroy(INFRA / "pipeline", "pipeline", really, run=run)
    for env in ENVIRONMENTS:
        destroy(INFRA, env, really, f"-var=environment={env}", run=run)
    print(BY_HAND)
    if not really:
        return 0
    left = left_over(fabric, run)
    print("\n".join(f"still there: {x}" for x in left) or "nothing with this project's tag or name is left")
    return 1 if left else 0


if __name__ == "__main__":
    raise SystemExit(main())
