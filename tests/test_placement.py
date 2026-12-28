"""The rule in SQL on the paper firm from test_gold, and the published comparison worked out again.

Ada may see M1 and M2. Ben is walled off from M2.
"""

import json
import re
import sys
from pathlib import Path

import pytest

from matterfab import generator, practice_map, walls
from matterfab import local_warehouse as wh
from test_gold import Warehouse, firm

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import measure_placement as placement  # noqa: E402

ADA, BEN, STRANGER = "ada.orr@firm.example", "ben.pike@firm.example", "somebody@firm.example"
RULE = placement.RULE.read_text(encoding="utf-8")


@pytest.fixture
def w(deployed):
    with wh.connect("wh_matter") as conn:
        w = Warehouse(conn)
        w.load(firm())
        yield w


def looks(w, login):
    with placement.acting_as(w.conn, login):
        return (placement.matters(w.conn), *(
            [r for r, in w.q(f"SELECT {c} FROM gold.{t} ORDER BY 1")] for c, t in (
                ("entry_id", "fact_time_entry"), ("entry_id", "fact_billing"), ("collected_cents", "fact_collection"),
                ("user_principal_name", "matter_access"))))


def test_what_each_person_sees_by_hand(w):
    with placement.rule_in_sql(w.conn, [ADA, BEN, STRANGER]):
        assert looks(w, ADA) == (["M1", "M2"], ["E1", "E2", "E3", "E4", "E5"], ["E1", "E2", "E3"], [50000, 50001], [ADA, ADA])
        assert looks(w, BEN) == (["M1"], ["E1", "E2", "E3", "E4"], ["E1", "E2", "E3"], [50000, 50001], [BEN])
        assert looks(w, STRANGER) == ([], [], [], [], [])
        with placement.acting_as(w.conn, BEN), pytest.raises(Exception, match="SELECT permission was denied"):
            w.q("SELECT * FROM gold.ethical_wall")
    # And nothing is left on the tables afterwards.
    assert placement.matters(w.conn) == ["M1", "M2"]
    assert w.q("SELECT COUNT(*) FROM sys.security_policies") == [(0,)]


def test_the_load_is_filtered_too_and_changes_nothing(w):
    before = w.everything()
    with placement.rule_in_sql(w.conn, []):
        with pytest.raises(Exception, match="no such matter for entry E1"):
            w.load()
        placement.execute(w.conn, "INSERT INTO walls.unfiltered VALUES ('dbo')")
        w.load()
    assert w.everything() == before


def test_a_hidden_bill_can_be_read_from_the_errors(w):
    """Nobody here may see M1, and its largest line is $900. M2 has no bill to find."""
    [(m1,), (m2,)] = w.q("SELECT matter_key FROM gold.dim_matter ORDER BY matter_id")
    with placement.rule_in_sql(w.conn, [STRANGER]), placement.acting_as(w.conn, STRANGER):
        assert [placement.largest_bill(w.conn, k)[0] for k in (m1, m2)] == [90000, 0]


def test_the_rule_covers_every_table_that_names_a_matter():
    """A table left out is a table everybody can read, and no engine would mention it."""
    keyed = {p.stem for p in (wh.ITEM / "gold" / "Tables").glob("*.sql") if re.search(r"^\s+matter_key\s", p.read_text(encoding="utf-8"), re.M)}
    assert set(re.findall(r"ON gold\.(\w+)", RULE)) == keyed


def test_the_rule_is_not_in_the_item_that_ships():
    assert [p for p in wh.ITEM.rglob("*.sql") if re.search(r"SECURITY POLICY|\bwalls\.", p.read_text(encoding="utf-8"))] == []


def test_the_newest_record_worked_out_again_from_the_firm():
    f = generator.build(list(practice_map.load()))
    r = json.loads(sorted((REPO / "measurements").glob("placement-*.json"))[-1].read_text(encoding="utf-8"))
    pairs, n = sum(map(len, walls.access(f).values())), len(f["walls"])
    everybody = len(f["timekeepers"]) * len(f["matters"])
    right = {"missing": 0, "extra": 0, "walls_open": 0}
    assert r["arms"] == {
        "sql_asked_in_sql": right, "model_role": right, "both_let_through": right,
        "sql_behind_a_report": {**right, "missing": pairs},
        "sql_behind_a_report_let_through": {"missing": 0, "extra": everybody - pairs, "walls_open": n}}
    assert r["measures_in_sql"] == {"values": 14 * len(f["timekeepers"]), "apart": []}
    assert r["new_wall_before_a_refresh"]["still_open"] == {"sql": False, "model": True}
    assert r["load_gold"] == {"rule applies to it": f"no such matter for entry {min(e['entry_id'] for e in f['entries'])}", "let through": "loaded"}
    top = {}
    for i in f["invoices"]:
        top[i["matter_id"]] = max([top.get(i["matter_id"], 0), *(l["billed_cents"] for l in i["lines"])])
    read = r["largest_bill_read_from_errors"]
    assert [[x["login"], x["matter"]] for x in read] == walls.walled_pairs(f)
    assert [x["cents"] for x in read] == [top[x["matter"]] for x in read] and all(x["right"] for x in read)
