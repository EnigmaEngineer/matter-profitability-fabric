"""Deploy the warehouse item to a local SQL Server and run its T-SQL.

There is no Fabric Warehouse to install. SQL Server 2022 runs the same procedure and views
unchanged. It refuses NOT ENFORCED, so those statements are left out. That makes the two
engines agree about the part that matters. A repeated key goes in without a complaint on
either of them.

What SQL Server cannot say is whether Fabric accepts the file. The build in sql/wh_matter
answers that with Microsoft's own compiler.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ITEM = REPO / "fabric" / "wh_matter.Warehouse"
LAKEHOUSE = REPO / "sql" / "lh_matter" / "silver.sql"
# Views read tables and the procedure reads views, so the order is by what depends on what.
ORDER = ["Security/*.sql", "lake/Views/*.sql", "gold/Tables/*.sql", "build/Views/*.sql",
         "gold/StoredProcedures/*.sql"]
COLLATION = "Latin1_General_100_BIN2_UTF8"


def batches(text: str) -> list[str]:
    return [b.strip() for b in re.split(r"(?mi)^GO\s*$", text) if b.strip()]


def item_files() -> list[Path]:
    return [p for pattern in ORDER for p in sorted(ITEM.glob(pattern))]


def runs_here(batch: str) -> bool:
    return not re.fullmatch(r"ALTER TABLE \S+ ADD CONSTRAINT [^;]+ NOT ENFORCED;", batch)


def connect(database: str = "master", autocommit: bool = True):
    import pymssql

    # Always this machine. deploy() drops two databases by name, and an address from the
    # environment could point that at something real.
    return pymssql.connect(server="127.0.0.1", port=os.environ.get("MSSQL_PORT", "1433"), user="sa",
                           password=os.environ["MSSQL_SA_PASSWORD"], database=database,
                           autocommit=autocommit)


def deploy() -> None:
    with connect() as master, master.cursor() as c:
        for db in ("wh_matter", "lh_matter"):
            c.execute(f"IF DB_ID('{db}') IS NOT NULL "
                      f"BEGIN ALTER DATABASE {db} SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE {db}; END")
            c.execute(f"CREATE DATABASE {db} COLLATE {COLLATION}")
            # Fabric runs everything under snapshot isolation.
            c.execute(f"ALTER DATABASE {db} SET ALLOW_SNAPSHOT_ISOLATION ON")
    with connect("lh_matter") as lake, lake.cursor() as c:
        for b in batches(LAKEHOUSE.read_text(encoding="utf-8")):
            c.execute(b)
    with connect("wh_matter") as wh, wh.cursor() as c:
        for path in item_files():
            for b in batches(path.read_text(encoding="utf-8")):
                if runs_here(b):
                    c.execute(b)


def lake_columns() -> dict[str, list[tuple[str, str]]]:
    """Table to columns and types, read out of the DDL."""
    out = {}
    for b in batches(LAKEHOUSE.read_text(encoding="utf-8")):
        m = re.fullmatch(r"CREATE TABLE silver\.(\w+) \((.*)\);", b, re.S)
        if m:
            out[m[1]] = re.findall(r"(\w+) (VARCHAR\(8000\)|DATE|BIGINT) NULL", m[2])
    return out


def fill(conn, table: str, rows: list[dict]) -> None:
    """Replace one silver table with these rows."""
    names = [n for n, _ in lake_columns()[table]]
    with conn.cursor() as c:
        c.execute(f"TRUNCATE TABLE lh_matter.silver.{table}")
        marks = ", ".join(["%s"] * len(names))
        # 1000 rows is the most a VALUES list takes, and a statement per row is slow.
        for i in range(0, len(rows), 200):
            part = rows[i:i + 200]
            c.execute(f"INSERT INTO lh_matter.silver.{table} ({', '.join(names)}) VALUES "
                      + ", ".join([f"({marks})"] * len(part)),
                      tuple(r.get(n) for r in part for n in names))


def query(conn, sql: str, *args) -> list[tuple]:
    with conn.cursor() as c:
        c.execute(sql, args or None)
        return [tuple(r) for r in c.fetchall()]


def load_gold(conn, load_date: str) -> None:
    with conn.cursor() as c:
        c.execute("EXEC gold.load_gold @load_date = %s", (load_date,))
        # pymssql raises an error from inside a procedure only when the results are read.
        while c.nextset():
            pass
