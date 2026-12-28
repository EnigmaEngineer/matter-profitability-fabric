"""The pipeline item is the only description of how bronze gets its files.

Nothing here can run it. What can be checked is that it and silver agree, because they
live in different tools and neither would notice the other changing.
"""

import json
import re
from pathlib import Path

import pytest

from matterfab import bronze, exports, generator, practice_map

FABRIC = Path(__file__).resolve().parents[1] / "fabric"
DAY = "2026-03-06"


@pytest.fixture(scope="module")
def pipeline():
    return json.loads((FABRIC / "pl_land_bronze.DataPipeline" / "pipeline-content.json").read_text(encoding="utf-8"))["properties"]


def activity(pipeline, name):
    return next(a for a in pipeline["activities"] if a["name"] == name)


def evaluate(node, item):
    """Enough of the pipeline expression language to build a path."""
    if isinstance(node, str):
        return node
    inner = re.fullmatch(r"@concat\((.*)\)", node["value"]).group(1)
    values = {"item()": item, "pipeline().parameters.load_date": DAY}
    return "".join(a[1:-1] if a.startswith("'") else values[a] for a in inner.split(", "))


@pytest.mark.parametrize("loop, parameter, entities, path", [
    ("Each SFTP file", "sftp_entities", bronze.SFTP_ENTITIES, bronze.csv_path),
    ("Each API resource", "rest_entities", bronze.REST_ENTITIES, bronze.pages_path),
])
def test_the_pipeline_writes_every_file_where_silver_reads_it(pipeline, loop, parameter, entities, path):
    each = activity(pipeline, loop)["typeProperties"]
    assert each["items"]["value"] == f"@pipeline().parameters.{parameter}"
    assert tuple(pipeline["parameters"][parameter]["defaultValue"]) == entities
    sink = each["activities"][0]["typeProperties"]["sink"]["datasetSettings"]
    assert sink["linkedService"]["properties"]["typeProperties"]["rootFolder"] == "Files"
    where = sink["typeProperties"]["location"]
    for entity in entities:
        assert f"{evaluate(where['folderPath'], entity)}/{evaluate(where['fileName'], entity)}" == path(entity, DAY)


def test_the_pagination_rule_follows_the_field_the_api_sends(pipeline, tmp_path):
    exports.write(generator.build(list(practice_map.load())), tmp_path)
    copy = activity(pipeline, "Each API resource")["typeProperties"]["activities"][0]["typeProperties"]
    field = copy["source"]["paginationRules"]["QueryParameters.cursor"].removeprefix("$.")
    for entity in bronze.REST_ENTITIES:
        pages = sorted((tmp_path / "rest" / entity).glob("page-*.json"))
        cursors = [json.loads(p.read_text(encoding="utf-8"))[field] for p in pages]
        assert cursors == [p.stem for p in pages[1:]] + [None]
    # One document per line. The other pattern is a JSON array and silver could not read it.
    assert copy["sink"]["formatSettings"]["filePattern"] == "setOfObjects"


def test_silver_waits_for_both_loops_and_gets_the_same_date(pipeline):
    silver = activity(pipeline, "Load silver")
    assert {d["activity"]: d["dependencyConditions"] for d in silver["dependsOn"]} == {
        "Each SFTP file": ["Succeeded"], "Each API resource": ["Succeeded"]}
    assert silver["typeProperties"]["parameters"]["load_date"]["value"]["value"] == "@pipeline().parameters.load_date"


def test_the_model_is_refreshed_last_and_only_after_gold(pipeline):
    """It is also the only refresh. If gold fails the reports stay on the last good load."""
    wait, refresh = activity(pipeline, "Wait for the Delta logs"), activity(pipeline, "Refresh the model")
    assert wait["dependsOn"] == [{"activity": "Load gold", "dependencyConditions": ["Succeeded"]}]
    assert refresh["dependsOn"] == [{"activity": wait["name"], "dependencyConditions": ["Succeeded"]}]
    assert not [a["name"] for a in pipeline["activities"] for d in a["dependsOn"] if d["activity"] == refresh["name"]]
    call = refresh["typeProperties"]
    # Transactional, or a report could see new hours beside the old access list.
    assert (call["commitMode"], call["waitOnCompletion"]) == ("Transactional", True)


def test_item_references_point_at_items_in_this_folder(pipeline):
    ids = {}
    for p in FABRIC.glob("*/.platform"):
        meta = json.loads(p.read_text(encoding="utf-8"))
        assert p.parent.name == f"{meta['metadata']['displayName']}.{meta['metadata']['type']}"
        ids[meta["metadata"]["type"]] = meta["config"]["logicalId"]
    assert len(set(ids.values())) == len(ids) == 5
    text = json.dumps(pipeline)
    assert set(re.findall(r'"artifactId": "([^"]+)"', text)) == {ids["Lakehouse"], ids["Warehouse"]}
    assert re.findall(r'"notebookId": "([^"]+)"', text) == [ids["Notebook"]]
    assert re.findall(r'"datasetId": "([^"]+)"', text) == [ids["SemanticModel"]]


def test_the_notebook_compiles_and_calls_what_exists():
    from matterfab import silver

    source = (FABRIC / "nb_silver.Notebook" / "notebook-content.py").read_text(encoding="utf-8")
    compile(source, "notebook-content.py", "exec")
    called = set(re.findall(r"silver\.(\w+)\(", source))
    assert called == {"run", "reconcile", "publish"}
    assert all(callable(getattr(silver, name)) for name in called)


def test_no_credential_sits_in_an_item():
    for p in FABRIC.rglob("*"):
        if p.is_file():
            assert not re.search(r"password|secret|accountkey|encryptedcredential", p.read_text(encoding="utf-8"), re.I), p
