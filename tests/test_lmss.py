"""The LMSS reader, graded on a small hand written OWL file and on the real subset."""

import json
from pathlib import Path

from matterfab import lmss

REPO = Path(__file__).resolve().parents[1]
SUBSET = REPO / "data" / "lmss" / "lmss-subset.json"
SOURCE = REPO / "config" / "lmss_source.json"

OWL_TEXT = """<?xml version="1.0"?>
<rdf:RDF xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#">
  <owl:Class rdf:about="{area}"><rdfs:label>Area of Law</rdfs:label>
    <rdfs:subClassOf rdf:resource="http://www.w3.org/2002/07/owl#Thing"/></owl:Class>
  <owl:Class rdf:about="{service}"><rdfs:label>Service</rdfs:label>
    <rdfs:subClassOf rdf:resource="http://www.w3.org/2002/07/owl#Thing"/></owl:Class>
  <owl:Class rdf:about="urn:x:disp"><rdfs:label>Dispute Service</rdfs:label>
    <rdfs:subClassOf rdf:resource="{service}"/></owl:Class>
  <owl:Class rdf:about="urn:x:bk"><rdfs:label>Bankruptcy Practice</rdfs:label>
    <rdfs:subClassOf rdf:resource="{service}"/></owl:Class>
  <owl:Class rdf:about="urn:x:settle"><rdfs:label>Settlement Practice</rdfs:label>
    <rdfs:subClassOf rdf:resource="urn:x:bk"/>
    <rdfs:subClassOf rdf:resource="urn:x:disp"/></owl:Class>
  <owl:Class rdf:about="urn:x:old"><rdfs:label>Old Practice</rdfs:label>
    <rdfs:subClassOf rdf:resource="urn:x:disp"/>
    <owl:deprecated rdf:datatype="http://www.w3.org/2001/XMLSchema#boolean">true</owl:deprecated></owl:Class>
  <owl:Class rdf:about="urn:x:tax"><rdfs:label>Tax Law</rdfs:label>
    <rdfs:subClassOf rdf:resource="{area}"/></owl:Class>
  <owl:Class rdf:about="urn:x:both"><rdfs:label>Straddler</rdfs:label>
    <rdfs:subClassOf rdf:resource="{area}"/>
    <rdfs:subClassOf rdf:resource="{service}"/></owl:Class>
  <owl:Class rdf:about="urn:x:currency"><rdfs:label>Currency</rdfs:label>
    <rdfs:subClassOf rdf:resource="http://www.w3.org/2002/07/owl#Thing"/></owl:Class>
</rdf:RDF>
""".format(area=lmss.AREA_OF_LAW, service=lmss.SERVICE)


def small(tmp_path):
    p = tmp_path / "small.owl"
    p.write_text(OWL_TEXT, encoding="utf-8")
    return lmss.parse_owl(p)


def test_a_class_with_two_parents_reaches_both(tmp_path):
    tax = small(tmp_path)
    assert {"urn:x:bk", "urn:x:disp", lmss.SERVICE} <= tax.ancestors("urn:x:settle")


def test_the_second_parent_is_not_dropped(tmp_path):
    """Remove the first parent and the class must still be a Service through the second."""
    tax = small(tmp_path)
    c = tax.classes["urn:x:settle"]
    only_second = lmss.Taxonomy({**tax.classes, c.iri: lmss.LmssClass(c.iri, c.label, ("urn:x:disp",), False)})
    assert only_second.in_branch("urn:x:settle", lmss.SERVICE)


def test_deprecated_is_read_from_the_flag(tmp_path):
    tax = small(tmp_path)
    assert tax.classes["urn:x:old"].deprecated
    assert not tax.classes["urn:x:disp"].deprecated


def test_a_root_is_not_in_its_own_branch(tmp_path):
    tax = small(tmp_path)
    assert not tax.in_branch(lmss.SERVICE, lmss.SERVICE)


def test_the_extract_keeps_both_branches_and_nothing_else(tmp_path):
    out = lmss.extract_branches(small(tmp_path))
    assert "urn:x:currency" not in out
    assert {"urn:x:tax", "urn:x:settle", lmss.AREA_OF_LAW, lmss.SERVICE} <= set(out)
    assert out["urn:x:settle"]["parents"] == ["urn:x:bk", "urn:x:disp"]


def test_the_committed_subset_names_the_pinned_source():
    doc = json.loads(SUBSET.read_text(encoding="utf-8"))
    src = json.loads(SOURCE.read_text(encoding="utf-8"))
    assert doc["source"]["commit"] == src["commit"]
    assert doc["source"]["sha256"] == src["sha256"]


def test_the_real_branches_do_not_overlap():
    """Mapping relies on a class being an area or a service and never both."""
    tax = lmss.load_subset(SUBSET)
    assert lmss.branch_counts(tax)["in_both_branches"] == 0


def test_labels_are_read(tmp_path):
    tax = small(tmp_path)
    assert tax.classes["urn:x:settle"].label == "Settlement Practice"
    assert tax.classes[lmss.SERVICE].label == "Service"


def test_branch_counts_against_hand_counted_values(tmp_path):
    """Counted by reading OWL_TEXT above, not by calling the function being graded.

    The README publishes these counts for the real file, and the record they render
    from is written by this same function. So the record cannot grade it.
    """
    counts = lmss.branch_counts(small(tmp_path))
    assert counts["area_of_law"] == {
        "direct_children": 2, "classes": 2, "with_more_than_one_parent": 1, "deprecated": 0,
    }
    assert counts["service"] == {
        "direct_children": 3, "classes": 5, "with_more_than_one_parent": 2, "deprecated": 1,
    }
    assert counts["in_both_branches"] == 1
