"""The semantic model's measures on a firm small enough to do on paper.

Ada is a partner at $1,000 in 2025 and $1,100 from January. Ben is an associate at $500 and
is promoted to $600 on 1 February 2026. Every expected figure below was worked out by hand
from these rows and none was copied from a run.
"""

import re
from datetime import date, timedelta

import pytest

from matterfab.local_warehouse import ITEM as WAREHOUSE
from matterfab.model import ITEM, Model, definition, source_tables


def D(s):
    return date.fromisoformat(s)


# entry, rate period and matter. Then the day, tenths of an hour, and dollars at standard.
ENTRIES = [
    ("E1", 1, 1, "2025-12-30", 20, 2000),
    ("E2", 2, 1, "2026-01-10", 10, 1100),
    ("E3", 3, 1, "2026-01-20", 40, 2000),
    ("E4", 4, 1, "2026-02-05", 50, 3000),
    ("E5", 3, 2, "2026-01-25", 20, 1000),
    ("E6", 2, 2, "2026-02-10", 5, 550),    # on no invoice yet
    ("E7", 4, 1, "2026-02-20", 10, 600),
    ("E8", 2, 3, "2026-02-12", 10, 1100),
]
# invoice, date, then what each entry was billed at
INVOICES = [
    ("I1", "2026-01-31", {"E1": 1800, "E2": 1100, "E3": 1500}),
    ("I2", "2026-02-28", {"E4": 2400, "E7": 0}),
    ("I3", "2026-02-28", {"E5": 1000}),    # Kestrel has paid nothing
    ("I4", "2026-02-28", {"E8": 0}),       # written off whole
]
# payment, invoice and date. Then the share of each line. P1 is half of I1 and P2 a quarter.
PAYMENTS = [
    ("P1", "I1", "2026-02-15", {"E1": 900, "E2": 550, "E3": 750}),
    ("P2", "I1", "2026-03-10", {"E1": 450, "E2": 275, "E3": 375}),
    ("P3", "I2", "2026-03-20", {"E4": 1200}),
]


def star():
    person = {1: ("TK1", "Ada Orr", "Partner", 1000), 2: ("TK1", "Ada Orr", "Partner", 1100),
              3: ("TK2", "Ben Pike", "Associate", 500), 4: ("TK2", "Ben Pike", "Senior Associate", 600)}
    span = {1: ("2025-01-01", "2026-01-01"), 2: ("2026-01-01", "9999-12-31"),
            3: ("2025-01-01", "2026-02-01"), 4: ("2026-02-01", "9999-12-31")}
    entry = {e[0]: e for e in ENTRIES}
    sent = {i: D(d) for i, d, _ in INVOICES}
    days = [D("2025-01-01") + timedelta(days=n) for n in range(730)]
    return {
        "dim_date": [{"date_day": d, "year_number": d.year, "quarter_number": (d.month + 2) // 3, "month_number": d.month,
                      "month_start": d.replace(day=1), "year_month": d.isoformat()[:7]} for d in days],
        "dim_timekeeper": [{"timekeeper_key": k, "timekeeper_id": p[0], "full_name": p[1], "title": p[2],
                            "user_principal_name": f"{p[0]}@firm.example", "standard_rate_cents": p[3] * 100,
                            "valid_from": D(span[k][0]), "valid_to_exclusive": D(span[k][1]), "rate_entered_on": D(span[k][0])}
                           for k, p in person.items()],
        "dim_matter": [{"matter_key": k, "matter_id": f"M{k}", "client_id": f"C{k}", "client_name": c, "practice_code": p,
                        "area_of_law": p, "service": "Advice", "responsible_timekeeper_id": "TK1",
                        "opened_on": D("2025-01-05"), "closed_on": None}
                       for k, c, p in ((1, "Calder", "TAX"), (2, "Kestrel", "LIT"), (3, "Lindqvist", "LIT"))],
        # Ada is walled off from Kestrel. Ben has nothing to do with Lindqvist.
        "matter_access": [{"user_principal_name": f"{who}@firm.example", "matter_key": k}
                          for who, k in (("tk1", 1), ("tk1", 3), ("tk2", 1), ("tk2", 2))],
        "fact_time_entry": [{"entry_id": e, "timekeeper_key": k, "matter_key": m, "worked_on": D(w), "recorded_on": D(w),
                             "hours_tenths": h, "stamped_cents": v * 100, "standard_cents": v * 100} for e, k, m, w, h, v in ENTRIES],
        "fact_billing": [{"invoice_id": i, "entry_id": e, "timekeeper_key": entry[e][1], "matter_key": entry[e][2],
                          "invoice_date": D(d), "worked_on": D(entry[e][3]), "standard_cents": entry[e][5] * 100,
                          "billed_cents": b * 100} for i, d, lines in INVOICES for e, b in lines.items()],
        "fact_collection": [{"payment_id": p, "invoice_id": i, "entry_id": e, "timekeeper_key": entry[e][1],
                             "matter_key": entry[e][2], "paid_on": D(d), "invoice_date": sent[i], "collected_cents": c * 100}
                            for p, i, d, lines in PAYMENTS for e, c in lines.items()],
    }


