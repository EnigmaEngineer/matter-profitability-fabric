"""Synthetic practice management data for one law firm.

There is no public law firm data, so this makes it. The shapes follow what a
practice management system exports. Timekeepers carry a rate history. Matters belong
to clients and collect time entries. Invoices write down individual lines and
payments settle the invoices.

Money is integer cents inside this module. Hours are integer tenths, because that is
how firms bill (six minute increments) and because a float hour is how a realization
figure drifts by a cent per thousand rows.

Every figure this produces is a consequence of the parameters below. Realization on
this data says what the generator was told, and nothing about any real firm.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

SEED = 7
START = date(2024, 1, 1)
AS_OF = date(2026, 11, 30)

# Standard rates in cents per hour for the first year. A firm sets these per person,
# so each timekeeper gets one somewhere in the band.
RATE_BANDS_CENTS = {
    "Partner": (95_000, 125_000),
    "Counsel": (78_000, 90_000),
    "Senior Associate": (62_000, 72_000),
    "Associate": (42_000, 56_000),
    "Paralegal": (22_000, 28_000),
}
HEADCOUNT = {"Partner": 8, "Counsel": 3, "Senior Associate": 6, "Associate": 9, "Paralegal": 5}

FIRST = ["Amara", "Bilal", "Clara", "Dev", "Elena", "Farid", "Grace", "Hana", "Idris",
         "Jonah", "Keira", "Laleh", "Marcus", "Nadia", "Omar", "Priya", "Quinn", "Rosa",
         "Sami", "Tomas", "Uma", "Viktor", "Wen", "Yara", "Zane", "Ines", "Kofi", "Lena",
         "Mateo", "Noor", "Owen"]
LAST = ["Abbott", "Barros", "Chen", "Dalton", "Eze", "Fischer", "Gill", "Haddad", "Iqbal",
        "Jensen", "Kowal", "Lindqvist", "Mensah", "Novak", "Okafor", "Petrov", "Quraishi",
        "Rahman", "Sato", "Thorne", "Urquhart", "Varga", "Wolfe", "Yilmaz", "Zielinski",
        "Moreau", "Nakamura", "Ortiz", "Pryce", "Sandoval", "Tran"]
CLIENT_A = ["Calder", "Brightwater", "Kestrel", "Halden", "Marrow", "Ostrander", "Pellam",
            "Redfern", "Stanmore", "Tolland", "Wexcombe", "Ashgrove", "Fenwick", "Lowther"]
CLIENT_B = ["Freight", "Biologics", "Energy", "Holdings", "Foods", "Capital", "Robotics",
            "Retail", "Shipping", "Software", "Mining", "Insurance", "Media", "Health"]
TASKS = ["review and revise draft", "call with client", "research", "prepare for hearing",
         "draft correspondence", "document review", "internal conference", "revise schedules",
         "attend meeting", "analyse comments from counterparty"]

EMAIL_DOMAIN = "firm.example"


@dataclass
class Timekeeper:
    tk_id: str
    first: str
    last: str
    title: str
    practice_codes: list[str]
    hired_on: date
    rates: list[dict] = field(default_factory=list)

    @property
    def upn(self) -> str:
        return f"{self.first}.{self.last}@{EMAIL_DOMAIN}".lower()


@dataclass
class Matter:
    matter_id: str
    client_id: str
    practice_code: str
    responsible_tk: str
    opened_on: date
    closed_on: date | None
    team: list[str]
    discount: float


def rate_known_on(rates: list[dict], day: date, known_on: date) -> int:
    """The rate a practice management system would have stamped on an entry.

    The system prices an entry when it is recorded, from the rates keyed in by then.
    That is not the rate in force on the day the work was done, and valuing hours at
    the wrong one is the most common way realization gets misstated.
    So January time recorded before the late 2026 rate round carries the 2025 rate,
    even though the 2026 rate was in force on the day the work was done. The export
    keeps the stamped rate because that is what a real export carries. Revaluing at
    the effective rate is the gold layer's job.
    """
    visible = [r for r in rates if r["entered_on"] <= known_on and r["effective_from"] <= day]
    if not visible:
        raise ValueError(f"no rate known on {known_on} for work on {day}")
    return max(visible, key=lambda r: r["effective_from"])["rate_cents"]


def round_rate(cents: float) -> int:
    # Rates are set in whole tens of dollars. It also keeps tenths times rate exact.
    return int(round(cents / 1000.0)) * 1000


def business_days(a: date, b: date):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def month_starts(a: date, b: date):
    d = date(a.year, a.month, 1)
    while d <= b:
        yield d
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def build(practice_codes: list[str], seed: int = SEED, as_of: date = AS_OF) -> dict:
    rng = random.Random(seed)
    codes = sorted(practice_codes)

    names = [(f, l) for f, l in zip(rng.sample(FIRST, len(FIRST)), rng.sample(LAST, len(LAST)))]
    tks: list[Timekeeper] = []
    n = 0
    for title, count in HEADCOUNT.items():
        for _ in range(count):
            n += 1
            first, last = names[n - 1]
            home = codes[(n * 5) % len(codes)]
            groups = [home]
            # A few people sit in two groups. They are the ones an additive security
            # model gets wrong, so the data has to contain some.
            if rng.random() < 0.25:
                groups.append(rng.choice([c for c in codes if c != home]))
            hired = START if rng.random() < 0.8 else START + timedelta(days=rng.randint(60, 500))
            tks.append(Timekeeper(f"TK{n:03d}", first, last, title, groups, hired))

    promoted = set()
    for tk in tks:
        lo, hi = RATE_BANDS_CENTS[tk.title]
        rate = round_rate(rng.uniform(lo, hi))
        title = tk.title
        periods: list[tuple[date, int, date, str]] = []
        for year in (2024, 2025, 2026):
            start = max(date(year, 1, 1), tk.hired_on)
            if start > as_of:
                break
            if year > 2024:
                rate = round_rate(rate * rng.uniform(1.03, 1.07))
            # Rates are approved in January and keyed in whenever finance gets to it.
            # The 2026 round went in late, so it was entered after time was recorded
            # against it.
            if tk.hired_on >= date(year + 1, 1, 1):
                # Not here yet, so no rate for that year. The raise above is still drawn,
                # or everybody after this person would get different numbers.
                continue
            entered = start - timedelta(days=20)
            if year == 2026 and tk.title == "Partner":
                entered = date(2026, 2, 16)
            periods.append((start, rate, entered, title))
            if title == "Associate" and year == 2025 and len(promoted) < 3 and rng.random() < 0.5:
                promoted.add(tk.tk_id)
                title = "Senior Associate"
                jump = date(2025, 7, 1)
                rate = round_rate(rate * 1.18)
                periods.append((jump, rate, jump - timedelta(days=10), title))
        for i, (frm, cents, entered, t) in enumerate(periods):
            to = periods[i + 1][0] if i + 1 < len(periods) else None
            tk.rates.append({"effective_from": frm, "effective_to": to, "rate_cents": cents,
                             "entered_on": entered, "title": t})
        tk.title = title

    by_id = {t.tk_id: t for t in tks}
    clients = [{"client_id": f"C{i+1:03d}", "name": f"{a} {b}"}
               for i, (a, b) in enumerate(zip(CLIENT_A, rng.sample(CLIENT_B, len(CLIENT_B))))]

    matters: list[Matter] = []
    for i in range(44):
        code = codes[i % len(codes)]
        group = [t for t in tks if code in t.practice_codes]
        partners = [t for t in group if t.title == "Partner"] or [t for t in tks if t.title == "Partner"]
        lead = rng.choice(partners)
        others = [t for t in group if t.tk_id != lead.tk_id]
        team = [lead.tk_id] + [t.tk_id for t in rng.sample(others, min(len(others), rng.randint(1, 3)))]
        opened = START + timedelta(days=rng.randint(0, 900))
        closed = opened + timedelta(days=rng.randint(120, 600)) if rng.random() < 0.4 else None
        if closed and closed > as_of:
            closed = None
        matters.append(Matter(f"M{2400 + i:05d}", rng.choice(clients)["client_id"], code,
                              lead.tk_id, opened, closed, team, rng.uniform(0.82, 1.0)))

    # Ethical walls. Each one blocks somebody who would otherwise be eligible, which
    # means somebody in the matter's practice group who is not on its team.
    walls = []
    for m in rng.sample(matters, 6):
        eligible = [t for t in tks if m.practice_code in t.practice_codes and t.tk_id not in m.team]
        multi = [t for t in eligible if len(t.practice_codes) > 1]
        pick = (multi or eligible or [None])[0]
        if pick is None:
            continue
        walls.append({"wall_id": f"W{len(walls)+1:03d}", "matter_id": m.matter_id,
                      "tk_id": pick.tk_id, "effective_from": m.opened_on,
                      "reason": "prior adverse representation"})
    walled = {(w["matter_id"], w["tk_id"]) for w in walls}

    entries = []
    for m in matters:
        end = min(m.closed_on or as_of, as_of)
        for tk_id in m.team:
            if (m.matter_id, tk_id) in walled:
                raise AssertionError("a walled timekeeper ended up on the team")
            tk = by_id[tk_id]
            p = 0.22 if tk.title in ("Associate", "Senior Associate", "Paralegal") else 0.12
            for d in business_days(max(m.opened_on, tk.hired_on), end):
                if rng.random() >= p:
                    continue
                tenths = rng.randint(2, 65)
                recorded = d + timedelta(days=rng.choice([0, 0, 0, 1, 1, 2, 3, 9, 24]))
                if recorded > as_of:
                    # Work done before the cutoff and keyed in after it does not exist
                    # yet as far as an export taken on the cutoff can tell.
                    continue
                rate = rate_known_on(tk.rates, d, recorded)
                entries.append({"tk_id": tk_id, "matter_id": m.matter_id, "worked_on": d,
                                "recorded_on": recorded, "hours_tenths": tenths,
                                "rate_cents": rate, "worked_cents": tenths * rate // 10,
                                "narrative": rng.choice(TASKS)})
    entries.sort(key=lambda e: (e["worked_on"], e["matter_id"], e["tk_id"]))
    for i, e in enumerate(entries, 1):
        e["entry_id"] = f"TE{i:07d}"

    by_matter: dict[str, list[dict]] = {}
    for e in entries:
        by_matter.setdefault(e["matter_id"], []).append(e)

    invoices, payments = [], []
    for m in matters:
        billed_ids: set[str] = set()
        for ms in month_starts(m.opened_on, as_of):
            nxt = date(ms.year + (ms.month == 12), ms.month % 12 + 1, 1)
            inv_date = nxt + timedelta(days=9)
            if inv_date > as_of:
                break
            # An entry recorded after the bill was cut waits for the next bill. That
            # is what makes WIP older than a month.
            lines = [e for e in by_matter.get(m.matter_id, [])
                     if e["entry_id"] not in billed_ids and e["worked_on"] < nxt
                     and e["recorded_on"] < inv_date]
            if not lines:
                continue
            inv_id = f"INV{len(invoices)+1:06d}"
            out_lines = []
            for e in lines:
                billed_ids.add(e["entry_id"])
                factor = 0.0 if rng.random() < 0.04 else m.discount
                out_lines.append({"entry_id": e["entry_id"], "worked_cents": e["worked_cents"],
                                  "billed_cents": int(e["worked_cents"] * factor)})
            total = sum(l["billed_cents"] for l in out_lines)
            invoices.append({"invoice_id": inv_id, "matter_id": m.matter_id,
                             "invoice_date": inv_date, "period_start": ms,
                             "period_end": nxt - timedelta(days=1),
                             "billed_cents": total, "lines": out_lines})
            if total == 0:
                continue
            share = rng.uniform(0.86, 1.0) if rng.random() < 0.85 else rng.uniform(0.3, 0.8)
            due = int(total * share)
            lag = rng.randint(21, 95)
            parts = [due] if rng.random() < 0.75 else [due // 2, due - due // 2]
            for k, amt in enumerate(parts):
                paid_on = inv_date + timedelta(days=lag + 30 * k)
                if paid_on > as_of or amt == 0:
                    continue
                payments.append({"payment_id": f"PAY{len(payments)+1:06d}", "invoice_id": inv_id,
                                 "paid_on": paid_on, "amount_cents": amt})

    return {"as_of": as_of, "seed": seed, "timekeepers": tks, "clients": clients,
            "matters": matters, "walls": walls, "entries": entries,
            "invoices": invoices, "payments": payments}
