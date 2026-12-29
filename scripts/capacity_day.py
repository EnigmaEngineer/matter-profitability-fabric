"""What one load a day can cost, as far as anyone can say without running it.

    python scripts/capacity_day.py

Capacity units are a rate times a duration. Microsoft publishes most of the rates. The durations
only exist once this has run on Fabric, and local timings are from another machine and another
engine. So this counts what can be counted and leaves the total empty.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import bronze, generator, practice_map  # noqa: E402

DOCS = "https://learn.microsoft.com/en-us/fabric/"
# Read 2026-12-29. Microsoft says it can change them at any time.
RATES = {
    "activity_run_cu_hours": (0.0056, "data-factory/pricing-pipelines", "0.0056 CU hours for each non-copy activity run"),
    "copy_cu_per_throughput_unit": (1.5, "data-factory/pricing-pipelines", "you consume 1.5 CU hours for data movement Copy activities"),
    "spark_vcores_per_cu": (2, "data-engineering/spark-job-concurrency-and-queueing", "One capacity unit = two Spark VCores"),
    "spark_vcores_per_medium_node": (8, "data-engineering/spark-job-concurrency-and-queueing", "`Medium` nodes (8 VCores each)"),
    "warehouse_cu_per_vcore": (0.538, "enterprise/fabric-operations", "is equivalent to 0.538 Fabric Capacity Units (CUs)"),
    "warehouse_vcores_per_vnode": (4, "data-warehouse/usage-reporting", "A vNode is a collection of four vCores"),
    "f2_cu_hours_per_day": (48, "enterprise/throttling", "An F2 provides 2 CUs, or 48 CU hours per day"),
    "example_usd_per_cu_hour": (0.18, "data-factory/pricing-scenario-load-1-tb-parquet-to-data-warehouse", "Total run cost at $0.18/CU hour"),
}


def activity_runs(pipeline: dict) -> Counter:
    """Runs by type for one load with nothing retried. A loop is a run and so is each turn of it."""
    runs: Counter = Counter()

    def walk(activities: list[dict], times: int) -> None:
        for a in activities:
            runs[a["type"]] += times
            if a["type"] == "ForEach":
                name = re.fullmatch(r"@pipeline\(\)\.parameters\.(\w+)", a["typeProperties"]["items"]["value"])[1]
                walk(a["typeProperties"]["activities"], times * len(pipeline["parameters"][name]["defaultValue"]))

    walk(pipeline["activities"], 1)
    return runs


def bytes_landed(firm: dict) -> int:
    with tempfile.TemporaryDirectory() as t:
        bronze.land(firm, Path(t), generator.AS_OF)
        return sum(p.stat().st_size for p in Path(t).rglob("*") if p.is_file())


def work_out(runs: Counter, landed: int, budget: int) -> dict:
    r = {k: v[0] for k, v in RATES.items()}
    copies = runs["Copy"]
    others = sum(runs.values()) - copies
    notebook = r["spark_vcores_per_medium_node"] / r["spark_vcores_per_cu"]
    idle_usd = r["f2_cu_hours_per_day"] * r["example_usd_per_cu_hour"]
    return {
        "copies": copies,
        "bytes_landed": landed,
        "other_runs": others,
        "orchestration_cu_hours": round(others * r["activity_run_cu_hours"], 4),
        "notebook_cu_on_one_node": notebook,
        "warehouse_cu_per_vnode": round(r["warehouse_cu_per_vcore"] * r["warehouse_vcores_per_vnode"], 3),
        "notebook_hours_that_fill_an_f2_day": r["f2_cu_hours_per_day"] / notebook,
        "f2_cu_hours_per_day": r["f2_cu_hours_per_day"],
        "f2_usd_per_day_at_the_example_price": round(idle_usd, 2),
        "monthly_budget_usd": budget,
        "days_until_one_f2_spends_the_budget": round(budget / idle_usd, 1),
        # Not zero and not a guess. Three durations and the refresh rate are missing.
        "load_cu_hours": None,
    }


def measure() -> dict:
    pipeline = json.loads((REPO / "fabric/pl_land_bronze.DataPipeline/pipeline-content.json").read_text(encoding="utf-8"))["properties"]
    variables = (REPO / "infra" / "variables.tf").read_text(encoding="utf-8")
    budget = int(re.search(r'variable "monthly_budget_usd" \{[^}]*default\s*=\s*(\d+)', variables)[1])
    runs = activity_runs(pipeline)
    return {
        "measured_on": date.today().isoformat(),
        "runs": dict(runs),
        "day": work_out(runs, bytes_landed(generator.build(list(practice_map.load()))), budget),
        "rates": {k: {"value": v, "page": DOCS + page, "says": says} for k, (v, page, says) in RATES.items()},
    }


def main() -> int:
    record = measure()
    dest = REPO / "measurements" / f"capacity-{record['measured_on']}.json"
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(record["day"], indent=1))
    print(f"wrote {dest.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
