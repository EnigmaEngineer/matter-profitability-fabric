"""Run bronze to gold over a sequence of drops and price the other ways of valuing an hour.

    MSSQL_SA_PASSWORD=... python scripts/measure_gold.py

Spark builds silver, SQL Server runs the warehouse item's own T-SQL, and gold refuses any
load that does not tie to bronze. Weekly drops cover the weeks around 16 February 2026,
when partner rates in force since 1 January were finally keyed in. The last drop is the
full export.

Two kinds of alternative are priced against gold. Three are other joins over the finished
data. Two are other ways of loading, and they need the drops because what they get wrong
depends on what had been loaded before the rate turned up.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import bronze, generator, local_spark, practice_map, replay, silver  # noqa: E402
from matterfab import local_warehouse as wh  # noqa: E402

FIRST_DROP = date(2025, 12, 26)
LAST_WEEKLY = date(2026, 2, 27)

VALUE = "(e.hours_tenths * {rate} + 5) / 10"
JOINS = {
    "as_of": "SELECT e.entry_id, e.standard_cents AS cents FROM gold.fact_time_entry AS e",
    "stamped": "SELECT e.entry_id, e.worked_cents AS cents FROM lake.time_entries AS e",
    "latest_rate": f"""SELECT e.entry_id, {VALUE.format(rate='r.standard_rate_cents')} AS cents
        FROM lake.time_entries AS e INNER JOIN lake.rates AS r
        ON r.timekeeper_id = e.timekeeper_id AND r.effective_to_exclusive IS NULL""",
    "between": f"""SELECT e.entry_id, {VALUE.format(rate='r.standard_rate_cents')} AS cents
        FROM lake.time_entries AS e INNER JOIN lake.rates AS r
        ON r.timekeeper_id = e.timekeeper_id
        AND e.worked_on BETWEEN r.effective_from AND COALESCE(r.effective_to_exclusive, '9999-12-31')""",
}
LOADS = {
    "insert_only": "SELECT i.entry_id, i.standard_cents AS cents FROM arms.insert_only AS i",
    "dated_by_load": f"""SELECT e.entry_id, {VALUE.format(rate='d.rate_cents')} AS cents
        FROM lake.time_entries AS e INNER JOIN arms.dated_by_load AS d
        ON d.timekeeper_id = e.timekeeper_id AND e.worked_on >= d.valid_from AND e.worked_on < d.valid_to""",
}


def drop_dates() -> list[date]:
    days, d = [], FIRST_DROP
    while d <= LAST_WEEKLY:
        days.append(d)
        d += timedelta(days=7)
    return days + [generator.AS_OF]


def execute(conn, *statements: str) -> None:
    with conn.cursor() as c:
        for s in statements:
            c.execute(s)


def to_lakehouse(spark, tables: Path, conn) -> None:
    """Stands in for the SQL endpoint, which shows the same Delta tables with no copy."""
    for name, columns in wh.lake_columns().items():
        frame = spark.read.format("delta").load(str(tables / name)).select(*[n for n, _ in columns])
        wh.fill(conn, name, [r.asDict() for r in frame.collect()])


def follow_with_the_other_loads(conn, day: str) -> None:
    # Facts go in once and are never looked at again.
    execute(conn, """INSERT INTO arms.insert_only SELECT f.entry_id, f.standard_cents FROM gold.fact_time_entry AS f
                     WHERE NOT EXISTS (SELECT 1 FROM arms.insert_only AS i WHERE i.entry_id = f.entry_id)""")
    # Type 2 by comparing today's rate with yesterday's, dated by the day it was noticed.
    todays = f"""(SELECT r.timekeeper_id, r.standard_rate_cents FROM lake.rates AS r WHERE r.effective_from <= '{day}'
                  AND (r.effective_to_exclusive IS NULL OR r.effective_to_exclusive > '{day}'))"""
    execute(conn, f"""UPDATE d SET valid_to = '{day}' FROM arms.dated_by_load AS d INNER JOIN {todays} AS r
                      ON r.timekeeper_id = d.timekeeper_id
                      WHERE d.valid_to = '9999-12-31' AND d.rate_cents <> r.standard_rate_cents""",
            f"""INSERT INTO arms.dated_by_load SELECT r.timekeeper_id, r.standard_rate_cents,
                CASE WHEN EXISTS (SELECT 1 FROM arms.dated_by_load AS p WHERE p.timekeeper_id = r.timekeeper_id)
                     THEN CAST('{day}' AS DATE) ELSE '1900-01-01' END, '9999-12-31'
                FROM {todays} AS r WHERE NOT EXISTS (SELECT 1 FROM arms.dated_by_load AS d
                WHERE d.timekeeper_id = r.timekeeper_id AND d.valid_to = '9999-12-31')""")


def price(conn, arm: str, since: date | None = None) -> dict:
    where = f"WHERE g.worked_on >= '{since}'" if since else ""
    rows, cents, wrong, entries, over, under = wh.query(conn, f"""
        SELECT COUNT_BIG(*), SUM(a.cents), COUNT_BIG(CASE WHEN a.cents <> g.standard_cents THEN 1 END),
               COUNT_BIG(DISTINCT a.entry_id),
               COALESCE(SUM(CASE WHEN a.cents > g.standard_cents THEN a.cents - g.standard_cents END), 0),
               COALESCE(SUM(CASE WHEN a.cents < g.standard_cents THEN g.standard_cents - a.cents END), 0)
        FROM ({arm}) AS a INNER JOIN gold.fact_time_entry AS g ON g.entry_id = a.entry_id {where}""")[0]
    return {"rows": rows, "extra_rows": rows - entries, "standard_cents": int(cents), "rows_at_another_value": wrong,
            "over_cents": int(over), "under_cents": int(under)}


def main() -> int:
    firm = generator.build(list(practice_map.load()))
    codes = practice_map.load()
    days = drop_dates()
    work = Path(tempfile.mkdtemp(prefix="gold-"))
    files, tables = work / "Files", work / "Tables"
    spark = local_spark.session(str(work / "warehouse"))
    wh.deploy()
    loads = []
    with wh.connect("wh_matter") as conn:
        execute(conn, "CREATE SCHEMA arms",
                "CREATE TABLE arms.insert_only (entry_id VARCHAR(20), standard_cents BIGINT)",
                "CREATE TABLE arms.dated_by_load (timekeeper_id VARCHAR(20), rate_cents BIGINT, valid_from DATE, valid_to DATE)",
                "CREATE TABLE arms.before (entry_id VARCHAR(20), timekeeper_key BIGINT)")
        for d in days:
            day = d.isoformat()
            bronze.land(replay.known_by(firm, d, whole_day=d == generator.AS_OF), files, d)
            silver.run(spark, str(files), str(tables), day, codes)
            silver.publish(spark, str(tables), day, silver.reconcile(spark, str(files), str(tables), day))
            to_lakehouse(spark, tables, conn)
            execute(conn, "TRUNCATE TABLE arms.before",
                    "INSERT INTO arms.before SELECT f.entry_id, f.timekeeper_key FROM gold.fact_time_entry AS f")
            wh.load_gold(conn, day)
            moved = wh.query(conn, """SELECT COUNT(*) FROM arms.before AS b INNER JOIN gold.fact_time_entry AS f
                                      ON f.entry_id = b.entry_id AND f.timekeeper_key <> b.timekeeper_key""")[0][0]
            follow_with_the_other_loads(conn, day)
            off = {e: [r, int(c)] for e, r, c in wh.query(conn, "SELECT entity, rows_off, cents_off FROM build.reconciliation")}
            entries, periods = wh.query(conn, "SELECT (SELECT COUNT(*) FROM gold.fact_time_entry), (SELECT COUNT(*) FROM gold.dim_timekeeper)")[0]
            loads.append({"load_date": day, "entries": entries, "rate_periods": periods,
                          "entries_moved_to_another_period": moved, "off_from_bronze": off})
            print(loads[-1], flush=True)

        record = {
            "measured_on": date.today().isoformat(),
            "engine": wh.query(conn, "SELECT @@VERSION")[0][0].split("\n")[0].strip(),
            "loads": loads,
            "joins": {n: price(conn, sql) for n, sql in JOINS.items()},
            "loading": {"since": FIRST_DROP.isoformat(),
                        **{n: price(conn, sql, FIRST_DROP) for n, sql in {"as_of": JOINS["as_of"], **LOADS}.items()}},
            "facts": {t: dict(zip(("rows", "cents"), (n, int(c)))) for t, n, c in wh.query(conn, """
                SELECT 'fact_time_entry', COUNT_BIG(*), SUM(standard_cents) FROM gold.fact_time_entry
                UNION ALL SELECT 'fact_billing', COUNT_BIG(*), SUM(billed_cents) FROM gold.fact_billing
                UNION ALL SELECT 'fact_collection', COUNT_BIG(*), SUM(collected_cents) FROM gold.fact_collection""")},
        }
    dest = REPO / "measurements" / f"gold-{record['measured_on']}.json"
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: record[k] for k in ("engine", "joins", "loading", "facts")}, indent=1))
    print(f"wrote {dest.relative_to(REPO)}")
    spark.stop()
    shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
