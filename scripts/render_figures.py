"""Render the README's figure blocks from the newest records under measurements/.

    python scripts/render_figures.py          print the blocks
    python scripts/render_figures.py --write  replace them in README.md

The README never carries a figure typed by hand. The test in tests/test_readme.py
renders each block again and compares it line for line.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"


def newest_record(kind: str = "exports") -> tuple[Path, dict]:
    path = sorted((REPO / "measurements").glob(f"{kind}-*.json"))[-1]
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


ARM_NAMES = {
    "worked_on_after": "worked_on > mark, merge",
    "recorded_on_after": "recorded_on > mark, merge",
    "recorded_on_from_append": "recorded_on >= mark, append",
    "recorded_on_from_merge": "recorded_on >= mark, merge",
    "shipped": "silver.py",
}


def render_watermarks(path: Path, r: dict) -> str:
    def row(name, a):
        return f"  {ARM_NAMES[name]:<28} {a['lost_rows']:>5} {usd(a['lost_cents']):>14} {a['extra_copies']:>7}"

    return "\n".join([
        f"from {path.relative_to(REPO).as_posix()}",
        "",
        f"{len(r['drops'])} drops, {r['drops'][0]} to {r['drops'][-1]}. "
        f"{r['entries_after_the_first_drop']} of {r['entries_in_the_final_drop']} entries arrive after the first.",
        "",
        f"  {'load':<28} {'lost':>5} {'lost USD':>14} {'copies':>7}",
        *[row(n, r["clean"][n]) for n in ARM_NAMES],
        "",
        "same drops, one entry recorded in 2206",
        *[row(n, a) for n, a in r["one_date_in_2206"].items()],
    ])


BLOCKS = {"exports": render, "watermarks": render_watermarks}


def markers(kind: str) -> tuple[str, str]:
    return f"<!-- {kind}:start -->", f"<!-- {kind}:end -->"


def block(kind: str) -> str:
    start, end = markers(kind)
    return f"{start}\n```\n{BLOCKS[kind](*newest_record(kind))}\n```\n{end}"


def published(doc: str, kind: str) -> str:
    start, end = markers(kind)
    return doc[doc.index(start):doc.index(end) + len(end)]


def main(argv=None) -> int:
    if argv and "--write" in argv:
        doc = README.read_text(encoding="utf-8")
        for kind in BLOCKS:
            doc = doc.replace(published(doc, kind), block(kind))
        README.write_text(doc, encoding="utf-8", newline="\n")
    else:
        print("\n\n".join(block(kind) for kind in BLOCKS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
