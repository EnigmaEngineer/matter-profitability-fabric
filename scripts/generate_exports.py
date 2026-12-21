"""Generate the synthetic firm and write both export shapes.

    python scripts/generate_exports.py

Writes data/exports/<as of date>/ (ignored by git) and a record under measurements/
naming every file with its row count and hash. The record is what gets committed,
so a later run can tell whether the generator still produces the same firm.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import exports, generator, lmss, practice_map  # noqa: E402

SUBSET = REPO / "data" / "lmss" / "lmss-subset.json"


def main() -> int:
    codes = practice_map.load()
    tax = lmss.load_subset(SUBSET)
    bad = practice_map.problems(codes, tax)
    if bad:
        # Generating matters under a code that does not map would put rows in bronze
        # that no practice area report can ever show.
        print("\n".join(bad), file=sys.stderr)
        return 1

    firm = generator.build(list(codes))
    out = REPO / "data" / "exports" / firm["as_of"].isoformat()
    if out.exists():
        shutil.rmtree(out)
    files = exports.write(firm, out)

    record = {
        "measured_on": date.today().isoformat(),
        "generator_seed": firm["seed"],
        "as_of": firm["as_of"].isoformat(),
        "files": exports.describe(files, out),
        "counts": {k: len(firm[k]) for k in
                   ("timekeepers", "clients", "matters", "walls", "entries", "invoices", "payments")},
        "totals_cents": {
            "worked_at_stamped_rate": sum(e["worked_cents"] for e in firm["entries"]),
            "billed": sum(i["billed_cents"] for i in firm["invoices"]),
            "collected": sum(p["amount_cents"] for p in firm["payments"]),
        },
        "taxonomy": {
            "lmss_commit": tax.source["commit"],
            "mapped_practice_codes": len(codes),
            "branches": lmss.branch_counts(tax),
        },
    }
    dest = REPO / "measurements" / f"exports-{record['measured_on']}.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files under {out.relative_to(REPO)}")
    print(f"wrote {dest.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
