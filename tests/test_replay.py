"""The replayed drops, and the published losses worked out a second way without Spark."""

import json
from datetime import date
from pathlib import Path

import pytest

from matterfab import bronze, generator, practice_map, replay

REPO = Path(__file__).resolve().parents[1]
CUT = date(2025, 12, 20)


@pytest.fixture(scope="module")
def firm():
    return generator.build(list(practice_map.load()))


def test_a_drop_holds_only_what_had_been_keyed_in(firm):
    seen = replay.known_by(firm, CUT, whole_day=True)
    assert seen["entries"] == [e for e in firm["entries"] if e["recorded_on"] <= CUT]
    assert max(i["invoice_date"] for i in seen["invoices"]) <= CUT < max(i["invoice_date"] for i in firm["invoices"])
    assert max(p["paid_on"] for p in seen["payments"]) <= CUT < max(p["paid_on"] for p in firm["payments"])
    assert {m.matter_id for m in seen["matters"]} == {m.matter_id for m in firm["matters"] if m.opened_on <= CUT}


def test_a_date_equal_to_the_cut_is_in(firm):
    inv, pay, matter = firm["invoices"][50], firm["payments"][50], firm["matters"][20]
    wall = firm["walls"][0]
    assert inv in replay.known_by(firm, inv["invoice_date"])["invoices"]
    assert pay in replay.known_by(firm, pay["paid_on"])["payments"]
    assert matter.matter_id in {m.matter_id for m in replay.known_by(firm, matter.opened_on)["matters"]}
    assert wall in replay.known_by(firm, wall["effective_from"])["walls"]


def test_the_extract_catches_half_of_its_own_day(firm):
    day = date(2026, 3, 6)
    whole = [e for e in replay.known_by(firm, day, True)["entries"] if e["recorded_on"] == day]
    half = [e for e in replay.known_by(firm, day)["entries"] if e["recorded_on"] == day]
    assert 0 < len(half) < len(whole)


def test_a_matter_closed_later_is_still_open_in_the_drop(firm):
    closed = next(m for m in firm["matters"] if m.closed_on)
    day_before = date.fromordinal(closed.closed_on.toordinal() - 1)
    def closed_on(cut):
        return next(m.closed_on for m in replay.known_by(firm, cut)["matters"] if m.matter_id == closed.matter_id)
    assert closed_on(day_before) is None
    assert closed_on(closed.closed_on) == closed.closed_on
    assert closed.closed_on is not None, "the finished firm was edited in place"


def test_a_rate_nobody_has_entered_leaves_the_current_one_open_ended(firm):
    full = next(t for t in firm["timekeepers"] if t.title == "Partner" and len(t.rates) == 3)
    late = next(t for t in replay.known_by(firm, date(2026, 2, 15))["timekeepers"] if t.tk_id == full.tk_id)
    assert [r["effective_from"].year for r in late.rates] == [2024, 2025]
    assert late.rates[-1]["effective_to"] is None
    assert full.rates[1]["effective_to"] == date(2026, 1, 1), "the finished firm was edited in place"
    entered = next(t for t in replay.known_by(firm, date(2026, 2, 16))["timekeepers"] if t.tk_id == full.tk_id)
    assert len(entered.rates) == 3


def test_a_promotion_shows_on_the_day_it_takes_effect_and_not_when_it_was_keyed(firm):
    tk = next(t for t in firm["timekeepers"] if len({r["title"] for r in t.rates}) > 1)
    def title(cut):
        return next(t.title for t in replay.known_by(firm, cut)["timekeepers"] if t.tk_id == tk.tk_id)
    assert title(date(2025, 6, 25)) == "Associate"
    assert title(date(2025, 7, 1)) == "Senior Associate"


def test_nobody_is_in_a_drop_before_the_day_they_were_hired(firm):
    late = max(firm["timekeepers"], key=lambda t: t.hired_on)
    before = date.fromordinal(late.hired_on.toordinal() - 1)
    assert late.tk_id not in {t.tk_id for t in replay.known_by(firm, before)["timekeepers"]}
    assert late.tk_id in {t.tk_id for t in replay.known_by(firm, late.hired_on)["timekeepers"]}


def test_landing_puts_one_page_on_each_line(firm, tmp_path):
    bronze.land(replay.known_by(firm, CUT), tmp_path, CUT)
    day = CUT.isoformat()
    for entity in bronze.SFTP_ENTITIES:
        assert (tmp_path / bronze.csv_path(entity, day)).is_file()
    pages = [json.loads(l) for l in (tmp_path / bronze.pages_path("invoices", day)).read_text().splitlines()]
    assert len(pages) > 1
    assert [p["next_cursor"] is None for p in pages] == [False] * (len(pages) - 1) + [True]
    assert sum(len(p["items"]) for p in pages) == len(replay.known_by(firm, CUT)["invoices"])
    assert not (tmp_path / "_staging").exists()


def test_the_published_losses_agree_with_sets_and_no_spark(firm):
    """Same drops, no Spark, no silver.py. Python sets and a loop.

    replay_watermarks.py measures through the loader it is measuring, so its record needs
    a second opinion.
    """
    record = json.loads(sorted((REPO / "measurements").glob("watermarks-*.json"))[-1].read_text())
    days = [date.fromisoformat(d) for d in record["drops"]]
    drops = [replay.known_by(firm, d, whole_day=d == generator.AS_OF)["entries"] for d in days]
    cents = {e["entry_id"]: e["worked_cents"] for e in firm["entries"]}

    def walk(column, take, typo=None):
        got, mark = [], None
        for drop in drops:
            rows = [(e["entry_id"], date(2206, 1, 1) if e["entry_id"] == typo else e[column]) for e in drop]
            new = [(i, d) for i, d in rows if mark is None or take(d, mark)]
            got += [i for i, _ in new]
            mark = max([d for _, d in new] + ([mark] if mark else []))
        lost = set(cents) - set(got)
        return {"lost_rows": len(lost), "lost_cents": sum(cents[i] for i in lost)}, len(got) - len(set(got))

    after, since = (lambda d, m: d > m), (lambda d, m: d >= m)
    clean = record["clean"]
    for arm, column, take in (("worked_on_after", "worked_on", after),
                              ("recorded_on_after", "recorded_on", after),
                              ("recorded_on_from_merge", "recorded_on", since)):
        want, _ = walk(column, take)
        assert {k: clean[arm][k] for k in want} == want, arm
        assert want["lost_rows"] > 0 or arm == "recorded_on_from_merge"
    assert clean["recorded_on_from_append"]["extra_copies"] == walk("recorded_on", since)[1] > 0
    assert clean["shipped"] == clean["recorded_on_from_merge"]

    victim = drops[0][-1]["entry_id"]
    want, _ = walk("recorded_on", since, typo=victim)
    got = record["one_date_in_2206"]["recorded_on_from_merge"]
    assert {k: got[k] for k in want} == want
    held = record["one_date_in_2206"]["shipped"]
    assert (held["lost_rows"], held["lost_cents"]) == (1, cents[victim])
    assert record["entries_after_the_first_drop"] == len(cents) - len(drops[0])
    assert record["entries_in_the_final_drop"] == len(cents)
