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


JOIN_NAMES = {
    "as_of": "gold, as of the day worked",
    "stamped": "rate stamped when recorded",
    "latest_rate": "everybody's latest rate",
    "between": "BETWEEN on the period dates",
}
LOAD_NAMES = {
    "as_of": "gold",
    "insert_only": "facts inserted once",
    "dated_by_load": "periods dated by the load",
}


def render_gold(path: Path, r: dict) -> str:
    def rows(names, arms):
        right = arms["as_of"]["standard_cents"]
        yield f"  {'':<28} {'extra':>5} {'wrong':>6} {'total USD':>14} {'off by USD':>12}"
        for k, name in names.items():
            a = arms[k]
            yield (f"  {name:<28} {a['extra_rows']:>5} {a['rows_at_another_value']:>6} "
                   f"{usd(a['standard_cents']):>14} {usd(a['standard_cents'] - right):>12}")

    f, n = r["facts"], r["loads"]
    moved = [l for l in n if l["entries_moved_to_another_period"]]
    off = sum(abs(x) for l in n for pair in l["off_from_bronze"].values() for x in pair)
    return "\n".join([
        f"from {path.relative_to(REPO).as_posix()}",
        "",
        f"fact_time_entry {f['fact_time_entry']['rows']} rows  {usd(f['fact_time_entry']['cents'])} at standard rates",
        f"fact_billing    {f['fact_billing']['rows']} rows  {usd(f['fact_billing']['cents'])} billed",
        f"fact_collection {f['fact_collection']['rows']} rows  {usd(f['fact_collection']['cents'])} collected",
        f"{len(n)} loads, off from bronze by {off} rows and cents in total",
        *[f"load of {l['load_date']} moved {l['entries_moved_to_another_period']} entries to another rate period" for l in moved],
        "",
        "every entry, joined to a rate another way",
        *rows(JOIN_NAMES, r["joins"]),
        "",
        f"entries worked since {r['loading']['since']}, loaded another way",
        *rows(LOAD_NAMES, r["loading"]),
    ])


def render_model(path: Path, r: dict) -> str:
    c, t, q = r["compared"], r["total"], r["quarter"]
    dollars = lambda name: f"{t[name]:,.2f}"  # noqa: E731
    lines = [
        f"from {path.relative_to(REPO).as_posix()}, {r['evaluator']}",
        "",
        f"{c['measures']} measures over {sum(c['slices'].values())} slices, {c['values']} values against SQL. {len(c['apart'])} differ.",
        "",
        f"  worked       {dollars('Worked value'):>14}      collected    {dollars('Collected'):>14}",
        f"  on invoices  {dollars('Value of billed work'):>14}      still owed   {dollars('Still owed'):>14}",
        f"  billed       {dollars('Billed'):>14}      not billed   {dollars('Not yet billed'):>14}",
        f"  billing realization {t['Billing realization']:.1%}   collection rate {t['Collection rate']:.1%}   overall {t['Overall realization']:.1%}",
        "",
        f"Q{q['quarter']} {q['year']}, collection rate by matter",
        f"  matters billed {q['billed_matters']}, still owing {q['still_owed']:,.2f}",
        f"  blank without the + 0  {q['blank_without_zero']:>3}, owing {q['still_owed_by_the_blank_ones']:,.2f}",
        f"  blank as shipped       {q['blank_as_shipped']:>3}",
        "",
        "one month, two readings of the same rate       over 100%   highest           as shipped",
    ]
    for name, label in (("collection", "cash received / billed"), ("realization", "billed / worked")):
        m = r["months"][name]
        h = m["highest"]
        lines.append(f"  {label:<44} {m['over_100_percent']:>2} of {m['months']}   {h['bare']:.1%} {h['month']}   {h['shipped']:.1%}")
    return "\n".join(lines)


DESIGN_NAMES = {
    "shipped": "allow list, one role",
    "second_role": "walls in a second role",
    "block_list": "block list, one role",
}


