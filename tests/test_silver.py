"""Silver graded on small hand written drops, through real Delta tables.

The drops are typed out here rather than generated, so a wrong answer can be found by
reading the test.
"""

import json
import shutil
from datetime import date

import pytest

from matterfab import bronze, silver

CODES = {"TAX": {"area_of_law": {"iri": "a1", "label": "Tax Law"},
                 "service": {"iri": "s1", "label": "Advice"}}}
E1 = ["TE1", "TK1", "M1", "2026-03-02", "2026-03-02", "1.5", "800.00", "1200.00", "research"]
E2 = ["TE2", "TK1", "M1", "2026-03-03", "2026-03-06", "0.1", "812.50", "81.25", "call, with client"]
INV1 = {"invoiceId": "INV1", "matterId": "M1", "invoiceDate": "2026-03-05", "periodStart": "2026-03-01",
        "periodEnd": "2026-03-31", "billedAmountCents": 100000,
        "lines": [{"timeEntryId": "TE1", "workedAmountCents": 120000, "billedAmountCents": 100000}]}
PAY1 = {"paymentId": "PAY1", "invoiceId": "INV1", "paidOn": "2026-03-06", "amountCents": 90000}


@pytest.fixture
def lake(spark, tmp_path):
    return Lake(spark, tmp_path)


class Lake:
    def __init__(self, spark, root):
        self.spark, self.files, self.tables = spark, root / "Files", root / "Tables"

    def csv(self, entity, day, header, rows):
        p = self.files / bronze.csv_path(entity, day)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [",".join(f'"{v}"' if "," in v else v for v in r) for r in [header.split(), *rows]]
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def pages(self, entity, day, *pages, finished=True):
        p = self.files / bronze.pages_path(entity, day)
        p.parent.mkdir(parents=True, exist_ok=True)
        last = len(pages) - 1
        p.write_text("".join(json.dumps({"items": items, "next_cursor": None if finished and i == last else "x"}) + "\n"
                             for i, items in enumerate(pages)), encoding="utf-8")

    def entries(self, day, *rows):
        self.csv("time_entries", day, "entry_id timekeeper_id matter_id worked_on recorded_on hours "
                 "rate_usd amount_usd narrative", rows)

    def small_tables(self, day, practice="TAX", wall_from="2026-01-01", closed="", rate="800.00", rate_to=""):
        self.csv("timekeepers", day, "timekeeper_id first_name last_name current_title user_principal_name "
                 "practice_groups hired_on", [["TK1", "A", "B", "Partner", "A.B@firm.example", "TAX|IP", "2024-01-01"]])
        self.csv("rates", day, "timekeeper_id title standard_rate_usd effective_from effective_to_exclusive entered_on",
                 [["TK1", "Partner", rate, "2026-01-01", rate_to, "2025-12-12"]])
        self.csv("clients", day, "client_id client_name", [["C1", "Calder"]])
        self.csv("matters", day, "matter_id client_id practice_code responsible_timekeeper_id opened_on closed_on",
                 [["M1", "C1", practice, "TK1", "2026-01-05", closed]])
        self.csv("ethical_walls", day, "wall_id matter_id timekeeper_id effective_from reason",
                 [["W1", "M1", "TK1", wall_from, "adverse"]])

    def load_entries(self, day):
        silver.load_time_entries(self.spark, str(self.files), str(self.tables), day)

    def load_invoices(self, day):
        silver.load_invoices(self.spark, str(self.files), str(self.tables), day)

    def load_payments(self, day):
        silver.load_payments(self.spark, str(self.files), str(self.tables), day)

    def run(self, day):
        silver.run(self.spark, str(self.files), str(self.tables), day, CODES)

    def reconcile(self, day):
        return silver.reconcile(self.spark, str(self.files), str(self.tables), day)

    def wrong(self, day):
        """Only the entities and counts that are not zero."""
        out = {}
        for name, r in self.reconcile(day).items():
            odd = {k: v for k, v in r.items() if v and k not in ("rows_in_the_drop", "cents_in_the_drop")}
            if odd:
                out[name] = odd
        return out

    def table(self, name):
        return [r.asDict() for r in self.spark.read.format("delta").load(str(self.tables / name)).collect()]

    def ids(self, name="time_entries", key="entry_id"):
        return sorted(r[key] for r in self.table(name))

    def held(self, entity="time_entries"):
        return {r["key"]: r["reason"] for r in self.table(f"quarantine_{entity}")}

    def version(self, name):
        return self.spark.sql(f"describe history delta.`{self.tables / name}`").count()


