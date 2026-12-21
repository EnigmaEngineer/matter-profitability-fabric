"""Write the generated firm out in the two shapes the real sources arrive in.

The practice management system drops CSV files on an SFTP server overnight. Billing
and collections come from a REST API that pages JSON. The two disagree about money
on purpose. The CSV carries dollars as decimal text and the API carries integer
cents, because that is what the two kinds of system usually do. Conforming them is
silver's job, and a silver layer tested only against one shape has not been tested.
"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path

PAGE_SIZE = 200


def usd(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def hours(tenths: int) -> str:
    return f"{tenths // 10}.{tenths % 10}"


def _iso(d: date | None) -> str:
    return d.isoformat() if d else ""


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # newline="" and an explicit terminator, or Windows writes CRLF and the hash of
    # the same export differs between the two machines that build it.
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _write_pages(folder: Path, items: list[dict]) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    pages = [items[i:i + PAGE_SIZE] for i in range(0, len(items), PAGE_SIZE)] or [[]]
    for n, page in enumerate(pages, 1):
        nxt = f"page-{n + 1:04d}" if n < len(pages) else None
        p = folder / f"page-{n:04d}.json"
        p.write_text(json.dumps({"items": page, "next_cursor": nxt}, indent=1) + "\n",
                     encoding="utf-8", newline="\n")
        paths.append(p)
    return paths


def write(firm: dict, out: Path) -> list[Path]:
    sftp = out / "sftp"
    rest = out / "rest"
    written: list[Path] = []

    tks = firm["timekeepers"]
    p = sftp / "timekeepers.csv"
    _write_csv(p, ["timekeeper_id", "first_name", "last_name", "current_title", "user_principal_name",
                   "practice_groups", "hired_on"],
               [[t.tk_id, t.first, t.last, t.title, t.upn, "|".join(t.practice_codes),
                 _iso(t.hired_on)] for t in tks])
    written.append(p)

    p = sftp / "rates.csv"
    _write_csv(p, ["timekeeper_id", "title", "standard_rate_usd", "effective_from",
                   "effective_to_exclusive", "entered_on"],
               [[t.tk_id, r["title"], usd(r["rate_cents"]), _iso(r["effective_from"]),
                 _iso(r["effective_to"]), _iso(r["entered_on"])] for t in tks for r in t.rates])
    written.append(p)

    p = sftp / "clients.csv"
    _write_csv(p, ["client_id", "client_name"], [[c["client_id"], c["name"]] for c in firm["clients"]])
    written.append(p)

    p = sftp / "matters.csv"
    _write_csv(p, ["matter_id", "client_id", "practice_code", "responsible_timekeeper_id",
                   "opened_on", "closed_on"],
               [[m.matter_id, m.client_id, m.practice_code, m.responsible_tk,
                 _iso(m.opened_on), _iso(m.closed_on)] for m in firm["matters"]])
    written.append(p)

    p = sftp / "ethical_walls.csv"
    _write_csv(p, ["wall_id", "matter_id", "timekeeper_id", "effective_from", "reason"],
               [[w["wall_id"], w["matter_id"], w["tk_id"], _iso(w["effective_from"]), w["reason"]]
                for w in firm["walls"]])
    written.append(p)

    p = sftp / "time_entries.csv"
    _write_csv(p, ["entry_id", "timekeeper_id", "matter_id", "worked_on", "recorded_on", "hours",
                   "rate_usd", "amount_usd", "narrative"],
               [[e["entry_id"], e["tk_id"], e["matter_id"], _iso(e["worked_on"]),
                 _iso(e["recorded_on"]), hours(e["hours_tenths"]), usd(e["rate_cents"]),
                 usd(e["worked_cents"]), e["narrative"]] for e in firm["entries"]])
    written.append(p)

    invoices = [{
        "invoiceId": i["invoice_id"], "matterId": i["matter_id"],
        "invoiceDate": _iso(i["invoice_date"]), "periodStart": _iso(i["period_start"]),
        "periodEnd": _iso(i["period_end"]), "billedAmountCents": i["billed_cents"],
        "lines": [{"timeEntryId": l["entry_id"], "workedAmountCents": l["worked_cents"],
                   "billedAmountCents": l["billed_cents"]} for l in i["lines"]],
    } for i in firm["invoices"]]
    written += _write_pages(rest / "invoices", invoices)

    payments = [{"paymentId": p_["payment_id"], "invoiceId": p_["invoice_id"],
                 "paidOn": _iso(p_["paid_on"]), "amountCents": p_["amount_cents"]}
                for p_ in firm["payments"]]
    written += _write_pages(rest / "payments", payments)
    return written


def describe(paths: list[Path], root: Path) -> list[dict]:
    out = []
    for p in sorted(paths):
        data = p.read_bytes()
        if p.suffix == ".csv":
            rows = data.count(b"\n") - 1
        else:
            rows = len(json.loads(data)["items"])
        out.append({"path": p.relative_to(root).as_posix(), "rows": rows,
                    "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    return out