def render_walls(path: Path, r: dict) -> str:
    m, n = r["measures"], len(r["walls"])
    return "\n".join([
        f"from {path.relative_to(REPO).as_posix()}, {r['evaluator']}",
        "",
        f"{r['logins']} logins, {r['matters']} matters, {r['pairs']} pairs allowed, {n} walls",
        f"  {len(r['problems'])} pairs wrong. {m['values']} measure values against SQL, {len(m['apart'])} differ.",
        "",
        f"  {'':<24} {'walls':>10} {'after a':>10} {'most a walled':>14} {'a login':>10}",
        f"  {'':<24} {'open':>10} {'rename':>10} {'person sees':>14} {'not listed':>10}",
        *[f"  {name:<24} {'%d of %d' % (d['walls_open'], n):>10} {'%d of %d' % (d['walls_open_after_a_rename'], n):>10} "
          f"{d['most_seen_by_a_walled_person']:>14} {d['seen_by_a_stranger']:>10}"
          for name, d in ((DESIGN_NAMES[k], r["designs"][k]) for k in DESIGN_NAMES)],
    ])


ARMS = {
    "sql_asked_in_sql": "rule in SQL, asked in SQL",
    "model_role": "role in the model",
    "sql_behind_a_report": "rule in SQL, fixed identity",
    "sql_behind_a_report_let_through": "  the same, identity let through",
    "both_let_through": "  and with the role as well",
}


def render_placement(path: Path, r: dict) -> str:
    n, late = r["walls"], r["new_wall_before_a_refresh"]["still_open"]
    read = r["largest_bill_read_from_errors"]
    hold = {True: "open", False: "closed"}
    return "\n".join([
        f"from {path.relative_to(REPO).as_posix()}",
        "",
        f"{r['logins']} logins, {r['matters']} matters, {r['pairs']} pairs allowed, {n} walls",
        "",
        f"  {'':<34} {'hidden':>7} {'shown':>7} {'walls':>7}",
        f"  {'':<34} {'wrongly':>7} {'wrongly':>7} {'open':>7}",
        *[f"  {ARMS[k]:<34} {r['arms'][k]['missing']:>7} {r['arms'][k]['extra']:>7} {'%d of %d' % (r['arms'][k]['walls_open'], n):>7}" for k in ARMS],
        "",
        f"  a new wall before the next refresh   SQL {hold[late['sql']]}, model {hold[late['model']]}",
        f"  largest line behind a wall, read from SQL errors   {sum(x['right'] for x in read)} of {len(read)}, "
        f"{max(x['questions'] for x in read)} queries each",
        "  gold.load_gold with the rule on",
        *[f"    {k:<22} {r['load_gold'][k]}" for k in ("rule applies to it", "let through")],
    ])


def render_capacity(path: Path, r: dict) -> str:
    d = r["day"]
    f2, runs = d["f2_cu_hours_per_day"], d["orchestration_cu_hours"]
    return "\n".join([
        f"from {path.relative_to(REPO).as_posix()}, rates read that day",
        "",
        "one load",
        f"  {'%d copies, %.1f MB' % (d['copies'], d['bytes_landed'] / 1e6):<24} 1.5 CU per unit of throughput   not timed",
        f"  {'%d other activity runs' % d['other_runs']:<24} {runs} CU hours",
        f"  {'silver notebook':<24} {'%g CU on one medium node' % d['notebook_cu_on_one_node']:<31} not timed",
        f"  {'gold':<24} {'%s CU per four cores' % d['warehouse_cu_per_vnode']:<31} not timed",
        f"  {'model refresh':<24} {'no rate found':<31} not timed",
        f"  {'in total':<24} {'not known' if d['load_cu_hours'] is None else d['load_cu_hours']}",
        "",
        "one F2 left on for a day",
        f"  {f2} CU hours. The {d['other_runs']} runs above are {runs / f2:.2%} of it.",
        f"  the notebook would have to run {d['notebook_hours_that_fill_an_f2_day']:g} hours to fill it",
        f"  {d['f2_usd_per_day_at_the_example_price']:.2f} USD at the price in Microsoft's examples",
        f"  the {d['monthly_budget_usd']} USD monthly budget lasts {d['days_until_one_f2_spends_the_budget']} days",
    ])


BLOCKS = {"exports": render, "watermarks": render_watermarks, "gold": render_gold, "model": render_model,
          "walls": render_walls, "placement": render_placement, "capacity": render_capacity}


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
