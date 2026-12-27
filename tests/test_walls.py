"""The role on the paper firm, and the comparison that grades it.

Ada may see Calder and Lindqvist. Ben may see Calder and Kestrel. The figures are worked out
by hand from the rows in tests/test_model.py, one matter at a time.
"""

import json
import re
from pathlib import Path

import pytest

from matterfab import generator, practice_map, walls
from matterfab.model import Model, definition, roles
from test_model import CLIENT, MONTH, NAMES, TITLE, same, star

ADA, BEN = "tk1@firm.example", "tk2@firm.example"
_ = None
NOTHING = (_,) * len(NAMES)

BY_HAND = [
    (ADA, {}, (14, 700, 2, 9800, 0, 9800, 6800, 3000, 6800 / 9800, 4500, 4500, 2300, 4500 / 6800, 4500 / 9800)),
    (BEN, {}, (15.5, 10250 / 15.5, 2, 10250, 550, 9700, 7800, 1900, 7800 / 9700, 4500, 4500, 3300, 4500 / 7800, 4500 / 9700)),
    # Two of the three February invoices, and cash that belongs to January's.
    (ADA, {MONTH: "2026-02"}, (7, 4700 / 7, 2, 4700, 0, 4700, 2400, 2300, 2400 / 4700, 2200, 1200, 1200, 0.5, 1200 / 4700)),
    (BEN, {TITLE: "Partner"}, (3.5, 3650 / 3.5, 1, 3650, 550, 3100, 2900, 200, 2900 / 3100, 2175, 2175, 725, 0.75, 2175 / 3100)),
    (ADA, {CLIENT: "Kestrel"}, NOTHING),
    (BEN, {CLIENT: "Lindqvist"}, NOTHING),
    ("nobody@firm.example", {}, NOTHING),
    ("", {}, NOTHING),
]


@pytest.mark.parametrize("login, where, want", BY_HAND, ids=[f"{u or 'blank'} {' '.join(w.values())}" for u, w, _w in BY_HAND])
def test_every_measure_through_the_role_by_hand(login, where, want):
    got = dict(zip(NAMES, Model(star(), login=login)(*NAMES, **where)))
    assert {n: (got[n], w) for n, w in zip(NAMES, want) if not same(got[n], w)} == {}


def test_one_person_after_another_each_get_their_own():
    """The evaluator remembers answers. Asking for two people in one process is the case."""
    seen = {u: [r[0] for r in Model(star(), login=u).tables["Matter"]["rows"]] for u in (ADA, BEN, "x", ADA.upper(), ADA)}
    assert seen == {ADA: [1, 3], BEN: [1, 2], "x": [], ADA.upper(): [1, 3]}


def test_the_list_itself_shows_a_person_only_their_own_lines():
    assert Model(star(), login=ADA).tables["Matter access"]["rows"] == [[ADA, 1], [ADA, 3]]


def test_a_fact_whose_matter_is_missing_is_not_shown_to_anybody_in_a_role():
    s = star()
    s["dim_matter"] = [m for m in s["dim_matter"] if m["client_name"] != "Lindqvist"]
    assert Model(s)("Worked value") == [11350]
    assert Model(s, login=ADA)("Worked value") == [8700]


def test_a_second_role_opens_the_wall():
    [shipped] = roles().values()
    kestrel = {"Matter": 'Matter[client_name] = "Kestrel"'}
    assert Model(star(), login=ADA, through=[shipped, kestrel])("Worked value", **{CLIENT: "Kestrel"}) == [1550]


def test_a_role_with_no_filter_on_a_table_shows_all_of_it():
    assert Model(star(), login=ADA, through=[{"Calendar": "TRUE ()"}])("Worked value") == [11350]


def test_there_is_one_role_and_it_filters_the_matters_and_the_list():
    assert {name: sorted(filters) for name, filters in roles().items()} == {"Fee earner": ["Matter", "Matter access"]}
    assert [r["name"] for r in definition()["roles"]] == ["Fee earner"]


def test_a_filter_that_cannot_be_read_is_an_error_and_not_an_open_door(tmp_path):
    (tmp_path / "roles").mkdir()
    (tmp_path / "roles" / "a.tmdl").write_text("role Loose\n\tmodelPermission: read\n\n\ttablePermission Matter\n", encoding="utf-8")
    with pytest.raises(ValueError, match="could not read every filter"):
        roles(tmp_path)