NAMES = ("Hours", "Average rate", "Timekeepers", "Worked value", "Not yet billed", "Value of billed work", "Billed",
         "Written down", "Billing realization", "Collected", "Collected on these invoices", "Still owed",
         "Collection rate", "Overall realization")
MONTH, CLIENT, TITLE, WHO = "Calendar__year_month", "Matter__client_name", "Timekeeper__title", "Timekeeper__full_name"
_ = None

# One line a slice, in the order of NAMES. None is a blank, which a report shows as empty.
BY_HAND = [
    ({}, (16.5, 11350 / 16.5, 2, 11350, 550, 10800, 7800, 3000, 7800 / 10800, 4500, 4500, 3300, 4500 / 7800, 4500 / 10800)),
    ({MONTH: "2025-12"}, (2, 1000, 1, 2000, 0, _, _, _, _, _, _, _, _, _)),
    ({MONTH: "2026-01"}, (7, 4100 / 7, 2, 4100, 0, 5100, 4400, 700, 4400 / 5100, _, 3300, 1100, 0.75, 3300 / 5100)),
    ({MONTH: "2026-02"}, (7.5, 700, 2, 5250, 550, 5700, 3400, 2300, 3400 / 5700, 2200, 1200, 2200, 1200 / 3400, 1200 / 5700)),
    # Money came in and nothing was sent. The rate has no invoices to be about.
    ({MONTH: "2026-03"}, (_, _, _, _, _, _, _, _, _, 2300, _, _, _, _)),
    # Paid nothing. 0% and not blank.
    ({CLIENT: "Kestrel"}, (2.5, 620, 2, 1550, 550, 1000, 1000, 0, 1, _, _, 1000, 0, 0)),
    # Billed at nothing, so there is nothing to collect and no rate to give.
    ({CLIENT: "Lindqvist"}, (1, 1100, 1, 1100, 0, 1100, 0, 1100, 0, _, _, 0, _, 0)),
    # Ben's January hours stay with the title he held then, and so does the cash for them.
    ({TITLE: "Associate"}, (6, 500, 1, 3000, 0, 3000, 2500, 500, 2500 / 3000, 1125, 1125, 1375, 0.45, 0.375)),
    ({TITLE: "Senior Associate"}, (6, 600, 1, 3600, 0, 3600, 2400, 1200, 2400 / 3600, 1200, 1200, 1200, 0.5, 1200 / 3600)),
    ({WHO: "Ben Pike"}, (12, 550, 1, 6600, 0, 6600, 4900, 1700, 4900 / 6600, 2325, 2325, 2575, 2325 / 4900, 2325 / 6600)),
    ({WHO: "Ada Orr", MONTH: "2026-02"}, (1.5, 1100, 1, 1650, 550, 1100, 0, 1100, 0, 1450, _, 0, _, 0)),
]


def same(got, want):
    # Blank against zero is the difference several of these measures exist for.
    return got is None if want is None else got is not None and got == pytest.approx(want, rel=1e-12, abs=1e-9)


@pytest.fixture(scope="module")
def model():
    return Model(star())


@pytest.mark.parametrize("where, want", BY_HAND, ids=[" ".join(w.values()) or "everything" for w, _w in BY_HAND])
def test_every_measure_by_hand(model, where, want):
    got = dict(zip(NAMES, model(*NAMES, **where)))
    assert {n: (got[n], w) for n, w in zip(NAMES, want) if not same(got[n], w)} == {}


def test_no_measure_is_left_out():
    assert sorted(NAMES) == sorted(m["name"] for t in definition()["tables"] for m in t["measures"])


