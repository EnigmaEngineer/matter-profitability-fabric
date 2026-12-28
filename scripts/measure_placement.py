"""Put the walls in SQL, ask the same questions, and compare with the role in the model.

    MSSQL_SA_PASSWORD=... python scripts/measure_placement.py

The rule in sql/placement/row_policy.sql goes on the local gold tables and comes off again.
matterfab/walls.py says who should see what, as it does for the model. Run it after
scripts/measure_gold.py, which leaves the star it needs.
"""

from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

from measure_model import agree, expected, parts, star  # noqa: E402

from matterfab import generator, practice_map, walls  # noqa: E402
from matterfab import local_warehouse as wh  # noqa: E402
from matterfab.model import Model, source_tables  # noqa: E402

RULE = REPO / "sql" / "placement" / "row_policy.sql"
REPORT = "report.identity"


def execute(conn, *statements: str) -> None:
    with conn.cursor() as c:
        for s in statements:
            c.execute(s)


@contextmanager
def rule_in_sql(conn, logins):
    """The rule on, and a user for each login. Everything it adds is dropped at the end."""
    try:
        execute(conn, *wh.batches(RULE.read_text(encoding="utf-8")))
        for u in logins:
            # Table by table. gold.ethical_wall says who is walled off from what, and the schema has it.
            execute(conn, f"CREATE USER [{u}] WITHOUT LOGIN", *[f"GRANT SELECT ON gold.{t} TO [{u}]" for t in source_tables().values()])
        yield
    finally:
        execute(conn, "DROP SECURITY POLICY IF EXISTS walls.matters", "DROP FUNCTION IF EXISTS walls.may_see",
                "DROP FUNCTION IF EXISTS walls.is_me", "DROP TABLE IF EXISTS walls.unfiltered", "DROP SCHEMA IF EXISTS walls",
                *[f"DROP USER IF EXISTS [{u}]" for u in logins])


@contextmanager
def acting_as(conn, login):
    execute(conn, f"EXECUTE AS USER = '{login}'")
    try:
        yield
    finally:
        execute(conn, "REVERT")


def matters(conn) -> list[str]:
    return [m for m, in wh.query(conn, "SELECT matter_id FROM gold.dim_matter ORDER BY matter_id")]


def in_model(rows: dict, login: str | None) -> list[str]:
    t = Model(rows, login=login).tables["Matter"]
    at = t["columns"].index("matter_id")
    return sorted(r[at] for r in t["rows"])


def largest_bill(conn, matter_key: int) -> tuple[int, int]:
    """The largest line billed on a matter, in cents, from whether a query fails. No row is ever
    returned. The division runs on rows the rule is about to hide."""
    low, high, asked = 0, 2 ** 31, 0
    while low < high:
        guess, asked = (low + high) // 2, asked + 1
        try:
            wh.query(conn, "SELECT COUNT_BIG(*) FROM gold.fact_billing WHERE matter_key = %s "
                           "AND 1 / (CASE WHEN billed_cents > %s THEN 0 ELSE 1 END) = 5", matter_key, guess)
            high = guess
        except Exception as e:
            if "Divide by zero" not in str(e):
                raise
            low = guess + 1
    return low, asked


def tally(want: dict, walled: list, seen: dict) -> dict:
    return {
        "missing": sum(len(set(ids) - set(seen[u])) for u, ids in want.items()),
        "extra": sum(len(set(seen[u]) - set(ids)) for u, ids in want.items()),
        "walls_open": sum(m in seen[u] for u, m in walled),
    }


def load(conn) -> str:
    try:
        wh.load_gold(conn, generator.AS_OF.isoformat())
    except Exception as e:
        return e.args[1].decode().split("DB-Lib")[0]
    return "loaded"


def main() -> int:
    firm = generator.build(list(practice_map.load()))
    want, walled = walls.access(firm), walls.walled_pairs(firm)
    with wh.connect("wh_matter") as conn:
        [(loaded,)] = wh.query(conn, "SELECT load_date FROM gold.load_state")
        if loaded != generator.AS_OF:
            raise SystemExit(f"gold holds the load of {loaded}. Run scripts/measure_gold.py first")
        rows = star(conn)
        should = {u: expected(parts(conn, [], ids)[()]) for u, ids in want.items()}
        key = {r["matter_id"]: r["matter_key"] for r in rows["dim_matter"]}
        largest = dict(wh.query(conn, "SELECT matter_key, MAX(billed_cents) FROM gold.fact_billing GROUP BY matter_key"))

        with rule_in_sql(conn, [*want, REPORT]):
            seen, apart, read = {}, [], []
            for u in want:
                with acting_as(conn, u):
                    seen[u] = matters(conn)
                    got = expected(parts(conn, []).get((), {}))
                apart += [[u, n, got[n], v] for n, v in should[u].items() if not agree(got[n], v)]
            for u, m in walled:
                with acting_as(conn, u):
                    cents, asked = largest_bill(conn, key[m])
                read.append({"login": u, "matter": m, "cents": cents, "right": cents == largest.get(key[m]), "questions": asked})

            # A wall that lands after the model last refreshed.
            who, what = next((u, ids[0]) for u, ids in want.items() if ids)
            execute(conn, "BEGIN TRANSACTION",
                    f"DELETE FROM walls.unfiltered; INSERT INTO walls.unfiltered VALUES ('dbo'); "
                    f"DELETE FROM gold.matter_access WHERE user_principal_name = '{who}' AND matter_key = {key[what]}")
            with acting_as(conn, who):
                late = {"sql": what in matters(conn), "model": what in in_model(rows, who)}
            execute(conn, "ROLLBACK TRANSACTION")

            loads = {"rule applies to it": load(conn)}
            with acting_as(conn, REPORT):
                filtered = star(conn)
            execute(conn, f"INSERT INTO walls.unfiltered VALUES ('dbo'), ('{REPORT}')")
            loads["let through"] = load(conn)
            with acting_as(conn, REPORT):
                through = star(conn)

    arms = {
        "sql_asked_in_sql": seen,
        "model_role": {u: in_model(rows, u) for u in want},
        "sql_behind_a_report": {u: in_model(filtered, None) for u in want},
        "sql_behind_a_report_let_through": {u: in_model(through, None) for u in want},
        "both_let_through": {u: in_model(through, u) for u in want},
    }
    record = {
        "measured_on": date.today().isoformat(),
        "logins": len(want), "matters": len(key), "pairs": sum(map(len, want.values())), "walls": len(walled),
        "arms": {n: tally(want, walled, s) for n, s in arms.items()},
        "measures_in_sql": {"values": sum(map(len, should.values())), "apart": apart},
        "new_wall_before_a_refresh": {"login": who, "matter": what, "still_open": late},
        "load_gold": loads,
        "largest_bill_read_from_errors": read,
    }
    dest = REPO / "measurements" / f"placement-{record['measured_on']}.json"
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(record, indent=1))
    print(f"wrote {dest.relative_to(REPO)}")
    wrong = [n for n in ("sql_asked_in_sql", "model_role") if any(record["arms"][n].values())]
    return 1 if wrong or apart else 0


if __name__ == "__main__":
    raise SystemExit(main())
