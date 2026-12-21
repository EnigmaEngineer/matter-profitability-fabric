"""Fetch LMSS at a pinned commit, check it, and rebuild the committed subset.

    python scripts/fetch_lmss.py            fetch if missing, then rebuild the subset
    python scripts/fetch_lmss.py --verify   rebuild in memory and fail if it differs

The URL names a commit and not a branch. A branch moves, and the mapping in
config/practice_map.json was checked against one particular version of the taxonomy.
A new LMSS release is a deliberate bump of config/lmss_source.json and not
something that arrives on the next run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from matterfab import lmss  # noqa: E402

SOURCE = REPO / "config" / "lmss_source.json"
OWL_PATH = REPO / "data" / "lmss" / "LMSS.owl"
SUBSET = REPO / "data" / "lmss" / "lmss-subset.json"


def raw_url(src: dict) -> str:
    owner_repo = src["repository"].removeprefix("github.com/")
    return f"https://raw.githubusercontent.com/{owner_repo}/{src['commit']}/{src['path']}"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(src: dict, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(raw_url(src), timeout=120) as resp, tmp.open("wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)
    tmp.replace(dest)


def check(src: dict, path: Path) -> None:
    size = path.stat().st_size
    digest = sha256_of(path)
    if size != src["size_bytes"] or digest != src["sha256"]:
        raise SystemExit(
            f"{path} is {size} bytes with sha256 {digest}. "
            f"The pinned source says {src['size_bytes']} bytes and {src['sha256']}."
        )


def build_subset(src: dict) -> str:
    tax = lmss.parse_owl(OWL_PATH)
    doc = {
        "source": {k: src[k] for k in ("repository", "commit", "path", "sha256")},
        "roots": lmss.BRANCHES,
        "classes": lmss.extract_branches(tax),
    }
    return json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)

    src = json.loads(SOURCE.read_text(encoding="utf-8"))
    if not OWL_PATH.exists():
        fetch(src, OWL_PATH)
    check(src, OWL_PATH)

    text = build_subset(src)
    if args.verify:
        if not SUBSET.exists() or SUBSET.read_text(encoding="utf-8") != text:
            print(f"{SUBSET.relative_to(REPO)} does not match the pinned source", file=sys.stderr)
            return 1
        print(f"{SUBSET.relative_to(REPO)} matches {src['commit'][:12]}")
        return 0
    SUBSET.write_text(text, encoding="utf-8")
    print(f"wrote {SUBSET.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
