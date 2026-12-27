"""Gold graded on a firm small enough to work out by hand, on a real T-SQL engine.

TK1 is a partner at $1,000 in 2025 and $1,100 from 1 January 2026. TK2 is an associate at
$500 who is promoted to $600 on 1 July 2025. An hour each keeps the arithmetic visible.
"""

import copy
from datetime import date

import pytest

from matterfab import local_warehouse as wh

DAY = "2026-03-06"


def D(s):
    return date.fromisoformat(s)


def entry(i, tk, matter, worked, tenths, stamped_rate, recorded=None):
    return {"entry_id": i, "timekeeper_id": tk, "matter_id": matter, "worked_on": D(worked),
            "recorded_on": D(recorded or worked), "hours_tenths": tenths, "stamped_rate_cents": stamped_rate,
            "worked_cents": tenths * stamped_rate // 10}


def rate(tk, title, dollars, start, end, entered):
    return {"timekeeper_id": tk, "title": title, "standard_rate_cents": dollars * 100, "effective_from": D(start),
            "effective_to_exclusive": D(end) if end else None, "entered_on": D(entered)}


def wall(i, matter, tk, start="2025-01-05"):
    return {"wall_id": i, "matter_id": matter, "timekeeper_id": tk, "effective_from": D(start), "reason": "acted for the other side"}


def firm():
    return {
        "timekeepers": [
            {"timekeeper_id": "TK1", "first_name": "Ada", "last_name": "Orr", "user_principal_name": "ada.orr@firm.example"},
            {"timekeeper_id": "TK2", "first_name": "Ben", "last_name": "Pike", "user_principal_name": "ben.pike@firm.example"}],
        "rates": [
            rate("TK1", "Partner", 1000, "2025-01-01", "2026-01-01", "2024-12-12"),
            rate("TK1", "Partner", 1100, "2026-01-01", None, "2026-02-16"),
            rate("TK2", "Associate", 500, "2025-01-01", "2025-07-01", "2024-12-12"),
            rate("TK2", "Senior Associate", 600, "2025-07-01", None, "2025-06-21")],
        "clients": [{"client_id": "C1", "client_name": "Calder"}, {"client_id": "C2", "client_name": "Kestrel"}],
        "matters": [
            {"matter_id": m, "client_id": "C1", "practice_code": "TAX", "area_label": "Tax Law", "service_label": "Advice",
             "responsible_timekeeper_id": "TK1", "opened_on": D("2025-01-05"), "closed_on": None} for m in ("M1", "M2")],
        "timekeeper_groups": [{"timekeeper_id": tk, "practice_code": "TAX"} for tk in ("TK1", "TK2")],
        "ethical_walls": [wall("W1", "M2", "TK2")],
        "time_entries": [
            entry("E1", "TK1", "M1", "2025-12-31", 10, 100000),
            # Recorded before finance keyed in the 2026 rate, so it was stamped at the old one.
            entry("E2", "TK1", "M1", "2026-01-01", 10, 100000),
            entry("E3", "TK2", "M1", "2025-06-30", 10, 50000),
            entry("E4", "TK2", "M1", "2025-07-01", 10, 60000),
            entry("E5", "TK1", "M2", "2026-02-20", 10, 110000)],
        "invoices": [{"invoice_id": "I1", "matter_id": "M1", "invoice_date": D("2026-02-10")}],
        "invoice_lines": [
            {"invoice_id": "I1", "entry_id": "E1", "worked_cents": 100000, "billed_cents": 90000},
            {"invoice_id": "I1", "entry_id": "E2", "worked_cents": 100000, "billed_cents": 90000},
            {"invoice_id": "I1", "entry_id": "E3", "worked_cents": 50000, "billed_cents": 0}],
        "payments": [{"payment_id": "P1", "invoice_id": "I1", "paid_on": D("2026-03-02"), "amount_cents": 100001}],
    }


def totals(f):
    return {"time_entries": (len(f["time_entries"]), sum(e["worked_cents"] for e in f["time_entries"])),
            "invoice_lines": (len(f["invoice_lines"]), sum(l["billed_cents"] for l in f["invoice_lines"])),
            "payments": (len(f["payments"]), sum(p["amount_cents"] for p in f["payments"]))}


class Warehouse:
    tables = ("dim_timekeeper", "dim_matter", "dim_date", "fact_time_entry", "fact_billing", "fact_collection", "load_state",
              "ethical_wall", "matter_access")

    def __init__(self, conn):
        self.conn = conn
        for t in self.tables:
            with conn.cursor() as c:
                c.execute(f"TRUNCATE TABLE gold.{t}")

    def silver(self, f, day=DAY, control=None):
        for name in ("timekeepers", "rates", "clients", "matters", "timekeeper_groups", "ethical_walls", "time_entries",
                     "invoices", "invoice_lines", "payments"):
            wh.fill(self.conn, name, [{"load_date": day, **r} for r in f[name]])
        wh.fill(self.conn, "control_totals", [
            {"load_date": day, "entity": e, "row_count": n, "total_cents": c}
            for e, (n, c) in (control or totals(f)).items()])

    def load(self, f=None, day=DAY, control=None):
        if f is not None:
            self.silver(f, day, control)
        wh.load_gold(self.conn, day)

    def q(self, sql, *args):
        return wh.query(self.conn, sql, *args)

    def everything(self):
        cols = {t: "*" for t in self.tables} | {"load_state": "load_date"}
        return {t: sorted(self.q(f"SELECT {cols[t]} FROM gold.{t}"), key=repr) for t in self.tables}

    def standard(self):
        return dict(self.q("SELECT entry_id, standard_cents FROM gold.fact_time_entry"))

    def access(self):
        got = {}
        for login, matter in self.q("SELECT a.user_principal_name, m.matter_id FROM gold.matter_access AS a "
                                    "INNER JOIN gold.dim_matter AS m ON m.matter_key = a.matter_key ORDER BY m.matter_id"):
            got.setdefault(login.split("@")[0], []).append(matter)
        return got

    def facts(self):
        """Every fact row, with business keys in place of the generated ones."""
        return {t: sorted(self.q(
            f"SELECT d.timekeeper_id, d.valid_from, m.matter_id, {cols} FROM gold.{t} AS f "
            "INNER JOIN gold.dim_timekeeper AS d ON d.timekeeper_key = f.timekeeper_key "
            "INNER JOIN gold.dim_matter AS m ON m.matter_key = f.matter_key")) for t, cols in {
                "fact_time_entry": "f.entry_id, f.worked_on, f.recorded_on, f.hours_tenths, f.stamped_cents, f.standard_cents",
                "fact_billing": "f.invoice_id, f.entry_id, f.invoice_date, f.worked_on, f.standard_cents, f.billed_cents",
                "fact_collection": "f.payment_id, f.invoice_id, f.entry_id, f.paid_on, f.invoice_date, f.collected_cents",
            }.items()}

    def refuses(self, match, f=None, **kw):
        before = self.everything()
        with pytest.raises(Exception, match=match):
            self.load(f, **kw)
        assert self.everything() == before, "a refused load left something behind"


@pytest.fixture
def w(deployed):
    with wh.connect("wh_matter") as conn:
        yield Warehouse(conn)


def test_each_hour_is_valued_at_the_rate_in_force_the_day_it_was_worked(w):
    w.load(firm())
    assert w.standard() == {"E1": 100000, "E2": 110000, "E3": 50000, "E4": 60000, "E5": 110000}
    assert dict(w.q("SELECT entry_id, stamped_cents FROM gold.fact_time_entry"))["E2"] == 100000


def test_the_title_on_a_fact_is_the_one_held_that_day(w):
    w.load(firm())
    got = dict(w.q("SELECT f.entry_id, d.title FROM gold.fact_time_entry AS f "
                   "INNER JOIN gold.dim_timekeeper AS d ON d.timekeeper_key = f.timekeeper_key"))
    assert (got["E3"], got["E4"]) == ("Associate", "Senior Associate")


def before_the_late_rate():
    f = firm()
    f["rates"][0]["effective_to_exclusive"] = None
    del f["rates"][1]
    f["time_entries"] = f["time_entries"][:4]
    return f


def test_a_rate_keyed_in_late_moves_hours_already_loaded(w):
    w.load(before_the_late_rate(), day="2026-02-13")
    assert w.standard()["E2"] == 100000
    keys = dict(w.q("SELECT valid_from, timekeeper_key FROM gold.dim_timekeeper WHERE timekeeper_id = 'TK1'"))
    e1 = w.q("SELECT timekeeper_key FROM gold.fact_time_entry WHERE entry_id = 'E1'")
    w.load(firm())
    assert w.standard()["E2"] == 110000
    after = w.q("SELECT valid_from, valid_to_exclusive, timekeeper_key FROM gold.dim_timekeeper "
                "WHERE timekeeper_id = 'TK1' ORDER BY valid_from")
    assert [(a, b) for a, b, _ in after] == [(D("2025-01-01"), D("2026-01-01")), (D("2026-01-01"), D("9999-12-31"))]
    assert after[0][2] == keys[D("2025-01-01")], "the old period got a new key"
    assert w.q("SELECT timekeeper_key FROM gold.fact_time_entry WHERE entry_id = 'E1'") == e1
    # The bill and the cash follow the hour to its new period.
    for fact in ("fact_billing", "fact_collection"):
        assert w.q(f"SELECT DISTINCT timekeeper_key FROM gold.{fact} WHERE entry_id = 'E2'") == [(after[1][2],)]
    assert w.q("SELECT standard_cents FROM gold.fact_billing WHERE entry_id = 'E2'") == [(110000,)]


def test_loading_the_same_silver_again_changes_nothing_not_even_a_key(w):
    w.load(firm())
    before = w.everything()
    w.load()
    assert w.everything() == before


def test_a_rate_period_taken_back_goes_away_and_its_hours_move(w):
    w.load(firm())
    f = before_the_late_rate()
    w.load(f)
    assert w.standard()["E2"] == 100000
    assert w.q("SELECT COUNT(*) FROM gold.dim_timekeeper WHERE timekeeper_id = 'TK1'") == [(1,)]


def test_a_new_name_shows_on_every_period_and_a_corrected_rate_on_its_own(w):
    w.load(firm())
    f = firm()
    f["timekeepers"][1].update(last_name="Pike-Shaw", user_principal_name="ben.shaw@firm.example")
    f["rates"][2].update(standard_rate_cents=52000, title="Junior Associate", entered_on=D("2026-03-01"))
    w.load(f)
    assert w.q("SELECT full_name, user_principal_name, title, standard_rate_cents, rate_entered_on "
               "FROM gold.dim_timekeeper WHERE timekeeper_id = 'TK2' ORDER BY valid_from") == [
        ("Ben Pike-Shaw", "ben.shaw@firm.example", "Junior Associate", 52000, D("2026-03-01")),
        ("Ben Pike-Shaw", "ben.shaw@firm.example", "Senior Associate", 60000, D("2025-06-21"))]
    assert w.standard()["E3"] == 52000


def test_a_matter_is_overwritten_in_place_and_removed_when_it_is_gone(w):
    w.load(firm())
    keys = dict(w.q("SELECT matter_id, matter_key FROM gold.dim_matter"))
    f = firm()
    f["matters"][0].update(client_id="C2", practice_code="LIT", area_label="Litigation", service_label="Dispute",
                           responsible_timekeeper_id="TK2", opened_on=D("2025-01-06"), closed_on=D("2026-03-01"))
    del f["matters"][1], f["time_entries"][4]
    f["ethical_walls"] = [wall("W1", "M1", "TK1")]
    w.load(f)
    assert w.q("SELECT * FROM gold.dim_matter") == [
        (keys["M1"], "M1", "C2", "Kestrel", "LIT", "Litigation", "Dispute", "TK2", D("2025-01-06"), D("2026-03-01"))]


def test_odd_cents_round_half_up(w):
    f = firm()
    f["rates"][1]["standard_rate_cents"] = 110005
    f["time_entries"][1]["hours_tenths"] = 1
    f["time_entries"][4]["hours_tenths"] = 3
    w.load(f)
    # 11000.5 and 33001.5
    assert (w.standard()["E2"], w.standard()["E5"]) == (11001, 33002)


def test_a_payment_is_spread_over_the_billed_lines_to_the_cent(w):
    f = firm()
    f["invoice_lines"] = [{"invoice_id": "I1", "entry_id": e, "worked_cents": 1, "billed_cents": b}
                          for e, b in (("E1", 100), ("E2", 100), ("E3", 0), ("E4", 100))]
    f["payments"] = [{"payment_id": p, "invoice_id": "I1", "paid_on": D("2026-03-02"), "amount_cents": a}
                     for p, a in (("P1", 200), ("P2", 7), ("P3", -100))]
    w.load(f)
    got = {}
    for p, e, c in w.q("SELECT payment_id, entry_id, collected_cents FROM gold.fact_collection ORDER BY entry_id"):
        got.setdefault(p, {})[e] = c
    assert got == {"P1": {"E1": 66, "E2": 67, "E4": 67}, "P2": {"E1": 2, "E2": 2, "E4": 3},
                   "P3": {"E1": -33, "E2": -33, "E4": -34}}


def test_a_large_line_gets_a_large_share(w):
    f = firm()
    f["invoice_lines"][1]["billed_cents"] = 30000
    f["payments"][0]["amount_cents"] = 60000
    w.load(f)
    assert dict(w.q("SELECT entry_id, collected_cents FROM gold.fact_collection")) == {"E1": 45000, "E2": 15000}


def test_changes_to_facts_are_followed(w):
    w.load(firm())
    f = firm()
    f["time_entries"][0].update(hours_tenths=20, worked_cents=200000, recorded_on=D("2026-01-02"))
    del f["time_entries"][3]
    f["invoice_lines"][0]["billed_cents"] = 80000
    del f["invoice_lines"][2]
    f["invoices"][0]["invoice_date"] = D("2026-02-11")
    f["payments"][0].update(paid_on=D("2026-03-03"), amount_cents=170000)
    w.load(f)
    assert w.standard() == {"E1": 200000, "E2": 110000, "E3": 50000, "E5": 110000}
    assert w.q("SELECT entry_id, invoice_date, standard_cents, billed_cents FROM gold.fact_billing ORDER BY entry_id") == [
        ("E1", D("2026-02-11"), 200000, 80000), ("E2", D("2026-02-11"), 110000, 90000)]
    assert w.q("SELECT entry_id, paid_on, invoice_date, collected_cents FROM gold.fact_collection ORDER BY entry_id") == [
        ("E1", D("2026-03-03"), D("2026-02-11"), 80000), ("E2", D("2026-03-03"), D("2026-02-11"), 90000)]


def with_(path, **changes):
    table, i = path
    def edit(f):
        f[table][i].update(changes)
    return edit


def repeat(table, i=0):
    return lambda f: f[table].append(copy.deepcopy(f[table][i]))


def same_rate_new_period(f):
    """A change of title with no raise. The hour moves to a new period and no money moves."""
    f["rates"][0]["effective_to_exclusive"] = D("2025-12-01")
    f["rates"].append(rate("TK1", "Senior Partner", 1000, "2025-12-01", "2026-01-01", "2025-11-20"))


def all_to_the_other_matter(f):
    for r in f["time_entries"] + f["invoices"]:
        r["matter_id"] = "M2"


def renumber_the_invoice(f):
    for r in f["invoices"] + f["invoice_lines"] + f["payments"]:
        r["invoice_id"] = "I7"


def renumber_an_entry(f):
    for r in f["time_entries"] + f["invoice_lines"]:
        r["entry_id"] = {"E1": "E8"}.get(r["entry_id"], r["entry_id"])


def twice_the_hours_at_half_the_rate(f):
    f["rates"][0]["standard_rate_cents"] = 50000
    for e in f["time_entries"]:
        e["hours_tenths"] *= 2


def drop_a_twin(f):
    del f["time_entries"][5], f["invoice_lines"][3]


# One field at a time. Two changes together hide which of them was noticed.
ONE_CHANGE = {
    "same rate, new period": same_rate_new_period,
    "matter": all_to_the_other_matter,
    "invoice number": renumber_the_invoice,
    "entry number": renumber_an_entry,
    "twice the hours at half the rate": twice_the_hours_at_half_the_rate,
    "one of two identical entries removed": drop_a_twin,
    "rate corrected": with_(("rates", 0), standard_rate_cents=101000),
    "worked_on": with_(("time_entries", 0), worked_on=D("2025-12-30")),
    "recorded_on": with_(("time_entries", 0), recorded_on=D("2026-01-02")),
    "stamped amount": with_(("time_entries", 0), worked_cents=99000),
    "hours, at the same stamped amount": with_(("time_entries", 0), hours_tenths=11),
    "invoice_date": with_(("invoices", 0), invoice_date=D("2026-02-11")),
    "billed": with_(("invoice_lines", 0), billed_cents=80000),
    "paid_on": with_(("payments", 0), paid_on=D("2026-03-03")),
    "paid amount": with_(("payments", 0), amount_cents=90000),
    "payment number": with_(("payments", 0), payment_id="P7"),
}


@pytest.mark.parametrize("name", ONE_CHANGE)
def test_loading_a_change_ends_where_loading_from_nothing_does(w, name):
    f = firm()
    f["time_entries"].append({**f["time_entries"][0], "entry_id": "E6"})
    f["invoice_lines"].append({**f["invoice_lines"][0], "entry_id": "E6"})
    # Twins only stay twins in the cash if the cents divide.
    f["payments"][0]["amount_cents"] = 27000
    w.load(f)
    before = w.facts()
    ONE_CHANGE[name](f)
    w.load(f)
    changed = w.facts()
    assert changed != before
    Warehouse(w.conn).load(f)
    assert changed == w.facts()


def test_the_calendar_covers_whole_years_once(w):
    w.load(firm())
    n, distinct, first, last = w.q("SELECT COUNT(*), COUNT(DISTINCT date_day), MIN(date_day), MAX(date_day) FROM gold.dim_date")[0]
    assert (n, distinct, first, last) == (730, 730, D("2025-01-01"), D("2026-12-31"))
    assert w.q("SELECT * FROM gold.dim_date WHERE date_day = '2026-08-09'") == [
        (D("2026-08-09"), 2026, 3, 8, D("2026-08-01"), "2026-08")]


REFUSED = {
    "timekeeper listed twice: TK1": repeat("timekeepers"),
    "client listed twice: C1": repeat("clients"),
    "matter listed twice: M1": repeat("matters"),
    "matter with no client: M2": with_(("matters", 1), client_id="C9"),
    "rate for somebody who is not a timekeeper: TK2": lambda f: f["timekeepers"].pop(1),
    "rate period that ends before it starts: TK2": with_(("rates", 3), effective_to_exclusive=D("2025-07-01")),
    "rate periods that overlap: TK1": with_(("rates", 0), effective_to_exclusive=D("2026-01-02")),
    "rate periods that overlap: TK2": with_(("rates", 2), effective_to_exclusive=None),
    # Without these a wall goes up around nothing, or for nobody.
    "wall around a matter that does not exist: W1": with_(("ethical_walls", 0), matter_id="m2"),
    "wall for somebody who is not a timekeeper: W1": with_(("ethical_walls", 0), timekeeper_id="TK"),
    "login shared by two timekeepers: ada.orr@firm.example": with_(("timekeepers", 1), user_principal_name="Ada.Orr@firm.example"),
    "timekeeper with no login: TK2": with_(("timekeepers", 1), user_principal_name=" "),
    "no rate in force for entry E3": lambda f: f["rates"].pop(2),
    "no such matter for entry E5": with_(("time_entries", 4), matter_id="M9"),
    "billed entry is not in silver: I1 E9": with_(("invoice_lines", 0), entry_id="E9"),
    "invoice for a matter that does not exist: I1 E1": with_(("invoices", 0), matter_id="M9"),
    "invoice bills time from another matter: I1 E5": with_(("invoice_lines", 0), entry_id="E5"),
    "payment on an invoice that billed nothing: P1": with_(("payments", 0), invoice_id="I9"),
}


@pytest.mark.parametrize("message", REFUSED)
def test_a_silver_that_cannot_be_joined_safely_is_refused_and_named(w, message):
    w.load(firm())
    f = firm()
    REFUSED[message](f)
    w.refuses(message, f)


def test_an_invoice_with_only_zero_lines_cannot_be_paid(w):
    f = firm()
    for l in f["invoice_lines"]:
        l["billed_cents"] = 0
    w.refuses("billed nothing: P1", f)


SNAPSHOTS = ("control_totals", "timekeepers", "rates", "matters", "clients", "timekeeper_groups", "ethical_walls")


@pytest.mark.parametrize("table", SNAPSHOTS)
@pytest.mark.parametrize("sees", ["the last load", "nothing", "half of the last", "half of the next"])
def test_a_table_the_endpoint_has_not_refreshed_stops_the_load(w, table, sees):
    w.load(firm(), day="2026-02-27")
    w.silver(firm())
    where = {"the last load": "UPDATE {} SET load_date = '2026-02-27'", "nothing": "DELETE FROM {}",
             "half of the last": "UPDATE TOP (1) {} SET load_date = '2026-02-27'",
             "half of the next": "UPDATE TOP (1) {} SET load_date = '2026-03-13'"}[sees]
    with w.conn.cursor() as c:
        c.execute(where.format(f"lh_matter.silver.{table}"))
    w.refuses(f"silver.{table} is not showing the load of 2026-03-06")


@pytest.mark.parametrize("entity", ["time_entries", "invoice_lines", "payments"])
@pytest.mark.parametrize("off", [(1, 0), (0, 1), None])
def test_gold_that_does_not_tie_to_bronze_is_rolled_back(w, entity, off):
    w.load(firm())
    control = totals(firm())
    if off is None:
        del control[entity]
        expected = "rows off by unknown, cents off by unknown"
    else:
        n, c = control[entity]
        control[entity] = (n + off[0], c + off[1])
        expected = f"rows off by {-off[0]}, cents off by {-off[1]}"
    w.refuses(f"{entity} does not tie to bronze. {expected}", firm(), control=control)


def test_an_entry_silver_holds_twice_is_caught_by_the_tie_out(w):
    f = firm()
    control = totals(f)
    f["time_entries"].append(dict(f["time_entries"][4]))
    w.refuses("time_entries does not tie to bronze. rows off by 1", f, control=control)


def test_a_line_whose_invoice_header_never_arrived_is_caught_by_the_tie_out(w):
    f = firm()
    f["invoice_lines"].append({"invoice_id": "I2", "entry_id": "E4", "worked_cents": 60000, "billed_cents": 50000})
    w.refuses("invoice_lines does not tie to bronze. rows off by -1, cents off by -50000", f)


def test_an_older_load_is_refused_and_the_same_date_is_not(w):
    w.load(firm())
    w.refuses("gold already holds the load of 2026-03-06", firm(), day="2026-03-05")
    w.load(firm())
    w.load(firm(), day="2026-03-13")
    assert w.q("SELECT load_date FROM gold.load_state") == [(D("2026-03-13"),)]


def test_the_second_of_two_loads_running_at_once_fails(w):
    """Both start from the same snapshot, both find the same new entry, both insert it."""
    f = firm()
    late = f["time_entries"].pop()
    w.load(f)
    f["time_entries"].append(late)
    w.silver(f)
    with wh.connect("wh_matter") as other, other.cursor() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SNAPSHOT; BEGIN TRANSACTION; SELECT COUNT(*) FROM gold.load_state")
        c.fetchall()
        w.load()
        # On load_state and not on a table that happens to be updated further down.
        with pytest.raises(Exception, match="aborted due to update conflict.*gold.load_state"):
            wh.load_gold(other, DAY)
    assert w.q("SELECT COUNT(*) FROM gold.fact_time_entry WHERE entry_id = 'E5'") == [(1,)]


def test_a_person_sees_their_groups_and_a_wall_takes_one_matter_out(w):
    w.load(firm())
    assert w.access() == {"ada.orr": ["M1", "M2"], "ben.pike": ["M1"]}


def open_to(**changes):
    """The base firm with M1 moved to litigation, where nobody is."""
    f = firm()
    f["matters"][0].update(practice_code="LIT", **changes)
    return f


def test_the_responsible_partner_sees_a_matter_outside_their_groups(w):
    w.load(open_to())
    assert w.access() == {"ada.orr": ["M1", "M2"]}
    w.load(open_to(responsible_timekeeper_id="TK2"))
    assert w.access() == {"ada.orr": ["M2"], "ben.pike": ["M1"]}


def test_a_wall_beats_being_responsible_and_beats_every_group(w):
    f = firm()
    f["timekeeper_groups"].append({"timekeeper_id": "TK1", "practice_code": "LIT"})
    f["ethical_walls"].append(wall("W2", "M1", "TK1"))
    w.load(f)
    assert w.access() == {"ada.orr": ["M2"], "ben.pike": ["M1"]}


def test_a_wall_that_starts_next_month_is_already_up(w):
    f = firm()
    f["ethical_walls"].append(wall("W2", "M1", "TK2", start="2026-04-01"))
    w.load(f)
    assert w.access() == {"ada.orr": ["M1", "M2"]}


def test_a_wall_missing_from_the_next_file_stays_up_until_somebody_lifts_it(w):
    f = firm()
    f["ethical_walls"].append(wall("W2", "M1", "TK2"))
    w.load(f)
    del f["ethical_walls"][0]
    w.load(f, day="2026-03-13")
    assert w.access() == {"ada.orr": ["M1", "M2"]}
    assert w.q("SELECT wall_id, last_seen FROM gold.ethical_wall ORDER BY wall_id") == [("W1", D(DAY)), ("W2", D("2026-03-13"))]
    with w.conn.cursor() as c:
        c.execute("DELETE FROM gold.ethical_wall WHERE wall_id = 'W1'")
    w.load(f, day="2026-03-13")
    assert w.access() == {"ada.orr": ["M1", "M2"], "ben.pike": ["M2"]}


def test_a_wall_moved_to_another_person_blocks_both(w):
    w.load(firm())
    f = firm()
    f["ethical_walls"][0]["timekeeper_id"] = "TK1"
    w.load(f)
    assert w.access() == {"ada.orr": ["M1"], "ben.pike": ["M1"]}


def test_a_wall_listed_twice_is_one_wall(w):
    f = firm()
    f["ethical_walls"].append(wall("W2", "M2", "TK2", start="2025-06-01"))
    w.load(f)
    w.load(f)
    assert w.q("SELECT matter_id, timekeeper_id, wall_id, effective_from FROM gold.ethical_wall") == [("M2", "TK2", "W1", D("2025-01-05"))]


def test_access_follows_a_change_of_group_and_a_change_of_login(w):
    w.load(firm())
    f = firm()
    f["timekeeper_groups"][1]["practice_code"] = "LIT"
    w.load(f)
    assert w.access() == {"ada.orr": ["M1", "M2"]}
    f = firm()
    f["timekeepers"][1]["user_principal_name"] = "ben.shaw@firm.example"
    w.load(f)
    assert w.access() == {"ada.orr": ["M1", "M2"], "ben.shaw": ["M1"]}
