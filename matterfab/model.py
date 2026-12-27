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


def roles(folder: Path = ITEM / "definition") -> dict[str, dict[str, str]]:
    """Role to table to filter. The reader above finds the roles and returns every filter empty,
    and an empty filter means everybody sees everything."""
    out = {}
    for p in sorted((folder / "roles").glob("*.tmdl")):
        text = p.read_text(encoding="utf-8")
        name = re.search(r"^role (.+)$", text, re.M)[1].strip("'")
        out[name] = {t.strip("'"): " ".join(f.split()) for t, f in re.findall(
            r"^\ttablePermission ('[^']+'|\w+) =(.*(?:\n\t\t.*)*)", text, re.M)}
        if len(out[name]) != text.count("tablePermission") or not all(out[name].values()):
            raise ValueError(f"could not read every filter in {p.name}")
    return out


class Model:
    """The model over a star held in memory. `star` maps a warehouse table to rows as dicts.

    With `login` it is what that person sees through `through`, a list of roles. Without one it
    is what a workspace admin sees, because roles do not apply to them.
    """

    def __init__(self, star: dict[str, list[dict]], measures: dict[str, str] | None = None,
                 login: str | None = None, through: list[dict[str, str]] | None = None):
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
        if login is not None:
            self.secure(login, list(roles().values()) if through is None else through)

    def secure(self, login: str, through: list[dict[str, str]]) -> None:
        """Take out the rows this login may not see, and then the facts that hang off them."""
        kept = {}
        for table in {t for role in through for t in role}:
            # A row survives if any role lets it through. A role that says nothing about a table
            # shows all of it.
            keep = set()
            for role in through:
                keep |= self._passes(table, role[table], login) if table in role else set(range(len(self.tables[table]["rows"])))
            kept[table] = [r for i, r in enumerate(self.tables[table]["rows"]) if i in keep]
        for table, rows in kept.items():
            self.tables[table] = {**self.tables[table], "rows": rows}
        for r in self.relationships:
            if r["ToTable"] in kept:
                one, many = self.tables[r["ToTable"]], self.tables[r["FromTable"]]
                keys = {row[one["columns"].index(r["ToColumn"])] for row in one["rows"]}
                at = many["columns"].index(r["FromColumn"])
                self.tables[r["FromTable"]] = {**many, "rows": [row for row in many["rows"] if row[at] in keys]}

    def _passes(self, table: str, rule: str, login: str) -> set[int]:
        # The evaluator answers USERPRINCIPALNAME with an empty string. Replacing its function
        # is worse, because it remembers the first person's answer and gives it to the next.
        rule = re.sub(r"USERPRINCIPALNAME \(\)", lambda _: '"' + login.replace('"', '""') + '"', rule)
        t = self.tables[table]
        numbered = {"columns": [*t["columns"], "_row"], "rows": [[*r, i] for i, r in enumerate(t["rows"])]}
        got = self.engine.evaluate_measures_batch(
            ["visible"], {**self.tables, table: numbered},
            {"visible": f"CONCATENATEX ( FILTER ( '{table}', {rule} ), '{table}'[_row], \",\" )"}, {}, relationships=[])
        return {int(i) for i in (got["visible"] or "").split(",") if i}

    def __call__(self, *names: str, **where) -> list:
        """Measures under a filter. Calendar__year_month="2026-01" filters that column."""
        context = {k.replace("__", "."): v if isinstance(v, list) else [v] for k, v in where.items()}
        got = self.engine.evaluate_measures_batch(list(names), self.tables, self.measures, context,
                                                  relationships=self.relationships)
        return [got[n] for n in names]


def _value(v):
    return datetime(v.year, v.month, v.day) if isinstance(v, date) else v