def edit(row, **changes):
    names = ("entry_id", "tk", "matter", "worked_on", "recorded_on", "hours", "rate", "amount", "narrative")
    row = list(row)
    for k, v in changes.items():
        row[names.index(k)] = v
    return row


def test_text_dollars_and_hours_become_exact_integers(lake):
    lake.entries("2026-03-06", E1, E2)
    lake.load_entries("2026-03-06")
    got = {r["entry_id"]: r for r in lake.table("time_entries")}
    assert (got["TE1"]["hours_tenths"], got["TE1"]["stamped_rate_cents"], got["TE1"]["worked_cents"]) == (15, 80000, 120000)
    assert (got["TE2"]["hours_tenths"], got["TE2"]["stamped_rate_cents"], got["TE2"]["worked_cents"]) == (1, 81250, 8125)
    assert got["TE2"]["worked_on"] == date(2026, 3, 3)
    assert got["TE2"]["recorded_on"] == date(2026, 3, 6)
    assert got["TE2"]["narrative"] == "call, with client"
    assert lake.held() == {}


@pytest.mark.parametrize("changes, reason", [
    ({"entry_id": ""}, "missing_key"),
    ({"tk": ""}, "no_timekeeper"),
    ({"matter": ""}, "no_matter"),
    ({"hours": ""}, "hours_shape"),
    ({"rate": ""}, "rate_shape"),
    ({"amount": ""}, "amount_shape"),
    ({"worked_on": "2026-02-30"}, "worked_on_not_a_date"),
    ({"recorded_on": "06/03/2026"}, "recorded_on_not_a_date"),
    ({"recorded_on": "2206-03-06"}, "recorded_after_the_export"),
    ({"worked_on": "2026-03-07"}, "recorded_before_it_was_worked"),
    ({"hours": "1.55"}, "hours_shape"),
    ({"rate": "800.005"}, "rate_shape"),
    ({"amount": "1200"}, "amount_shape"),
    ({"amount": "1200.01"}, "amount_is_not_hours_times_rate"),
])
def test_each_rule_refuses_the_row_that_breaks_it_and_only_that_row(lake, changes, reason):
    bad = edit(edit(E1, entry_id="TE9", recorded_on="2026-03-06"), **changes)
    lake.entries("2026-03-06", E1, bad)
    lake.load_entries("2026-03-06")
    assert lake.ids() == ["TE1"]
    assert list(lake.held().values()) == [reason]


def test_both_copies_of_a_repeated_key_are_held(lake):
    lake.entries("2026-03-06", E1, E2, edit(E2, hours="0.2", amount="162.50"))
    lake.load_entries("2026-03-06")
    assert lake.ids() == ["TE1"]
    assert [r["reason"] for r in lake.table("quarantine_time_entries")] == ["repeated_key"] * 2


def test_a_repeat_is_seen_even_when_one_copy_is_behind_the_watermark(lake):
    lake.entries("2026-03-06", E1, E2)
    lake.load_entries("2026-03-06")
    lake.entries("2026-03-09", E1, E2, edit(E1, recorded_on="2026-03-09"))
    lake.load_entries("2026-03-09")
    assert lake.held() == {"TE1": "repeated_key"}
    assert {r["entry_id"]: r["recorded_on"] for r in lake.table("time_entries")}["TE1"] == date(2026, 3, 2)


