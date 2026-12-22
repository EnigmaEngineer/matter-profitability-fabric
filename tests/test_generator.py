"""Date edges in the generator that the byte hash record would hide.

The record test fails on any edit at all, so it never says which edge moved.
"""

from datetime import date

from matterfab import generator, practice_map


def test_month_starts_cross_a_year_end():
    assert list(generator.month_starts(date(2024, 11, 20), date(2025, 2, 1))) == [
        date(2024, 11, 1), date(2024, 12, 1), date(2025, 1, 1), date(2025, 2, 1)]


def test_december_work_is_billed_in_january():
    firm = generator.build(list(practice_map.load()))
    december = [i for i in firm["invoices"] if i["period_start"] == date(2024, 12, 1)]
    assert december
    assert {(i["period_end"], i["invoice_date"]) for i in december} == {(date(2024, 12, 31), date(2025, 1, 10))}


def test_the_cutoff_date_itself_is_inside_the_export():
    # The 10th is the day bills are dated, so a cutoff on it is the edge for invoices too.
    cut = date(2026, 11, 10)
    firm = generator.build(list(practice_map.load()), as_of=cut)
    assert max(e["recorded_on"] for e in firm["entries"]) == cut
    assert max(i["invoice_date"] for i in firm["invoices"]) == cut
    assert max(p["paid_on"] for p in firm["payments"]) <= cut
