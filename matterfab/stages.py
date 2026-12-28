"""What a promoted stage is still pointing at.

A deployment pipeline copies a Direct Lake model with its source written in it. Unless a
parameter rule changes that, the model in prod reads the dev warehouse and nothing fails. The
role reads its list from the same place, so prod would show dev's walls as well.
"""

from __future__ import annotations

import json
import re

GUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
CHECKED = ("SemanticModel", "DataPipeline", "Notebook")


def one(items: list[dict], kind: str, name: str) -> str:
    found = [i["id"] for i in items if (i["type"], i["displayName"]) == (kind, name)]
    if len(found) != 1:
        raise ValueError(f"expected one {kind} called {name} and found {len(found)}")
    return found[0].lower()


def refresh_of(pipeline: dict) -> dict:
    [refresh] = [a["typeProperties"] for a in pipeline["properties"]["activities"] if a["type"] == "PBISemanticModelRefresh"]
    return refresh


def refresh_here(text: str, workspace: str, model: str) -> str:
    """The pipeline with its refresh aimed at this stage. There is no deployment rule for a
    pipeline, so this is written in after every deployment."""
    pipeline = json.loads(text)
    refresh_of(pipeline).update(groupId=workspace, datasetId=model)
    return json.dumps(pipeline, indent=2) + "\n"


def problems(stage: str, stages: dict[str, dict], definitions: dict[str, dict[str, str]]) -> list[str]:
    """`stages` has a workspace id and its items for every stage. `definitions` has this stage's files."""
    elsewhere = {}
    for name, s in stages.items():
        if name != stage:
            elsewhere[s["workspace"].lower()] = f"the {name} workspace"
            elsewhere |= {i["id"].lower(): f"{i['displayName']} in {name}" for i in s["items"]}
    out = []
    for item, files in sorted(definitions.items()):
        for guid in sorted({g for text in files.values() for g in re.findall(GUID, text.lower())} & set(elsewhere)):
            out.append(f"{item} in {stage} points at {elsewhere[guid]}")

    here, items = stages[stage]["workspace"].lower(), stages[stage]["items"]
    model = "\n".join(definitions["sm_matter"].values())
    for name, want in (("WorkspaceId", here), ("WarehouseId", one(items, "Warehouse", "wh_matter"))):
        found = re.search(rf'expression {name} = "([^"]*)"', model)
        if not found or found[1].lower() != want:
            out.append(f"{name} in the {stage} model is {found[1] if found else 'missing'} and should be {want}")

    # A zero workspace id means "this one" in most activities. In this one it means nowhere, and
    # the refresh answers 401. https://github.com/microsoft/fabric-cicd/issues/1229
    refresh = refresh_of(json.loads(definitions["pl_land_bronze"]["pipeline-content.json"]))
    for field, want in (("groupId", here), ("datasetId", one(items, "SemanticModel", "sm_matter"))):
        if refresh[field].lower() != want:
            out.append(f"the refresh in {stage} has {field} {refresh[field]} and should have {want}")
    return out


def connection_problems(stage: str, bound: list[dict], fixed: str) -> list[str]:
    """Single sign on is an Automatic connection with no id. Every reader would then need the files."""
    if not bound:
        return [f"the {stage} model lists no connection at all"]
    return [f"the {stage} model reads {c['connectionDetails']['path']} through {c.get('id') or 'single sign on'} and not {fixed}"
            for c in bound if c.get("id", "").lower() != fixed.lower()]