def test_an_entry_recorded_later_on_the_watermark_date_is_picked_up(lake):
    same_day = edit(E2, entry_id="TE3")
    lake.entries("2026-03-06", E1, E2)
    lake.load_entries("2026-03-06")
    lake.entries("2026-03-09", E1, E2, same_day)
    lake.load_entries("2026-03-09")
    assert lake.ids() == ["TE1", "TE2", "TE3"]


def test_work_done_before_the_watermark_and_recorded_after_it_is_picked_up(lake):
    lake.entries("2026-03-06", E1, E2)
    lake.load_entries("2026-03-06")
    lake.entries("2026-03-20", E1, E2, edit(E1, entry_id="TE4", worked_on="2026-02-24", recorded_on="2026-03-20"))
    lake.load_entries("2026-03-20")
    assert lake.ids() == ["TE1", "TE2", "TE4"]


def test_a_correction_made_on_the_overlap_day_replaces_the_row(lake):
    lake.entries("2026-03-06", E1, E2)
    lake.load_entries("2026-03-06")
    lake.entries("2026-03-07", E1, edit(E2, hours="0.2", amount="162.50"))
    lake.load_entries("2026-03-07")
    assert {r["entry_id"]: r["worked_cents"] for r in lake.table("time_entries")} == {"TE1": 120000, "TE2": 16250}


def test_running_the_same_drop_twice_changes_no_data(lake):
    lake.entries("2026-03-06", E1, E2)
    lake.load_entries("2026-03-06")
    before = lake.table("time_entries")
    lake.load_entries("2026-03-06")
    assert lake.table("time_entries") == before
    last = lake.spark.sql(f"describe history delta.`{lake.tables / 'time_entries'}`").first()["operationMetrics"]
    assert last.get("numTargetRowsUpdated", "0") == "0"
    assert last.get("numTargetRowsInserted", "0") == "0"


def test_a_date_typed_as_2206_does_not_become_the_watermark(lake):
    lake.entries("2026-03-06", E1, edit(E2, recorded_on="2206-03-06"))
    lake.load_entries("2026-03-06")
    lake.entries("2026-03-20", E1, edit(E2, recorded_on="2206-03-06"),
                 edit(E1, entry_id="TE5", recorded_on="2026-03-18"))
    lake.load_entries("2026-03-20")
    assert lake.ids() == ["TE1", "TE5"]
    assert lake.held() == {"TE2": "recorded_after_the_export"}


def test_a_held_row_lands_once_it_is_fixed_even_though_its_date_is_behind(lake):
    lake.entries("2026-03-06", edit(E1, amount="1200.01"), E2)
    lake.load_entries("2026-03-06")
    assert lake.held() == {"TE1": "amount_is_not_hours_times_rate"}
    lake.entries("2026-03-20", E1, E2)
    lake.load_entries("2026-03-20")
    assert lake.ids() == ["TE1", "TE2"]
    assert lake.held() == {}


def crash_on(monkeypatch, suffix):
    real = silver.upsert

    def upsert(spark, rows, path, keys):
        if path.endswith(suffix):
            raise RuntimeError("the cluster went away")
        real(spark, rows, path, keys)
    monkeypatch.setattr(silver, "upsert", upsert)


def test_a_fixed_row_survives_a_crash_before_the_merge(lake, monkeypatch):
    lake.entries("2026-03-06", edit(E1, amount="1200.01"), E2)
    lake.load_entries("2026-03-06")
    lake.entries("2026-03-20", E1, E2)
    with monkeypatch.context() as m:
        crash_on(m, "/time_entries")
        with pytest.raises(RuntimeError):
            lake.load_entries("2026-03-20")
    lake.load_entries("2026-03-20")
    assert lake.ids() == ["TE1", "TE2"]


def test_a_new_refusal_is_on_record_before_the_watermark_moves(lake, monkeypatch):
    """The crash is after the merge this time. The held row is behind the new watermark."""
    real = silver.upsert

    def upsert(*args):
        real(*args)
        raise RuntimeError("the cluster went away")
    lake.entries("2026-03-06", edit(E1, amount="1200.01"), E2)
    with monkeypatch.context() as m:
        m.setattr(silver, "upsert", upsert)
        with pytest.raises(RuntimeError):
            lake.load_entries("2026-03-06")
    assert lake.ids() == ["TE2"]
    lake.entries("2026-03-20", E1, E2)
    lake.load_entries("2026-03-20")
    assert lake.ids() == ["TE1", "TE2"]


