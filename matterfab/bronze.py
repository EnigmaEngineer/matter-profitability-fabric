"""Where bronze files live, and a local stand in for the pipeline that lands them.

In Fabric the files arrive through fabric/pl_land_bronze.DataPipeline. Here they are
written by land(). Both have to agree with what silver reads, so the paths are in one
place and tests/test_pipeline_item.py compares the pipeline JSON against them.

Bronze is the bytes as received. CSV stays CSV. An API walk becomes one file with one
page document per line, because Spark reading multi line JSON takes the first document
in a file and drops the rest without a word.
"""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

from matterfab import exports

SFTP_ENTITIES = ("timekeepers", "rates", "clients", "matters", "ethical_walls", "time_entries")
REST_ENTITIES = ("invoices", "payments")
PAGES_FILE = "pages.jsonl"


def folder(source: str, entity: str, load_date: str) -> str:
    return f"bronze/{source}/{entity}/load_date={load_date}"


def csv_path(entity: str, load_date: str) -> str:
    return f"{folder('sftp', entity, load_date)}/{entity}.csv"


def pages_path(entity: str, load_date: str) -> str:
    return f"{folder('rest', entity, load_date)}/{PAGES_FILE}"


def land(firm: dict, files_root: Path, load_date: date) -> None:
    """Export the firm, then file it the way the pipeline does."""
    day = load_date.isoformat()
    staging = files_root / "_staging"
    exports.write(firm, staging)
    for entity in SFTP_ENTITIES:
        dest = files_root / csv_path(entity, day)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(staging / "sftp" / f"{entity}.csv", dest)
    for entity in REST_ENTITIES:
        dest = files_root / pages_path(entity, day)
        dest.parent.mkdir(parents=True, exist_ok=True)
        cursor, lines = "page-0001", []
        while cursor:
            page = json.loads((staging / "rest" / entity / f"{cursor}.json").read_text(encoding="utf-8"))
            lines.append(json.dumps(page, separators=(",", ":")))
            cursor = page["next_cursor"]
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    shutil.rmtree(staging)
