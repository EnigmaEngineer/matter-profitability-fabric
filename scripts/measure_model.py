"""Run every measure over the whole firm and compare each cell with SQL over the same star.

    MSSQL_SA_PASSWORD=... python scripts/measure_model.py

The measures go through the DAX evaluator in matterfab/model.py. The other side is plain
aggregates on SQL Server, with the ratios taken here. The two share the gold tables and
nothing else. Run it after scripts/measure_gold.py, which leaves the star of the last drop.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from datetime import date
from importlib.metadata import version
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import generator  # noqa: E402
from matterfab import local_warehouse as wh  # noqa: E402
from matterfab.model import Model, source_tables  # noqa: E402

# A report slices by these. SQL column, then model column.
SLICES = {
    "everything": [],
    "month": [("c.year_month", "Calendar.year_month")],
    "matter": [("m.matter_id", "Matter.matter_id")],
    "title": [("t.title", "Timekeeper.title")],
    "person": [("t.timekeeper_id", "Timekeeper.timekeeper_id")],
    "matter and month": [("m.matter_id", "Matter.matter_id"), ("c.year_month", "Calendar.year_month")],
    "practice and title": [("m.practice_code", "Matter.practice_code"), ("t.title", "Timekeeper.title")],
}
# What to add up, and which date puts it in a month.
PARTS = {
    "tenths": ("fact_time_entry", "worked_on", "SUM(f.hours_tenths)"),
    "worked": ("fact_time_entry", "worked_on", "SUM(f.standard_cents)"),
    "people": ("fact_time_entry", "worked_on", "COUNT(DISTINCT t.timekeeper_id)"),
    "value": ("fact_billing", "invoice_date", "SUM(f.standard_cents)"),
    "billed": ("fact_billing", "invoice_date", "SUM(f.billed_cents)"),
    "value_by_work": ("fact_billing", "worked_on", "SUM(f.standard_cents)"),
    "cash": ("fact_collection", "paid_on", "SUM(f.collected_cents)"),
    "cash_by_invoice": ("fact_collection", "invoice_date", "SUM(f.collected_cents)"),
}
# The one line versions, for the README.
OTHER = {
    "rate with no zero": "DIVIDE ( [Collected on these invoices], [Billed] )",
    "cash over billed": "DIVIDE ( [Collected], [Billed] )",
    "billed over worked": "DIVIDE ( [Billed], [Worked value] )",
}


def star(conn) -> dict[str, list[dict]]:
    out = {}
    for t in source_tables().values():
        names = [r[0] for r in wh.query(conn, "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
                                              "WHERE TABLE_SCHEMA = 'gold' AND TABLE_NAME = %s", t)]
        out[t] = [dict(zip(names, r)) for r in wh.query(conn, f"SELECT {', '.join(names)} FROM gold.{t}")]
    return out


def parts(conn, by: list, only: list[str] | None = None) -> dict[tuple, dict]:
    """`only` keeps some matters, for scripts/measure_walls.py."""
    cells = defaultdict(dict)
    for name, (fact, day, total) in PARTS.items():
        keys = [k for k, _ in by]
        sql = (f"SELECT {', '.join([*keys, total])} FROM gold.{fact} AS f "
               "INNER JOIN gold.dim_timekeeper AS t ON t.timekeeper_key = f.timekeeper_key "
               "INNER JOIN gold.dim_matter AS m ON m.matter_key = f.matter_key "
               f"INNER JOIN gold.dim_date AS c ON c.date_day = f.{day}"
               + (f" WHERE m.matter_id IN ({', '.join(['%s'] * len(only))})" if only is not None else "")
               + (f" GROUP BY {', '.join(keys)}" if keys else ""))
        for *key, v in wh.query(conn, sql, *(only or [])):
            if v is None:
                continue
            cells[tuple(key)][name] = int(v)
    return cells


def expected(p: dict) -> dict:
    """Blank wherever the report would have nothing to show."""
    def money(*names):
        return sum(sign * p.get(n, 0) for sign, n in names) / 100 if any(n in p for _, n in names) else None

    def ratio(top, bottom):
        return top / bottom if bottom else None

    return {
        "Hours": p["tenths"] / 10 if "tenths" in p else None,
        "Worked value": money((1, "worked")),
        "Average rate": ratio(p.get("worked", 0) / 10, p.get("tenths")),
        "Timekeepers": p.get("people"),
        "Not yet billed": money((1, "worked"), (-1, "value_by_work")),
        "Value of billed work": money((1, "value")),
        "Billed": money((1, "billed")),
        "Written down": money((1, "value"), (-1, "billed")),
        "Billing realization": ratio(p.get("billed", 0), p.get("value")),
        "Collected": money((1, "cash")),
        "Collected on these invoices": money((1, "cash_by_invoice")),
        "Still owed": money((1, "billed"), (-1, "cash_by_invoice")),
        "Collection rate": ratio(p.get("cash_by_invoice", 0), p.get("billed")),
        "Overall realization": ratio(p.get("cash_by_invoice", 0), p.get("value")),
    }


def agree(a, b) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-6)


def main() -> int:
    with wh.connect("wh_matter") as conn:
        [(loaded,)] = wh.query(conn, "SELECT load_date FROM gold.load_state")
        if loaded != generator.AS_OF:
            raise SystemExit(f"gold holds the load of {loaded}. Run scripts/measure_gold.py first")
        model = Model(star(conn), OTHER)
        compared, blank, apart = {}, 0, []
        for name, by in SLICES.items():
            cells = parts(conn, by)
            compared[name] = len(cells)
            for key, p in cells.items():
                want = expected(p)
                got = dict(zip(want, model(*want, **{c.replace(".", "__"): v for (_, c), v in zip(by, key)})))
                blank += sum(v is None for v in want.values())
                apart += [[name, list(key), m, got[m], want[m]] for m in want if not agree(got[m], want[m])]
        months = sorted(k for k, in parts(conn, SLICES["month"]))
        matters = sorted(k for k, in parts(conn, SLICES["matter"]))

    n = len(expected({}))
    total = dict(zip(expected({}), model(*expected({}))))
    record = {
        "measured_on": date.today().isoformat(),
        "evaluator": f"pbix-mcp {version('pbix-mcp')}",
        "compared": {"slices": compared, "measures": n, "values": n * sum(compared.values()), "blank_on_both_sides": blank,
                     "apart": apart},
        "total": {k: round(v, 6) for k, v in total.items()},
        "quarter": quarter(model, matters),
        "months": by_month(model, months),
    }
    dest = REPO / "measurements" / f"model-{record['measured_on']}.json"
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(record, indent=1))
    print(f"wrote {dest.relative_to(REPO)}")
    return 1 if apart else 0


def quarter(model, matters) -> dict:
    """The newest quarter by matter, with and without the zero."""
    year, q = generator.AS_OF.year, (generator.AS_OF.month + 2) // 3
    out = {"year": year, "quarter": q, "billed_matters": 0, "blank_without_zero": 0, "blank_as_shipped": 0,
           "still_owed": 0.0, "still_owed_by_the_blank_ones": 0.0}
    for m in matters:
        billed, owed, bare, shipped = model("Billed", "Still owed", "rate with no zero", "Collection rate", Matter__matter_id=m,
                                            Calendar__year_number=year, Calendar__quarter_number=q)
        if billed:
            out["billed_matters"] += 1
            out["still_owed"] += owed
            out["blank_as_shipped"] += shipped is None
            if bare is None:
                out["blank_without_zero"] += 1
                out["still_owed_by_the_blank_ones"] += owed
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in out.items()}


def by_month(model, months) -> dict:
    """How far apart the two readings of each rate get in one month."""
    out = {}
    for name, bare, shipped in (("collection", "cash over billed", "Collection rate"),
                                ("realization", "billed over worked", "Billing realization")):
        rows = [(m, *model(bare, shipped, Calendar__year_month=m)) for m in months]
        rows = [r for r in rows if r[1] is not None and r[2] is not None]
        high = max(rows, key=lambda r: r[1])
        out[name] = {"months": len(rows), "over_100_percent": sum(r[1] > 1 for r in rows),
                     "highest": {"month": high[0], "bare": round(high[1], 6), "shipped": round(high[2], 6)}}
    return out


if __name__ == "__main__":
    raise SystemExit(main())