def test_no_measure_switches_relationships_while_there_is_a_role():
    """The local evaluator is happy with it. Microsoft's RLS page says it may fail."""
    assert roles()
    text = {m["name"]: m["expression"] for t in definition()["tables"] for m in t["measures"]}
    assert [n for n, e in text.items() if re.search(r"USERELATIONSHIP|CROSSFILTER", e, re.I)] == []


WANT = {"a": ["M1", "M2"], "b": ["M1"], "c": []}
WALLS = [["b", "M2"]]


@pytest.mark.parametrize("seen, said", [
    (WANT, []),
    ({"b": ["M1"]}, []),
    ({**WANT, "stranger": []}, []),
    ({**WANT, "b": ["M1", "M2"]}, ["b can see M2 through a wall"]),
    ({**WANT, "c": ["M2"]}, ["c can see M2"]),
    ({**WANT, "a": ["M2"]}, ["a cannot see M1"]),
    ({**WANT, "stranger": ["M1"]}, ["stranger can see M1"]),
    ({"a": ["M1", "M2"]}, ["b is walled off from M2 and was not asked"]),
    ({**WANT, "b": "no such user"}, ["b got an error: no such user"]),
    ({}, ["b is walled off from M2 and was not asked"]),
])
def test_what_the_comparison_says(seen, said):
    assert walls.problems(WANT, WALLS, seen) == said


def test_the_newest_record_worked_out_again_from_the_firm():
    """With sets and no DAX and no SQL. The access list is read off the raw export fields."""
    firm = generator.build(list(practice_map.load()))
    record = json.loads(sorted((Path(__file__).resolve().parents[1] / "measurements").glob("walls-*.json"))[-1].read_text(encoding="utf-8"))
    login = {t.tk_id: t.upn for t in firm["timekeepers"]}
    everything = {m.matter_id for m in firm["matters"]}
    groups = {t.upn: {m.matter_id for m in firm["matters"] if set(t.practice_codes) & {m.practice_code}} for t in firm["timekeepers"]}
    for m in firm["matters"]:
        groups[login[m.team[0]]].add(m.matter_id)
    blocked = {}
    for w in firm["walls"]:
        blocked.setdefault(login[w["tk_id"]], set()).add(w["matter_id"])
    want = {u: ids - blocked.get(u, set()) for u, ids in groups.items()}
    assert {u: set(ids) for u, ids in record["access"].items()} == want
    # The record is only a copy. The function that wrote it is what grades everything else.
    assert {u: set(ids) for u, ids in walls.access(firm).items()} == want
    assert walls.walled_pairs(firm) == record["walls"]
    assert record["pairs"] == sum(map(len, want.values()))
    assert (record["problems"], record["measures"]["apart"]) == ([], [])
    n = len(firm["walls"])
    assert sorted(map(tuple, record["walls"])) == sorted((u, m) for u, ms in blocked.items() for m in ms)
    assert record["designs"] == {
        "shipped": {"walls_open": 0, "walls_open_after_a_rename": 0, "seen_by_a_stranger": 0,
                    "most_seen_by_a_walled_person": max(len(want[u]) for u in blocked)},
        # The second role shows everything it does not block, and the first one shows the rest.
        "second_role": {"walls_open": sum(m in groups[u] for u, ms in blocked.items() for m in ms), "walls_open_after_a_rename": n,
                        "seen_by_a_stranger": 0, "most_seen_by_a_walled_person": len(everything)},
        "block_list": {"walls_open": 0, "walls_open_after_a_rename": n, "seen_by_a_stranger": len(everything),
                       "most_seen_by_a_walled_person": max(len(everything - ms) for ms in blocked.values())},
    }


def test_nobody_is_kept_from_a_matter_they_recorded_time_on():
    """The rule is groups and responsibility. This is what would show it to be too narrow."""
    firm = generator.build(list(practice_map.load()))
    login, may_see = {t.tk_id: t.upn for t in firm["timekeepers"]}, walls.access(firm)
    assert {(e["tk_id"], e["matter_id"]) for e in firm["entries"] if e["matter_id"] not in may_see[login[e["tk_id"]]]} == set()
