"""The order, the state each step opens, and that a leftover is reported.

Terraform and az are stood in for by a recorder. No Azure or Fabric has been asked.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("teardown", REPO / "scripts" / "teardown.py")
teardown = importlib.util.module_from_spec(spec)
spec.loader.exec_module(teardown)
OVERRIDE = REPO / "infra" / "pipeline" / "teardown_override.tf"


class Shell:
    def __init__(self, fails_on=None, az=""):
        self.ran, self.fails_on, self.az = [], fails_on, az

    def __call__(self, *command, cwd=REPO):
        self.ran.append((cwd.name, command, OVERRIDE.exists()))
        if self.fails_on and self.fails_on in command:
            raise subprocess.CalledProcessError(1, command)
        return self.az if command[:3] == ("az", "group", "list") else ""

    def terraform(self, verb):
        return [(where, c) for where, c, _ in self.ran if c[0] == "terraform" and c[1] == verb]


class Tenant:
    def __init__(self, **found):
        self.found = found

    def every(self, path):
        return self.found.get(path, [])


def test_the_pipeline_goes_first_and_the_capacity_owner_last():
    sh = Shell()
    assert teardown.main(["--destroy"], sh, Tenant()) == 0
    keys = [next(a for a in c if a.startswith("-backend-config=")).removeprefix("-backend-config=key=") for _, c in sh.terraform("init")]
    assert keys == ["pipeline.tfstate", "prod.tfstate", "test.tfstate", "dev.tfstate"]
    # Each environment's own state, or a destroy of prod would open dev's.
    env = [next(a for a in c if a.startswith("-var=")).removeprefix("-var=environment=") for _, c in sh.terraform("destroy")[1:]]
    assert [f"{e}.tfstate" for e in env] == keys[1:]
    assert [where for where, _ in sh.terraform("destroy")] == ["pipeline", "infra", "infra", "infra"]


def test_without_the_flag_nothing_is_destroyed():
    sh = Shell()
    assert teardown.main([], sh, Tenant()) == 0
    assert not sh.terraform("destroy")
    assert len(sh.terraform("plan")) == 4 and all("-destroy" in c for _, c in sh.terraform("plan"))


def test_the_guard_is_off_only_while_the_pipeline_goes():
    assert re.search(r"prevent_destroy\s*=\s*true", (REPO / "infra" / "pipeline" / "main.tf").read_text(encoding="utf-8"))
    sh = Shell()
    teardown.main(["--destroy"], sh, Tenant())
    assert [guard_off for where, c, guard_off in sh.ran if c[0] == "terraform"] == [True, True] + [False] * 6
    with pytest.raises(subprocess.CalledProcessError):
        teardown.main(["--destroy"], Shell(fails_on="destroy"), Tenant())
    assert not OVERRIDE.exists()


def test_a_failed_step_stops_the_rest():
    """Going on would try to delete a workspace the pipeline still holds."""
    sh = Shell(fails_on="destroy")
    with pytest.raises(subprocess.CalledProcessError):
        teardown.main(["--destroy"], sh, Tenant())
    assert len(sh.terraform("destroy")) == 1


def test_the_real_shell_raises_and_hands_back_what_was_said(tmp_path):
    assert teardown.run("pwd", cwd=tmp_path).strip() == str(tmp_path.resolve())
    with pytest.raises(subprocess.CalledProcessError):
        teardown.run("false")


@pytest.mark.parametrize("az, found, says", [
    ("/subscriptions/x/resourceGroups/rg-matterprof-dev\n", {}, "resource group /subscriptions/x/resourceGroups/rg-matterprof-dev"),
    ("", {"workspaces": [{"displayName": "Matter Profitability TEST"}, {"displayName": "Somebody else's"}]}, "workspace Matter Profitability TEST"),
    ("", {"deploymentPipelines": [{"displayName": "Matter Profitability"}]}, "deployment pipeline Matter Profitability"),
    ("", {"connections": [{"displayName": None}, {"displayName": "matterprof-dev-sftp"}]}, "connection matterprof-dev-sftp"),
])
def test_anything_still_there_is_named_and_fails(capsys, az, found, says):
    assert teardown.main(["--destroy"], Shell(az=az), Tenant(**found)) == 1
    assert [l for l in capsys.readouterr().out.splitlines() if l.startswith("still there")] == [f"still there: {says}"]


def test_it_looks_for_the_names_terraform_gives():
    main, sources = ((REPO / "infra" / f).read_text(encoding="utf-8") for f in ("main.tf", "sources.tf"))
    key, value = teardown.TAG.split("=")
    assert re.search(rf'{key}\s*=\s*"{value}"', main)
    assert 'display_name = "Matter Profitability ${' in main and '"matterprof-${var.environment}"' in main
    assert '"kv-mprof-${' in sources


def test_every_environment_keeps_its_own_state():
    """One state for all three would plan test by turning dev into it."""
    for f in ("providers.tf", "pipeline/main.tf"):
        assert re.search(r'backend "azurerm" \{', (REPO / "infra" / f).read_text(encoding="utf-8"))
    workflow = (REPO / ".github" / "workflows" / "infra.yml").read_text(encoding="utf-8")
    assert '-backend-config="key=${{ inputs.environment }}.tfstate"' in workflow
