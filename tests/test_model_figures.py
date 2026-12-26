"""The newest model record, worked out again from the generated firm.

No SQL, no DAX and no gold tables. scripts/measure_model.py reads one star twice, so a
mistake in the star would sit on both sides of its comparison.
"""

import json
from collections import defaultdict
from pathlib import Path

import pytest

from matterfab import generator, practice_map

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def firm():
    return generator.build(list(practice_map.load()))


@pytest.fixture(scope="module")
def record():
    return json.loads(sorted((REPO / "measurements").glob("model-*.json"))[-1].read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def worth(firm):
    rates = {t.tk_id: t.rates for t in firm["timekeepers"]}
    return {e["entry_id"]: e["hours_tenths"] * next(
        r["rate_cents"] for r in rates[e["tk_id"]]
        if r["effective_from"] <= e["worked_on"] and (r["effective_to"] is None or e["worked_on"] < r["effective_to"])) // 10
        for e in firm["entries"]}


@pytest.fixture(scope="module")
def paid(firm):
    out = defaultdict(int)
    for p in firm["payments"]:
        out[p["invoice_id"]] += p["amount_cents"]
    return out


def month(d):
    return d.isoformat()[:7]


def test_the_totals(firm, record, worth, paid):
    billed = sum(i["billed_cents"] for i in firm["invoices"])
    on_invoices = sum(worth[l["entry_id"]] for i in firm["invoices"] for l in i["lines"])
    worked, cash, tenths = sum(worth.values()), sum(paid.values()), sum(e["hours_tenths"] for e in firm["entries"])
    assert record["total"] == pytest.approx({
        "Hours": tenths / 10, "Worked value": worked / 100, "Average rate": worked / tenths / 10,
        "Timekeepers": len({e["tk_id"] for e in firm["entries"]}), "Not yet billed": (worked - on_invoices) / 100,
        "Value of billed work": on_invoices / 100, "Billed": billed / 100, "Written down": (on_invoices - billed) / 100,
        "Billing realization": billed / on_invoices, "Collected": cash / 100, "Collected on these invoices": cash / 100,
        "Still owed": (billed - cash) / 100, "Collection rate": cash / billed, "Overall realization": cash / on_invoices,
    }, abs=1e-6)


def test_the_matters_that_would_have_gone_blank(firm, record, paid):
    q = record["quarter"]
    billed, cash = defaultdict(int), defaultdict(list)
    for i in firm["invoices"]:
        d = i["invoice_date"]
        if (d.year, (d.month + 2) // 3) == (q["year"], q["quarter"]):
            billed[i["matter_id"]] += i["billed_cents"]
            cash[i["matter_id"]] += [paid[i["invoice_id"]]] if i["invoice_id"] in paid else []
    silent = [m for m in billed if billed[m] and not cash[m]]
    assert (q["billed_matters"], q["blank_without_zero"], q["blank_as_shipped"]) == (
        sum(b != 0 for b in billed.values()), len(silent), 0)
    assert q["still_owed_by_the_blank_ones"] == pytest.approx(sum(billed[m] for m in silent) / 100)
    assert q["still_owed"] == pytest.approx(sum(b - sum(cash[m]) for m, b in billed.items() if b) / 100)


def test_the_months_over_100_percent(firm, record, worth, paid):
    worked, value, billed, came_in, for_these = (defaultdict(int) for _ in range(5))
    for e in firm["entries"]:
        worked[month(e["worked_on"])] += worth[e["entry_id"]]
    for i in firm["invoices"]:
        m = month(i["invoice_date"])
        billed[m] += i["billed_cents"]
        value[m] += sum(worth[l["entry_id"]] for l in i["lines"])
        for_these[m] += paid[i["invoice_id"]]
    for p in firm["payments"]:
        came_in[month(p["paid_on"])] += p["amount_cents"]
    for name, top, bottom, right, under in (("collection", came_in, billed, for_these, billed),
                                            ("realization", billed, worked, billed, value)):
        bare = {m: top[m] / bottom[m] for m in bottom if m in top}
        high = max(bare, key=bare.get)
        assert record["months"][name] == {
            "months": len(bare), "over_100_percent": sum(v > 1 for v in bare.values()),
            "highest": {"month": high, "bare": pytest.approx(bare[high], abs=1e-6),
                        "shipped": pytest.approx(right[high] / under[high], abs=1e-6)}}


def test_dax_and_sql_agreed_on_every_value(record):
    c = record["compared"]
    assert c["apart"] == []
    assert c["values"] == c["measures"] * sum(c["slices"].values())
    # Blank against blank is agreement about nothing, so most of them must not be that.
    assert c["blank_on_both_sides"] < c["values"] / 5