def full_drop(lake, day, **small):
    lake.small_tables(day, **small)
    lake.entries(day, E1, E2)
    lake.pages("invoices", day, [INV1])
    lake.pages("payments", day, [PAY1])


@pytest.fixture(scope="module")
def loaded_once(spark, tmp_path_factory):
    lake = Lake(spark, tmp_path_factory.mktemp("loaded"))
    full_drop(lake, "2026-03-06")
    lake.run("2026-03-06")
    full_drop(lake, "2026-03-20")
    return lake


@pytest.fixture
def loaded(loaded_once, tmp_path):
    """One clean load, and a second drop landed that nothing has edited yet.

    Copied and not built again. A whole load is ten Delta tables.
    """
    root = tmp_path / "lake"
    shutil.copytree(loaded_once.files.parent, root)
    return Lake(loaded_once.spark, root)


OLD_INV = {**INV1, "invoiceId": "INV0", "invoiceDate": "2026-02-10"}
OLD_PAY = {**PAY1, "paymentId": "PAY0", "paidOn": "2026-02-20"}
# Each of these sits behind a watermark, so the load that carries it cannot see it.
BEHIND = {
    "edited entry": (lambda l, d: l.entries(d, edit(E1, hours="1.0", amount="800.00"), E2),
                     {"time_entries": {"stale": 1, "variance_cents": 40000}}),
    "late invoice": (lambda l, d: l.pages("invoices", d, [OLD_INV, INV1]),
                     {"invoices": {"missing": 1, "variance_cents": -100000},
                      "invoice_lines": {"missing": 1, "variance_cents": -100000}}),
    "late payment": (lambda l, d: l.pages("payments", d, [OLD_PAY, PAY1]),
                     {"payments": {"missing": 1, "variance_cents": -90000}}),
}


@pytest.mark.parametrize("name", BEHIND)
def test_a_change_behind_the_watermark_is_found_by_reconcile_and_repaired_by_a_full_reload(loaded, name):
    change, expected = BEHIND[name]
    assert loaded.wrong("2026-03-06") == {}
    change(loaded, "2026-03-20")
    loaded.run("2026-03-20")
    assert loaded.wrong("2026-03-20") == expected
    silver.run(loaded.spark, str(loaded.files), str(loaded.tables), "2026-03-20", CODES, full=True)
    assert loaded.wrong("2026-03-20") == {}


def test_reconcile_counts_rows_on_either_side(loaded):
    loaded.entries("2026-03-20", E1, edit(E1, entry_id="TE7"))
    loaded.pages("payments", "2026-03-20", [])
    assert loaded.wrong("2026-03-20") == {
        "time_entries": {"missing": 1, "not_in_the_drop": 1, "variance_cents": 8125 - 120000},
        "payments": {"not_in_the_drop": 1, "variance_cents": 90000}}


def test_reconcile_reports_what_the_drop_adds_up_to_without_the_refused_rows(loaded):
    loaded.entries("2026-03-20", E1, E2, edit(E1, entry_id="TE8", amount="1.00", recorded_on="2026-03-19"))
    loaded.run("2026-03-20")
    r = loaded.reconcile("2026-03-20")
    assert {n: (x["rows_in_the_drop"], x["cents_in_the_drop"], x["quarantined"]) for n, x in r.items()} == {
        "time_entries": (2, 128125, 1), "invoices": (1, 100000, 0),
        "invoice_lines": (1, 100000, 0), "payments": (1, 90000, 0)}


@pytest.mark.parametrize("field", ["missing", "not_in_the_drop", "stale"])
def test_nothing_is_published_for_gold_when_silver_disagrees_with_the_drop(loaded, field):
    r = loaded.reconcile("2026-03-06")
    r["payments"][field] = 1
    with pytest.raises(silver.HeldLoad, match="payments"):
        silver.publish(loaded.spark, str(loaded.tables), "2026-03-06", r)
    assert not (loaded.tables / "control_totals").exists()