# A wrong version of each. The paper firm has to be able to tell the two apart, or agreeing
# with it means nothing.
OTHER_WAYS = {
    "Hours": "SUM ( 'Time entry'[hours_tenths] )",
    "Average rate": "DIVIDE ( AVERAGE ( Timekeeper[standard_rate_cents] ), 100 )",
    "Timekeepers": "COUNTROWS ( SUMMARIZE ( 'Time entry', Timekeeper[timekeeper_key] ) )",
    "Worked value": "DIVIDE ( SUM ( 'Invoice line'[standard_cents] ), 100 )",
    "Not yet billed": "[Worked value] - [Value of billed work]",
    "Value of billed work": "[Worked value]",
    "Billed": "[Collected]",
    "Written down": "[Worked value] - [Billed]",
    "Billing realization": "DIVIDE ( [Billed], [Worked value] )",
    "Collected": "CALCULATE ( DIVIDE ( SUM ( Cash[collected_cents] ), 100 ), REMOVEFILTERS ( Calendar ), "
                 "TREATAS ( VALUES ( Calendar[date_day] ), Cash[invoice_date] ) )",
    # Without REMOVEFILTERS the payment has to land in the month of its own invoice.
    "Collected on these invoices": "CALCULATE ( [Collected], TREATAS ( VALUES ( Calendar[date_day] ), Cash[invoice_date] ) )",
    "Still owed": "[Billed] - [Collected]",
    "Collection rate": "DIVIDE ( [Collected on these invoices], [Billed] )",
    "Overall realization": "DIVIDE ( [Collected on these invoices], [Value of billed work] )",
}


@pytest.mark.parametrize("name", NAMES)
def test_the_paper_firm_can_tell_a_wrong_version_apart(name):
    wrong = Model(star(), {name: OTHER_WAYS[name]})
    i = NAMES.index(name)
    assert [w for w, want in BY_HAND if not same(wrong(name, **w)[0], want[i])]


def test_the_zero_goes_inside_the_division():
    """Outside it, every month with no invoices at all gets a rate of 0%."""
    m = Model(star(), {"Outside": "DIVIDE ( [Collected on these invoices], [Billed] ) + 0"})
    march = {MONTH: "2026-03"}
    assert m("Outside", "Collection rate", **march) == [0, None]
    assert m("Outside", "Collection rate", **{CLIENT: "Kestrel"}) == [0, 0]


def test_half_a_load_keeps_the_money_and_loses_the_name():
    """Direct Lake can pick up new facts before the new rate period they point at."""
    s = star()
    s["dim_timekeeper"] = [t for t in s["dim_timekeeper"] if t["title"] != "Senior Associate"]
    m = Model(s)
    assert m("Worked value", "Billed") == [11350, 7800]
    assert m("Worked value", "Billed", Timekeeper__full_name="Ben Pike") == [3000, 2500]
    # Two people and a row with no name on it.
    assert m("Timekeepers") == [3]


def test_every_model_column_comes_from_the_warehouse_table_it_names():
    kinds = {"BIGINT": "int64", "INT": "int64", "DATE": "dateTime"}
    text = {n: (ITEM / "definition" / "tables" / f"{n}.tmdl").read_text(encoding="utf-8")
            for n in source_tables()}
    for name, table in source_tables().items():
        ddl = (WAREHOUSE / "gold" / "Tables" / f"{table}.sql").read_text(encoding="utf-8")
        body = re.search(r"CREATE TABLE gold\.\w+ \((.*?)\n\);", ddl, re.S)[1]
        want = [(n, n, kinds.get(t, "string")) for n, t in re.findall(r"^\s+(\w+)\s+([A-Z0-9]+)", body, re.M)]
        got = [(n, src, kind) for n, kind, src in
               re.findall(r"^\tcolumn (\w+)\n\t\tdataType: (\w+)\n(?:\t\t(?!sourceColumn).*\n)*\t\tsourceColumn: (\w+)$", text[name], re.M)]
        assert got == want, name


def test_each_fact_reaches_every_dimension_once_and_one_date_is_live():
    live = [(r["from_table"], r["from_column"], r["to_table"]) for r in definition()["relationships"]]
    assert all(r["is_active"] for r in definition()["relationships"])
    assert sorted((f, t) for f, _c, t in live) == sorted(
        (f, t) for f in ("Time entry", "Invoice line", "Cash") for t in ("Calendar", "Timekeeper", "Matter"))
    assert {(f, c) for f, c, t in live if t == "Calendar"} == {
        ("Time entry", "worked_on"), ("Invoice line", "invoice_date"), ("Cash", "paid_on")}
