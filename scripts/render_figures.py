"""Render the README's figure block from the newest record under measurements/.

    python scripts/render_figures.py          print the block
    python scripts/render_figures.py --write  replace it in README.md

The README never carries a figure typed by hand. The test in tests/test_readme.py
renders this block again and compares it line for line.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
START = "<!-- figures:start -->"
END = "<!-- figures:end -->"


def newest_record() -> tuple[Path, dict]:
    path = sorted((REPO / "measurements").glob("exports-*.json"))[-1]
    return path, json.loads(path.read_text(encoding="utf-8"))


def usd(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def render(path: Path, r: dict) -> str:
    t = r["taxonomy"]
    a, s = t["branches"]["area_of_law"], t["branches"]["service"]
    c = r["counts"]
    tot = r["totals_cents"]
    lines = [
        f"from {path.relative_to(REPO).as_posix()}",
        "",
        f"LMSS at {t['lmss_commit'][:12]}, real",
        f"  Area of Law   {a['classes']:>4} classes  {a['direct_children']:>3} top level  "
        f"{a['with_more_than_one_parent']:>3} with two or more parents",
        f"  Service       {s['classes']:>4} classes  {s['direct_children']:>3} top level  "
        f"{s['with_more_than_one_parent']:>3} with two or more parents",
        f"  practice codes mapped {t['mapped_practice_codes']}",
        "",
        f"exports as of {r['as_of']}, synthetic, seed {r['generator_seed']}",
        f"  timekeepers {c['timekeepers']}  clients {c['clients']}  matters {c['matters']}  walls {c['walls']}",
        f"  time entries {c['entries']}  invoices {c['invoices']}  payments {c['payments']}",
        f"  worked USD    {usd(tot['worked_at_stamped_rate']):>16}   at the rate stamped when recorded",
        f"  billed USD    {usd(tot['billed']):>16}",
        f"  collected USD {usd(tot['collected']):>16}",
    ]
    return "\n".join(lines)


def block(text: str) -> str:
    return f"{START}\n```\n{text}\n```\n{END}"


def main(argv=None) -> int:
    path, rec = newest_record()
    out = block(render(path, rec))
    if argv and "--write" in argv:
        doc = README.read_text(encoding="utf-8")
        i, j = doc.index(START), doc.index(END) + len(END)
        README.write_text(doc[:i] + out + doc[j:], encoding="utf-8", newline="\n")
    else:
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
