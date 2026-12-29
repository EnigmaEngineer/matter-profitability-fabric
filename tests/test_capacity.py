"""The day's capacity is counted from the pipeline file and never totalled."""

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("capacity_day", REPO / "scripts" / "capacity_day.py")
capacity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capacity)


def pipeline():
    return json.loads((REPO / "fabric/pl_land_bronze.DataPipeline/pipeline-content.json").read_text(encoding="utf-8"))["properties"]


def test_a_loop_counts_once_and_its_body_once_per_item():
    small = {"parameters": {"names": {"defaultValue": ["a", "b", "c"]}}, "activities": [
        {"type": "Wait", "typeProperties": {}},
        {"type": "ForEach", "typeProperties": {"items": {"value": "@pipeline().parameters.names"}, "activities": [
            {"type": "Copy", "typeProperties": {}}, {"type": "Lookup", "typeProperties": {}}]}}]}
    assert capacity.activity_runs(small) == {"Wait": 1, "ForEach": 1, "Copy": 3, "Lookup": 3}


def test_the_shipped_pipeline():
    assert capacity.activity_runs(pipeline()) == {
        "ForEach": 2, "Copy": 8, "TridentNotebook": 1, "SqlServerStoredProcedure": 1, "Wait": 1, "PBISemanticModelRefresh": 1}


def test_the_sums_by_hand():
    d = capacity.work_out(capacity.activity_runs(pipeline()), 10, 50)
    assert (d["copies"], d["other_runs"], d["orchestration_cu_hours"]) == (8, 6, 0.0336)
    # 8 cores at two to a unit, and 48 / 4.
    assert (d["notebook_cu_on_one_node"], d["notebook_hours_that_fill_an_f2_day"]) == (4, 12)
    assert d["warehouse_cu_per_vnode"] == 2.152
    # 48 x 0.18 = 8.64 and 50 / 8.64 = 5.79.
    assert (d["f2_usd_per_day_at_the_example_price"], d["days_until_one_f2_spends_the_budget"]) == (8.64, 5.8)
    assert d["load_cu_hours"] is None


def test_the_newest_record_is_what_the_files_say_now():
    path = sorted((REPO / "measurements").glob("capacity-*.json"))[-1]
    record, now = json.loads(path.read_text(encoding="utf-8")), capacity.measure()
    assert record.pop("measured_on") <= now.pop("measured_on")
    assert record == now
    variables = (REPO / "infra" / "variables.tf").read_text(encoding="utf-8")
    assert f"default = {now['day']['monthly_budget_usd']}\n" in variables.split('"monthly_budget_usd"')[1].split("}")[0]


def test_each_rate_has_a_page_and_a_sentence_with_the_figure_in_it():
    words = {2: "two", 4: "four"}
    for value, page, says in capacity.RATES.values():
        assert page and (str(value) in says or words.get(value, "?") in says), says
