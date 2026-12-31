"""Offline checks for first-draft rubrics (rubric_levels.py) in the three Canvas rubric scripts."""
import importlib.util
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "ursinus_inline_changes"))
pytest.importorskip("frontmatter")
pytest.importorskip("canvasapi")
import rubric_levels as rl
import canvas_sync_rubrics as csr
import ursinus_canvas_update_rubrics as uur

PAGE = """---
layout: assignment
title: "XX101: Essay"
info:
  rubric:
    - weight: 60
      description: Argument
      preemerging: a0
      beginning: a1
      progressing: a2
      proficient: a3
    - weight: 40
      description: Use of first-draft feedback
      preemerging: b0
      beginning: b1
      progressing: b2
      proficient: b3
  first_draft:
    rubric:
      - description: Thesis
        one: t1
        two: t2
        three: t3
      - description: Evidence
        one: e1
        two: e2
        three: e3
---
body
"""


@pytest.fixture
def page(tmp_path):
    p = tmp_path / "asmt-essay.md"
    p.write_text(PAGE)
    return str(p)


def test_final_rubric_unchanged(page):
    rows = csr.read_rubric(page)
    crit = rl.build_criteria(rows, 100)
    assert crit[0]["points"] == 60 and crit[0]["ratings"][1]["points"] == 30 and crit[1]["ratings"][2]["points"] == pytest.approx(34)
    assert [r["description"] for r in crit[0]["ratings"].values()] == ["Pre-Emerging", "Beginning", "Progressing", "Proficient"]
    assert crit[0]["criterion_use_range"] is True and crit[0]["long_description"] == "Argument"


def test_first_draft_is_three_levels_equal_rows(page):
    rows = csr.read_rubric(page, "first_draft")
    crit = rl.build_criteria(rows, 6, "first_draft")
    assert set(crit) == {0, 1}
    assert crit[0]["points"] == 3 and [r["points"] for r in crit[0]["ratings"].values()] == pytest.approx([1, 2, 3])
    assert [r["description"] for r in crit[1]["ratings"].values()] == ["1", "2", "3"]
    assert crit[1]["ratings"][2]["long_description"] == "e3"


def test_validation(page):
    assert csr.validate_rubric(csr.read_rubric(page), page) == []
    assert csr.validate_rubric(csr.read_rubric(page, "first_draft"), page, "first_draft") == []
    bad = [{"description": "x", "one": "a", "two": "b"}]
    assert any("'three'" in p for p in csr.validate_rubric(bad, page, "first_draft"))


def test_missing_first_draft_block(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("---\ninfo:\n  rubric: []\n---\n")
    with pytest.raises(ValueError):
        csr.read_rubric(str(p), "first_draft")


def test_payloads_match_across_scripts(page):
    for section, points in ((None, 100), ("first_draft", 6)):
        a = csr.build_rubric_payload(csr.read_rubric(page, section), 7, "Essay", points, section)
        b = uur.build_rubric_payload_exact(page, 7, "Essay", points, section)
        assert a == b
    assert a["rubric"]["points_possible"] == 6


def test_deliverable_carries_section(tmp_path, page):
    syll = tmp_path / "syllabus.md"
    syll.write_text("""---
schedule:
- deliverables:
  - dtitle: "Essay Due"
    rubricpath: %s
  - dtitle: "Essay First Draft Due"
    points: 6
    rubricpath: %s
    rubricsection: first_draft
---
""" % (page, page))
    found = csr.load_deliverables(str(syll))
    assert [d["section"] for d in found] == [None, "first_draft"]


@pytest.mark.parametrize("value, expected", [('"2.5"', 2.5), ('22.5', 22.5), ('"10"', 10), ('10.0', 10)])
def test_fractional_points(tmp_path, page, monkeypatch, capsys, value, expected):
    syllabus = tmp_path / "syllabus.md"
    syllabus.write_text(f"""---
schedule:
- deliverables:
  - dtitle: Essay Due
    rubricpath: {page}
    points: {value}
---
""")
    [row] = csr.load_deliverables(str(syllabus))
    assert row["points"] == expected
    rubric = csr.read_rubric(page)
    csr.describe(row, rubric, None, None)
    assert f"({expected} points)" in capsys.readouterr().out
    payload = csr.build_rubric_payload(rubric, 7, "Essay", row["points"])
    assert sum(c["points"] for c in payload["rubric"]["criteria"].values()) == pytest.approx(expected)

    seen = []
    monkeypatch.setattr(uur, "ensure_assignment", lambda **kwargs: object())
    monkeypatch.setattr(uur, "replace_assignment_rubric_delete_then_recreate",
                        lambda course, assignment, path, points, section: seen.append(points) or True)
    uur.process_markdown_assignments_only(str(syllabus), object())
    assert seen == [expected]


def test_points_default_and_invalid_values():
    assert rl.deliverable_points({}) == 100
    for value in ("nan", "inf", "invalid"):
        with pytest.raises(ValueError):
            rl.deliverable_points({"points": value})
