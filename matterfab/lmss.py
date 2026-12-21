"""Reads the SALI LMSS ontology, which is the one real dataset in this repo.

LMSS ships as a single OWL file of about 17 MB. Only two of its branches matter here.
Area of Law answers which practice a matter belongs to, and Service answers what kind
of work it is. Everything else in the file is ignored.

The taxonomy is a graph and not a tree. A class can sit under two parents, so
"is this a kind of Service" has to walk every parent and not just the first one.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

OWL = "http://www.w3.org/2002/07/owl#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"

THING = OWL + "Thing"
AREA_OF_LAW = "http://lmss.sali.org/RSYBzf149Mi5KE0YtmpUmr"
SERVICE = "http://lmss.sali.org/RDK1QEdQg1T8B5HQqMK2pZN"
BRANCHES = {"area_of_law": AREA_OF_LAW, "service": SERVICE}


@dataclass(frozen=True)
class LmssClass:
    iri: str
    label: str | None
    parents: tuple[str, ...]
    # No default. Every caller has read this flag from somewhere and should say so.
    deprecated: bool


@dataclass
class Taxonomy:
    classes: dict[str, LmssClass]
    source: dict = field(default_factory=dict)

    def __post_init__(self):
        self._children: dict[str, list[str]] = {}
        for c in self.classes.values():
            for p in c.parents:
                self._children.setdefault(p, []).append(c.iri)

    def ancestors(self, iri: str) -> set[str]:
        """Every class reachable upwards, through all parents and not only the first."""
        seen: set[str] = set()
        queue = deque(self.classes[iri].parents) if iri in self.classes else deque()
        while queue:
            p = queue.popleft()
            if p in seen:
                continue
            seen.add(p)
            if p in self.classes:
                queue.extend(self.classes[p].parents)
        return seen

    def descendants(self, iri: str) -> set[str]:
        seen: set[str] = set()
        queue = deque(self._children.get(iri, []))
        while queue:
            c = queue.popleft()
            if c in seen:
                continue
            seen.add(c)
            queue.extend(self._children.get(c, []))
        return seen

    def in_branch(self, iri: str, branch_root: str) -> bool:
        return iri != branch_root and branch_root in self.ancestors(iri)

    def children(self, iri: str) -> list[str]:
        return list(self._children.get(iri, []))


def parse_owl(path: Path) -> Taxonomy:
    """Parse the full OWL file with the standard library.

    rdflib would read it too. It takes a dependency and most of a minute to load a
    file this size, and the only things needed are labels, parents and the
    deprecated flag. Those are all plain child elements of owl:Class.
    """
    root = ET.parse(path).getroot()
    classes: dict[str, LmssClass] = {}
    for el in root.findall(f"{{{OWL}}}Class"):
        iri = el.get(f"{{{RDF}}}about")
        if not iri:
            continue
        label_el = el.find(f"{{{RDFS}}}label")
        parents = tuple(
            s.get(f"{{{RDF}}}resource")
            for s in el.findall(f"{{{RDFS}}}subClassOf")
            if s.get(f"{{{RDF}}}resource")
        )
        dep = el.find(f"{{{OWL}}}deprecated")
        classes[iri] = LmssClass(
            iri=iri,
            label=label_el.text if label_el is not None else None,
            parents=parents,
            deprecated=dep is not None and (dep.text or "").strip().lower() == "true",
        )
    return Taxonomy(classes)


def extract_branches(tax: Taxonomy) -> dict:
    """Keep the two branches this project maps onto, plus their roots.

    The subset is what gets committed. The full file is 17 MB and is not ours to
    redistribute, so it is fetched at a pinned commit and checked by hash instead.
    """
    keep: set[str] = set()
    for root in BRANCHES.values():
        keep.add(root)
        keep |= tax.descendants(root)
    out = {}
    for iri in sorted(keep):
        c = tax.classes[iri]
        out[iri] = {
            "label": c.label,
            # A parent outside the subset is kept as an IRI anyway. Dropping it would
            # make a class with two parents look like it has one.
            "parents": sorted(c.parents),
            "deprecated": c.deprecated,
        }
    return out


def load_subset(path: Path) -> Taxonomy:
    doc = json.loads(path.read_text(encoding="utf-8"))
    classes = {
        iri: LmssClass(iri, v["label"], tuple(v["parents"]), v["deprecated"])
        for iri, v in doc["classes"].items()
    }
    return Taxonomy(classes, source=doc["source"])


def branch_counts(tax: Taxonomy) -> dict:
    """Counts a reader can check against the published file."""
    out = {}
    for name, root in BRANCHES.items():
        members = tax.descendants(root)
        out[name] = {
            "direct_children": len(tax.children(root)),
            "classes": len(members),
            "with_more_than_one_parent": sum(
                1 for m in members if len(tax.classes[m].parents) > 1
            ),
            "deprecated": sum(1 for m in members if tax.classes[m].deprecated),
        }
    overlap = tax.descendants(AREA_OF_LAW) & tax.descendants(SERVICE)
    out["in_both_branches"] = len(overlap)
    return out
