"""Who should see which matter, worked out from the firm and not from the warehouse.

The same comparison grades whatever answered. Today that is the local evaluator. With a
workspace it is Fabric, asked over XMLA as each person by scripts/ask_as_each_person.fsx.
"""

from __future__ import annotations


def access(firm: dict) -> dict[str, list[str]]:
    """Login to matters. Own groups and own matters, less the walls."""
    walled = {(w["tk_id"], w["matter_id"]) for w in firm["walls"]}
    return {t.upn: sorted(m.matter_id for m in firm["matters"]
                          if (m.practice_code in t.practice_codes or m.team[0] == t.tk_id)
                          and (t.tk_id, m.matter_id) not in walled)
            for t in firm["timekeepers"]}


def walled_pairs(firm: dict) -> list[list[str]]:
    login = {t.tk_id: t.upn for t in firm["timekeepers"]}
    return sorted([login[w["tk_id"]], w["matter_id"]] for w in firm["walls"])


def problems(expected: dict[str, list[str]], walls: list[list[str]], seen: dict[str, list[str] | str]) -> list[str]:
    """Every way the answers differ. `seen` has a list of matters per login, or an error text.

    Asking only some people is allowed, because each one needs a real account. Leaving out a
    walled one is not. An error is a problem too. It shows no matters and proves nothing.
    """
    out = [f"{login} is walled off from {matter} and was not asked" for login, matter in walls if login not in seen]
    for login, got in sorted(seen.items()):
        if isinstance(got, str):
            out.append(f"{login} got an error: {got}")
            continue
        want = expected.get(login, [])
        out += [f"{login} can see {m}" + (" through a wall" if [login, m] in walls else "") for m in sorted(set(got) - set(want))]
        out += [f"{login} cannot see {m}" for m in sorted(set(want) - set(got))]
    return out