def test_the_published_totals_come_from_the_drop(loaded):
    r = loaded.reconcile("2026-03-06")
    r["invoices"]["cents_in_the_drop"] = 7
    silver.publish(loaded.spark, str(loaded.tables), "2026-03-06", r)
    got = {t["entity"]: (t["load_date"], t["row_count"], t["total_cents"]) for t in loaded.table("control_totals")}
    assert got == {"time_entries": ("2026-03-06", 2, 128125), "invoices": ("2026-03-06", 1, 7),
                   "invoice_lines": ("2026-03-06", 1, 100000), "payments": ("2026-03-06", 1, 90000)}


def test_a_line_taken_off_a_reissued_invoice_does_not_stay_behind(loaded):
    second = {"timeEntryId": "TE2", "workedAmountCents": 8125, "billedAmountCents": 5000}
    other = {**INV1, "invoiceId": "INV2", "invoiceDate": "2026-03-12", "billedAmountCents": 105000,
             "lines": [*INV1["lines"], second]}
    loaded.pages("invoices", "2026-03-20", [INV1, other])
    loaded.run("2026-03-20")
    full_drop(loaded, "2026-03-27")
    loaded.pages("invoices", "2026-03-27", [INV1, {**other, "billedAmountCents": 5000, "lines": [second]}])
    loaded.run("2026-03-27")
    assert sorted((r["invoice_id"], r["entry_id"]) for r in loaded.table("invoice_lines")) == [
        ("INV1", "TE1"), ("INV2", "TE2")]
    assert loaded.wrong("2026-03-27") == {}


def test_invoices_split_into_headers_and_lines(lake):
    lake.pages("invoices", "2026-03-06", [INV1])
    lake.load_invoices("2026-03-06")
    [head] = lake.table("invoices")
    assert (head["invoice_id"], head["matter_id"], head["billed_cents"]) == ("INV1", "M1", 100000)
    assert (head["invoice_date"], head["period_start"], head["period_end"]) == (
        date(2026, 3, 5), date(2026, 3, 1), date(2026, 3, 31))
    [line] = lake.table("invoice_lines")
    assert (line["invoice_id"], line["entry_id"], line["worked_cents"], line["billed_cents"]) == (
        "INV1", "TE1", 120000, 100000)


def test_every_page_of_a_walk_is_read(lake):
    lake.pages("invoices", "2026-03-06", [INV1], [{**INV1, "invoiceId": "INV2"}], [{**INV1, "invoiceId": "INV3"}])
    lake.load_invoices("2026-03-06")
    assert lake.ids("invoices", "invoice_id") == ["INV1", "INV2", "INV3"]


def test_a_walk_that_stopped_early_is_refused(lake):
    lake.pages("invoices", "2026-03-06", [INV1], finished=False)
    with pytest.raises(silver.HeldLoad, match="0 final pages"):
        lake.load_invoices("2026-03-06")
    assert not (lake.tables / "invoices").exists()


@pytest.mark.parametrize("changes, reason", [
    ({"billedAmountCents": 100001}, "lines_do_not_add_up"),
    ({"billedAmountCents": None}, "lines_do_not_add_up"),
    ({"matterId": None}, "no_matter"),
    ({"invoiceDate": "2026-03-07"}, "dated_after_the_export"),
    ({"invoiceDate": "soon"}, "invoice_date_not_a_date"),
])
def test_a_bad_invoice_is_held_along_with_its_lines(lake, changes, reason):
    lake.pages("invoices", "2026-03-06", [INV1, {**INV1, "invoiceId": "INV2", **changes}])
    lake.load_invoices("2026-03-06")
    assert lake.ids("invoices", "invoice_id") == ["INV1"]
    assert lake.ids("invoice_lines", "invoice_id") == ["INV1"]
    assert lake.held("invoices") == {"INV2": reason}


