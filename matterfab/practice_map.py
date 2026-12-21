"""The firm's practice codes and the LMSS classes each one maps to.

A practice management system has its own codes. Reporting by practice area has to
survive a firm renaming a group, so every code maps onto two LMSS classes. One is an
Area of Law and one is a Service.

The checks here are the ones an IRI cannot carry by itself. LMSS IRIs are random
strings, so a typo usually lands on nothing and is easy to catch. A pasted IRI that
belongs to a different class is valid and looks fine. The stored label is what
catches that.
"""

from __future__ import annotations

import json
from pathlib import Path

from matterfab import lmss

MAP_PATH = Path(__file__).resolve().parents[1] / "config" / "practice_map.json"


def load(path: Path = MAP_PATH) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8"))["codes"]


def problems(codes: dict[str, dict], tax: lmss.Taxonomy) -> list[str]:
    """Every reason the map cannot be trusted, rather than the first one."""
    out: list[str] = []
    for code, entry in sorted(codes.items()):
        for slot, root in lmss.BRANCHES.items():
            ref = entry.get(slot)
            if not ref:
                out.append(f"{code}: no {slot}")
                continue
            iri = ref["iri"]
            cls = tax.classes.get(iri)
            if cls is None:
                out.append(f"{code}: {slot} {iri} is not in LMSS {tax.source.get('commit', '')[:12]}")
                continue
            if cls.label != ref["label"]:
                out.append(f"{code}: {slot} {iri} is labelled {cls.label!r} and the map says {ref['label']!r}")
            if not tax.in_branch(iri, root):
                out.append(f"{code}: {slot} {iri} ({cls.label}) is not under the {slot} branch")
            if cls.deprecated:
                out.append(f"{code}: {slot} {iri} ({cls.label}) is deprecated")
    return out
