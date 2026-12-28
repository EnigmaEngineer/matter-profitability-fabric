"""The README's figures are rendered from the newest record, never typed."""

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("render_figures", REPO / "scripts" / "render_figures.py")
render_figures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render_figures)


@pytest.mark.parametrize("kind", ["exports", "watermarks", "gold", "model", "walls", "placement"])
def test_the_figure_block_matches_the_newest_record(kind):
    doc = (REPO / "README.md").read_text(encoding="utf-8")
    assert render_figures.published(doc, kind).splitlines() == render_figures.block(kind).splitlines()


@pytest.mark.parametrize("kind", ["exports", "watermarks", "gold", "model", "walls", "placement"])
def test_the_record_read_is_the_newest_one(kind):
    path, _ = render_figures.newest_record(kind)
    names = sorted(p.name for p in (REPO / "measurements").glob(f"{kind}-*.json"))
    assert path.name == names[-1]


def test_the_prose_figure_for_multiple_parents_matches_the_record():
    """44 is written in prose, outside the rendered block, so it needs its own check."""
    _, rec = render_figures.newest_record()
    b = rec["taxonomy"]["branches"]
    total = b["area_of_law"]["with_more_than_one_parent"] + b["service"]["with_more_than_one_parent"]
    doc = (REPO / "README.md").read_text(encoding="utf-8")
    assert f"there are {total} classes with" in doc


def test_the_prose_timekeeper_count_matches_the_record():
    _, rec = render_figures.newest_record()
    assert f"a firm of {rec['counts']['timekeepers']} timekeepers" in (REPO / "README.md").read_text(encoding="utf-8")
