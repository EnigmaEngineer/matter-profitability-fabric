"""Move the workspace one stage on, then check that the new stage stands on its own.

    export FABRIC_TOKEN="$(az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken -o tsv)"
    export ONELAKE_TOKEN="$(az account get-access-token --resource https://storage.azure.com --query accessToken -o tsv)"
    export DEPLOYMENT_PIPELINE_ID=... MODEL_CONNECTION_ID=...
    python scripts/promote.py test            deploy dev to test
    python scripts/promote.py dev             nothing to deploy, Git fills dev. The rest still runs
    python scripts/promote.py prod --check    change nothing and say what is wrong

MODEL_CONNECTION_ID is a cloud connection to this stage's warehouse with a fixed identity and
single sign on off.

TODO(syed): the first deployment to a stage always fails the check. The parameter rules on
sm_matter can only be made in the portal, once the model is there. Set WorkspaceId and
WarehouseId, then run this again.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import stages  # noqa: E402
from matterfab.fabric_api import Fabric  # noqa: E402


def library() -> bytes:
    """matterfab.zip as nb_silver adds it. The same bytes for the same code."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted((REPO / "matterfab").glob("*.py")):
            z.writestr(zipfile.ZipInfo(f"matterfab/{p.name}", (2026, 1, 1, 0, 0, 0)), p.read_bytes().replace(b"\r\n", b"\n"))
    return out.getvalue()


def survey(fabric: Fabric, pipeline: str) -> dict[str, dict]:
    found = sorted(fabric.every(f"deploymentPipelines/{pipeline}/stages"), key=lambda s: s["order"])
    return {s["displayName"].lower(): {"stage": s["id"], "workspace": s["workspaceId"],
                                       "items": fabric.every(f"workspaces/{s['workspaceId']}/items")} for s in found}


def check(fabric: Fabric, name: str, found: dict[str, dict], connection: str | None = None) -> list[str]:
    here = found[name]
    definitions = {i["displayName"]: fabric.definition(here["workspace"], i["id"])
                   for i in here["items"] if i["type"] in stages.CHECKED}
    absent = {"sm_matter", "pl_land_bronze"} - set(definitions)
    if absent:
        return [f"{name} has no {i}" for i in sorted(absent)]
    wrong = stages.problems(name, found, definitions)
    if connection is not None:
        model = stages.one(here["items"], "SemanticModel", "sm_matter")
        wrong += stages.connection_problems(name, fabric.every(f"workspaces/{here['workspace']}/items/{model}/connections"), connection)
    return wrong


def fill_in(fabric: Fabric, here: dict) -> None:
    """What a deployment leaves behind. The code in the lakehouse, and where the refresh goes."""
    workspace, items = here["workspace"], here["items"]
    lake = stages.one(items, "Lakehouse", "lh_matter")
    fabric.upload(workspace, lake, "Files/lib/matterfab.zip", library())
    fabric.upload(workspace, lake, "Files/lib/practice_map.json", (REPO / "config" / "practice_map.json").read_bytes())
    model, pipeline = stages.one(items, "SemanticModel", "sm_matter"), stages.one(items, "DataPipeline", "pl_land_bronze")
    files = fabric.definition(workspace, pipeline)
    files["pipeline-content.json"] = stages.refresh_here(files["pipeline-content.json"], workspace, model)
    fabric.replace_definition(workspace, pipeline, files)


def bind(fabric: Fabric, here: dict, connection: str) -> None:
    model = stages.one(here["items"], "SemanticModel", "sm_matter")
    for c in fabric.every(f"workspaces/{here['workspace']}/items/{model}/connections"):
        fabric.call("POST", f"workspaces/{here['workspace']}/semanticModels/{model}/bindConnection", {"connectionBinding": {
            "id": connection, "connectivityType": "ShareableCloud", "connectionDetails": c["connectionDetails"]}})


def promote(fabric: Fabric, pipeline: str, target: str, connection: str, note: str = "") -> list[str]:
    found = survey(fabric, pipeline)
    names = list(found)
    at = names.index(target)
    if at:
        source = names[at - 1]
        wrong = check(fabric, source, found)
        if wrong:
            return [f"nothing was deployed. {p}" for p in wrong]
        fabric.call("POST", f"deploymentPipelines/{pipeline}/deploy", {
            "sourceStageId": found[source]["stage"], "targetStageId": found[target]["stage"], "note": note[:1024]})
        # The first deployment makes items that were not there before.
        found = survey(fabric, pipeline)
    fill_in(fabric, found[target])
    wrong = check(fabric, target, found)
    if wrong:
        # Not bound yet. The connection would go on whatever stage the model reads now.
        return wrong
    bind(fabric, found[target], connection)
    return check(fabric, target, found, connection)


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("target", choices=["dev", "test", "prod"])
    a.add_argument("--check", action="store_true")
    args = a.parse_args()
    fabric = Fabric(os.environ["FABRIC_TOKEN"], os.environ.get("ONELAKE_TOKEN", ""))
    pipeline, connection = os.environ["DEPLOYMENT_PIPELINE_ID"], os.environ["MODEL_CONNECTION_ID"]
    if args.check:
        wrong = check(fabric, args.target, survey(fabric, pipeline), connection)
    else:
        wrong = promote(fabric, pipeline, args.target, connection, os.environ.get("GITHUB_SHA", ""))
    print("\n".join(wrong) if wrong else f"{args.target} reads nothing outside {args.target}")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
