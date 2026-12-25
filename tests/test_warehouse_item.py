"""Rules for the warehouse item that need no engine.

sql/wh_matter builds the item with Microsoft's compiler and that catches most of what Fabric
will not take. It was tried on one statement of each kind first. It said nothing about the
ones below, all of which Microsoft's pages list as unsupported. Pages read 2026-12-24.
"""

import json
import re

import pytest

from matterfab import local_warehouse as wh

# What the compiler lets through, with an example that has to be caught.
MISSED_BY_THE_COMPILER = {
    "tinyint": (r"\bTINYINT\b", "CREATE TABLE gold.a (n TINYINT NOT NULL);"),
    "datetime2 beyond 6 digits": (r"\b(DATETIME2|TIME)\b(?!\([0-6]\))", "CREATE TABLE gold.a (t DATETIME2(7) NULL);"),
    "identity that is not bigint": (r"(?<!BIGINT) IDENTITY\b(?!_)", "CREATE TABLE gold.a (id INT IDENTITY NOT NULL);"),
    "key inside create table": (r"CREATE TABLE[^;]*\b(PRIMARY KEY|UNIQUE|REFERENCES)\b", "CREATE TABLE gold.a (id BIGINT PRIMARY KEY NONCLUSTERED NOT ENFORCED);"),
    "computed column": (r"CREATE TABLE[^;]*\n?\s*\w+ AS ", "CREATE TABLE gold.a (id BIGINT NOT NULL, twice AS id * 2);"),
    "recursive query": (r"\bWITH (\w+) AS \((?:(?!\n\)).)*\b(FROM|JOIN) \1\b", "WITH n AS (SELECT 1 AS i UNION ALL SELECT i + 1 FROM n) SELECT i FROM n;"),
    "isolation level": (r"SET TRANSACTION ISOLATION", "SET TRANSACTION ISOLATION LEVEL SNAPSHOT;"),
    "savepoint": (r"\bSAVE TRAN", "SAVE TRANSACTION s;"),
}


def code(text):
    """Without comments and string literals, which are allowed to say anything."""
    return re.sub(r"'[^'\n]*'", "''", re.sub(r"--[^\n]*", "", text))


ITEM_SQL = {p.relative_to(wh.ITEM).as_posix(): code(p.read_text(encoding="utf-8")) for p in wh.ITEM.rglob("*.sql")}


@pytest.mark.parametrize("name", MISSED_BY_THE_COMPILER)
def test_nothing_fabric_refuses_is_in_the_item(name):
    pattern, example = MISSED_BY_THE_COMPILER[name]
    assert re.search(pattern, example, re.S), "the pattern does not catch its own example"
    assert [f for f, text in ITEM_SQL.items() if re.search(pattern, text, re.S)] == []


def test_only_the_lake_views_reach_into_the_lakehouse():
    """One folder to change when a lakehouse is renamed or a stage swaps it. A three part
    name for the warehouse's own tables breaks its Git sync."""
    reaching = {f for f, text in ITEM_SQL.items() if re.search(r"\b\w+\.\w+\.\w+\b", text)}
    assert reaching == {f for f in ITEM_SQL if f.startswith("lake/Views/")}
    for f in reaching:
        assert re.findall(r"\b\w+\.\w+\.\w+\b", ITEM_SQL[f]) == [f"lh_matter.silver.{f[11:-4]}"]


def test_the_local_run_leaves_out_nothing_but_the_unenforced_keys():
    assert {p.relative_to(wh.ITEM).as_posix() for p in wh.item_files()} == set(ITEM_SQL)
    left_out = [b for p in wh.item_files() for b in wh.batches(p.read_text(encoding="utf-8")) if not wh.runs_here(b)]
    everything = "\n".join(ITEM_SQL.values())
    assert len(left_out) == everything.count("NOT ENFORCED") == everything.count("ADD CONSTRAINT") > 0


def test_every_table_the_model_will_read_declares_a_key():
    for f, text in ITEM_SQL.items():
        if f.startswith("gold/Tables/") and not f.endswith("load_state.sql"):
            assert "PRIMARY KEY NONCLUSTERED" in text, f


def test_the_pipeline_loads_gold_last_and_with_the_same_date():
    pipeline = json.loads((wh.REPO / "fabric" / "pl_land_bronze.DataPipeline" / "pipeline-content.json").read_text(encoding="utf-8"))
    gold = next(a for a in pipeline["properties"]["activities"] if a["name"] == "Load gold")
    assert gold["dependsOn"] == [{"activity": "Load silver", "dependencyConditions": ["Succeeded"]}]
    call = gold["typeProperties"]
    schema, proc = re.fullmatch(r"\[(\w+)\]\.\[(\w+)\]", call["storedProcedureName"]).groups()
    text = ITEM_SQL[f"{schema}/StoredProcedures/{proc}.sql"]
    [(name, kind)] = re.findall(rf"CREATE PROCEDURE {schema}\.{proc} @(\w+) (\w+)", text)
    assert {n: (p["type"].upper(), p["value"]["value"]) for n, p in call["storedProcedureParameters"].items()} == {
        name: (kind, "@pipeline().parameters.load_date")}
    platform = json.loads((wh.ITEM / ".platform").read_text(encoding="utf-8"))
    assert gold["linkedService"]["properties"]["typeProperties"]["artifactId"] == platform["config"]["logicalId"]
