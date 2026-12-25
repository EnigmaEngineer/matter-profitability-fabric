"""Grades the generated exports by reading them back the way bronze will.

These parse the CSV and JSON files rather than the generator's objects. A check on
the objects would be the generator agreeing with itself. The rate lookup here is
written again from rates.csv for the same reason.
"""

import csv
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from matterfab import exports, generator, practice_map

REPO = Path(__file__).resolve().parents[1]
AS_OF = generator.AS_OF.isoformat()


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    root = tmp_path_factory.mktemp("exports")
    firm = generator.build(list(practice_map.load()))
    exports.write(firm, root)
    return root


def rows(out, name):
    with (out / "sftp" / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pages(out, name):
    folder = out / "rest" / name
    items, cursor, seen = [], "page-0001", 0
    while cursor:
        doc = json.loads((folder / f"{cursor}.json").read_text(encoding="utf-8"))
        items += doc["items"]
        cursor = doc["next_cursor"]
        seen += 1
    assert seen == len(list(folder.glob("page-*.json"))), "a page is not reachable by cursor"
    return items


def cents(usd: str) -> int:
    return int(Decimal(usd) * 100)


def test_the_same_seed_writes_the_same_bytes(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        exports.write(generator.build(list(practice_map.load())), d)
    fa = exports.describe([p for p in a.rglob("*") if p.is_file()], a)
    fb = exports.describe([p for p in b.rglob("*") if p.is_file()], b)
    assert fa == fb


def test_the_newest_record_still_describes_what_the_generator_writes(out):
    """A generator edit that changes the firm has to come with a new record.

    Reads the newest record by date rather than one named here, so a re-measure is
    picked up without anybody editing this file.
    """
    newest = sorted((REPO / "measurements").glob("exports-*.json"))[-1]
    record = json.loads(newest.read_text(encoding="utf-8"))
    fresh = exports.describe([p for p in out.rglob("*") if p.is_file()], out)
    assert fresh == record["files"]


def test_nothing_is_dated_after_the_cutoff(out):
    assert max(r["recorded_on"] for r in rows(out, "time_entries.csv")) <= AS_OF
    assert max(i["invoiceDate"] for i in pages(out, "invoices")) <= AS_OF
    assert max(p["paidOn"] for p in pages(out, "payments")) <= AS_OF


def test_rate_periods_do_not_overlap_or_leave_gaps(out):
    by_tk = defaultdict(list)
    for r in rows(out, "rates.csv"):
        by_tk[r["timekeeper_id"]].append(r)
    for tk, rs in by_tk.items():
        rs.sort(key=lambda r: r["effective_from"])
        for a, b in zip(rs, rs[1:]):
            assert a["effective_to_exclusive"] == b["effective_from"], tk
            # Two people hired in 2025 used to carry an empty 2024 period. The dates joined
            # up, so nothing here noticed, and their 2025 time was stamped at its rate.
            assert a["effective_from"] < a["effective_to_exclusive"], tk
        assert rs[-1]["effective_to_exclusive"] == "", tk


def test_each_entry_carries_the_rate_known_when_it_was_recorded(out):
    """Rewritten from rates.csv. Not generator.rate_known_on, which is what is graded."""
    by_tk = defaultdict(list)
    for r in rows(out, "rates.csv"):
        by_tk[r["timekeeper_id"]].append(r)
    late = 0
    for e in rows(out, "time_entries.csv"):
        known = [r for r in by_tk[e["timekeeper_id"]]
                 if r["entered_on"] <= e["recorded_on"] and r["effective_from"] <= e["worked_on"]]
        stamped = max(known, key=lambda r: r["effective_from"])["standard_rate_usd"]
        assert e["rate_usd"] == stamped, e["entry_id"]
        in_force = [r for r in by_tk[e["timekeeper_id"]] if r["effective_from"] <= e["worked_on"]
                    and (r["effective_to_exclusive"] == "" or e["worked_on"] < r["effective_to_exclusive"])]
        assert len(in_force) == 1
        late += in_force[0]["standard_rate_usd"] != stamped
    # The data has to contain some, or the as of join in gold has nothing to find.
    assert late > 0


def test_amount_is_hours_times_rate_to_the_cent(out):
    for e in rows(out, "time_entries.csv"):
        assert Decimal(e["hours"]) * Decimal(e["rate_usd"]) == Decimal(e["amount_usd"]), e["entry_id"]


def test_invoice_lines_agree_with_the_csv_across_the_two_money_shapes(out):
    amount = {e["entry_id"]: cents(e["amount_usd"]) for e in rows(out, "time_entries.csv")}
    billed_once = set()
    for inv in pages(out, "invoices"):
        assert inv["billedAmountCents"] == sum(l["billedAmountCents"] for l in inv["lines"])
        for line in inv["lines"]:
            assert line["timeEntryId"] not in billed_once, "an entry was billed twice"
            billed_once.add(line["timeEntryId"])
            assert line["workedAmountCents"] == amount[line["timeEntryId"]]
            assert 0 <= line["billedAmountCents"] <= line["workedAmountCents"]


def test_an_invoice_bills_only_its_own_period_and_only_what_was_recorded_before_it(out):
    entry = {e["entry_id"]: e for e in rows(out, "time_entries.csv")}
    for inv in pages(out, "invoices"):
        for line in inv["lines"]:
            e = entry[line["timeEntryId"]]
            assert e["matter_id"] == inv["matterId"]
            # Late entries roll forward into a later bill, so only the end is a bound.
            assert e["worked_on"] <= inv["periodEnd"], (inv["invoiceId"], e["entry_id"])
            assert e["recorded_on"] < inv["invoiceDate"], (inv["invoiceId"], e["entry_id"])


def test_collections_never_exceed_the_bill(out):
    billed = {i["invoiceId"]: i["billedAmountCents"] for i in pages(out, "invoices")}
    paid = defaultdict(int)
    for p in pages(out, "payments"):
        paid[p["invoiceId"]] += p["amountCents"]
    for inv, amt in paid.items():
        assert amt <= billed[inv], inv


def test_no_walled_timekeeper_recorded_time_on_the_walled_matter(out):
    walls = {(w["matter_id"], w["timekeeper_id"]) for w in rows(out, "ethical_walls.csv")}
    assert walls
    for e in rows(out, "time_entries.csv"):
        assert (e["matter_id"], e["timekeeper_id"]) not in walls, e["entry_id"]


def test_every_wall_blocks_somebody_who_was_otherwise_eligible(out):
    """A wall against somebody outside the practice group tests nothing in the security model."""
    groups = {t["timekeeper_id"]: set(t["practice_groups"].split("|")) for t in rows(out, "timekeepers.csv")}
    code = {m["matter_id"]: m["practice_code"] for m in rows(out, "matters.csv")}
    for w in rows(out, "ethical_walls.csv"):
        assert code[w["matter_id"]] in groups[w["timekeeper_id"]], w["wall_id"]
    assert any(len(groups[w["timekeeper_id"]]) > 1 for w in rows(out, "ethical_walls.csv"))


def test_no_time_is_recorded_as_worked_on_a_weekend(out):
    for e in rows(out, "time_entries.csv"):
        assert date.fromisoformat(e["worked_on"]).weekday() < 5, e["entry_id"]


def test_the_csv_uses_lf_line_endings(out):
    data = (out / "sftp" / "time_entries.csv").read_bytes()
    assert b"\r\n" not in data
