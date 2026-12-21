"""The practice code map checked against the real LMSS subset.

Each control below names the check it is meant to break. A control that passes
means the check it names is not doing anything.
"""

import copy
from pathlib import Path

from matterfab import generator, lmss, practice_map

REPO = Path(__file__).resolve().parents[1]
TAX = lmss.load_subset(REPO / "data" / "lmss" / "lmss-subset.json")
CODES = practice_map.load()


def test_the_real_map_has_no_problems():
    assert practice_map.problems(CODES, TAX) == []


def test_swapping_area_and_service_is_caught_by_the_branch_check():
    bad = copy.deepcopy(CODES)
    e = bad["CORP-MA"]
    e["area_of_law"], e["service"] = e["service"], e["area_of_law"]
    found = practice_map.problems(bad, TAX)
    assert any("not under the area_of_law branch" in p for p in found)
    assert any("not under the service branch" in p for p in found)


def test_a_valid_iri_for_the_wrong_class_is_caught_by_the_label():
    """The case an IRI alone cannot catch. Both IRIs exist and both are Areas of Law."""
    bad = copy.deepcopy(CODES)
    bad["TAX-ADV"]["area_of_law"]["iri"] = CODES["CORP-MA"]["area_of_law"]["iri"]
    found = practice_map.problems(bad, TAX)
    assert found == [
        f"TAX-ADV: area_of_law {CODES['CORP-MA']['area_of_law']['iri']} is labelled "
        f"'Corporate Law' and the map says 'Tax and Revenue Law'"
    ]


def test_an_iri_missing_from_the_taxonomy_is_caught():
    bad = copy.deepcopy(CODES)
    bad["IP-LIC"]["service"]["iri"] = "http://lmss.sali.org/Rnotarealclass"
    assert any("is not in LMSS" in p for p in practice_map.problems(bad, TAX))


def test_a_deprecated_class_is_caught():
    """No class in the two real branches is deprecated today, so this marks one."""
    iri = CODES["RE-LEASE"]["service"]["iri"]
    c = TAX.classes[iri]
    marked = lmss.Taxonomy({**TAX.classes, iri: lmss.LmssClass(c.iri, c.label, c.parents, True)},
                           source=TAX.source)
    assert any("deprecated" in p for p in practice_map.problems(CODES, marked))


def test_every_code_the_generator_uses_is_mapped():
    firm = generator.build(list(CODES))
    used = {m.practice_code for m in firm["matters"]}
    assert used <= set(CODES)
    assert used == set(CODES), "a mapped code with no matters is a practice nobody can test"

