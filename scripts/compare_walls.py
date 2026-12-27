"""Compare what scripts/ask_as_each_person.fsx got back with who should see what.

    python scripts/compare_walls.py seen.json

Logins are matched on the part before the @, because test accounts live in a real tenant and
the generated firm does not.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import generator, practice_map, walls  # noqa: E402


def name(login: str) -> str:
    return login.split("@")[0].lower()


def main(path: str) -> int:
    firm = generator.build(list(practice_map.load()))
    seen = {name(u): got for u, got in json.loads(Path(path).read_text(encoding="utf-8")).items()}
    want = {name(u): ids for u, ids in walls.access(firm).items()}
    found = walls.problems(want, [[name(u), m] for u, m in walls.walled_pairs(firm)], seen)
    print("\n".join(found) if found else f"{len(seen)} people asked, every wall held")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
