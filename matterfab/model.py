"""Evaluate the semantic model's own measures without Fabric.

The measures and relationships are read out of the TMDL files that would be deployed, so
nothing here restates one. The evaluator is pbix-mcp, a DAX engine written in Python by
somebody else. It is not Analysis Services. scripts/measure_model.py and the hand worked
fixture are what say how far to believe it on these measures.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ITEM = REPO / "fabric" / "sm_matter.SemanticModel"


def definition(folder: Path = ITEM / "definition") -> dict:
    from pbix_mcp.formats import tmdl_reader

    return tmdl_reader.parse_tmdl_folder(str(folder))


def source_tables(folder: Path = ITEM / "definition") -> dict[str, str]:
    """Model table to warehouse table. The reader above skips Direct Lake sources."""
    out = {}
    for p in sorted((folder / "tables").glob("*.tmdl")):
        text = p.read_text(encoding="utf-8")
        name = re.search(r"^table (.+)$", text, re.M)[1].strip("'")
        out[name] = re.search(r"^\t+entityName: (\w+)$", text, re.M)[1]
    return out


class Model:
    """The model over a star held in memory. `star` maps a warehouse table to rows as dicts."""

    def __init__(self, star: dict[str, list[dict]], measures: dict[str, str] | None = None):
        from pbix_mcp.dax import engine

        self.engine = engine
        d = definition()
        self.measures = {m["name"]: m["expression"] for t in d["tables"] for m in t["measures"]}
        self.measures |= measures or {}
        self.relationships = [
            {"FromTable": r["from_table"], "FromColumn": r["from_column"], "ToTable": r["to_table"],
             "ToColumn": r["to_column"], "IsActive": int(r["is_active"])}
            for r in d["relationships"]]
        sources = source_tables()
        self.tables = {}
        for t in d["tables"]:
            columns = [c["name"] for c in t["columns"]]
            rows = [[_value(r[c]) for c in columns] for r in star[sources[t["name"]]]]
            self.tables[t["name"]] = {"columns": columns, "rows": rows}

    def __call__(self, *names: str, **where) -> list:
        """Measures under a filter. Calendar__year_month="2026-01" filters that column."""
        context = {k.replace("__", "."): v if isinstance(v, list) else [v] for k, v in where.items()}
        got = self.engine.evaluate_measures_batch(list(names), self.tables, self.measures, context,
                                                  relationships=self.relationships)
        return [got[n] for n in names]


def _value(v):
    return datetime(v.year, v.month, v.day) if isinstance(v, date) else v
