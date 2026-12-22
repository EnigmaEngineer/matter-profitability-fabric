"""Replay weekly drops through five watermark designs and count what each one loses.

    python scripts/replay_watermarks.py

Every arm sees the same drops and ends on the same full export. The answer for each is
the difference between the table it built and that export. Four arms are designs somebody
would plausibly write. The fifth is the one silver.py ships, run through its own loader.

Then one entry is given a recorded date of 2206 in every drop, the kind of typo a person
makes once, and two arms run again.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import bronze, generator, local_spark, practice_map, replay, silver  # noqa: E402

FIRST_DROP = date(2026, 9, 25)
TYPO = ("2026-", "2206-")


def drop_dates() -> list[date]:
    days, d = [], FIRST_DROP
    while d < generator.AS_OF:
        days.append(d)
        d += timedelta(days=7)
    return days + [generator.AS_OF]


def land_all(firm: dict, files: Path, days: list[date]) -> None:
    for d in days:
        bronze.land(replay.known_by(firm, d, whole_day=d == generator.AS_OF), files, d)


def mistype_one(files: Path, days: list[date]) -> str:
    """Give the last entry of the first drop a recorded date in 2206, in every drop."""
    def read(d):
        with (files / bronze.csv_path("time_entries", d.isoformat())).open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    victim = read(days[0])[-1]["entry_id"]
    for d in days:
        rows = read(d)
        for r in rows:
            if r["entry_id"] == victim:
                r["recorded_on"] = r["recorded_on"].replace(*TYPO)
        with (files / bronze.csv_path("time_entries", d.isoformat())).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return victim


def plain_load(column: str, inclusive: bool, merge: bool):
    """A watermark load with no rules in it, which is how most of them start."""
    def load(spark, files, tables, day):
        path = f"{tables}/time_entries"
        mark = silver.watermark(spark, path, column)
        rows = silver.candidates(silver.raw_time_entries(spark, files, day), f"_{column}", mark,
                                 None, "entry_id", inclusive)
        rows = silver.time_entry_columns(rows)
        if merge:
            silver.upsert(spark, rows, path, ["entry_id"])
        else:
            rows.write.format("delta").mode("append").save(path)
    return load


ARMS = {
    "worked_on_after": plain_load("worked_on", False, True),
    "recorded_on_after": plain_load("recorded_on", False, True),
    "recorded_on_from_append": plain_load("recorded_on", True, False),
    "recorded_on_from_merge": plain_load("recorded_on", True, True),
    "shipped": silver.load_time_entries,
}


def run_arm(spark, load, files: Path, tables: Path, days: list[date]) -> dict:
    for d in days:
        load(spark, str(files), str(tables), d.isoformat())
    want = silver.time_entry_columns(silver.raw_time_entries(spark, str(files), days[-1].isoformat()))
    have = spark.read.format("delta").load(str(tables / "time_entries"))
    lost = want.join(have.select("entry_id"), "entry_id", "left_anti")
    n, cents = lost.selectExpr("count(*)", "coalesce(sum(worked_cents), 0)").first()
    rows = have.count()
    return {"rows": rows, "lost_rows": n, "lost_cents": cents,
            "extra_copies": rows - have.select("entry_id").distinct().count()}


def main() -> int:
    firm = generator.build(list(practice_map.load()))
    days = drop_dates()
    work = Path(tempfile.mkdtemp(prefix="replay-"))
    spark = local_spark.session(str(work / "warehouse"))
    clean, typo = work / "clean", work / "typo"
    land_all(firm, clean, days)
    land_all(firm, typo, days)
    mistype_one(typo, days)

    record = {
        "measured_on": date.today().isoformat(),
        "drops": [d.isoformat() for d in days],
        "entries_in_the_final_drop": len(firm["entries"]),
        "entries_after_the_first_drop": len(firm["entries"]) - len(replay.known_by(firm, days[0])["entries"]),
        "clean": {}, "one_date_in_2206": {},
    }
    for name, load in ARMS.items():
        record["clean"][name] = run_arm(spark, load, clean, work / "t" / name, days)
        print(name, record["clean"][name], flush=True)
    for name in ("recorded_on_from_merge", "shipped"):
        record["one_date_in_2206"][name] = run_arm(spark, ARMS[name], typo, work / "t2" / name, days)
        print("typo", name, record["one_date_in_2206"][name], flush=True)

    dest = REPO / "measurements" / f"watermarks-{record['measured_on']}.json"
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {dest.relative_to(REPO)}")
    spark.stop()
    shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
