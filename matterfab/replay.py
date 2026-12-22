"""What the firm's systems would have exported on an earlier date.

An incremental load can only be tested against a sequence of drops. Building the firm
again with an earlier cutoff gives a different firm, because the random stream shifts.
So this takes the finished firm and hides what nobody had keyed in yet.
"""

from __future__ import annotations

from copy import copy
from datetime import date


def _seen(entry: dict, cut: date, whole_day: bool) -> bool:
    if entry["recorded_on"] != cut or whole_day:
        return entry["recorded_on"] <= cut
    # The extract runs while people are still entering time. recorded_on is a date and
    # says nothing about the hour, so half of the last day is taken as already in.
    # Which half is arbitrary. That there are two halves is not.
    return int(entry["entry_id"][2:]) % 2 == 0


def known_by(firm: dict, cut: date, whole_day: bool = False) -> dict:
    tks = []
    for t in firm["timekeepers"]:
        rates = [dict(r) for r in t.rates if r["entered_on"] <= cut]
        if t.hired_on > cut or not rates:
            continue
        rates[-1]["effective_to"] = None
        c = copy(t)
        c.rates = rates
        c.title = max((r for r in rates if r["effective_from"] <= cut),
                      key=lambda r: r["effective_from"], default=rates[0])["title"]
        tks.append(c)

    matters = []
    for m in firm["matters"]:
        if m.opened_on > cut:
            continue
        c = copy(m)
        if c.closed_on and c.closed_on > cut:
            c.closed_on = None
        matters.append(c)

    return {
        **firm,
        "as_of": cut,
        "timekeepers": tks,
        "matters": matters,
        "walls": [w for w in firm["walls"] if w["effective_from"] <= cut],
        "entries": [e for e in firm["entries"] if _seen(e, cut, whole_day)],
        "invoices": [i for i in firm["invoices"] if i["invoice_date"] <= cut],
        "payments": [p for p in firm["payments"] if p["paid_on"] <= cut],
    }
