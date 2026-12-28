"""Put the Purview label on everything in a stage that holds client data.

    export FABRIC_TOKEN=...          a person who is a Fabric administrator
    export DEPLOYMENT_PIPELINE_ID=...
    python scripts/label_items.py test prod

Microsoft's call for this refuses service principals, so it cannot run in a workflow. A
deployment leaves the label of an item that is already there alone. That makes this a job for
the first deployment and for every new item after it.

dev is left out on purpose. Fabric may refuse to commit a labelled item to Git, and dev is the
stage that is connected to it.

TODO(syed): label_id in config/labels.json is empty until a label exists in Purview.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

from promote import survey  # noqa: E402

from matterfab.fabric_api import Fabric  # noqa: E402


def label(fabric: Fabric, pipeline: str, names: list[str], label_id: str, types: list[str]) -> list[str]:
    if "dev" in names:
        raise ValueError("dev is connected to Git and stays without a label")
    if not label_id:
        raise ValueError("label_id in config/labels.json is empty")
    found = survey(fabric, pipeline)
    items = [{"id": i["id"], "type": i["type"]} for n in names for i in found[n]["items"] if i["type"] in types]
    if not items:
        return ["there was nothing to label"]
    got = fabric.call("POST", "admin/items/bulkSetLabels", {"items": items, "labelId": label_id})
    # The call answers 200 when every item in it failed.
    status = {s["id"].lower(): s["status"] for s in got["itemsChangeLabelStatus"]}
    return [f"{i['type']} {i['id']} was not labelled: {status.get(i['id'].lower(), 'no answer')}"
            for i in items if status.get(i["id"].lower()) != "Succeeded"]


def main(names: list[str]) -> int:
    c = json.loads((REPO / "config" / "labels.json").read_text(encoding="utf-8"))
    wrong = label(Fabric(os.environ["FABRIC_TOKEN"]), os.environ["DEPLOYMENT_PIPELINE_ID"], names, c["label_id"], c["item_types"])
    print("\n".join(wrong) if wrong else f"labelled {', '.join(names)} as {c['label_name']}")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
