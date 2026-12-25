"""The figures in the newest gold record, worked out again with no SQL and no Spark.

measure_gold.py prices every alternative against gold itself, so an error in gold would
move both sides together.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from matterfab import generator, practice_map, replay

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def firm():
    return generator.build(list(practice_map.load()))


@pytest.fixture(scope="module")
def record():
    return json.loads(sorted((REPO / "measurements").glob("gold-*.json"))[-1].read_text(encoding="utf-8"))


def value(e, cents):
    return e["hours_tenths"] * cents // 10


def in_force(rates, day):
    [r] = [r for r in rates if r["effective_from"] <= day and (r["effective_to"] is None or day < r["effective_to"])]
    return r["rate_cents"]


def rates_of(firm):
    return {t.tk_id: t.rates for t in firm["timekeepers"]}


@pytest.fixture(scope="module")
def right(firm):
    rates = rates_of(firm)
    return {e["entry_id"]: value(e, in_force(rates[e["tk_id"]], e["worked_on"])) for e in firm["entries"]}


def priced(pairs, right):
    pairs = list(pairs)
    gaps = [cents - right[i] for i, cents in pairs]
    return {"rows": len(pairs), "extra_rows": len(pairs) - len({i for i, _ in pairs}), "standard_cents": sum(c for _, c in pairs),
            "rows_at_another_value": sum(g != 0 for g in gaps),
            "over_cents": sum(g for g in gaps if g > 0), "under_cents": -sum(g for g in gaps if g < 0)}


def test_the_joins(firm, record, right):
    rates = rates_of(firm)
    def between(e):
        for r in rates[e["tk_id"]]:
            if r["effective_from"] <= e["worked_on"] and (r["effective_to"] is None or e["worked_on"] <= r["effective_to"]):
                yield e["entry_id"], value(e, r["rate_cents"])
    assert record["joins"] == {
        "as_of": priced(right.items(), right),
        "stamped": priced(((e["entry_id"], e["worked_cents"]) for e in firm["entries"]), right),
        "latest_rate": priced(((e["entry_id"], value(e, rates[e["tk_id"]][-1]["rate_cents"])) for e in firm["entries"]), right),
        "between": priced((p for e in firm["entries"] for p in between(e)), right),
    }
    assert record["joins"]["between"]["extra_rows"] > 0


def test_the_loads(firm, record, right):
    drops = [replay.known_by(firm, date.fromisoformat(l["load_date"]), whole_day=l["load_date"] == generator.AS_OF.isoformat())
             for l in record["loads"]]
    once, noticed, moved = {}, {}, []
    was = {}
    for drop in drops:
        rates = rates_of(drop)
        now = {e["entry_id"]: value(e, in_force(rates[e["tk_id"]], e["worked_on"])) for e in drop["entries"]}
        period = {e["entry_id"]: max(r["effective_from"] for r in rates[e["tk_id"]] if r["effective_from"] <= e["worked_on"])
                  for e in drop["entries"]}
        moved.append(sum(period[i] != was[i] for i in was))
        was = period
        for i, cents in now.items():
            once.setdefault(i, cents)
        for tk, rs in rates.items():
            today = in_force(rs, drop["as_of"])
            seen = noticed.setdefault(tk, [(date(1900, 1, 1), today)])
            if seen[-1][1] != today:
                seen.append((drop["as_of"], today))
    assert [l["entries_moved_to_another_period"] for l in record["loads"]] == moved
    assert sum(moved) > 0
    assert [l["entries"] for l in record["loads"]] == [len(d["entries"]) for d in drops]

    since = date.fromisoformat(record["loading"]["since"])
    recent = [e for e in firm["entries"] if e["worked_on"] >= since]
    def by_load(e):
        return max((frm, cents) for frm, cents in noticed[e["tk_id"]] if frm <= e["worked_on"])[1]
    assert record["loading"] == {
        "since": since.isoformat(),
        "as_of": priced(((e["entry_id"], right[e["entry_id"]]) for e in recent), right),
        "insert_only": priced(((e["entry_id"], once[e["entry_id"]]) for e in recent), right),
        "dated_by_load": priced(((e["entry_id"], value(e, by_load(e))) for e in recent), right),
    }


def test_the_facts_add_up_to_the_firm(firm, record, right):
    billed_lines = {i["invoice_id"]: sum(l["billed_cents"] != 0 for l in i["lines"]) for i in firm["invoices"]}
    assert record["facts"] == {
        "fact_time_entry": {"rows": len(firm["entries"]), "cents": sum(right.values())},
        "fact_billing": {"rows": sum(len(i["lines"]) for i in firm["invoices"]), "cents": sum(i["billed_cents"] for i in firm["invoices"])},
        "fact_collection": {"rows": sum(billed_lines[p["invoice_id"]] for p in firm["payments"]),
                            "cents": sum(p["amount_cents"] for p in firm["payments"])},
    }
    assert [l["off_from_bronze"] for l in record["loads"]] == [
        {"time_entries": [0, 0], "invoice_lines": [0, 0], "payments": [0, 0]}] * len(record["loads"])
