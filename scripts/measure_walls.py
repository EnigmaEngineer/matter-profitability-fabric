"""Look at the model as every timekeeper and compare with who should see what.

    MSSQL_SA_PASSWORD=... python scripts/measure_walls.py

The access list comes from the gold tables, through T-SQL and the model's role. The other side
is matterfab/walls.py, which reads the generated firm. Each person's fourteen measures are
compared with SQL over the matters they should have. Two other ways of building the wall are
run on the same people. Run it after scripts/measure_gold.py, which leaves the star it needs.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from importlib.metadata import version
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

from measure_model import agree, expected, parts, star  # noqa: E402

from matterfab import generator, practice_map, walls  # noqa: E402
from matterfab import local_warehouse as wh  # noqa: E402
from matterfab.model import Model, roles  # noqa: E402

STRANGER = "somebody.new@firm.example"
MINE = "Matter[matter_key] IN CALCULATETABLE ( VALUES ( '{0}'[matter_key] ), '{0}'[user_principal_name] = USERPRINCIPALNAME () )"
GROUPS_ONLY = {"Matter": MINE.format("Before walls")}
NOT_WALLED = {"Matter": f"NOT ( {MINE.format('Walls')} )"}


def visible(model: Model) -> list[str]:
    t = model.tables["Matter"]
    at = t["columns"].index("matter_id")
    return sorted(r[at] for r in t["rows"])


def with_the_other_lists(rows: dict, firm: dict) -> Model:
    """The unsecured model plus the two tables the other designs would need."""
    m = Model(rows)
    key = {r["matter_id"]: r["matter_key"] for r in rows["dim_matter"]}
    before = walls.access({**firm, "walls": []})
    columns = ["user_principal_name", "matter_key"]
    m.tables["Before walls"] = {"columns": columns, "rows": [[u, key[i]] for u, ids in before.items() for i in ids]}
    m.tables["Walls"] = {"columns": columns, "rows": [[u, key[i]] for u, i in walls.walled_pairs(firm)]}
    return m


def main() -> int:
    firm = generator.build(list(practice_map.load()))
    want, walled = walls.access(firm), walls.walled_pairs(firm)
    behind = {u for u, _ in walled}
    [shipped] = roles().values()
    with wh.connect("wh_matter") as conn:
        [(loaded,)] = wh.query(conn, "SELECT load_date FROM gold.load_state")
        if loaded != generator.AS_OF:
            raise SystemExit(f"gold holds the load of {loaded}. Run scripts/measure_gold.py first")
        rows = star(conn)
        seen, values, apart = {}, 0, []
        for login in [*want, STRANGER]:
            m = Model(rows, login=login)
            seen[login] = visible(m)
            sql = expected(parts(conn, [], want.get(login, [])).get((), {}) if want.get(login) else {})
            got = dict(zip(sql, m(*sql)))
            values += len(sql)
            apart += [[login, n, got[n], sql[n]] for n in sql if not agree(got[n], sql[n])]

    def design(how):
        """`how` gives a login the roles it is in."""
        def look(login, as_login=None):
            m = with_the_other_lists(rows, firm)
            m.secure(as_login or login, how(login))
            return visible(m)

        return {
            "walls_open": sum(matter in look(login) for login, matter in walled),
            "walls_open_after_a_rename": sum(matter in look(login, "renamed." + login) for login, matter in walled),
            "most_seen_by_a_walled_person": max(len(look(u)) for u in behind),
            "seen_by_a_stranger": len(look(STRANGER)),
        }

    record = {
        "measured_on": date.today().isoformat(),
        "evaluator": f"pbix-mcp {version('pbix-mcp')}",
        "logins": len(want), "matters": len(rows["dim_matter"]), "pairs": sum(map(len, want.values())),
        "problems": walls.problems({**want, STRANGER: []}, walled, seen),
        "measures": {"values": values, "apart": apart},
        "designs": {
            "shipped": design(lambda _: [shipped]),
            "second_role": design(lambda u: [GROUPS_ONLY, NOT_WALLED] if u in behind else [GROUPS_ONLY]),
            "block_list": design(lambda _: [NOT_WALLED]),
        },
        "walls": walled,
        "access": want,
    }
    dest = REPO / "measurements" / f"walls-{record['measured_on']}.json"
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in record.items() if k != "access"}, indent=1))
    print(f"wrote {dest.relative_to(REPO)}")
    return 1 if record["problems"] or apart else 0


if __name__ == "__main__":
    raise SystemExit(main())