@pytest.mark.parametrize("dies_at", ["/invoice_lines", "/invoices"])
def test_no_invoice_loses_its_lines_to_a_crash(lake, monkeypatch, dies_at):
    lake.pages("invoices", "2026-03-06", [INV1])
    lake.load_invoices("2026-03-06")
    lake.pages("invoices", "2026-03-12", [INV1, {**INV1, "invoiceId": "INV2", "invoiceDate": "2026-03-08"},
                                          {**INV1, "invoiceId": "INV3", "invoiceDate": "2026-03-10"}])
    with monkeypatch.context() as m:
        crash_on(m, dies_at)
        with pytest.raises(RuntimeError):
            lake.load_invoices("2026-03-12")
    lake.load_invoices("2026-03-12")
    assert lake.ids("invoice_lines", "invoice_id") == lake.ids("invoices", "invoice_id") == ["INV1", "INV2", "INV3"]


@pytest.mark.parametrize("changes, reason", [
    ({"paidOn": "2026-03-07"}, "dated_after_the_export"),
    ({"paidOn": ""}, "paid_on_not_a_date"),
    ({"amountCents": None}, "no_amount"),
    ({"invoiceId": "INV9"}, "no_such_invoice"),
])
def test_a_bad_payment_is_held(lake, changes, reason):
    lake.pages("invoices", "2026-03-06", [INV1])
    lake.load_invoices("2026-03-06")
    lake.pages("payments", "2026-03-06", [PAY1, {**PAY1, "paymentId": "PAY2", **changes}])
    lake.load_payments("2026-03-06")
    [paid] = lake.table("payments")
    assert (paid["payment_id"], paid["invoice_id"], paid["paid_on"], paid["amount_cents"]) == (
        "PAY1", "INV1", date(2026, 3, 6), 90000)
    assert lake.held("payments") == {"PAY2": reason}


def test_a_whole_load_conforms_the_small_tables_and_replaces_them(lake):
    full_drop(lake, "2026-03-06")
    lake.run("2026-03-06")
    [m] = lake.table("matters")
    assert (m["area_iri"], m["area_label"], m["service_iri"], m["service_label"]) == ("a1", "Tax Law", "s1", "Advice")
    assert m["closed_on"] is None
    assert lake.table("timekeepers")[0]["user_principal_name"] == "a.b@firm.example"
    assert sorted(r["practice_code"] for r in lake.table("timekeeper_groups")) == ["IP", "TAX"]
    assert lake.table("rates")[0]["standard_rate_cents"] == 80000
    assert lake.ids("payments", "payment_id") == ["PAY1"]

    full_drop(lake, "2026-03-13", closed="2026-03-10")
    lake.run("2026-03-13")
    [m] = lake.table("matters")
    assert m["closed_on"] == date(2026, 3, 10)

    with pytest.raises(silver.HeldLoad, match="older than"):
        lake.run("2026-03-06")


@pytest.mark.parametrize("small", [{"wall_from": "2026-13-01"}, {"practice": "NOPE"}, {"closed": "soon"},
                                   {"rate": "800"}, {"rate_to": "2026-02-30"}])
def test_one_bad_row_in_a_small_table_holds_the_whole_load(lake, small):
    full_drop(lake, "2026-03-06", **small)
    with pytest.raises(silver.HeldLoad):
        lake.run("2026-03-06")
    assert not lake.tables.exists()


def test_the_lakehouse_ddl_matches_what_silver_writes(loaded):
    """The warehouse is built and tested against sql/lh_matter/silver.sql. That file is only
    worth something while it says what silver.py says."""
    from matterfab import local_warehouse

    silver.publish(loaded.spark, str(loaded.tables), "2026-03-06", loaded.reconcile("2026-03-06"))
    as_sql = {"string": "VARCHAR(8000)", "date": "DATE", "bigint": "BIGINT"}
    for table, columns in local_warehouse.lake_columns().items():
        frame = loaded.spark.read.format("delta").load(str(loaded.tables / table))
        assert [(n, as_sql[t]) for n, t in frame.dtypes] == columns, table
